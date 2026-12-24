"""Edit-API contract tests: POST /api/edit requests and answers (contract/edit.schema.json).

One valid and at least one invalid payload per operation; every answer example validates
against ``EditAnswer`` and matches its HTTP status; the example requests address rows and
records that exist in ``renovation.json``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

jsonschema = pytest.importorskip("jsonschema", reason="dev dependency jsonschema not installed")

pytestmark = pytest.mark.unit

OPS = (
    "add_row",
    "set_row_text",
    "delete_rows",
    "move_rows",
    "indent_rows",
    "add_requirement",
    "set_field",
    "delete_requirement",
    "change_kind",
    "set_tag",
    "add_column",
    "rename_column",
    "move_column",
    "remove_column",
)

PLAN_OPS = ("set_calendar", "set_calendar_days", "add_person", "set_person", "delete_person")

PLAN_REQUESTS: dict[str, Any] = json.loads(
    (
        Path(__file__).resolve().parents[2] / "contract" / "examples" / "plan-edit-requests.json"
    ).read_text(encoding="utf-8")
)


def _drop(key: str) -> Any:
    def change(body: dict[str, Any]) -> None:
        del body[key]

    return change


def _set(key: str, value: Any) -> Any:
    def change(body: dict[str, Any]) -> None:
        body[key] = value

    return change


# op -> (why it is invalid, change applied to the valid example)
INVALID: dict[str, list[tuple[str, Any]]] = {
    "add_row": [
        ("requirements are added with add_requirement", _set("kind", "req")),
        ("an empty new row is never sent", _set("text", "")),
    ],
    "set_row_text": [
        ("titles and notes are always in register.yaml", _set("row", {"id": "L1-LIB-012"})),
    ],
    "delete_rows": [("nothing to delete", _set("rows", []))],
    "move_rows": [("after is required (null for the top)", _drop("after"))],
    "indent_rows": [("one level at a time", _set("delta", 2))],
    "add_requirement": [
        ("kind is required (D53)", _drop("kind")),
        ("only requirement or assumption", _set("kind", "title")),
    ],
    "set_field": [
        ("a fingerprint has 12 hex characters", _set("fingerprint", "XYZ")),
        ("value is text or null", _set("value", 3)),
    ],
    "delete_requirement": [("the fingerprint is required", _drop("fingerprint"))],
    "change_kind": [("a kind of the register only", _set("kind", "milestone"))],
    "set_tag": [("clear with null, not an empty text", _set("value", ""))],
    "add_column": [("a position is 0 or more", _set("at", -1))],
    "rename_column": [("a name is required", _set("name", ""))],
    "move_column": [("a position is an integer", _set("to", "first"))],
    "remove_column": [("no other keys", _set("name", "Origin"))],
}


def _validator(edit_schema: dict[str, Any], ref: str | None = None) -> Any:
    schema = edit_schema if ref is None else {"$ref": ref, "$defs": edit_schema["$defs"]}
    return jsonschema.Draft202012Validator(schema)


def test_edit_schema_is_valid_draft_2020_12(edit_schema: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator.check_schema(edit_schema)
    assert edit_schema["title"] == "EditRequest"


def test_every_operation_is_in_the_schema(edit_schema: dict[str, Any]) -> None:
    defs = edit_schema["$defs"]
    assert tuple(defs["EditOp"]["enum"]) == OPS
    assert tuple(defs["PlanEditOp"]["enum"]) == PLAN_OPS
    # The root is one operation or a batch of them (M01, test_change_schema.py).
    assert edit_schema["anyOf"] == [{"$ref": "#/$defs/BatchOp"}, {"$ref": "#/$defs/Batch"}]
    ops = [defs[ref["$ref"].rsplit("/", 1)[1]]["properties"]["op"]["const"]
           for ref in defs["BatchOp"]["anyOf"]]  # fmt: skip
    assert tuple(ops[: len(OPS + PLAN_OPS)]) == OPS + PLAN_OPS
    for ref in defs["BatchOp"]["anyOf"]:
        node = defs[ref["$ref"].rsplit("/", 1)[1]]
        assert "op" in node["required"] and "token" in node["properties"]


def test_examples_cover_every_operation(edit_requests: dict[str, Any]) -> None:
    assert tuple(edit_requests) == OPS
    assert all(body["op"] == op for op, body in edit_requests.items())
    assert set(INVALID) == set(OPS)


@pytest.mark.parametrize("op", OPS)
def test_valid_request(op: str, edit_schema: dict[str, Any], edit_requests: dict[str, Any]) -> None:
    errors = list(_validator(edit_schema).iter_errors(edit_requests[op]))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize(
    ("op", "why", "change"),
    [(op, why, change) for op, cases in INVALID.items() for why, change in cases],
    ids=[f"{op}: {why}" for op, cases in INVALID.items() for why, _ in cases],
)
def test_invalid_request(
    op: str, why: str, change: Any, edit_schema: dict[str, Any], edit_requests: dict[str, Any]
) -> None:
    body = copy.deepcopy(edit_requests[op])
    change(body)
    assert not _validator(edit_schema).is_valid(body), why


def test_requests_have_a_known_op_and_never_an_empty_token(
    edit_schema: dict[str, Any], edit_requests: dict[str, Any]
) -> None:
    """The token is optional in the schema since M01: POST /api/edit's guard requires it
    (403), the /mcp tools and the operations of a batch carry none (events.md)."""
    validator = _validator(edit_schema)
    body = copy.deepcopy(edit_requests["set_tag"])
    del body["token"]
    assert validator.is_valid(body)
    assert not validator.is_valid({**edit_requests["set_tag"], "token": ""})
    assert not validator.is_valid({**edit_requests["set_tag"], "op": "rename_row"})
    # An operation's fields under another op's name are refused.
    assert not validator.is_valid({**edit_requests["set_tag"], "op": "set_row_text"})


STATUS_OF = {
    "EditOk": {200},
    "EditProblemAnswer": {400, 403},
    "EditConflictAnswer": {409},
    "EditRetryAnswer": {503},
}


def test_answer_examples(edit_schema: dict[str, Any], edit_answers: dict[str, Any]) -> None:
    requests = _validator(edit_schema)
    answers = _validator(edit_schema, "#/$defs/EditAnswer")
    statuses = set()
    for name, example in edit_answers.items():
        assert requests.is_valid(example["request"]), name
        assert answers.is_valid(example["body"]), name
        matching = [
            kind
            for kind in STATUS_OF
            if _validator(edit_schema, f"#/$defs/{kind}").is_valid(example["body"])
        ]
        assert len(matching) == 1, (name, matching)
        assert example["status"] in STATUS_OF[matching[0]], name
        statuses.add(example["status"])
    assert statuses == {200, 400, 403, 409, 503}
    assert edit_answers["forbidden"]["body"]["problem"]["code"] == "FORBIDDEN"
    assert edit_answers["created"]["body"]["created_id"] == "L1-LIB-013"


@pytest.mark.parametrize(
    "body",
    [
        {"ok": False},
        {"ok": True, "created_id": 7},
        {"problem": {"code": "OOPS", "message": "x"}},
        {"conflict": {"item": {"kind": "requirement", "id": "X"}, "yours": "a"}},
        {"conflict": {"item": {"kind": "phase"}, "yours": None, "theirs": None}},
        {"retry": 0, "file": "register.yaml"},
        {"retry": 5},
    ],
)
def test_invalid_answers_are_refused(body: dict[str, Any], edit_schema: dict[str, Any]) -> None:
    assert not _validator(edit_schema, "#/$defs/EditAnswer").is_valid(body)


def test_example_requests_address_the_renovation_register(
    edit_requests: dict[str, Any], examples: dict[str, Any]
) -> None:
    """Rows and records named in the examples exist in renovation.json as addressed."""
    snap = examples["renovation"]
    at = {(r["index"], r["fingerprint"]) for r in snap["register"]["rows"] if r["arranged"]}
    unarranged = {r["id"] for r in snap["register"]["rows"] if not r["arranged"]}
    records = {(r["id"], r["fingerprint"]) for r in snap["requirements"]["records"]}
    columns = {c["id"] for c in snap["register"]["columns"]}

    def check_row(ref: dict[str, Any] | None) -> None:
        if ref is None:
            return
        if "index" in ref:
            assert (ref["index"], ref["fingerprint"]) in at
        else:
            assert ref["id"] in unarranged

    for body in edit_requests.values():
        for key in ("row", "after"):
            if key in body:
                check_row(body[key])
        for ref in body.get("rows", []):
            check_row(ref)
        if body["op"] in ("set_field", "delete_requirement"):
            assert (body["id"], body["fingerprint"]) in records
        if body["op"] == "set_tag":
            assert body["column"] in columns
        if body["op"] in ("rename_column", "move_column", "remove_column"):
            assert body["id"] in columns


PLAN_INVALID: dict[str, list[tuple[str, Any]]] = {
    "set_calendar": [
        ("only the four settings with one value", _set("key", "holidays")),
        ("the fingerprint is required (null when no calendar)", _drop("fingerprint")),
    ],
    "set_calendar_days": [
        ("a date is YYYY-MM-DD", _set("days", [{"date": "5 May"}])),
        ("only holidays or exceptions", _set("key", "hours_per_day")),
    ],
    "add_person": [("a name is required", _set("name", ""))],
    "set_person": [
        ("id is not editable", _set("field", "id")),
        ("a fingerprint is required", _drop("fingerprint")),
    ],
    "delete_person": [("a fingerprint has 12 hex characters", _set("fingerprint", "x"))],
}


def test_plan_examples_cover_every_plan_operation() -> None:
    assert tuple(PLAN_REQUESTS) == PLAN_OPS
    assert all(body["op"] == op for op, body in PLAN_REQUESTS.items())
    assert set(PLAN_INVALID) == set(PLAN_OPS)


@pytest.mark.parametrize("op", PLAN_OPS)
def test_valid_plan_request(op: str, edit_schema: dict[str, Any]) -> None:
    errors = list(_validator(edit_schema).iter_errors(PLAN_REQUESTS[op]))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize(
    ("op", "why", "change"),
    [(op, why, change) for op, cases in PLAN_INVALID.items() for why, change in cases],
    ids=[f"{op}: {why}" for op, cases in PLAN_INVALID.items() for why, _ in cases],
)
def test_invalid_plan_request(op: str, why: str, change: Any, edit_schema: dict[str, Any]) -> None:
    body = copy.deepcopy(PLAN_REQUESTS[op])
    change(body)
    assert not _validator(edit_schema).is_valid(body), why
