"""link_plan: the three steps together, as the snapshot builder calls them."""

from __future__ import annotations

import pytest

from project_planner.engine.schedule import schedule
from project_planner.links import deliverable_dates, link_plan
from project_planner.planfiles.model import Deliverable, SourceLocation, Structure

from .conftest import RENOVATION, Item, make_plan

pytestmark = pytest.mark.unit


def test_link_plan_collects_every_problem_once_and_leaves_the_project_alone() -> None:
    plan = make_plan(
        [
            Item("T-A", days=2, requirements=["L1-ELEC-001", "L9-NOPE-001"], structure={"s": "x"}),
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
    links = link_plan(plan, RENOVATION)
    assert sorted(p.item_id or "" for p in links.problems) == ["D-1", "T-A", "T-A"]
    assert {p.field for p in links.problems} == {"requirements", "produced_by", "structure"}
    assert links.plan.problems == tuple(sorted(links.problems, key=lambda p: p.sort_key()))
    assert links.plan.project == plan.project
    assert len(links.plan.requirements) == 9
    assert links.deliverables.no_producer == ("D-1",)
    assert deliverable_dates(links.deliverables, schedule(plan.project))["D-1"] is not None
