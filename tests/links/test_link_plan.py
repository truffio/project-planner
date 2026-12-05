"""link_plan: the deliverables and structures steps together, as the snapshot builder calls them."""

from __future__ import annotations

import pytest

import project_planner.links as links_package
from project_planner.engine.schedule import schedule
from project_planner.links import deliverable_dates, link_plan
from project_planner.planfiles.loader import Loader
from project_planner.planfiles.model import Deliverable, SourceLocation, Structure

from .conftest import PLANS, Item, make_plan

pytestmark = pytest.mark.unit


def test_link_plan_collects_every_problem_once_and_leaves_the_project_alone() -> None:
    plan = make_plan(
        [
            Item("T-A", days=2, structure={"s": "x"}),
            Item("M-1", "milestone", after=["T-A"]),
        ],
        deliverables=[
            Deliverable(
                "D-1",
                "D",
                SourceLocation("plan.yaml", 3),
                produced_by=("T-NOPE",),
                milestone_id="M-1",
            )
        ],
        structures=[Structure("t", "T", SourceLocation("plan.yaml", 2))],
    )
    links = link_plan(plan)
    assert sorted(p.item_id or "" for p in links.problems) == ["D-1", "T-A"]
    assert {p.field for p in links.problems} == {"produced_by", "structure"}
    assert links.plan.problems == tuple(sorted(links.problems, key=lambda p: p.sort_key()))
    assert links.plan.project == plan.project
    assert links.deliverables.no_producer == ("D-1",)
    assert deliverable_dates(links.deliverables, schedule(plan.project))["D-1"] is not None


def test_requirement_links_are_gone() -> None:
    """No task -> requirement links, no coverage, no ReqViewer (D48, D49)."""
    assert not hasattr(links_package, "read_requirements")
    assert not hasattr(links_package, "reqviewer_findings")
    for name in ("renovation", "legacy-requirements"):
        links = link_plan(Loader().load(PLANS / name))
        assert links.requirements is not None  # temporary shim for the old snapshot builder
        assert links.requirements.nodes == ()
        assert dict(links.requirements.task_requirements) == {}
        assert links.requirements.uncovered == ()
        assert links.requirements.tasks_without_requirement == ()
        assert all(info.requirement_ids == () for info in links.plan.wbs.values())
        assert links.plan.requirements == ()
