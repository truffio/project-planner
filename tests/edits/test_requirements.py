"""Requirement operations: add_requirement, set_field, delete_requirement (R05, #213)."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import Plan, lines_with_endings

pytestmark = pytest.mark.unit


def record(plan: Plan, record_id: str) -> dict[str, Any]:
    return next(r for r in plan.view.records if r["id"] == record_id)


def record_text(plan: Plan, record_id: str) -> str:
    """The record's lines as written (LF)."""
    lines = lines_with_endings(plan.files.requirements)
    start = next(i for i, ln in enumerate(lines) if ln.strip() == f"- id: {record_id}")
    out = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.strip() or line.lstrip().startswith("- "):
            break
        out.append(line)
    return "".join(out).replace("\r\n", "\n")


def add(
    plan: Plan,
    after: str | None,
    kind: str = "requirement",
    indent: int = 1,
    statement: str = "New.",
) -> dict[str, Any]:
    return {
        "op": "add_requirement",
        "kind": kind,
        "after": None if after is None else plan.row(after),
        "indent": indent,
        "statement": statement,
    }


# ----------------------------------------------------------------------------- add_requirement


@pytest.mark.parametrize(
    ("after", "kind", "expected"),
    [
        ("TEC-013", "requirement", "TEC-033"),
        ("TEC-013", "assumption", "ASM-003"),
        ("TEC-032", "requirement", "TEC-033"),
        ("TEC-032", "assumption", "ASM-003"),
        ("PRJ-005", "requirement", "PRJ-011"),
        ("PRJ-005", "assumption", "ASM-003"),
        ("COM-002", "requirement", "COM-004"),
        ("COM-002", "assumption", "ASM-003"),
        ("Commercial", "requirement", "REQ-001"),
        ("Commercial", "assumption", "ASM-003"),
        (None, "requirement", "REQ-001"),
    ],
)
def test_new_ids_follow_the_fixture_table(
    fixture_plan: Plan, after: str | None, kind: str, expected: str
) -> None:
    indent = 0 if after is None else 1
    result, after_plan = fixture_plan.edit(add(fixture_plan, after, kind, indent))
    assert result.answer["created_id"] == expected
    assert record(after_plan, expected)["statement"] == "New."
    assert after_plan.shown(expected).arranged


def test_add_requirement_writes_the_record_after_the_nearest_record_above(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        add(any_plan, "TEC-013", statement="Study desks shall have task lighting.")
    )
    ids = after.view.record_ids
    assert ids[ids.index("TEC-013") + 1] == "TEC-033"
    assert record_text(after, "TEC-033") == (
        "  - id: TEC-033\n    statement: Study desks shall have task lighting.\n"
    )
    shown = [row.value for row in after.view.rows]
    assert shown[shown.index("TEC-013") + 1] == "TEC-033"
    assert after.shown("TEC-033").indent == 1
    assert [name for name, _ in result.writes] == ["requirements.yaml", "register.yaml"]
    assert result.answer["requirements"] == [{"id": "TEC-033", "fingerprint": after.rec("TEC-033")}]
    assert result.answer["rows"] == [
        {"index": 29, "fingerprint": after.view.row_prints[29], "id": "TEC-033"}
    ]
    # separated from its neighbours by blank lines, like the other records
    lines = [ln.rstrip("\r\n") for ln in lines_with_endings(after.files.requirements)]
    at = lines.index("  - id: TEC-033")
    assert lines[at - 1] == "" and lines[at + 2] == "" and lines[at + 3] == "  - id: TEC-014"


def test_add_an_assumption_writes_its_kind(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(add(fixture_plan, "TEC-013", "assumption"))
    assert record_text(after, "ASM-003") == (
        "  - id: ASM-003\n    kind: assumption\n    statement: New.\n"
    )
    assert record(after, "ASM-003")["kind"] == "assumption"


def test_add_below_a_title_without_a_record_above_goes_before_the_next_record(
    fixture_plan: Plan,
) -> None:
    _, after = fixture_plan.edit(add(fixture_plan, "Commercial"))
    assert after.view.record_ids[:2] == ["REQ-001", "COM-001"]
    lines = [ln.rstrip("\n") for ln in lines_with_endings(after.files.requirements)]
    at = lines.index("  - id: REQ-001")
    assert lines[at - 2 : at] == ["  # Commercial (RFT-2026-114 §2)", ""]
    assert lines[at + 2 : at + 4] == ["", "  - id: COM-001"]


def test_add_at_the_end_writes_the_unarranged_rows_first(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(add(fixture_plan, "TEC-032", indent=1))
    assert [r["id"] for r in result.answer["rows"]] == ["TEC-031", "TEC-032", "TEC-033"]
    assert after.view.record_ids[-1] == "TEC-033"
    assert [row.value for row in after.view.rows][-3:] == ["TEC-031", "TEC-032", "TEC-033"]


def test_add_requirement_deeper_than_allowed_is_refused(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(add(fixture_plan, "COM-001", indent=3))
    assert result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"
    assert result.writes == ()


def test_add_requirement_with_a_blank_statement_is_refused(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(add(fixture_plan, "COM-001", statement=" \n "))
    assert result.answer["problem"]["code"] == "INVALID_VALUE"


@pytest.mark.parametrize(
    ("statement", "written"),
    [
        ("Shelving: 150 kg per metre.", '    statement: "Shelving: 150 kg per metre."\n'),
        ("Line one\nLine two", "    statement: |-\n      Line one\n      Line two\n"),
        ("Ends with a break\n", "    statement: |\n      Ends with a break\n"),
        ("  indented first line\nsecond", '    statement: "  indented first line\\nsecond"\n'),
    ],
)
def test_statements_are_written_so_they_read_back_exactly(
    fixture_plan: Plan, statement: str, written: str
) -> None:
    _, after = fixture_plan.edit(add(fixture_plan, "TEC-013", statement=statement))
    assert record(after, "TEC-033")["statement"] == statement
    assert record_text(after, "TEC-033").endswith(written)


def test_used_ids_include_retired_ids_and_ids_of_stale_rows() -> None:
    plan = Plan.of(
        "requirements:\n  - id: REQ-001\n    statement: A.\n",
        "rows:\n  - {req: REQ-001}\nretired_ids: [REQ-002]\n",
    )
    result, after = plan.edit(add(plan, "REQ-001", indent=0))
    assert result.answer["created_id"] == "REQ-003"
    _, after = after.edit(add(after, "REQ-003", indent=0))
    assert after.view.record_ids == ["REQ-001", "REQ-003", "REQ-004"]


def test_other_plan_ids_are_never_given() -> None:
    from project_planner.edits import PlanTexts, apply

    files = PlanTexts(None, None, other_ids=frozenset({"REQ-001", "REQ-002"}))
    result = apply(
        files,
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": None,
            "indent": 0,
            "statement": "A.",
        },
    )
    assert result.answer["created_id"] == "REQ-003"


# ----------------------------------------------------------------------------- set_field


def set_field(plan: Plan, record_id: str, field: str, value: str | None) -> dict[str, Any]:
    return {
        "op": "set_field",
        "id": record_id,
        "fingerprint": plan.rec(record_id),
        "field": field,
        "value": value,
    }


def test_set_status_changes_one_line(any_plan: Plan) -> None:
    result, after = any_plan.edit(set_field(any_plan, "PRJ-004", "status", "Draft"))
    old = lines_with_endings(any_plan.files.requirements)
    new = lines_with_endings(after.files.requirements)
    assert len(old) == len(new)
    diff = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    nl = "\r\n" if "\r\n" in old[0] else "\n"
    assert diff == [(f"    status: Approved{nl}", f"    status: Draft{nl}")]
    assert result.answer == {
        "ok": True,
        "requirements": [{"id": "PRJ-004", "fingerprint": after.rec("PRJ-004")}],
    }
    assert [name for name, _ in result.writes] == ["requirements.yaml"]


def test_set_statement_of_a_folded_statement(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        set_field(fixture_plan, "TEC-004", "statement", "One building management system.")
    )
    assert record_text(after, "TEC-004") == (
        "  - id: TEC-004\n"
        "    level: L1\n"
        "    requirement_type: Functional\n"
        "    statement: One building management system.\n"
        "    status: Approved\n"
        '    provenance: {kind: source, ref: "RFT-2026-114 §5.4"}\n'
    )


def test_a_folded_statement_edited_over_several_lines_stays_folded(fixture_plan: Plan) -> None:
    """#230: each line of the text is a line of the block; the value joins them with spaces."""
    text = (
        "Heating, ventilation and lighting shall be controlled\n"
        "from one building management system."
    )
    _, after = fixture_plan.edit(set_field(fixture_plan, "TEC-004", "statement", text))
    assert record_text(after, "TEC-004") == (
        "  - id: TEC-004\n"
        "    level: L1\n"
        "    requirement_type: Functional\n"
        "    statement: >-\n"
        "      Heating, ventilation and lighting shall be controlled\n"
        "      from one building management system.\n"
        "    status: Approved\n"
        '    provenance: {kind: source, ref: "RFT-2026-114 §5.4"}\n'
    )
    assert record(after, "TEC-004")["statement"] == text.replace("\n", " ")


def test_a_folded_statement_keeps_its_paragraphs(fixture_plan: Plan) -> None:
    text = "Heating and ventilation\nfrom one system.\n\nLighting from the same system."
    _, after = fixture_plan.edit(set_field(fixture_plan, "TEC-004", "statement", text))
    assert (
        "    statement: >-\n"
        "      Heating and ventilation\n"
        "      from one system.\n"
        "\n"
        "      Lighting from the same system.\n"
        "    status: Approved\n"
    ) in after.files.requirements.replace("\r\n", "\n")
    assert record(after, "TEC-004")["statement"] == (
        "Heating and ventilation from one system.\nLighting from the same system."
    )


def test_a_folded_statement_rewritten_as_one_line_is_wrapped(any_plan: Plan) -> None:
    """#383: a long text sent as one line (an assistant's) stays folded, at the old width."""
    text = (
        "Heating, ventilation, lighting and the door locks of every room shall be controlled "
        "from one building management system with one panel."
    )
    before = record_text(any_plan, "TEC-004").split("\n")
    head = before.index("    statement: >-")
    width = max(len(line) for line in before[head + 1 : head + 3])
    _, after = any_plan.edit(set_field(any_plan, "TEC-004", "statement", text))
    assert record(after, "TEC-004")["statement"] == text
    lines = record_text(after, "TEC-004").split("\n")
    assert lines[: head + 1] == before[: head + 1]
    body = lines[head + 1 : lines.index("    status: Approved")]
    assert len(body) > 1 and all(len(line) <= width for line in body)
    assert " ".join(line.strip() for line in body) == text


def test_wrapping_a_folded_statement_never_changes_its_text(fixture_plan: Plan) -> None:
    """#383: where a line break would lose a space, the text is written as it is."""
    text = "  ".join(["Heating and lighting shall be controlled from one system."] * 3)
    _, after = fixture_plan.edit(set_field(fixture_plan, "TEC-004", "statement", text))
    assert record(after, "TEC-004")["statement"] == text


def test_only_the_changed_lines_of_a_folded_statement_differ(any_plan: Plan) -> None:
    text = (
        "Heating, ventilation and lighting shall be controlled from one building\n"
        "management system and one panel."
    )
    _, after = any_plan.edit(set_field(any_plan, "TEC-004", "statement", text))
    old = lines_with_endings(any_plan.files.requirements)
    new = lines_with_endings(after.files.requirements)
    nl = "\r\n" if "\r\n" in old[0] else "\n"
    diff = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    assert diff == [
        (f"      management system.{nl}", f"      management system and one panel.{nl}")
    ]


def test_a_new_key_goes_where_reference_10_puts_it(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        set_field(fixture_plan, "PRJ-004", "rationale", "Exams start in June.")
    )
    assert record_text(after, "PRJ-004") == (
        "  - id: PRJ-004\n"
        "    level: L0\n"
        "    requirement_type: Constraint\n"
        "    statement: >-\n"
        "      Phase A shall be complete within six weeks of contract award.\n"
        "    rationale: Exams start in June.\n"
        "    status: Approved\n"
        '    provenance: {kind: source, ref: "RFT-2026-114 §4.2"}\n'
    )
    _, after = after.edit(set_field(after, "PRJ-004", "kind", "assumption"))
    assert record_text(after, "PRJ-004").startswith("  - id: PRJ-004\n    kind: assumption\n")
    _, after = after.edit(set_field(after, "PRJ-004", "verification", "Inspection"))
    assert record_text(after, "PRJ-004").endswith("    verification: Inspection\n")


def test_remove_a_field_with_null(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(set_field(fixture_plan, "PRJ-002", "rationale", None))
    assert "rationale" not in record(after, "PRJ-002")
    _, after = after.edit(set_field(after, "TEC-001", "verification", None))
    assert "verification" not in record(after, "TEC-001")
    _, again = after.edit(set_field(after, "TEC-001", "verification", None))
    assert again.files == after.files  # removing a key that is not there changes nothing


def test_a_multi_line_value_is_a_literal_block(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(set_field(fixture_plan, "PRJ-001", "rationale", "First.\nSecond."))
    assert record(after, "PRJ-001")["rationale"] == "First.\nSecond."
    assert "    rationale: |-\n      First.\n      Second.\n" in record_text(after, "PRJ-001")


@pytest.mark.parametrize("value", ["2027", "true", "null", "~", "a: b", "- x", "#tag", "'q'", ""])
def test_values_read_back_as_the_same_text(fixture_plan: Plan, value: str) -> None:
    _, after = fixture_plan.edit(set_field(fixture_plan, "PRJ-001", "note", value))
    assert record(after, "PRJ-001")["note"] == value


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("id", "PRJ-999", "FIELD_LOCKED"),
        ("statement", None, "INVALID_VALUE"),
        ("statement", "  ", "INVALID_VALUE"),
        ("kind", "risk", "INVALID_VALUE"),
        ("kind", None, "INVALID_VALUE"),
        ("level", "", "INVALID_VALUE"),
        ("status", " ", "INVALID_VALUE"),
        ("type", "Functional", "INVALID_VALUE"),
        ("parents", "PRJ-001", "INVALID_VALUE"),
        ("provenance", "brief", "INVALID_VALUE"),
        ("provenance.kind", "guess", "INVALID_VALUE"),
        ("provenance.kind", None, "INVALID_VALUE"),
        ("provenance.page", "4", "INVALID_VALUE"),
        ("provenance.date", "5 March", "INVALID_VALUE"),
        ("provenance.ref", "", "INVALID_VALUE"),
        ("bad\nkey", "x", "INVALID_VALUE"),
    ],
)
def test_refused_fields_and_values(
    fixture_plan: Plan, field: str, value: str | None, code: str
) -> None:
    result, _ = fixture_plan.apply(set_field(fixture_plan, "PRJ-004", field, value))
    assert result.status == 400 and result.answer["problem"]["code"] == code
    assert result.writes == ()


def test_set_one_key_of_the_provenance_record(any_plan: Plan) -> None:
    _, after = any_plan.edit(set_field(any_plan, "PRJ-004", "provenance.quote", "six weeks"))
    assert record(after, "PRJ-004")["provenance"] == {
        "kind": "source",
        "ref": "RFT-2026-114 §4.2",
        "quote": "six weeks",
    }
    assert '    provenance: {kind: source, ref: "RFT-2026-114 §4.2", quote: six weeks}' in (
        record_text(after, "PRJ-004")
    )
    _, after = after.edit(set_field(after, "PRJ-004", "provenance.on", "2026-12-05"))
    assert record(after, "PRJ-004")["provenance"]["date"] == "2026-12-05"
    # one key at a time: "confirmed" without "by" is a warning the loader reports, not refused
    _, after = after.edit(set_field(after, "PRJ-004", "provenance.kind", "confirmed"), clean=False)
    _, after = after.edit(set_field(after, "PRJ-004", "provenance.by", "owner"))
    assert list(record(after, "PRJ-004")["provenance"]) == ["kind", "ref", "quote", "by", "date"]
    _, after = after.edit(set_field(after, "PRJ-004", "provenance.quote", None))
    assert "quote" not in record(after, "PRJ-004")["provenance"]
    _, after = after.edit(set_field(after, "PRJ-004", "provenance", None))
    assert "provenance" not in record(after, "PRJ-004")


NO_PROVENANCE = "requirements:\n  - id: R-1\n    statement: A.\n"


@pytest.mark.parametrize("sub", ["kind", "by", "date", "on", "note"])
def test_on_a_record_without_provenance_only_a_source_can_be_set(sub: str) -> None:
    plan = Plan.of(NO_PROVENANCE, None)
    value = {"kind": "proposed", "date": "2026-12-05", "on": "2026-12-05"}.get(sub, "owner")
    result, _ = plan.apply(set_field(plan, "R-1", f"provenance.{sub}", value))
    assert result.status == 400 and result.answer["problem"]["code"] == "INVALID_VALUE"
    assert result.writes == ()


def test_setting_the_source_of_a_record_without_provenance_makes_a_source_record() -> None:
    plan = Plan.of(NO_PROVENANCE, None)
    _, after = plan.edit(set_field(plan, "R-1", "provenance.ref", "Brief §4"))
    assert (
        after.files.requirements
        == NO_PROVENANCE + "    provenance: {kind: source, ref: Brief §4}\n"
    )
    # then other keys can be added to it
    _, after = after.edit(set_field(after, "R-1", "provenance.quote", "within six weeks"))
    assert record(after, "R-1")["provenance"] == {
        "kind": "source",
        "ref": "Brief §4",
        "quote": "within six weeks",
    }
    # a quote alone also starts a source record (the loader reports the missing ref)
    _, after = plan.edit(set_field(plan, "R-1", "provenance.quote", "six weeks"), clean=False)
    assert record(after, "R-1")["provenance"] == {"kind": "source", "quote": "six weeks"}


def test_setting_the_source_never_changes_the_kind() -> None:
    plan = Plan.of(
        NO_PROVENANCE + "    provenance: {kind: confirmed, by: owner, date: 2026-11-30}\n", None
    )
    _, after = plan.edit(set_field(plan, "R-1", "provenance.ref", "Minutes 30 Nov"))
    assert record(after, "R-1")["provenance"] == {
        "kind": "confirmed",
        "ref": "Minutes 30 Nov",
        "by": "owner",
        "date": "2026-11-30",
    }
    plan = Plan.of(NO_PROVENANCE + "    provenance: {kind: proposed, by: agent}\n", None)
    _, after = plan.edit(set_field(plan, "R-1", "provenance.ref", "Brief"))
    assert record(after, "R-1")["provenance"]["kind"] == "proposed"


@pytest.mark.parametrize(
    ("provenance", "expected"),
    [
        # ref was all it said besides its kind: the whole provenance record goes
        ("{kind: source, ref: Brief}", None),
        ("{kind: confirmed, ref: Brief}", None),
        # anything else stays; only ref goes
        ("{kind: source, ref: Brief, quote: six weeks}", "{kind: source, quote: six weeks}"),
        ("{kind: confirmed, ref: Brief, by: owner}", "{kind: confirmed, by: owner}"),
        ("{kind: proposed, by: agent}", "{kind: proposed, by: agent}"),
    ],
)
def test_clearing_the_source(provenance: str, expected: str | None) -> None:
    plan = Plan.of(NO_PROVENANCE + f"    provenance: {provenance}\n", None)
    result, after = plan.apply(set_field(plan, "R-1", "provenance.ref", None))
    assert result.status == 200
    tail = "" if expected is None else f"    provenance: {expected}\n"
    assert after.files.requirements == NO_PROVENANCE + tail
    if expected == provenance:
        assert result.writes == ()


def test_comments_inside_a_record_are_kept() -> None:
    text = (
        "requirements:\n"
        "  - id: R-1\n"
        "    # agreed with the city on 3 March\n"
        "    statement: A.   # short\n"
        "    status: Draft\n"
        "    # end of R-1\n"
    )
    plan = Plan.of(text, None)
    _, after = plan.edit(set_field(plan, "R-1", "status", "Approved"))
    assert after.files.requirements == text.replace("status: Draft", "status: Approved")
    _, after = plan.edit(set_field(plan, "R-1", "statement", "B."))
    assert after.files.requirements == text.replace("statement: A.   # short", "statement: B.")


def test_a_key_on_the_dash_line_keeps_the_dash() -> None:
    plan = Plan.of("requirements:\n  - statement: A.\n    id: R-1\n", None)
    _, after = plan.edit(set_field(plan, "R-1", "statement", "B."))
    assert after.files.requirements == "requirements:\n  - statement: B.\n    id: R-1\n"
    _, after = plan.edit(set_field(plan, "R-1", "level", "L2"))
    assert (
        after.files.requirements == "requirements:\n  - statement: A.\n    id: R-1\n    level: L2\n"
    )


def test_a_flow_record_is_rewritten_whole_in_block_style() -> None:
    plan = Plan.of(
        "requirements:\n  - {id: R-1, statement: 'A, b.', provenance: {kind: proposed, by: x}}\n"
        "  - id: R-2\n    statement: C.\n",
        None,
    )
    _, after = plan.edit(set_field(plan, "R-1", "status", "Draft"))
    assert after.files.requirements == (
        "requirements:\n"
        "  - id: R-1\n"
        "    statement: 'A, b.'\n"
        "    provenance: {kind: proposed, by: x}\n"
        "    status: Draft\n"
        "  - id: R-2\n    statement: C.\n"
    )


def test_set_field_on_a_changed_record_is_a_conflict(fixture_plan: Plan) -> None:
    request = set_field(fixture_plan, "PRJ-004", "status", "Draft")
    _, theirs = fixture_plan.edit(set_field(fixture_plan, "PRJ-004", "status", "Rejected"))
    result, _ = theirs.apply(request)
    assert result.status == 409
    assert result.answer == {
        "conflict": {
            "item": {"kind": "requirement", "id": "PRJ-004"},
            "yours": "Draft",
            "theirs": "Rejected",
        }
    }
    assert result.writes == ()


def test_set_field_on_a_deleted_record_is_a_conflict(fixture_plan: Plan) -> None:
    request = set_field(fixture_plan, "PRJ-010", "status", "Draft")
    _, theirs = fixture_plan.edit(
        {"op": "delete_requirement", "id": "PRJ-010", "fingerprint": fixture_plan.rec("PRJ-010")}
    )
    result, _ = theirs.apply(request)
    assert result.status == 409
    assert result.answer["conflict"]["theirs"] is None


# ----------------------------------------------------------------------------- delete_requirement


def test_delete_requirement_removes_record_and_row_and_retires_the_id(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        {"op": "delete_requirement", "id": "PRJ-010", "fingerprint": any_plan.rec("PRJ-010")}
    )
    assert "PRJ-010" not in after.view.record_ids
    assert "PRJ-010" not in [row.value for row in after.view.rows]
    assert after.view.retired == ["PRJ-006", "PRJ-007", "PRJ-008", "PRJ-009", "PRJ-010"]
    assert [name for name, _ in result.writes] == ["register.yaml", "requirements.yaml"]
    old = [ln.rstrip("\r\n") for ln in lines_with_endings(any_plan.files.requirements)]
    new = [ln.rstrip("\r\n") for ln in lines_with_endings(after.files.requirements)]
    at = old.index("  - id: PRJ-010")
    assert new == old[: at - 1] + old[at + 6 :]  # the record and the blank line above it
    _, after = after.edit(add(after, "PRJ-005"))
    assert after.view.record_ids[after.view.record_ids.index("PRJ-005") + 1] == "PRJ-011"


def test_delete_requirement_moves_its_nested_rows_up() -> None:
    plan = Plan.of(
        "requirements:\n"
        "  - id: A\n    statement: a.\n"
        "  - id: B\n    statement: b.\n"
        "  - id: C\n    statement: c.\n",
        "rows:\n  - {req: A}\n  - {req: B, indent: 1}\n  - {req: C, indent: 2}\n",
    )
    result, after = plan.edit({"op": "delete_requirement", "id": "B", "fingerprint": plan.rec("B")})
    # retired_ids is a new key: written at the end, after a blank line
    assert after.files.register == (
        "rows:\n  - {req: A}\n  - {req: C, indent: 1}\n\nretired_ids: [B]\n"
    )
    assert [row["id"] for row in result.answer["rows"]] == ["C"]
    assert after.files.requirements == (
        "requirements:\n  - id: A\n    statement: a.\n  - id: C\n    statement: c.\n"
    )


def test_delete_an_unarranged_record(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        {"op": "delete_requirement", "id": "TEC-031", "fingerprint": fixture_plan.rec("TEC-031")}
    )
    assert [row.value for row in after.view.rows][-1] == "TEC-032"
    assert "TEC-031" in after.view.retired


def test_delete_a_requirement_already_gone_answers_ok_and_writes_nothing(
    fixture_plan: Plan,
) -> None:
    request = {
        "op": "delete_requirement",
        "id": "PRJ-010",
        "fingerprint": fixture_plan.rec("PRJ-010"),
    }
    _, after = fixture_plan.edit(request)
    result, again = after.apply(request)
    assert result.status == 200 and result.answer == {"ok": True}
    assert result.writes == () and again.files == after.files


def test_delete_a_changed_requirement_is_a_conflict(fixture_plan: Plan) -> None:
    request = {
        "op": "delete_requirement",
        "id": "PRJ-010",
        "fingerprint": fixture_plan.rec("PRJ-010"),
    }
    _, theirs = fixture_plan.edit(set_field(fixture_plan, "PRJ-010", "status", "Draft"))
    result, _ = theirs.apply(request)
    assert result.status == 409
    assert result.answer["conflict"] == {
        "item": {"kind": "requirement", "id": "PRJ-010"},
        "yours": None,
        "theirs": None,
    }


def test_delete_the_last_record_leaves_an_empty_list() -> None:
    plan = Plan.of("requirements:\n  - id: A\n    statement: a.\n", None)
    _, after = plan.edit({"op": "delete_requirement", "id": "A", "fingerprint": plan.rec("A")})
    assert after.files.requirements == "requirements: []\n"
    assert after.files.register == "retired_ids: [A]\n"
