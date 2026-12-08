"""requirements.yaml and register.yaml as read by the plan loader (R03, #211).

Unit tests per reader (records, kinds, levels, provenance, other keys, lines and
fingerprints) and one problem test per code of reference section 10 (file, line, item,
field, fallback).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from project_planner.engine.errors import Severity
from project_planner.planfiles.fingerprint import fingerprint
from project_planner.planfiles.model import (
    Fallback,
    LoadedPlan,
    Problem,
    ProvenanceKind,
    RecordKind,
    RegisterRowKind,
)

from .conftest import HEADER, PLANS, codes, load, only, write

pytestmark = pytest.mark.unit

LEFT = Fallback.LEFT_OUT
DEFAULT = Fallback.DEFAULT_USED
W = Severity.WARNING
E = Severity.ERROR


def where(p: Problem) -> tuple[str, int | None, str | None, str | None, str, Fallback | None]:
    return (p.file, p.line, p.item_id, p.field, p.code, p.fallback)


def plan_with(tmp_path: Path, requirements: str | None, register: str | None = None) -> LoadedPlan:
    files = {"plan.yaml": HEADER}
    if requirements is not None:
        files["requirements.yaml"] = requirements
    if register is not None:
        files["register.yaml"] = register
    write(tmp_path, files)
    return load(tmp_path)


RECORDS = """\
requirements:
  # Commercial

  - id: COM-001
    level: L0
    requirement_type: Constraint
    statement: >-
      The contractor shall hold
      liability insurance.
    rationale: The city asks for it.
    status: Approved
    provenance: {kind: source, ref: "RFT §2.1", quote: "insurance"}
    verification: Inspection
    owners: [city, architect]
    limits: {min: 5, currency: "USD"}

  - id: ASM-001
    kind: assumption
    statement: The library stays closed.
    provenance: {kind: proposed, by: requirements-agent}
  -
    id: R-3
    level: 1
    statement: Third.
"""

REGISTER = """\
columns:
  - {id: origin, name: Origin}
rows:
  - {title: Commercial, tags: {origin: RFT}}
  - {req: COM-001, indent: 1, tags: {origin: RFT}}
  - {note: "Check the bond.", indent: 1}

retired_ids: [COM-002, COM-002, OLD-1]
"""


# --- requirements.yaml ------------------------------------------------------------


def test_records_kinds_levels_provenance_and_other_keys(tmp_path: Path) -> None:
    plan = plan_with(tmp_path, RECORDS)
    assert plan.problems == ()
    assert plan.files == ("plan.yaml", "requirements.yaml")
    com, asm, third = plan.requirement_records
    assert (com.id, com.kind, com.level, com.requirement_type, com.status) == (
        "COM-001",
        RecordKind.REQUIREMENT,
        "L0",
        "Constraint",
        "Approved",
    )
    assert com.statement == "The contractor shall hold liability insurance."
    assert com.rationale == "The city asks for it."
    assert com.provenance is not None and com.provenance.kind is ProvenanceKind.SOURCE
    assert (com.provenance.ref, com.provenance.quote) == ("RFT §2.1", "insurance")
    # Other keys are kept as written, in file order; lists and mappings in flow style.
    assert list(com.other_fields.items()) == [
        ("verification", "Inspection"),
        ("owners", "[city, architect]"),
        ("limits", '{min: 5, currency: "USD"}'),
    ]
    assert asm.kind is RecordKind.ASSUMPTION and asm.is_assumption and asm.level is None
    assert asm.provenance is not None and asm.provenance.by == "requirements-agent"
    assert third.level == "1"  # a number is read as its text
    assert third.provenance is None and third.requirement_type is None


def test_record_lines_and_fingerprints(tmp_path: Path) -> None:
    plan = plan_with(tmp_path, RECORDS)
    lines = RECORDS.splitlines()
    com, asm, third = plan.requirement_records
    # The record's lines run from its '-' to its last line of content (blank line excluded).
    assert (com.location.file, com.location.line, com.last_line) == ("requirements.yaml", 4, 15)
    assert com.fingerprint == fingerprint("\n".join(lines[3:15]))
    assert (asm.location.line, asm.last_line) == (17, 20)
    assert asm.fingerprint == fingerprint("\n".join(lines[16:20]))
    # A '-' alone on its line starts the entry.
    assert (third.location.line, third.last_line) == (21, 24)
    assert third.fingerprint == fingerprint("\n".join(lines[20:24]))
    assert plan.location_of("R-3") == third.location


def test_fingerprints_ignore_line_endings_and_follow_every_other_change(tmp_path: Path) -> None:
    a = plan_with(tmp_path / "a", RECORDS)
    write(tmp_path / "b", {"plan.yaml": HEADER})
    (tmp_path / "b" / "requirements.yaml").write_bytes(RECORDS.replace("\n", "\r\n").encode())
    b = load(tmp_path / "b")
    assert [r.fingerprint for r in a.requirement_records] == [
        r.fingerprint for r in b.requirement_records
    ]
    c = plan_with(tmp_path / "c", RECORDS.replace("Third.", "Third!"))
    assert [r.fingerprint for r in c.requirement_records][:2] == [
        r.fingerprint for r in a.requirement_records
    ][:2]
    assert c.requirement_records[2].fingerprint != a.requirement_records[2].fingerprint


def test_records_share_the_id_registry_with_plan_items(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "plan.yaml": HEADER + "wbs: [{id: T-1, name: Task, duration: 1d}]\n",
            "requirements.yaml": (
                "requirements:\n"
                "  - {id: T-1, statement: Clash with a task.}\n"
                "  - {id: R-1, statement: First.}\n"
                "  - {id: R-1, statement: Second.}\n"
            ),
        },
    )
    plan = load(tmp_path)
    assert [where(p) for p in plan.problems] == [
        ("requirements.yaml", 2, "T-1", "id", "DUPLICATE_ID", LEFT),
        ("requirements.yaml", 4, "R-1", "id", "DUPLICATE_ID", LEFT),
    ]
    assert "task" in plan.problems[0].message
    assert [(r.id, r.statement) for r in plan.requirement_records] == [("R-1", "First.")]


def test_record_problems(tmp_path: Path) -> None:
    text = (
        "requirements:\n"  # 1
        "  - {statement: No id.}\n"  # 2
        "  - {id: 'bad id', statement: Bad.}\n"  # 3
        "  - just text\n"  # 4
        "  - {id: R-1}\n"  # 5
        "  - {id: R-2, kind: constraint, statement: S}\n"  # 6
        "  - {id: R-3, type: Functional, statement: S}\n"  # 7
        "  - {id: R-4, type: Old, requirement_type: New, statement: S}\n"  # 8
        "  - {id: R-5, statement: S, parents: [R-1]}\n"  # 9
        "  - {id: R-6, statement: S, 'Parent(s)': R-1}\n"  # 10
        "  - {id: R-7, statement: [a, b], level: [x], status: ok}\n"  # 11
        "  - {id: R-8, statement: S, provenance: {kind: source}}\n"  # 12
    )
    plan = plan_with(tmp_path, text)
    assert [(*where(p), p.severity) for p in plan.problems] == [
        ("requirements.yaml", 2, None, "id", "MISSING_KEY", LEFT, E),
        ("requirements.yaml", 3, None, "id", "BAD_VALUE", LEFT, E),
        ("requirements.yaml", 4, None, "requirements", "BAD_VALUE", LEFT, E),
        ("requirements.yaml", 5, "R-1", "statement", "MISSING_KEY", DEFAULT, E),
        ("requirements.yaml", 6, "R-2", "kind", "BAD_VALUE", DEFAULT, E),
        ("requirements.yaml", 7, "R-3", "type", "REQ_TYPE_RENAMED", None, W),
        ("requirements.yaml", 8, "R-4", "type", "REQ_TYPE_RENAMED", LEFT, W),
        ("requirements.yaml", 9, "R-5", "parents", "LINK_NOT_USED", LEFT, W),
        ("requirements.yaml", 10, "R-6", "Parent(s)", "LINK_NOT_USED", LEFT, W),
        ("requirements.yaml", 11, "R-7", "level", "BAD_VALUE", LEFT, E),
        ("requirements.yaml", 11, "R-7", "statement", "BAD_VALUE", DEFAULT, E),
        ("requirements.yaml", 12, "R-8", "provenance", "SOURCE_WITHOUT_REF", None, W),
    ]
    by_id = {r.id: r for r in plan.requirement_records}
    assert list(by_id) == ["R-1", "R-2", "R-3", "R-4", "R-5", "R-6", "R-7", "R-8"]
    assert by_id["R-1"].statement == "" and by_id["R-7"].statement == ""
    assert by_id["R-2"].kind is RecordKind.REQUIREMENT
    assert by_id["R-3"].requirement_type == "Functional"
    assert by_id["R-4"].requirement_type == "New"
    # Links and the old type are not other fields.
    for rid in ("R-3", "R-4", "R-5", "R-6"):
        assert dict(by_id[rid].other_fields) == {}
    assert by_id["R-7"].level is None and by_id["R-7"].status == "ok"
    assert by_id["R-8"].provenance is not None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "FILE_SHAPE"),
        ("- {id: R-1, statement: S}\n", "FILE_SHAPE"),
        ("records: []\n", "FILE_SHAPE"),
        ("requirements: {id: R-1}\n", "BAD_VALUE"),
        ("requirements: [\n", "YAML_SYNTAX"),
    ],
)
def test_requirements_file_shape(tmp_path: Path, text: str, expected: str) -> None:
    plan = plan_with(tmp_path, text)
    assert codes(plan.problems) == [expected]
    assert plan.problems[0].file == "requirements.yaml"
    assert plan.requirement_records == ()


def test_unknown_top_level_key_and_empty_list(tmp_path: Path) -> None:
    plan = plan_with(tmp_path, "requirements:\nother: 1\n")
    p = only(plan, "UNKNOWN_KEY")
    assert (p.file, p.line, p.field, p.severity) == ("requirements.yaml", 2, "other", W)
    assert plan.requirement_records == ()


def test_requirements_in_plan_yaml_are_an_unknown_key(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": HEADER + "requirements: []\n"})
    p = only(load(tmp_path), "UNKNOWN_KEY")
    assert (p.file, p.line, p.field) == ("plan.yaml", 3, "requirements")


# --- register.yaml ----------------------------------------------------------------


def test_register_rows_columns_and_retired_ids(tmp_path: Path) -> None:
    plan = plan_with(tmp_path, RECORDS, REGISTER)
    assert plan.problems == ()
    assert plan.files == ("plan.yaml", "requirements.yaml", "register.yaml")
    reg = plan.register
    assert reg.file == "register.yaml"
    assert [(c.id, c.name, c.location.line) for c in reg.columns] == [("origin", "Origin", 2)]
    assert reg.retired_ids == ("COM-002", "OLD-1")
    title, req, note = reg.rows
    assert (title.kind, title.text, title.indent, dict(title.tags)) == (
        RegisterRowKind.TITLE,
        "Commercial",
        0,
        {"origin": "RFT"},
    )
    assert (req.kind, req.req_id, req.indent, req.index) == (RegisterRowKind.REQ, "COM-001", 1, 1)
    assert (note.kind, note.text, note.index) == (RegisterRowKind.NOTE, "Check the bond.", 2)
    lines = REGISTER.splitlines()
    for row, line in zip(reg.rows, (4, 5, 6), strict=True):
        assert row.arranged
        assert (row.location.file, row.location.line, row.last_line) == (  # type: ignore[union-attr]
            "register.yaml",
            line,
            line,
        )
        assert row.fingerprint == fingerprint(lines[line - 1])
    # Unarranged records follow, unindented, in file order.
    shown = plan.register_rows()
    assert [(r.req_id or r.text, r.arranged) for r in shown] == [
        ("Commercial", True),
        ("COM-001", True),
        ("Check the bond.", True),
        ("ASM-001", False),
        ("R-3", False),
    ]


def test_no_register_file_shows_every_record_unarranged(tmp_path: Path) -> None:
    plan = plan_with(tmp_path, RECORDS)
    assert plan.register.file is None and plan.register.rows == ()
    assert [r.req_id for r in plan.register_rows()] == ["COM-001", "ASM-001", "R-3"]
    assert not any(r.arranged for r in plan.register_rows())


def test_register_row_problems(tmp_path: Path) -> None:
    register = (
        "columns:\n"  # 1
        "  - {id: origin, name: Origin}\n"  # 2
        "rows:\n"  # 3
        "  - {req: COM-001, indent: 1}\n"  # 4  index 0: too deep for the first row
        "  - {req: NOPE-1}\n"  # 5  index 1
        "  - {req: COM-001, indent: 1}\n"  # 6  index 2: second row of COM-001
        "  - {title: A, note: B}\n"  # 7  index 3
        "  - {indent: 1}\n"  # 8  index 4
        "  - {title: ''}\n"  # 9  index 5
        "  - just text\n"  # 10 index 6
        "  - {title: T, indent: -1}\n"  # 11 index 7
        "  - {req: ASM-001, indent: 3, extra: 1}\n"  # 12 index 8: deeper than 1
        "  - {note: N, indent: 2, tags: {origin: [a], other: x, nothing: ~}}\n"  # 13 index 9
        "  - {note: M, tags: [x]}\n"  # 14 index 10
        "  - {req: 'bad id'}\n"  # 15 index 11
    )
    plan = plan_with(tmp_path, RECORDS, register)
    assert [(*where(p), p.severity) for p in plan.problems] == [
        ("register.yaml", 4, "COM-001", "indent", "OUT_OF_RANGE", DEFAULT, E),
        ("register.yaml", 5, "NOPE-1", "req", "REGISTER_UNKNOWN_ID", LEFT, E),
        ("register.yaml", 6, "COM-001", "req", "DUPLICATE_ENTRY", LEFT, E),
        ("register.yaml", 7, None, "rows", "BAD_VALUE", LEFT, E),
        ("register.yaml", 8, None, "rows", "BAD_VALUE", LEFT, E),
        ("register.yaml", 9, None, "title", "BAD_VALUE", LEFT, E),
        ("register.yaml", 10, None, "rows", "BAD_VALUE", LEFT, E),
        ("register.yaml", 11, None, "indent", "BAD_VALUE", DEFAULT, E),
        ("register.yaml", 12, "ASM-001", "extra", "UNKNOWN_KEY", LEFT, W),
        ("register.yaml", 12, "ASM-001", "indent", "OUT_OF_RANGE", DEFAULT, E),
        ("register.yaml", 13, None, "tags", "BAD_VALUE", LEFT, E),
        ("register.yaml", 13, None, "tags", "UNKNOWN_REF", LEFT, E),
        ("register.yaml", 13, None, "tags", "UNKNOWN_REF", LEFT, E),
        ("register.yaml", 14, None, "tags", "BAD_VALUE", LEFT, E),
        ("register.yaml", 15, None, "req", "BAD_VALUE", LEFT, E),
    ]
    rows = plan.register.rows
    assert [(r.index, r.req_id or r.text, r.indent) for r in rows] == [
        (0, "COM-001", 0),  # clamped to 0
        (7, "T", 0),  # bad indent: 0
        (8, "ASM-001", 1),  # clamped to one deeper than the row kept above
        (9, "N", 2),
        (10, "M", 0),
    ]
    assert dict(rows[3].tags) == {}  # bad and undeclared tags left out


def test_register_tag_values(tmp_path: Path) -> None:
    register = (
        "columns: [{id: a, name: A}, {id: b, name: B}, {id: c, name: C}]\n"
        "rows:\n"
        "  - {req: COM-001, tags: {a: 3, b: ~, c: ''}}\n"
        "  - {req: ASM-001, tags: {c: true, a: Text}}\n"
    )
    plan = plan_with(tmp_path, RECORDS, register)
    assert plan.problems == ()
    # Free text as written; null and empty are no value; written order kept.
    assert [dict(r.tags) for r in plan.register.rows] == [{"a": "3"}, {"c": "true", "a": "Text"}]
    assert list(plan.register.rows[1].tags) == ["c", "a"]
    assert [r.req_id for r in plan.register_rows() if not r.arranged] == ["R-3"]


def test_register_columns_and_retired_ids_problems(tmp_path: Path) -> None:
    register = (
        "columns:\n"  # 1
        "  - {id: origin, name: Origin}\n"  # 2
        "  - {id: origin, name: Again}\n"  # 3
        "  - {name: No id}\n"  # 4
        "  - {id: cat}\n"  # 5
        "  - text\n"  # 6
        "  - {id: x, name: X, width: 3}\n"  # 7
        "rows: []\n"  # 8
        "retired_ids: [OK-1, 'not ok', [a]]\n"  # 9
        "extra: 1\n"  # 10
    )
    plan = plan_with(tmp_path, RECORDS, register)
    assert [(*where(p), p.severity) for p in plan.problems] == [
        ("register.yaml", 3, "origin", "id", "DUPLICATE_ENTRY", LEFT, E),
        ("register.yaml", 4, None, "id", "MISSING_KEY", LEFT, E),
        ("register.yaml", 5, None, "name", "MISSING_KEY", LEFT, E),
        ("register.yaml", 6, None, "columns", "BAD_VALUE", LEFT, E),
        ("register.yaml", 7, "x", "width", "UNKNOWN_KEY", LEFT, W),
        ("register.yaml", 9, None, "retired_ids", "BAD_VALUE", LEFT, E),
        ("register.yaml", 9, None, "retired_ids", "BAD_VALUE", LEFT, E),
        ("register.yaml", 10, None, "extra", "UNKNOWN_KEY", LEFT, W),
    ]
    assert [c.id for c in plan.register.columns] == ["origin", "x"]
    assert plan.register.columns[0].name == "Origin"
    assert plan.register.retired_ids == ("OK-1",)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", ["FILE_SHAPE"]), ("[a]\n", ["FILE_SHAPE"]), ("rows: [\n", ["YAML_SYNTAX"])],
)
def test_register_file_shape(tmp_path: Path, text: str, expected: list[str]) -> None:
    plan = plan_with(tmp_path, RECORDS, text)
    assert codes(plan.problems) == expected
    assert plan.register.file == "register.yaml" and plan.register.rows == ()
    assert len(plan.register_rows()) == 3


def test_register_names_a_record_left_out(tmp_path: Path) -> None:
    plan = plan_with(
        tmp_path,
        "requirements:\n  - {id: R-1}\n  - {statement: no id}\n",
        "rows:\n  - {req: R-1}\n  - {req: R-2}\n",
    )
    assert [p.code for p in plan.problems if p.file == "register.yaml"] == ["REGISTER_UNKNOWN_ID"]
    assert [r.req_id for r in plan.register.rows] == ["R-1"]


def test_register_fixture() -> None:
    """The S8 fixture: 43 records, 47 rows, two unarranged records last (its README)."""
    plan = load(PLANS / "register")
    assert plan.problems == ()
    assert len(plan.requirement_records) == 43
    assert sum(r.is_assumption for r in plan.requirement_records) == 2
    rows = plan.register.rows
    assert len(rows) == 47 and [r.index for r in rows] == list(range(47))
    kinds = [r.kind for r in rows]
    assert kinds.count(RegisterRowKind.TITLE) == 5 and kinds.count(RegisterRowKind.NOTE) == 1
    prj = rows[10]
    assert (prj.req_id, prj.indent, prj.location.line, dict(prj.tags)) == (  # type: ignore[union-attr]
        "PRJ-004",
        2,
        21,
        {"origin": "RFT", "category": "Project"},
    )
    assert [(r.req_id, r.arranged) for r in plan.register_rows()[-2:]] == [
        ("TEC-031", False),
        ("TEC-032", False),
    ]
    assert plan.register.retired_ids == ("PRJ-006", "PRJ-007", "PRJ-008", "PRJ-009")
    record = plan.requirement_record("PRJ-004")
    assert record is not None
    assert record.statement == "Phase A shall be complete within six weeks of contract award."
    assert record.provenance is not None and record.provenance.ref == "RFT-2026-114 §4.2"
    assert dict(plan.requirement_record("TEC-001").other_fields) == {  # type: ignore[union-attr]
        "verification": "Inspection"
    }
    assert all(r.fingerprint and r.last_line for r in plan.requirement_records)


def test_reader_agrees_with_schema_rules(tmp_path: Path) -> None:
    """The loader applies the rules of planfiles.schema.rule_errors, with lines."""
    from project_planner.planfiles.schema import load_yaml_as_json, rule_errors

    register = (
        "columns: [{id: a, name: A}, {id: a, name: B}]\n"
        "rows:\n"
        "  - {req: COM-001, indent: 2, tags: {b: x}}\n"
        "  - {req: COM-001}\n"
        "  - {req: NOPE}\n"
        "  - {title: T, indent: 5}\n"
    )
    plan = plan_with(tmp_path, RECORDS, register)
    rule_codes = sorted(
        e.path
        for e in rule_errors(
            "registerFile",
            load_yaml_as_json(register),
            known_ids=[r.id for r in plan.requirement_records],
        )
    )
    assert rule_codes == [
        "columns/1/id",
        "rows/0/indent",
        "rows/0/tags/b",
        "rows/1/req",
        "rows/2/req",
        "rows/3/indent",
    ]
    assert sorted(codes(plan.problems)) == sorted(
        [
            "DUPLICATE_ENTRY",
            "OUT_OF_RANGE",
            "UNKNOWN_REF",
            "DUPLICATE_ENTRY",
            "REGISTER_UNKNOWN_ID",
            "OUT_OF_RANGE",
        ]
    )


FOLDED = """\
requirements:
  - id: R-1
    statement: >-
      The first line
      and the second.

      A new paragraph.
    rationale: >
      Folded on one line.
  - id: R-2
    statement: |-
      Literal
      lines.
    note: >-
      Folded
        and more indented.
"""


def test_folded_values_keep_their_lines_as_written(tmp_path: Path) -> None:
    """#230: the value is what YAML reads; ``layout`` holds the lines of a folded block."""
    plan = plan_with(tmp_path, FOLDED)
    r1, r2 = plan.requirement_records
    assert r1.statement == "The first line and the second.\nA new paragraph."
    assert r1.layout == {"statement": "The first line\nand the second.\n\nA new paragraph."}
    assert r1.rationale == "Folded on one line.\n"
    assert r2.statement == "Literal\nlines."
    assert r2.layout == {"note": "Folded\n  and more indented."}
