"""Old requirement layout (format 0.1): level files, Type, links (R03, #211).

The level files ``requirements/L*.md`` are read by the fallback reader with the level
from the file name; ``Type`` is read as the requirement type; parent links and task
``requirements`` are ignored and reported once each.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from project_planner.engine.errors import Severity
from project_planner.engine.schedule import schedule
from project_planner.planfiles.legacy_requirements import file_level, level_file_paths
from project_planner.planfiles.loader import check_folder
from project_planner.planfiles.model import Fallback, ProvenanceKind, RecordKind

from .conftest import HEADER, PLANS, codes, load, write

pytestmark = pytest.mark.unit

LEGACY = PLANS / "legacy-requirements"
W = Severity.WARNING


def test_legacy_fixture_problems_are_exactly_those_of_its_readme() -> None:
    """README of legacy-requirements, 'Expected problems with format 0.2 rules'."""
    problems = check_folder(LEGACY)
    assert all(p.severity is W for p in problems)
    assert Counter(p.code for p in problems) == {
        "FORMAT_OLDER": 1,
        "REQ_LEGACY_LEVEL_FILES": 2,
        "REQ_TYPE_RENAMED": 8,
        "LINK_NOT_USED": 9,
    }
    where = {(p.code, p.file, p.line) for p in problems}
    assert ("FORMAT_OLDER", "plan.yaml", 3) in where
    assert {(f, ln) for c, f, ln in where if c == "REQ_LEGACY_LEVEL_FILES"} == {
        ("requirements/L0.md", None),
        ("requirements/L1.md", None),
    }
    assert {(f, ln) for c, f, ln in where if c == "REQ_TYPE_RENAMED"} == {
        *(("requirements/L0.md", n) for n in (9, 21, 33)),
        *(("requirements/L1.md", n) for n in (9, 21, 37, 50, 66)),
    }
    assert {(f, ln) for c, f, ln in where if c == "LINK_NOT_USED"} == {
        *(("requirements/L1.md", n) for n in (12, 24, 40, 53, 69)),
        ("wbs/20-works.yaml", 21),
        ("wbs/20-works.yaml", 33),
        ("wbs/30-finishing.yaml", 11),
        ("wbs/30-finishing.yaml", 23),
    }
    links = {p.item_id: p for p in problems if p.code == "LINK_NOT_USED"}
    assert links["T-REWIRE"].field == "requirements"
    assert links["L1-ELEC-001"].field == "Parent(s)"
    assert all(p.fallback is Fallback.LEFT_OUT for p in links.values())


def test_legacy_records_read_as_the_readme_says() -> None:
    plan = load(LEGACY)
    assert plan.files[-2:] == ("requirements/L0.md", "requirements/L1.md")
    table = [
        (
            r.id,
            r.kind.value,
            r.level,
            r.requirement_type,
            r.provenance.kind.value if r.provenance else None,
            r.provenance.ref if r.provenance else None,
            r.provenance.by if r.provenance else None,
            r.status,
        )
        for r in plan.requirement_records
    ]
    assert table == [
        ("L0-REN-001", "requirement", "L0", "Feature", "source", "brief.md §2", None, "Approved"),
        ("L0-REN-002", "requirement", "L0", "Feature", "source", "brief.md §2", None, "Approved"),
        (
            "L0-REN-003",
            "requirement",
            "L0",
            "Feature",
            "proposed",
            None,
            "requirements-agent",
            "Draft",
        ),
        ("L0-ASM-001", "assumption", "L0", None, "proposed", None, "survey-agent", "Open"),
        (
            "L1-ELEC-001",
            "requirement",
            "L1",
            "Functional",
            "source",
            "brief.md §2",
            None,
            "Approved",
        ),
        (
            "L1-ELEC-002",
            "requirement",
            "L1",
            "Functional",
            "proposed",
            None,
            "requirements-agent",
            "Draft",
        ),
        (
            "L1-BATH-001",
            "requirement",
            "L1",
            "Functional",
            "confirmed",
            "brief.md §2",
            "owner",
            "Approved",
        ),
        ("L1-HEAT-001", "requirement", "L1", "Functional", "source", "brief.md §2", None, "Draft"),
        (
            "L1-FIN-001",
            "requirement",
            "L1",
            "Functional",
            "proposed",
            None,
            "requirements-agent",
            "Draft",
        ),
    ]
    asm = plan.requirement_record("L0-ASM-001")
    assert asm is not None and asm.is_assumption
    assert asm.statement == "The load-bearing walls need no reinforcement."
    assert dict(asm.other_fields) == {"affects": "L0-REN-002"}
    rec = plan.requirement_record("L1-ELEC-001")
    assert rec is not None
    assert rec.rationale == "The old wiring cannot be certified."
    assert (rec.location.file, rec.location.line, rec.last_line) == ("requirements/L1.md", 7, 15)
    assert rec.fingerprint is None
    # No register file: all nine records are unarranged, shown in reading order.
    assert plan.register.file is None
    assert [r.req_id for r in plan.register_rows()] == [r[0] for r in table]
    # Links are gone: none on the tasks, and their provenance went with them.
    assert all(info.requirement_ids == () for info in plan.wbs.values())
    assert "requirements" not in plan.wbs["T-REWIRE"].provenance
    assert "effort" in plan.wbs["T-REWIRE"].provenance
    assert plan.requirements == ()
    # Links never change dates or costs.
    assert schedule(plan.project).project_finish is not None


def test_level_from_file_name_and_natural_order(tmp_path: Path) -> None:
    block = "```req\nID: {id}\nStatement: S {id}.\n```\n"
    write(
        tmp_path,
        {
            "plan.yaml": HEADER,
            "requirements/L10.md": block.format(id="TEN-1"),
            "requirements/L2.md": block.format(id="TWO-1"),
            "requirements/L2-extra.md": block.format(id="TWO-2")
            + "```req\nID: LVL-1\nLevel: L7\nStatement: S.\n```\n",
            "requirements/notes.md": block.format(id="NOT-READ"),
            "requirements/L3.txt": block.format(id="NOT-READ-2"),
        },
    )
    assert level_file_paths(tmp_path) == [
        "requirements/L2-extra.md",
        "requirements/L2.md",
        "requirements/L10.md",
    ]
    assert (file_level("L2-extra.md"), file_level("Lx.md")) == ("L2", "Lx")
    plan = load(tmp_path)
    assert [(r.id, r.level) for r in plan.requirement_records] == [
        ("TWO-2", "L2"),
        ("LVL-1", "L7"),  # a Level field wins over the file name
        ("TWO-1", "L2"),
        ("TEN-1", "L10"),
    ]
    assert codes(plan.problems) == ["REQ_LEGACY_LEVEL_FILES"] * 3


def test_yaml_records_come_first_and_ids_stay_unique(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "plan.yaml": HEADER,
            "requirements.yaml": "requirements:\n  - {id: R-1, statement: From YAML.}\n",
            "requirements/L0.md": (
                "```req\nID: R-1\nStatement: Again.\n```\n\n"
                "```asm\nID: A-1\nAssumption: Assumed.\n```\n"
            ),
            "register.yaml": "rows:\n  - {req: A-1}\n",
        },
    )
    plan = load(tmp_path)
    assert plan.files == ("plan.yaml", "requirements.yaml", "requirements/L0.md", "register.yaml")
    assert [(r.id, r.statement, r.kind) for r in plan.requirement_records] == [
        ("R-1", "From YAML.", RecordKind.REQUIREMENT),
        ("A-1", "Assumed.", RecordKind.ASSUMPTION),
    ]
    dup = [p for p in plan.problems if p.code == "DUPLICATE_ID"]
    assert [(p.file, p.line, p.item_id) for p in dup] == [("requirements/L0.md", 2, "R-1")]
    assert [r.req_id for r in plan.register_rows()] == ["A-1", "R-1"]


def test_block_problems_never_lose_the_rest(tmp_path: Path) -> None:
    text = (
        "# Level 0\n"  # 1
        "<!-- BEGIN SECTION A -->\n"  # 2
        "### R-1\n"  # 3
        "```req\n"  # 4
        "ID: R-1\n"  # 5
        "Statement: First line\n"  # 6
        "  continued.\n"  # 7
        "Statement: twice\n"  # 8
        "not a field line\n"  # 9
        "Parent(s): —\n"  # 10
        "Proposed by: agent-a\n"  # 11
        "Source: brief.md §1\n"  # 12
        "Allocated to: Team B\n"  # 13
        "```\n"  # 14
        "```asm\n"  # 15
        "Assumption: no ID.\n"  # 16
        "```\n"  # 17
        "```REQ\n"  # 18
        "ID: R-LOST\n"  # 19
        "```\n"  # 20
        "```req\n"  # 21
        "  indented first\n"  # 22
        "ID: R-2\n"  # 23
        "Parent(s): R-1, R-9\n"  # 24
        "Parents: R-1\n"  # 25
        "```\n"  # 26
        "```req\n"  # 27
        "ID: bad id\n"  # 28
        "```\n"  # 29
        "```req\n"  # 30
        "ID: R-3\n"  # 31
        "Confirmed by: owner\n"  # 32
        "Proposed by: agent-b\n"  # 33
        "Type:\n"  # 34
        "Statement: unclosed\n"  # 35
    )
    write(tmp_path, {"plan.yaml": HEADER, "requirements/L0.md": text})
    plan = load(tmp_path)
    got = [(p.line, p.item_id, p.field, p.code, p.fallback) for p in plan.problems]
    LEFT, DEFAULT = Fallback.LEFT_OUT, Fallback.DEFAULT_USED
    assert got == [
        (None, None, None, "REQ_LEGACY_LEVEL_FILES", None),
        (8, None, "Statement", "DUPLICATE_ENTRY", LEFT),
        (9, None, None, "BAD_VALUE", LEFT),
        (15, None, "ID", "MISSING_KEY", LEFT),
        (18, None, None, "BAD_VALUE", LEFT),
        (21, "R-2", "Statement", "MISSING_KEY", DEFAULT),
        (22, None, None, "BAD_VALUE", LEFT),
        (24, "R-2", "Parent(s)", "LINK_NOT_USED", LEFT),
        (25, "R-2", "Parents", "LINK_NOT_USED", LEFT),
        (28, None, "ID", "BAD_VALUE", LEFT),
        (30, None, None, "BAD_VALUE", None),
        (34, "R-3", "Type", "REQ_TYPE_RENAMED", None),
    ]
    by_id = {r.id: r for r in plan.requirement_records}
    assert list(by_id) == ["R-1", "R-2", "R-3"]
    r1 = by_id["R-1"]
    assert r1.statement == "First line continued."
    # Proposed by beats Source; Source is kept as an other field, so nothing is lost.
    assert r1.provenance is not None and r1.provenance.kind is ProvenanceKind.PROPOSED
    assert r1.provenance.by == "agent-a"
    assert dict(r1.other_fields) == {"source": "brief.md §1", "allocated_to": "Team B"}
    r3 = by_id["R-3"]
    assert r3.provenance is not None and r3.provenance.kind is ProvenanceKind.CONFIRMED
    assert r3.statement == "unclosed"
    assert dict(r3.other_fields) == {"proposed_by": "agent-b"}
    assert r3.requirement_type is None
    assert r3.last_line == 35
