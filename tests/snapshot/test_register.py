"""The snapshot's ``requirements`` and ``register`` sections (R04 #212).

The loader that fills ``LoadedPlan.requirement_records`` and ``LoadedPlan.register`` is R03's. These
tests do not depend on it: they build the plan by hand or with the stand-in of ``standin.py``
(``conftest.build_with``) and check only what the builder does with it.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from project_planner.planfiles import load_folder
from project_planner.planfiles.fingerprint import fingerprint, fingerprint_lines, split_lines
from project_planner.planfiles.model import (
    Fallback,
    LoadedPlan,
    Problem,
    Provenance,
    ProvenanceKind,
    RecordKind,
    Register,
    RegisterColumn,
    RegisterRow,
    RegisterRowKind,
    Requirement,
    Severity,
    SourceLocation,
)

from . import standin
from .conftest import PLANS, build, build_with, schema_errors

SRC = Path(__file__).resolve().parents[2] / "src" / "project_planner" / "snapshot"


def made(plan: LoadedPlan) -> Any:
    """``plan_of`` for ``build_with``: always this plan."""
    return lambda _folder: plan


def minimal(tmp_path: Path) -> Path:
    """A folder with the smallest plan (no tasks); the plan is replaced by the tests."""
    (tmp_path / "plan.yaml").write_text(
        'format: "0.2"\nproject: {id: P, name: P, start: "2027-03-01"}\n', encoding="utf-8"
    )
    return tmp_path


def req(rid: str, text: str = "x", **kw: Any) -> Requirement:
    return Requirement(rid, SourceLocation("requirements.yaml", kw.pop("line", 3)), text, **kw)


def req_row(rid: str, indent: int = 0, index: int | None = 0, **kw: Any) -> RegisterRow:
    return RegisterRow(
        RegisterRowKind.REQ,
        indent,
        req_id=rid,
        index=index,
        location=SourceLocation("register.yaml", (index or 0) + 2),
        fingerprint=kw.pop("fingerprint", "0123456789ab"),
        **kw,
    )


# ------------------------------------------------------------------- the register fixture


@pytest.fixture(scope="module")
def reg() -> Any:
    return build_with(standin.with_register, "register")


def test_register_fixture_validates_and_has_no_problems(reg: Any) -> None:
    assert schema_errors(reg) == []
    assert reg["meta"]["schema_version"] == "2.0"
    assert reg["problems"] == []


def test_register_fixture_requirements(reg: Any) -> None:
    section = reg["requirements"]
    assert section["layout"] == "yaml"
    assert section["files"] == ["requirements.yaml"]
    records = section["records"]
    assert len(records) == 43
    assert [r["id"] for r in records][:4] == ["COM-001", "COM-002", "COM-003", "PRJ-001"]
    by_id = {r["id"]: r for r in records}
    assert [i for i, r in by_id.items() if r["kind"] == "assumption"] == ["ASM-001", "ASM-002"]
    prj4 = by_id["PRJ-004"]
    assert prj4["level"] == "L0" and prj4["requirement_type"] == "Constraint"
    assert prj4["statement"] == "Phase A shall be complete within six weeks of contract award."
    assert prj4["fields"] == {"status": "Approved"}
    assert prj4["provenance"] == {"kind": "source", "ref": "RFT-2026-114 §4.2"}
    assert prj4["file"] == "requirements.yaml" and prj4["line"] > 1
    # rationale and status first, then the other keys as written.
    assert list(by_id["PRJ-002"]["fields"]) == ["rationale", "status"]
    assert by_id["TEC-001"]["fields"]["verification"] == "Inspection"
    assert list(by_id["TEC-001"]["fields"])[-1] == "verification"


def test_folded_values_carry_their_lines_as_written() -> None:
    """#230: with the real loader, a folded statement over several lines has ``as_written``."""
    records = {r["id"]: r for r in build_with(load_folder, "register")["requirements"]["records"]}
    written = records["TEC-004"]["as_written"]["statement"]
    assert written == (
        "Heating, ventilation and lighting shall be controlled from one building"
        + chr(10)
        + "management system."
    )
    assert records["TEC-004"]["statement"] == written.replace(chr(10), " ")
    assert "as_written" not in records["PRJ-004"]  # folded, but on one line
    assert "as_written" not in records["COM-001"]


def test_register_fixture_rows_in_display_order(reg: Any) -> None:
    register = reg["register"]
    assert register["columns"] == [
        {"id": "origin", "name": "Origin"},
        {"id": "category", "name": "Category"},
    ]
    rows = register["rows"]
    assert len(rows) == 49
    arranged, unarranged = rows[:47], rows[47:]
    assert all(r["arranged"] for r in arranged)
    assert [r["index"] for r in arranged] == list(range(47))
    assert [(r["kind"], r["indent"], r.get("id") or r.get("text")) for r in rows[:5]] == [
        ("title", 0, "Commercial"),
        ("req", 1, "COM-001"),
        ("req", 1, "COM-002"),
        ("note", 1, "Clarify the retention percentage with the city before bidding."),
        ("req", 1, "COM-003"),
    ]
    assert rows[1]["tags"] == {"origin": "RFT", "category": "Commercial"}
    assert rows[0]["tags"] == {"origin": "RFT"}
    assert "id" not in rows[0] and "text" not in rows[1]
    # The two records without a row: at the end, unindented, in file order, no index or print.
    assert unarranged == [
        {
            "index": None,
            "kind": "req",
            "id": i,
            "indent": 0,
            "tags": {},
            "fingerprint": None,
            "arranged": False,
        }
        for i in ("TEC-031", "TEC-032")
    ]


def test_register_fixture_counts_keep_assumptions_apart(reg: Any) -> None:
    assert reg["register"]["counts"] == {
        "requirements": 41,
        "assumptions": 2,
        "titles": 5,
        "notes": 1,
    }


def test_every_requirement_is_in_the_register_exactly_once(reg: Any) -> None:
    shown = [r["id"] for r in reg["register"]["rows"] if r["kind"] == "req"]
    assert sorted(shown) == sorted(r["id"] for r in reg["requirements"]["records"])
    assert len(shown) == len(set(shown)) == 43


def test_fingerprints_are_those_of_the_file_lines(reg: Any) -> None:
    folder = PLANS / "register"
    reg_lines = split_lines((folder / "register.yaml").read_text(encoding="utf-8"))
    # A row's single line in register.yaml: the line the file has at its position.
    rows = [r for r in reg["register"]["rows"] if r["arranged"]]
    lines = [
        i + 1
        for i, text in enumerate(reg_lines)
        if text.lstrip().startswith("- {") and (i + 1) >= 9
    ]
    assert len(lines) == len(rows) == 47
    for r, line in zip(rows, lines, strict=True):
        assert r["fingerprint"] == fingerprint(reg_lines[line - 1] + "\n")
    # A record's lines: from its '- id:' line to the line before the next blank or comment line
    # at its own depth (the records of this fixture are separated by blank lines).
    req_lines = split_lines((folder / "requirements.yaml").read_text(encoding="utf-8"))
    for rec in reg["requirements"]["records"]:
        first = rec["line"]
        assert req_lines[first - 1].strip() == f"- id: {rec['id']}"
        last = first
        while last < len(req_lines) and req_lines[last].strip():
            last += 1
        assert rec["fingerprint"] == fingerprint_lines(req_lines, (first, last))


def test_fingerprints_change_with_the_line(tmp_path: Path) -> None:
    folder = tmp_path / "copy"
    folder.mkdir()
    for name in ("plan.yaml", "register.yaml", "requirements.yaml"):
        text = (PLANS / "sprints" / name).read_text(encoding="utf-8")
        (folder / name).write_text(text, encoding="utf-8")
    before = build_with(standin.with_register, folder)
    text = (folder / "register.yaml").read_text(encoding="utf-8")
    (folder / "register.yaml").write_text(
        text.replace("{req: L0-BOOK-002}", "{req: L0-BOOK-002, indent: 0}"), encoding="utf-8"
    )
    after = build_with(standin.with_register, folder)
    a, b = before["register"]["rows"], after["register"]["rows"]
    assert a[0]["fingerprint"] == b[0]["fingerprint"]
    assert a[1]["fingerprint"] != b[1]["fingerprint"]


# --------------------------------------------------------------- other fixtures


@pytest.mark.parametrize("name", ["renovation", "sprints"])
def test_fixture_registers_validate(name: str) -> None:
    snap = build_with(standin.with_register, name)
    assert schema_errors(snap) == []
    ids = [r["id"] for r in snap["requirements"]["records"]]
    shown = [r["id"] for r in snap["register"]["rows"] if r["kind"] == "req"]
    assert sorted(ids) == sorted(shown) and ids
    if name == "renovation":
        assert snap["register"]["counts"] == {
            "requirements": 8,
            "assumptions": 1,
            "titles": 0,
            "notes": 0,
        }
        assert [r["indent"] for r in snap["register"]["rows"]] == [0, 1, 1, 0, 1, 1, 0, 1, 0]
    # Nothing else of the plan changed: it is scheduled as before.
    assert snap["meta"]["state"] == "ready"


# --------------------------------------------------------------- made by hand


def test_no_requirements_file_layout_none(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    snap = build_with(lambda p: load_folder(p), folder)
    assert snap["requirements"] == {"layout": "none", "files": [], "records": []}
    assert snap["register"] == {
        "columns": [],
        "rows": [],
        "counts": {"requirements": 0, "assumptions": 0, "titles": 0, "notes": 0},
    }
    assert schema_errors(snap) == []


def test_empty_folder_has_empty_sections() -> None:
    snap = build("empty")
    assert snap["requirements"]["layout"] == "none"
    assert snap["register"]["rows"] == [] and snap["register"]["columns"] == []
    assert snap["register"]["counts"]["requirements"] == 0
    assert schema_errors(snap) == []


def test_register_file_without_rows_shows_every_record_unarranged(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    plan = replace(
        base,
        files=(*base.files, "requirements.yaml"),
        requirement_records=(
            req("B-2", "second", line=7, fingerprint="b" * 12),
            req("A-1", "first", line=3, kind=RecordKind.ASSUMPTION, fingerprint="a" * 12),
        ),
    )
    snap = build_with(made(plan), folder)
    rows = snap["register"]["rows"]
    # In requirements.yaml order, not sorted.
    assert [(r["id"], r["arranged"], r["index"], r["fingerprint"]) for r in rows] == [
        ("B-2", False, None, None),
        ("A-1", False, None, None),
    ]
    assert snap["register"]["counts"] == {
        "requirements": 1,
        "assumptions": 1,
        "titles": 0,
        "notes": 0,
    }
    assert [r["kind"] for r in snap["requirements"]["records"]] == ["requirement", "assumption"]
    assert [r["fingerprint"] for r in snap["requirements"]["records"]] == ["b" * 12, "a" * 12]
    assert schema_errors(snap) == []


def test_arranged_rows_then_unarranged_in_file_order(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    register = Register(
        "register.yaml",
        (RegisterColumn("c1", "C1", SourceLocation("register.yaml", 2)),),
        (
            RegisterRow(
                RegisterRowKind.TITLE,
                0,
                text="Head",
                index=0,
                fingerprint="1" * 12,
                location=SourceLocation("register.yaml", 5),
            ),
            # Entries 1 and 2 were left out by the loader: indexes skip numbers.
            req_row("R3", 1, index=3, fingerprint="3" * 12, tags={"c1": "v", "zz": "dropped"}),
            req_row("R1", 1, index=4, fingerprint="4" * 12),
            RegisterRow(
                RegisterRowKind.NOTE,
                1,
                text="n",
                index=5,
                fingerprint="5" * 12,
                location=SourceLocation("register.yaml", 9),
            ),
        ),
    )
    plan = replace(
        base,
        files=(*base.files, "requirements.yaml", "register.yaml"),
        requirement_records=(
            req("R1"),
            req("R2"),
            req("R3"),
            req("R4"),
            req("A1", kind="assumption"),
        ),
        register=register,
    )
    snap = build_with(made(plan), folder)
    rows = snap["register"]["rows"]
    assert [(r["kind"], r.get("id"), r["index"], r["arranged"]) for r in rows] == [
        ("title", None, 0, True),
        ("req", "R3", 3, True),
        ("req", "R1", 4, True),
        ("note", None, 5, True),
        ("req", "R2", None, False),
        ("req", "R4", None, False),
        ("req", "A1", None, False),
    ]
    assert rows[0]["text"] == "Head" and rows[3]["text"] == "n"
    assert rows[1]["tags"] == {"c1": "v"}  # only declared columns
    assert [r["fingerprint"] for r in rows] == [
        "1" * 12,
        "3" * 12,
        "4" * 12,
        "5" * 12,
        None,
        None,
        None,
    ]
    assert [r["indent"] for r in rows] == [0, 1, 1, 1, 0, 0, 0]
    assert snap["register"]["counts"] == {
        "requirements": 4,
        "assumptions": 1,
        "titles": 1,
        "notes": 1,
    }
    assert snap["register"]["columns"] == [{"id": "c1", "name": "C1"}]
    assert schema_errors(snap) == []


def test_a_row_without_a_record_or_a_repeat_is_not_shown(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    plan = replace(
        base,
        requirement_records=(req("R1"),),
        register=Register(
            "register.yaml",
            rows=(req_row("R1", index=0), req_row("R1", index=1), req_row("X", index=2)),
        ),
    )
    rows = build_with(made(plan), folder)["register"]["rows"]
    assert [(r["id"], r["index"]) for r in rows] == [("R1", 0)]


def test_record_fields_provenance_and_levels(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    plain = req("R1", "Plain.")
    full = req(
        "R2",
        "Full.",
        level="L1",
        requirement_type="Functional",
        rationale="Why.",
        status="Draft",
        provenance=Provenance(ProvenanceKind.PROPOSED, by="agent", note="n"),
        other_fields={"verification": "Inspection", "tags": "[a, b]"},
        fingerprint="f" * 12,
    )
    plan = replace(base, requirement_records=(plain, full))
    snap = build_with(made(plan), folder)
    r1, r2 = snap["requirements"]["records"]
    assert r1["level"] is None and r1["requirement_type"] is None and r1["fields"] == {}
    assert "provenance" not in r1
    assert r2["fields"] == {
        "rationale": "Why.",
        "status": "Draft",
        "verification": "Inspection",
        "tags": "[a, b]",
    }
    assert r2["provenance"] == {"kind": "proposed", "by": "agent", "note": "n"}
    assert (r2["level"], r2["requirement_type"], r2["line"]) == ("L1", "Functional", 3)
    # No fingerprint from the loader: computed here, 12 hex characters.
    assert len(r1["fingerprint"]) == 12 and r2["fingerprint"] == "f" * 12
    assert schema_errors(snap) == []


def test_layout_legacy_when_a_record_comes_from_a_level_file(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    (folder / "requirements").mkdir()
    (folder / "requirements" / "L0.md").write_text("# L0\n```req\nID: A\n```\n", encoding="utf-8")
    base = load_folder(folder)
    old = Requirement("A", SourceLocation("requirements/L0.md", 2), "old", level="L0", last_line=4)
    plan = replace(base, files=(*base.files, "requirements/L0.md"), requirement_records=(old,))
    snap = build_with(made(plan), folder)
    assert snap["requirements"]["layout"] == "legacy"
    assert snap["requirements"]["files"] == ["requirements/L0.md"]
    (rec,) = snap["requirements"]["records"]
    assert rec["file"] == "requirements/L0.md" and rec["line"] == 2
    assert rec["fingerprint"] == fingerprint("```req\nID: A\n```\n")
    assert [r["arranged"] for r in snap["register"]["rows"]] == [False]
    assert schema_errors(snap) == []


def test_requirements_file_without_records_is_layout_yaml(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    plan = replace(base, files=(*base.files, "requirements.yaml"))
    snap = build_with(made(plan), folder)
    assert snap["requirements"] == {"layout": "yaml", "files": ["requirements.yaml"], "records": []}


# ------------------------------------------------------------------------- problems


def test_requirements_problems_flow_through_the_not_shown_machinery(tmp_path: Path) -> None:
    folder = minimal(tmp_path)
    base = load_folder(folder)
    problems = (
        Problem(
            "register.yaml",
            7,
            "NOPE",
            "req",
            "REGISTER_UNKNOWN_ID",
            "row 5 names NOPE, which requirements.yaml does not have",
            fallback=Fallback.LEFT_OUT,
        ),
        Problem(
            "requirements/L1.md",
            12,
            "L1-A",
            "parents",
            "LINK_NOT_USED",
            "the parent field of L1-A is not used",
            fallback=Fallback.LEFT_OUT,
            severity=Severity.WARNING,
        ),
        Problem(
            "requirements/L1.md",
            None,
            None,
            None,
            "REQ_LEGACY_LEVEL_FILES",
            "requirements are in old level files",
            severity=Severity.WARNING,
        ),
        Problem(
            "requirements/L1.md",
            9,
            "L1-A",
            "type",
            "REQ_TYPE_RENAMED",
            "L1-A says type: read as requirement_type",
            severity=Severity.WARNING,
        ),
    )
    plan = replace(base, problems=problems)
    snap = build_with(made(plan), folder)
    listed = {p["code"]: p for p in snap["problems"]}
    assert set(listed) == {
        "REGISTER_UNKNOWN_ID",
        "LINK_NOT_USED",
        "REQ_LEGACY_LEVEL_FILES",
        "REQ_TYPE_RENAMED",
    }
    assert listed["REGISTER_UNKNOWN_ID"]["fallback"] == "left_out"
    assert listed["REGISTER_UNKNOWN_ID"]["fallback_text"] == "row left out"
    assert listed["LINK_NOT_USED"]["fallback"] == "left_out"
    assert listed["LINK_NOT_USED"]["fallback_text"] == "link ignored"
    assert listed["REQ_LEGACY_LEVEL_FILES"]["fallback"] == "reported"
    assert listed["REQ_TYPE_RENAMED"]["fallback"] == "reported"
    # Entries not used count as not shown; the reported ones do not; the plan is incomplete.
    assert snap["totals"]["counts"]["not_shown"] == 2
    assert snap["meta"]["state"] == "incomplete"
    assert schema_errors(snap) == []


# --------------------------------------------------------------- no coverage anywhere

COVERAGE_KEYS = {"uncovered", "tasks_without_requirement"}


def _keys(data: Any, out: set[str]) -> set[str]:
    if isinstance(data, dict):
        for key, value in data.items():
            out.add(key)
            _keys(value, out)
    elif isinstance(data, list):
        for value in data:
            _keys(value, out)
    return out


@pytest.mark.parametrize("name", ["renovation", "sprints", "register", "legacy-requirements"])
def test_no_coverage_in_the_snapshot(name: str) -> None:
    snap = build_with(standin.with_register, name)
    assert not COVERAGE_KEYS & _keys(snap, set())
    for r in snap["rows"]:
        assert "requirements" not in r
    for rec in snap["requirements"]["records"]:
        assert not {"tasks", "parents", "children", "source", "status"} & set(rec)
    assert set(snap["register"]["counts"]) == {"requirements", "assumptions", "titles", "notes"}
    text = json.dumps(snap).lower()
    assert "coverage" not in text


def test_no_coverage_field_or_text_in_the_builder() -> None:
    for path in sorted(SRC.glob("*.py")):
        if path.name == "types.py":  # frozen contract file (R02); only says there is none
            continue
        text = path.read_text(encoding="utf-8").lower()
        for word in ("uncovered", "tasks_without_requirement", "coverage", "task_requirements"):
            assert word not in text, f"{path.name} still mentions {word}"
        assert "links.requirements" not in text and "attach_requirements" not in text
