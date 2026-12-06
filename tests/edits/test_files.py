"""Files: missing and empty files, line endings, BOM, comments, flow lists, refusals (R05, #213)."""

from __future__ import annotations

from typing import Any

import pytest

from project_planner.edits import PlanTexts, apply, decode, encode

from .conftest import Plan, fixture_files, lines_with_endings

pytestmark = pytest.mark.unit

ADD_TITLE = {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "Scope"}


def add_req(
    after: Any = None, statement: str = "The roof shall not leak.", indent: int = 0
) -> dict:
    return {
        "op": "add_requirement",
        "kind": "requirement",
        "after": after,
        "indent": indent,
        "statement": statement,
    }


# ----------------------------------------------------------------------------- missing files


def test_first_requirement_of_a_folder_creates_both_files() -> None:
    plan = Plan.of(None, None)
    result, after = plan.edit(add_req())
    assert result.answer["created_id"] == "REQ-001"
    assert after.files.requirements == (
        "requirements:\n  - id: REQ-001\n    statement: The roof shall not leak.\n"
    )
    assert after.files.register == "rows:\n  - {req: REQ-001}\n"
    assert [name for name, _ in result.writes] == ["requirements.yaml", "register.yaml"]


def test_no_register_yet_every_record_is_unarranged() -> None:
    plan = Plan.of(
        "requirements:\n  - id: A-1\n    statement: a.\n  - id: A-2\n    statement: b.\n", None
    )
    assert [(r.value, r.arranged) for r in plan.view.rows] == [("A-1", False), ("A-2", False)]
    result, after = plan.edit(ADD_TITLE)
    assert after.files.register == "rows:\n  - {title: Scope}\n"
    assert [r.value for r in after.view.rows] == ["Scope", "A-1", "A-2"]
    assert result.writes == (("register.yaml", "rows:\n  - {title: Scope}\n"),)
    _, after = plan.edit({"op": "move_rows", "rows": [{"id": "A-2"}], "after": None})
    assert after.files.register == "rows:\n  - {req: A-2}\n  - {req: A-1}\n"
    _, after = plan.edit({"op": "add_column", "name": "Owner"})
    assert after.files.register == "columns:\n  - {id: owner, name: Owner}\n"


def test_a_register_without_requirements_file() -> None:
    plan = Plan.of(None, "rows:\n  - {title: Scope}\n")
    _, after = plan.edit(add_req(plan.row("Scope"), indent=1))
    assert after.files.requirements == (
        "requirements:\n  - id: REQ-001\n    statement: The roof shall not leak.\n"
    )
    assert after.files.register == "rows:\n  - {title: Scope}\n  - {req: REQ-001, indent: 1}\n"


@pytest.mark.parametrize(
    ("register", "expected"),
    [
        ("", "rows:\n  - {title: Scope}\n"),
        ("# Arranged by hand.\n", "# Arranged by hand.\nrows:\n  - {title: Scope}\n"),
        ("rows: []\n", "rows:\n  - {title: Scope}\n"),
        ("rows: []   # nothing yet\n", "rows:   # nothing yet\n  - {title: Scope}\n"),
        ("rows:\n", "rows:\n  - {title: Scope}\n"),
        ("rows: ~\n", "rows:\n  - {title: Scope}\n"),
        (
            "columns:\n  - {id: a, name: A}\n",
            "columns:\n  - {id: a, name: A}\n\nrows:\n  - {title: Scope}\n",
        ),
        (
            "# Register.\nretired_ids: [X-1]\n",
            "# Register.\nrows:\n  - {title: Scope}\n\nretired_ids: [X-1]\n",
        ),
        (
            "columns: []\n\n# Gone for good.\nretired_ids: [X-1]\n",
            "columns: []\n\nrows:\n  - {title: Scope}\n\n# Gone for good.\nretired_ids: [X-1]\n",
        ),
    ],
)
def test_an_empty_register(register: str, expected: str) -> None:
    plan = Plan.of(None, register)
    _, after = plan.edit(ADD_TITLE)
    assert after.files.register == expected


def test_new_files_take_the_other_files_line_endings() -> None:
    plan = Plan.of("requirements:\r\n  - id: A-1\r\n    statement: a.\r\n", None)
    _, after = plan.edit(ADD_TITLE)
    assert after.files.register == "rows:\r\n  - {title: Scope}\r\n"


# ----------------------------------------------------------------------------- bytes kept


def test_crlf_files_stay_crlf_through_every_kind_of_edit() -> None:
    plan = Plan(fixture_files("\r\n"))
    steps = [
        lambda p: {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": p.rec("PRJ-004"),
            "field": "rationale",
            "value": "Two\nlines",
        },
        lambda p: add_req(p.row("TEC-013"), indent=1),
        lambda p: {"op": "move_rows", "rows": [p.row("Reading room")], "after": None},
        lambda p: {"op": "delete_requirement", "id": "COM-002", "fingerprint": p.rec("COM-002")},
        lambda p: {"op": "add_column", "name": "Owner", "at": 0},
        lambda p: {"op": "set_tag", "row": {"id": "TEC-032"}, "column": "owner", "value": "Jo"},
    ]
    for step in steps:
        _, plan = plan.edit(step(plan))
    for text in (plan.files.requirements, plan.files.register):
        assert text is not None
        assert "\n" not in text.replace("\r\n", "")


def test_a_bom_and_a_missing_final_line_break_are_kept() -> None:
    req = "\ufeffrequirements:\n  - id: A-1\n    statement: a."
    reg = "\ufeffrows:\n  - {req: A-1}"
    plan = Plan.of(req, reg)
    _, after = plan.edit(
        {
            "op": "set_field",
            "id": "A-1",
            "fingerprint": plan.rec("A-1"),
            "field": "statement",
            "value": "b.",
        }
    )
    assert after.files.requirements == "\ufeffrequirements:\n  - id: A-1\n    statement: b."
    _, after = plan.edit(
        {"op": "add_row", "kind": "note", "after": plan.row("A-1"), "indent": 1, "text": "n"}
    )
    assert after.files.register == "\ufeffrows:\n  - {req: A-1}\n  - {note: n, indent: 1}"
    _, after = plan.edit(
        {
            "op": "set_field",
            "id": "A-1",
            "fingerprint": plan.rec("A-1"),
            "field": "status",
            "value": "Open",
        }
    )
    assert after.files.requirements == req + "\n    status: Open"


def test_mixed_line_endings_each_line_keeps_its_own() -> None:
    req = "requirements:\r\n  - id: A-1\n    statement: a.\r\n  - id: A-2\r\n    statement: b.\n"
    plan = Plan.of(req, None)
    _, after = plan.edit(
        {
            "op": "set_field",
            "id": "A-2",
            "fingerprint": plan.rec("A-2"),
            "field": "statement",
            "value": "c.",
        }
    )
    assert after.files.requirements == (
        "requirements:\r\n  - id: A-1\n    statement: a.\r\n  - id: A-2\r\n    statement: c.\r\n"
    )


def test_decode_and_encode_keep_the_bom() -> None:
    data = b"\xef\xbb\xbfrows: []\r\n"
    assert decode(data) == "\ufeffrows: []\r\n"
    assert encode(decode(data)) == data


def test_comments_and_blank_lines_survive_a_series_of_edits() -> None:
    plan = Plan(fixture_files("\n"))
    comments = [ln for ln in lines_with_endings(plan.files.register) if ln.lstrip().startswith("#")]
    req_comments = [
        ln for ln in lines_with_endings(plan.files.requirements) if ln.lstrip().startswith("#")
    ]
    for request in (
        {"op": "delete_rows", "rows": [plan.row("Technical")]},
        {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "Top"},
        {"op": "remove_column", "id": "category"},
    ):
        _, plan = plan.edit(request)
    _, plan = plan.edit(
        {"op": "delete_requirement", "id": "TEC-031", "fingerprint": plan.rec("TEC-031")}
    )
    _, plan = plan.edit(add_req(plan.row("COM-001"), indent=1))
    assert [
        ln for ln in lines_with_endings(plan.files.register) if ln.lstrip().startswith("#")
    ] == comments
    assert [
        ln for ln in lines_with_endings(plan.files.requirements) if ln.lstrip().startswith("#")
    ] == req_comments


# ----------------------------------------------------------------------------- unusual YAML


def test_a_flow_list_of_rows_is_first_written_one_row_per_line() -> None:
    plan = Plan.of(
        "requirements:\n  - id: A-1\n    statement: a.\n",
        "rows: [{title: T}, {req: A-1, indent: 1}]\nretired_ids: []\n",
    )
    result, after = plan.edit(
        {
            "op": "set_row_text",
            "row": {"index": 0, "fingerprint": plan.view.row_prints[0]},
            "text": "U",
        }
    )
    assert after.files.register == (
        "rows:\n  - {title: U}\n  - {req: A-1, indent: 1}\nretired_ids: []\n"
    )
    # every row got a line of its own, so every row has a new fingerprint and is reported
    assert result.answer["rows"] == [
        {"index": 0, "fingerprint": after.view.row_prints[0]},
        {"index": 1, "fingerprint": after.view.row_prints[1], "id": "A-1"},
    ]


def test_a_flow_list_of_records_is_first_written_in_block_style() -> None:
    plan = Plan.of("requirements: [{id: A-1, statement: a.}, {id: A-2, statement: b.}]\n", None)
    _, after = plan.edit(
        {
            "op": "set_field",
            "id": "A-2",
            "fingerprint": plan.rec("A-2"),
            "field": "status",
            "value": "Open",
        }
    )
    assert after.files.requirements == (
        "requirements:\n"
        "  - id: A-1\n    statement: a.\n"
        "  - id: A-2\n    statement: b.\n    status: Open\n"
    )


def test_retired_ids_in_block_style_get_a_new_entry() -> None:
    plan = Plan.of(
        "requirements:\n  - id: A-1\n    statement: a.\n",
        "rows:\n  - {req: A-1}\nretired_ids:\n  - A-0\n",
    )
    _, after = plan.edit({"op": "delete_requirement", "id": "A-1", "fingerprint": plan.rec("A-1")})
    assert after.files.register == "rows: []\nretired_ids:\n  - A-0\n  - A-1\n"


@pytest.mark.parametrize(
    "retired", ["retired_ids:\n", "retired_ids: []\n", "retired_ids: ~  # none\n"]
)
def test_empty_retired_ids_get_the_id(retired: str) -> None:
    plan = Plan.of(
        "requirements:\n  - id: A-1\n    statement: a.\n", "rows:\n  - {title: T}\n" + retired
    )
    _, after = plan.edit({"op": "delete_requirement", "id": "A-1", "fingerprint": plan.rec("A-1")})
    expected = "retired_ids: [A-1]\n" if "#" not in retired else "retired_ids: [A-1]  # none\n"
    assert after.files.register == "rows:\n  - {title: T}\n" + expected


def test_rows_left_out_by_the_loader_stay_as_written() -> None:
    register = (
        "rows:\n"
        "  - {req: GONE-1, indent: 4}\n"
        "  - {title: T}\n"
        "  - {req: A-1, indent: 1}\n"
        "  - {req: A-1}\n"
        "  - just text\n"
    )
    plan = Plan.of("requirements:\n  - id: A-1\n    statement: a.\n", register)
    assert [r.value for r in plan.view.rows] == ["T", "A-1"]
    result, after = plan.apply(
        {"op": "add_row", "kind": "note", "after": plan.row("A-1"), "indent": 2, "text": "n"}
    )
    assert result.status == 200
    assert after.files.register == register.replace(
        "  - {req: A-1, indent: 1}\n", "  - {req: A-1, indent: 1}\n  - {note: n, indent: 2}\n"
    )
    # a new ID never takes one a stale row names
    result, _ = plan.apply(add_req(plan.row("T"), indent=1))
    assert result.answer["created_id"] == "REQ-001"


# ----------------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("requirements", "register"),
    [
        ("requirements: [\n", None),
        (None, "rows:\n  - {title: T\n"),
        ("- id: A\n", None),
        (None, "rows: {title: T}\n"),
        ("requirements: text\n", None),
        (None, "{rows: []}\n"),
    ],
)
def test_a_file_that_cannot_be_read_is_not_edited(
    requirements: str | None, register: str | None
) -> None:
    result = apply(PlanTexts(requirements, register), ADD_TITLE)
    assert result.status == 400
    assert result.answer["problem"]["code"] == "FILE_NOT_READABLE"
    assert result.writes == ()


def test_the_old_layout_is_not_edited() -> None:
    result = apply(PlanTexts(None, None, legacy=True), ADD_TITLE)
    assert result.answer["problem"]["code"] == "LEGACY_LAYOUT"


@pytest.mark.parametrize(
    "request_",
    [
        None,
        {},
        {"op": "rename_row"},
        {"op": "add_row", "kind": "title", "after": None, "indent": 0},
        {**ADD_TITLE, "extra": 1},
        {**ADD_TITLE, "kind": "req"},
        {**ADD_TITLE, "indent": -1},
        {**ADD_TITLE, "indent": True},
        {**ADD_TITLE, "text": ""},
        {**ADD_TITLE, "token": ""},
        {**ADD_TITLE, "after": {"index": 0}},
        {**ADD_TITLE, "after": {"index": 0, "fingerprint": "XYZ"}},
        {**ADD_TITLE, "after": {"id": ""}},
        {"op": "delete_rows", "rows": []},
        {"op": "indent_rows", "rows": [{"id": "A"}], "delta": 2},
        {"op": "set_field", "id": "A", "fingerprint": "0123456789ab", "field": "x", "value": 3},
        {"op": "set_tag", "row": {"id": "A"}, "column": "c", "value": ""},
        {"op": "add_column", "name": "N", "at": "1"},
    ],
)
def test_an_invalid_request_is_refused(request_: Any) -> None:
    result = apply(PlanTexts(None, None), request_)
    assert result.status == 400 and result.answer["problem"]["code"] == "INVALID_REQUEST"


def test_the_token_is_accepted_and_ignored() -> None:
    result = apply(PlanTexts(None, None), {**ADD_TITLE, "token": "k7Qd2v9RmX4sT1pZ"})
    assert result.status == 200
