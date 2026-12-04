"""Requirements: records read with ReqViewer, task links, unknown references, coverage (B08)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from project_planner.links import (
    REQUIREMENTS_FORMAT,
    attach_requirements,
    read_requirements,
)
from project_planner.planfiles.model import (
    Fallback,
    Problem,
    ProblemCode,
    ProvenanceKind,
    RequirementKind,
    RequirementRecord,
    SourceLocation,
)

from .conftest import RENOVATION, Item, make_plan

pytestmark = pytest.mark.unit


def renovation_plan(extra: list[Item] | None = None):  # type: ignore[no-untyped-def]
    """The renovation tasks and requirement links of the fixture, built in code."""
    items = [
        Item("G-PREP", "group"),
        Item("T-SURVEY", parent="G-PREP", days=2),
        Item("T-PERMIT-APP", parent="G-PREP", days=1, after=["T-SURVEY"]),
        Item("T-PERMIT-WAIT", parent="G-PREP", days=15, after=["T-PERMIT-APP"]),
        Item("M-PERMIT", "milestone", parent="G-PREP", after=["T-PERMIT-WAIT"]),
        Item("G-WORKS", "group"),
        Item("T-DEMO", parent="G-WORKS", days=3),
        Item(
            "T-REWIRE",
            parent="G-WORKS",
            days=12,
            requirements=["L1-ELEC-001", "L1-ELEC-002"],
            line=21,
        ),
        Item("T-PLUMB", parent="G-WORKS", days=6, requirements=["L1-BATH-001"]),
        Item("T-PLASTER", parent="G-WORKS", days=4),
        Item("G-FINISH", "group"),
        Item("T-PAINT", parent="G-FINISH", days=6, requirements=["L1-FIN-001"]),
        Item("T-INSPECT", parent="G-FINISH", days=1, requirements=["L1-ELEC-001"]),
        Item("T-CLEAN", parent="G-FINISH", days=1),
        Item("M-HANDOVER", "milestone", parent="G-FINISH"),
        *(extra or []),
    ]
    return make_plan(items)


# ----------------------------------------------------------------------------- reading


def test_fixture_records_are_read_in_level_order_with_parents() -> None:
    records, problems = read_requirements(RENOVATION)
    assert problems == ()
    assert [r.id for r in records] == [
        "L0-REN-001",
        "L0-REN-002",
        "L0-REN-003",
        "L0-ASM-001",
        "L1-ELEC-001",
        "L1-ELEC-002",
        "L1-BATH-001",
        "L1-HEAT-001",
        "L1-FIN-001",
    ]
    by_id = {r.id: r for r in records}
    assert by_id["L0-ASM-001"].kind is RequirementKind.ASM
    assert by_id["L0-ASM-001"].statement == "The load-bearing walls need no reinforcement."
    assert by_id["L1-ELEC-001"].kind is RequirementKind.REQ
    assert by_id["L1-ELEC-001"].level == "L1"
    assert by_id["L1-ELEC-001"].type == "Functional"
    assert by_id["L1-ELEC-001"].status == "Approved"
    assert by_id["L1-ELEC-001"].section == "ELECTRICAL"
    assert by_id["L1-ELEC-001"].parent_ids == ("L0-REN-001",)
    assert by_id["L0-REN-001"].parent_ids == ()
    assert by_id["L0-REN-001"].type == "Feature"
    assert by_id["L1-ELEC-001"].fields["Rationale"] == "The old wiring cannot be certified."


def test_records_know_their_file_and_line() -> None:
    records, _ = read_requirements(RENOVATION)
    by_id = {r.id: r for r in records}
    assert by_id["L0-REN-001"].location == SourceLocation("requirements/L0.md", 7)
    assert by_id["L1-HEAT-001"].location.file == "requirements/L1.md"
    text = (RENOVATION / "requirements" / "L1.md").read_text(encoding="utf-8").splitlines()
    line = by_id["L1-HEAT-001"].location.line
    assert line is not None and text[line - 1] == "```req"
    assert text[line].startswith("ID: L1-HEAT-001")


def test_provenance_confirmed_wins_then_source_then_proposed() -> None:
    records, _ = read_requirements(RENOVATION)
    prov = {r.id: r.provenance for r in records}
    confirmed = prov["L1-BATH-001"]  # Source: ... and Confirmed by: owner
    assert confirmed is not None
    assert confirmed.kind is ProvenanceKind.CONFIRMED
    assert confirmed.by == "owner"
    assert confirmed.ref == "brief.md §2"
    source = prov["L1-ELEC-001"]
    assert source is not None
    assert (source.kind, source.ref) == (ProvenanceKind.SOURCE, "brief.md §2")
    proposed = prov["L1-ELEC-002"]
    assert proposed is not None
    assert (proposed.kind, proposed.by) == (ProvenanceKind.PROPOSED, "requirements-agent")
    asm = prov["L0-ASM-001"]
    assert asm is not None and asm.kind is ProvenanceKind.PROPOSED


def test_source_and_vague_wording_are_taken_as_written() -> None:
    """TO 58: the source is shown; a badly worded requirement raises no problem."""
    links = attach_requirements(renovation_plan(), RENOVATION)
    elec = links.node("L1-ELEC-001")
    assert elec is not None and elec.source == "brief.md §2"
    fin = links.node("L1-FIN-001")
    assert fin is not None
    assert fin.record.statement == "The rooms shall look nice and bright."
    assert links.problems == ()
    assert links.plan.problems == ()


def test_no_requirements_folder_is_fine(tmp_path: Path) -> None:
    assert read_requirements(tmp_path) == ((), ())
    assert read_requirements(tmp_path / "missing") == ((), ())


# -------------------------------------------------------------------- links and coverage


def test_task_with_two_requirements_shows_both() -> None:
    links = attach_requirements(renovation_plan(), RENOVATION)
    assert links.task_requirements["T-REWIRE"] == ("L1-ELEC-001", "L1-ELEC-002")
    elec1 = links.node("L1-ELEC-001")
    elec2 = links.node("L1-ELEC-002")
    assert elec1 is not None and elec2 is not None
    assert elec1.tasks == ("T-REWIRE", "T-INSPECT")  # WBS order
    assert elec2.tasks == ("T-REWIRE",)
    assert links.node("L1-BATH-001").tasks == ("T-PLUMB",)  # type: ignore[union-attr]


def test_coverage_matches_the_renovation_readme() -> None:
    """B08: L1-HEAT-001 has no task; tasks without a requirement are listed, informational."""
    links = attach_requirements(renovation_plan(), RENOVATION)
    assert links.uncovered == ("L1-HEAT-001",)
    assert links.tasks_without_requirement == (
        "T-SURVEY",
        "T-PERMIT-APP",
        "T-PERMIT-WAIT",
        "T-DEMO",
        "T-PLASTER",
        "T-CLEAN",
    )
    # features are covered through their children; an assumption is never uncovered
    for rid in ("L0-REN-001", "L0-REN-002", "L0-REN-003", "L0-ASM-001"):
        node = links.node(rid)
        assert node is not None and not node.uncovered
    # milestones and groups are not listed
    assert "M-PERMIT" not in links.tasks_without_requirement
    assert "G-PREP" not in links.tasks_without_requirement
    # the coverage gap is a flag, not a problem
    assert links.problems == ()


def test_tree_order_is_depth_first_from_the_roots() -> None:
    links = attach_requirements(renovation_plan(), RENOVATION)
    assert [(n.id, n.depth) for n in links.nodes] == [
        ("L0-REN-001", 0),
        ("L1-ELEC-001", 1),
        ("L1-ELEC-002", 1),
        ("L0-REN-002", 0),
        ("L1-BATH-001", 1),
        ("L1-HEAT-001", 1),
        ("L0-REN-003", 0),
        ("L1-FIN-001", 1),
        ("L0-ASM-001", 0),
    ]
    assert links.node("L0-REN-002").children == ("L1-BATH-001", "L1-HEAT-001")  # type: ignore[union-attr]


def test_feature_without_children_and_tasks_is_uncovered() -> None:
    lone = RequirementRecord(
        "L0-LONE-001", RequirementKind.REQ, "L0", SourceLocation("requirements/L0.md", 3), "x"
    )
    links = attach_requirements(renovation_plan(), records=[lone])
    assert links.uncovered == ("L0-LONE-001",)


def test_unknown_requirement_is_a_problem_and_the_link_is_left_out() -> None:
    """TO 57: an unknown requirement ID is reported with file, line, item and field."""
    plan = renovation_plan([Item("T-EXTRA", days=1, requirements=["L1-ELEC-001", "L1-NOPE-009"])])
    links = attach_requirements(plan, RENOVATION)
    (problem,) = links.problems
    assert problem.code == ProblemCode.UNKNOWN_REF
    assert (problem.file, problem.line) == ("wbs/T-EXTRA.yaml", 5)
    assert (problem.item_id, problem.field) == ("T-EXTRA", "requirements")
    assert "L1-NOPE-009" in problem.message
    assert problem.fallback is Fallback.LEFT_OUT
    assert problem.is_error
    assert links.plan.problems == (problem,)
    assert links.task_requirements["T-EXTRA"] == ("L1-ELEC-001",)  # the known one stays
    assert "T-EXTRA" not in links.node("L1-HEAT-001").tasks  # type: ignore[union-attr]


def test_task_with_only_unknown_links_counts_as_without_requirement() -> None:
    plan = renovation_plan([Item("T-EXTRA", days=1, requirements=["L1-NOPE-009"])])
    links = attach_requirements(plan, RENOVATION)
    assert "T-EXTRA" in links.tasks_without_requirement
    assert "T-EXTRA" not in links.task_requirements


def test_link_to_an_assumption_is_a_wrong_kind_problem() -> None:
    plan = renovation_plan([Item("T-EXTRA", days=1, requirements=["L0-ASM-001"])])
    links = attach_requirements(plan, RENOVATION)
    (problem,) = links.problems
    assert problem.code == ProblemCode.WRONG_REF_KIND
    assert problem.item_id == "T-EXTRA"
    assert "T-EXTRA" not in links.task_requirements
    assert links.node("L0-ASM-001").tasks == ()  # type: ignore[union-attr]


def test_milestone_links_count_but_milestones_are_never_listed_without() -> None:
    plan = renovation_plan([Item("M-ACCEPT", "milestone", requirements=["L1-HEAT-001"])])
    links = attach_requirements(plan, RENOVATION)
    assert links.node("L1-HEAT-001").tasks == ("M-ACCEPT",)  # type: ignore[union-attr]
    assert links.uncovered == ()


def test_attach_sets_requirements_and_keeps_the_rest() -> None:
    plan = renovation_plan()
    links = attach_requirements(plan, RENOVATION)
    assert len(links.plan.requirements) == 9
    assert links.plan.project == plan.project
    assert links.plan.wbs == plan.wbs


def test_a_problem_the_loader_already_reported_is_not_repeated() -> None:
    plan = renovation_plan([Item("T-EXTRA", days=1, requirements=["L1-NOPE-009"])])
    already = Problem(
        "wbs/T-EXTRA.yaml",
        5,
        "T-EXTRA",
        "requirements",
        ProblemCode.UNKNOWN_REF,
        "unknown requirement L1-NOPE-009",
    )
    links = attach_requirements(replace(plan, problems=(already,)), RENOVATION)
    assert links.problems == ()
    assert links.plan.problems == (already,)


# ------------------------------------------------------------------- problems in the files


def _write(folder: Path, name: str, text: str) -> None:
    (folder / "requirements").mkdir(exist_ok=True)
    (folder / "requirements" / name).write_text(text, encoding="utf-8")


def test_duplicate_id_unknown_parent_and_format_errors_become_problems(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "L1.md",
        "```req\nID: L1-A-001\nStatement: First.\nParent(s): L0-X-001\n```\n\n"
        "```req\nID: L1-A-001\nStatement: Again.\nParent(s): —\n```\n\n"
        "```req\nStatement: No ID here.\n```\n\n"
        "```req\nID: L1-A-002\nthis is not a field\nStatement: Bad line.\n```\n",
    )
    records, problems = read_requirements(tmp_path)
    assert [r.id for r in records] == ["L1-A-001", "L1-A-002"]
    assert records[0].statement == "First."  # the first one is kept
    by_code: dict[str, list[Problem]] = {}
    for p in problems:
        by_code.setdefault(p.code, []).append(p)
    (dup,) = by_code[ProblemCode.DUPLICATE_ID]
    assert (dup.file, dup.line, dup.item_id, dup.field) == (
        "requirements/L1.md",
        7,
        "L1-A-001",
        "ID",
    )
    assert dup.fallback is Fallback.LEFT_OUT
    (parent,) = by_code[ProblemCode.UNKNOWN_REF]
    assert (parent.file, parent.line, parent.item_id) == ("requirements/L1.md", 1, "L1-A-001")
    assert parent.field == "Parent(s)" and "L0-X-001" in parent.message
    formats = by_code[REQUIREMENTS_FORMAT]
    assert {(p.line, p.fallback) for p in formats} == {(13, Fallback.LEFT_OUT), (19, None)}
    assert all(p.file == "requirements/L1.md" and p.is_error for p in formats)


def test_attach_reads_the_folder_of_the_plan(tmp_path: Path) -> None:
    shutil.copytree(RENOVATION / "requirements", tmp_path / "requirements")
    plan = replace(renovation_plan(), folder=str(tmp_path))
    assert attach_requirements(plan).uncovered == ("L1-HEAT-001",)
