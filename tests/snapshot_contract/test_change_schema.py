"""The plan-change contract (M01, #323): the operations of ``ChangeOp``, origins, batches with
labels, two-step deletion and the answers (contract/edit.schema.json), and their agreement
with the snapshot (``proposed``, ``ChangedEvent``) and the plan-file schema.

One valid and at least one invalid payload per operation; every answer example validates
and matches its HTTP status; the examples name items of ``assistant.json`` and
``sprints.json``.
"""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from .conftest import CONTRACT, EXAMPLES_DIR, ROOT, load_json, load_script

jsonschema = pytest.importorskip("jsonschema", reason="dev dependency jsonschema not installed")

pytestmark = pytest.mark.unit

CHANGE_OPS = (
    "add_item",
    "set_item",
    "move_item",
    "delete_item",
    "set_sizing",
    "clear_sizing",
    "add_dependency",
    "set_dependency",
    "remove_dependency",
    "set_assignment",
    "remove_assignment",
    "set_need",
    "remove_need",
    "add_series",
    "set_series",
    "remove_series",
    "add_track",
    "set_track",
    "remove_track",
    "add_backlog_item",
    "set_backlog_item",
    "move_backlog_item",
    "delete_backlog_item",
    "place_item",
    "unplace_item",
    "set_setting",
    "confirm_values",
    "batch",
)

PROBLEM_CODES = [
    "INVALID_REQUEST",
    "FIELD_LOCKED",
    "INVALID_VALUE",
    "NOT_ALLOWED",
    "INDENT_NOT_ALLOWED",
    "COLUMN_NAME_TAKEN",
    "LEGACY_LAYOUT",
    "FILE_NOT_READABLE",
    "FORBIDDEN",
    "NEEDS_CONFIRMATION",
    "NOT_FOUND",
    "DEPENDENCY_LOOP",
    "NOT_PROPOSED",
]
"""The final list of refusal codes of the edit layer (M02 §5 point 10); the /mcp layer adds
NO_PROJECT and UNKNOWN_TOOL of its own."""


def _drop(key: str) -> Any:
    def change(body: dict[str, Any]) -> None:
        del body[key]

    return change


def _set(key: str, value: Any) -> Any:
    def change(body: dict[str, Any]) -> None:
        body[key] = value

    return change


def _nested(body: dict[str, Any]) -> None:
    body["ops"] = [copy.deepcopy(body)]


# op -> (why it is invalid, change applied to the valid example)
CHANGE_INVALID: dict[str, list[tuple[str, Any]]] = {
    "add_item": [
        ("group, task or milestone", _set("kind", "phase")),
        ("the parent is required (null for the top level)", _drop("parent")),
        ("origin cannot be confirmed", _set("origin", {"kind": "confirmed"})),
    ],
    "set_item": [("sizing goes through set_sizing", _set("duration", "3d"))],
    "move_item": [("the new parent is required", _drop("parent"))],
    "delete_item": [("confirmed is a boolean", _set("confirmed", "yes"))],
    "set_sizing": [
        ("effort or duration, not both (none is 400 INVALID_REQUEST)", _set("effort", "3d")),
        ("a size needs an origin", _drop("origin")),
    ],
    "clear_sizing": [("nothing but the item", _set("duration", "3d"))],
    "add_dependency": [
        ("FS, SS, FF or SF", _set("type", "XX")),
        ("the successor is required", _drop("successor")),
    ],
    "set_dependency": [("a lag is text with its unit", _set("lag", 2))],
    "remove_dependency": [("the predecessor is required", _drop("predecessor"))],
    "set_assignment": [
        ("the percent is required", _drop("percent")),
        ("a percent is a number or its text", _set("percent", True)),
    ],
    "remove_assignment": [("the person is required", _drop("person"))],
    "set_need": [("at least one person", _set("count", 0))],
    "remove_need": [("the role is required", _drop("role"))],
    "add_series": [("the sprint length is required", _drop("sprint_length"))],
    "set_series": [("tracks are changed with the track ops", _set("field", "tracks"))],
    "remove_series": [("the series is required", _drop("id"))],
    "add_track": [
        ("the series is required", _drop("series")),
        ("a member names a person", _set("members", [{"percent": 50}])),
    ],
    "set_track": [("members is a list", _set("members", "P-A1"))],
    "remove_track": [("confirmed is a boolean", _set("confirmed", "x"))],
    "add_backlog_item": [("a name is required", _drop("name"))],
    "set_backlog_item": [("placements go through place_item", _set("field", "placement"))],
    "move_backlog_item": [("the new parent is required", _drop("parent"))],
    "delete_backlog_item": [("the item is required", _drop("id"))],
    "place_item": [("a sprint ID ends in its number", _set("sprint", "Sprint three"))],
    "unplace_item": [("the item is required", _drop("item"))],
    "set_setting": [("calendar keys go through set_calendar", _set("key", "hours_per_day"))],
    "confirm_values": [
        ("at least one value", _set("values", [])),
        ("a value names a field", _set("values", [{"item": "T-SURVEY"}])),
    ],
    "batch": [
        ("at least one operation", _set("ops", [])),
        ("no batch inside a batch", _nested),
    ],
}


def _validator(edit_schema: dict[str, Any], ref: str | None = None) -> Any:
    schema = edit_schema if ref is None else {"$ref": ref, "$defs": edit_schema["$defs"]}
    return jsonschema.Draft202012Validator(schema)


def _op_of(defs: dict[str, Any], ref: dict[str, str]) -> str:
    const: str = defs[ref["$ref"].rsplit("/", 1)[1]]["properties"]["op"]["const"]
    return const


# --- operations ------------------------------------------------------------------------


def test_change_ops_are_in_the_schema_and_apart_from_the_implemented_ones(
    edit_schema: dict[str, Any],
) -> None:
    defs = edit_schema["$defs"]
    assert tuple(defs["ChangeOp"]["enum"]) == CHANGE_OPS
    implemented = set(defs["EditOp"]["enum"]) | set(defs["PlanEditOp"]["enum"])
    assert not implemented & set(CHANGE_OPS)
    in_batch = [_op_of(defs, ref) for ref in defs["BatchOp"]["anyOf"]]
    assert sorted(in_batch) == sorted(implemented | set(CHANGE_OPS) - {"batch"})
    assert _op_of(defs, {"$ref": "#/$defs/Batch"}) == "batch"


def test_examples_cover_every_change_op(change_requests: dict[str, Any]) -> None:
    assert tuple(change_requests) == CHANGE_OPS
    assert all(body["op"] == op for op, body in change_requests.items())
    assert set(CHANGE_INVALID) == set(CHANGE_OPS)
    assert not any("token" in body for body in change_requests.values())


@pytest.mark.parametrize("op", CHANGE_OPS)
def test_valid_change_request(
    op: str, edit_schema: dict[str, Any], change_requests: dict[str, Any]
) -> None:
    validator = _validator(edit_schema)
    errors = list(validator.iter_errors(change_requests[op]))
    assert not errors, [e.message for e in errors]
    # The same request through POST /api/edit, with the viewer's token.
    assert validator.is_valid({"token": "k7Qd2v9RmX4sT1pZ", **change_requests[op]})


@pytest.mark.parametrize(
    ("op", "why", "change"),
    [(op, why, change) for op, cases in CHANGE_INVALID.items() for why, change in cases],
    ids=[f"{op}: {why}" for op, cases in CHANGE_INVALID.items() for why, _ in cases],
)
def test_invalid_change_request(
    op: str, why: str, change: Any, edit_schema: dict[str, Any], change_requests: dict[str, Any]
) -> None:
    body = copy.deepcopy(change_requests[op])
    change(body)
    assert not _validator(edit_schema).is_valid(body), why


def test_fingerprints_are_optional_on_the_change_ops(
    edit_schema: dict[str, Any], change_requests: dict[str, Any]
) -> None:
    defs = edit_schema["$defs"]
    for ref in defs["BatchOp"]["anyOf"]:
        node = defs[ref["$ref"].rsplit("/", 1)[1]]
        if node["properties"]["op"]["const"] in CHANGE_OPS:
            assert "fingerprint" not in node["required"], node["properties"]["op"]
    validator = _validator(edit_schema)
    for body in change_requests.values():
        if "fingerprint" in body:
            assert validator.is_valid({k: v for k, v in body.items() if k != "fingerprint"})


def test_every_deletion_accepts_confirmed(edit_schema: dict[str, Any]) -> None:
    defs = edit_schema["$defs"]
    ops = [_op_of(defs, ref) for ref in defs["BatchOp"]["anyOf"]]
    deletions = [op for op in ops if op.startswith(("delete_", "remove_"))]
    assert len(deletions) == 11
    for ref in defs["BatchOp"]["anyOf"]:
        node = defs[ref["$ref"].rsplit("/", 1)[1]]
        if node["properties"]["op"]["const"] in deletions:
            assert node["properties"]["confirmed"]["type"] == "boolean"


# --- origins -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "origin",
    [
        {"kind": "owner"},
        {"kind": "owner", "note": "said on the phone"},
        {"kind": "source", "ref": "brief.md §4"},
        {"kind": "source", "ref": "brief.md §4", "quote": "about three weeks"},
        {"kind": "proposed", "note": "two days per room"},
    ],
)
def test_valid_origins(origin: dict[str, Any], edit_schema: dict[str, Any]) -> None:
    assert _validator(edit_schema, "#/$defs/Origin").is_valid(origin)


@pytest.mark.parametrize(
    ("why", "origin"),
    [
        ("only confirm_values confirms", {"kind": "confirmed", "by": "owner"}),
        ("a proposal says why", {"kind": "proposed"}),
        ("a source says where", {"kind": "source", "quote": "three weeks"}),
        ("the toolkit adds by and date", {"kind": "owner", "by": "owner"}),
        ("an owner value has no ref", {"kind": "owner", "ref": "brief.md"}),
        ("no empty note", {"kind": "proposed", "note": ""}),
    ],
)
def test_invalid_origins(why: str, origin: dict[str, Any], edit_schema: dict[str, Any]) -> None:
    assert not _validator(edit_schema, "#/$defs/Origin").is_valid(origin), why


def test_origin_kinds_are_the_provenance_kinds_but_confirmed(
    edit_schema: dict[str, Any], schema: dict[str, Any]
) -> None:
    origin = {
        edit_schema["$defs"][ref["$ref"].rsplit("/", 1)[1]]["properties"]["kind"]["const"]
        for ref in edit_schema["$defs"]["Origin"]["anyOf"]
    }
    assert origin == {"owner", "source", "proposed"}
    assert set(schema["$defs"]["ProvenanceKind"]["enum"]) == origin | {"confirmed"}
    plan = load_json(
        ROOT / "src" / "project_planner" / "planfiles" / "schema" / "planfiles.schema.json"
    )
    assert set(plan["$defs"]["provenance"]["properties"]["kind"]["enum"]) == origin | {"confirmed"}


# --- batches and labels ------------------------------------------------------------------


def test_a_batch_names_items_it_creates_by_label(
    edit_schema: dict[str, Any], change_requests: dict[str, Any]
) -> None:
    validator = _validator(edit_schema)
    batch = change_requests["batch"]
    labels = [op["label"] for op in batch["ops"] if "label" in op]
    used = {v for op in batch["ops"] for v in op.values() if isinstance(v, str) and v[:1] == "@"}
    assert used == {f"@{label}" for label in labels}
    bad = copy.deepcopy(batch)
    bad["ops"][1]["parent"] = "@not a label"
    assert not validator.is_valid(bad)
    bad = copy.deepcopy(batch)
    bad["ops"][0]["label"] = "x" * 41
    assert not validator.is_valid(bad)
    # A register row added in the batch is named {id: "@label"} by the register ops.
    rows = {
        "op": "batch",
        "ops": [
            {"op": "add_requirement", "kind": "requirement", "after": None, "indent": 0,
             "statement": "Study desks shall have task lighting.", "label": "desk",
             "origin": {"kind": "proposed", "note": "the brief asks for study desks"}},
            {"op": "indent_rows", "rows": [{"id": "@desk"}], "delta": 1},
        ],
    }  # fmt: skip
    assert validator.is_valid(rows)


# --- answers -----------------------------------------------------------------------------

STATUS_OF = {
    "EditOk": {200},
    "EditProblemAnswer": {400, 403},
    "EditConflictAnswer": {409},
    "EditRetryAnswer": {503},
}


def test_change_answer_examples(
    edit_schema: dict[str, Any], change_answers: dict[str, Any]
) -> None:
    requests = _validator(edit_schema)
    answers = _validator(edit_schema, "#/$defs/EditAnswer")
    for name, example in change_answers.items():
        assert requests.is_valid(example["request"]), name
        assert answers.is_valid(example["body"]), name
        matching = [
            kind
            for kind in STATUS_OF
            if _validator(edit_schema, f"#/$defs/{kind}").is_valid(example["body"])
        ]
        assert len(matching) == 1 and example["status"] in STATUS_OF[matching[0]], name
        ops = example["request"].get("ops") or example["request"].get("values") or [None]
        for key in ("problem", "conflict"):
            if "index" in example["body"].get(key, {}):
                assert example["body"][key]["index"] < len(ops), name
    ok = change_answers["batch_ok"]
    labelled = [(i, op["label"]) for i, op in enumerate(ok["request"]["ops"]) if "label" in op]
    assert [(c["index"], c["label"]) for c in ok["body"]["created"]] == labelled
    asking = change_answers["needs_confirmation"]["body"]["problem"]
    assert asking["code"] == "NEEDS_CONFIRMATION" and asking["dependents"]
    assert asking["item"]["id"] == change_answers["needs_confirmation"]["request"]["id"]
    assert "confirmed" not in change_answers["needs_confirmation"]["request"]
    codes = {e["body"].get("problem", {}).get("code") for e in change_answers.values()}
    assert {"NEEDS_CONFIRMATION", "DEPENDENCY_LOOP", "NOT_FOUND", "NOT_PROPOSED"} <= codes


def test_the_refusal_codes_are_final(edit_schema: dict[str, Any]) -> None:
    assert edit_schema["$defs"]["EditProblemCode"]["enum"] == PROBLEM_CODES


@pytest.mark.parametrize(
    "body",
    [
        {"problem": {"code": "NEEDS_CONFIRMATION", "message": "x", "dependents": [{"id": "T"}]}},
        {"problem": {"code": "NOT_FOUND", "message": "x", "index": -1}},
        {"ok": True, "created": [{"index": 0, "label": "a b", "id": "T-001"}]},
        {"ok": True, "items": [{"kind": "row", "id": "x", "change": "added"}]},
        {"conflict": {"item": {"kind": "project"}, "yours": None, "theirs": None}},
    ],
)
def test_invalid_change_answers_are_refused(
    body: dict[str, Any], edit_schema: dict[str, Any]
) -> None:
    assert not _validator(edit_schema, "#/$defs/EditAnswer").is_valid(body)


# --- agreement with the snapshot ---------------------------------------------------------


def test_written_kinds_are_the_changed_kinds(
    edit_schema: dict[str, Any], schema: dict[str, Any]
) -> None:
    defs, snap = edit_schema["$defs"], schema["$defs"]
    assert defs["WrittenItemKind"]["enum"] == snap["ChangedItemKind"]["enum"]
    assert defs["WrittenChange"]["enum"] == snap["ChangeKind"]["enum"]
    assert snap["ChangeAuthor"]["enum"] == ["assistant", "owner-chat", "owner-viewer", "file"]


def test_changed_events_validate_and_report_what_the_writes_report(
    schema: dict[str, Any], change_answers: dict[str, Any]
) -> None:
    validator = _validator(schema, "#/$defs/ChangedEvent")
    events = load_json(EXAMPLES_DIR / "changed-events.json")
    for name, event in events.items():
        assert validator.is_valid(event), name
        assert (event["items"] == []) == (event["author"] == "file"), name
    written = change_answers["batch_ok"]["body"]["items"]
    assert events["assistant"]["items"] == [
        {k: i[k] for k in ("kind", "id", "change")} for i in written
    ]
    assert re.fullmatch(r"[^·]+( · [^·]+)*", events["assistant"]["summary"])


def test_the_assistant_snapshot_fills_the_new_fields(
    examples: dict[str, Any], change_requests: dict[str, Any], change_answers: dict[str, Any]
) -> None:
    snap = examples["assistant"]
    assert snap["project"]["in_git"] is False and snap["meta"]["branch"] is None
    assert re.fullmatch(r"[0-9a-f]{12}", snap["project"]["fingerprint"])
    assert all(re.fullmatch(r"[0-9a-f]{12}", row["fingerprint"]) for row in snap["rows"])
    assert snap["meta"]["last_change"]["by"] == "assistant"
    kinds = {row["inputs"]["sizing"]["provenance"]["kind"] for row in snap["rows"]
             if (row.get("inputs") or {}).get("sizing")}  # fmt: skip
    assert "owner" in kinds
    script = load_script(CONTRACT / "examples" / "make_examples.py", "_pp_make_examples_m01")
    assert snap["proposed"] == script.proposed_values(snap)
    assert {v["item_kind"] for v in snap["proposed"]} == {"row", "person", "requirement"}
    proposed = {(v["item"], v["field"]) for v in snap["proposed"]}
    for value in change_requests["confirm_values"]["values"]:
        assert (value["item"], value["field"]) in proposed
    refused = change_answers["not_proposed"]
    index = refused["body"]["problem"]["index"]
    value = refused["request"]["values"][index]
    assert (value["item"], value["field"]) not in proposed


def test_change_requests_name_items_that_exist(
    examples: dict[str, Any], change_requests: dict[str, Any]
) -> None:
    reno, spr = examples["assistant"], examples["sprints"]
    wbs = {r["id"] for r in reno["rows"]}
    people = {p["id"] for p in reno["people"]}
    series = {s["id"] for s in spr["sprints"]["series"]}
    tracks = {t["id"] for s in spr["sprints"]["series"] for t in s["tracks"]}
    backlog = {b["id"] for b in spr["sprints"]["backlog"]}
    sprints = {s["label"] for s in spr["sprints"]["series"][0]["sprints"]}
    team = {p["id"] for p in spr["people"]}
    refs = {
        "id": wbs | series | tracks | backlog,
        "parent": wbs | backlog | {r["id"] for r in spr["rows"] if r["kind"] == "group"},
        "place_after": wbs | series | tracks | backlog,
        "predecessor": wbs,
        "successor": wbs,
        "task": wbs,
        "person": people,
        "series": series,
        "item": backlog,
        "sprint": sprints,
    }
    for op, body in change_requests.items():
        if op in ("batch", "confirm_values", "set_setting"):
            continue
        for key, known in refs.items():
            value = body.get(key)
            if isinstance(value, str) and not value.startswith("@"):
                assert value in known, (op, key, value)
        for member in body.get("members", []):
            assert member["person"] in team, (op, member)
