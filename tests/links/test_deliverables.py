"""Deliverables: links, unknown references, no-producer flag, dates (TO 71)."""

from __future__ import annotations

import datetime as dt

import pytest

from project_planner.engine.schedule import schedule
from project_planner.links import attach_deliverables, deliverable_dates
from project_planner.planfiles.model import (
    Deliverable,
    Fallback,
    ProblemCode,
    SourceLocation,
)

from .conftest import Item, make_plan

pytestmark = pytest.mark.unit


def deliverable(did: str, produced_by: list[str], milestone: str | None = None) -> Deliverable:
    return Deliverable(
        did,
        did,
        SourceLocation("plan.yaml", 40),
        produced_by=tuple(produced_by),
        milestone_id=milestone,
    )


ITEMS = [
    Item("T-A", days=2),
    Item("T-B", days=3, after=["T-A"]),
    Item("T-WAIT", days=5, after=["T-B"]),
    Item("M-OUT", "milestone", after=["T-WAIT"]),
    Item("T-UNSIZED"),
    Item("G-GROUP", "group"),
]


def test_deliverable_takes_the_milestone_date() -> None:
    """Two tasks and a milestone: the date is the milestone's, not the tasks' latest finish."""
    plan = make_plan(ITEMS, deliverables=[deliverable("D-1", ["T-A", "T-B"], "M-OUT")])
    result = schedule(plan.project)
    links = attach_deliverables(plan)
    (item,) = links.items
    assert item.task_ids == ("T-A", "T-B") and item.milestone_id == "M-OUT"
    assert not item.no_producer and links.problems == ()
    dates = deliverable_dates(plan, result)
    milestone_finish = result.node("M-OUT").finish
    assert milestone_finish is not None
    assert dates["D-1"] == milestone_finish
    task_finish = result.node("T-B").finish
    assert task_finish is not None and milestone_finish > task_finish


def test_without_milestone_the_date_is_the_latest_finish_of_the_work() -> None:
    plan = make_plan(ITEMS, deliverables=[deliverable("D-2", ["T-A", "T-B"])])
    result = schedule(plan.project)
    finishes = [result.node(t).finish for t in ("T-A", "T-B")]
    assert all(f is not None for f in finishes)
    assert deliverable_dates(plan, result)["D-2"] == max(f for f in finishes if f is not None)
    assert isinstance(deliverable_dates(plan, result)["D-2"], dt.datetime)


def test_date_is_unknown_when_a_needed_finish_is_unknown() -> None:
    plan = make_plan(
        ITEMS,
        deliverables=[
            deliverable("D-PARTIAL", ["T-A", "T-UNSIZED"]),
            deliverable("D-NONE", []),
            deliverable("D-MS", ["T-A"], "M-OUT"),
        ],
    )
    result = schedule(plan.project)
    assert result.node("T-UNSIZED").finish is None
    dates = deliverable_dates(plan, result)
    assert dates["D-PARTIAL"] is None  # never a latest finish over part of the work
    assert dates["D-NONE"] is None
    assert dates["D-MS"] is not None


def test_unknown_task_link_is_reported_and_left_out() -> None:
    plan = make_plan(ITEMS, deliverables=[deliverable("D-3", ["T-A", "T-NOPE"], "M-OUT")])
    links = attach_deliverables(plan)
    (problem,) = links.problems
    assert problem.code == ProblemCode.UNKNOWN_REF
    assert (problem.file, problem.line) == ("plan.yaml", 40)
    assert (problem.item_id, problem.field) == ("D-3", "produced_by")
    assert "T-NOPE" in problem.message
    assert problem.fallback is Fallback.LEFT_OUT
    assert links.items[0].task_ids == ("T-A",)
    assert links.plan.problems == (problem,)
    assert links.no_producer == ()


def test_deliverable_without_producing_task_is_flagged() -> None:
    plan = make_plan(
        ITEMS,
        deliverables=[
            deliverable("D-EMPTY", []),
            deliverable("D-ONLY-BAD", ["T-NOPE"]),
            deliverable("D-OK", ["T-A"]),
        ],
    )
    links = attach_deliverables(plan)
    assert links.no_producer == ("D-EMPTY", "D-ONLY-BAD")
    assert [p.item_id for p in links.problems] == ["D-ONLY-BAD"]  # an empty list is no error
    assert links.item("D-EMPTY").no_producer  # type: ignore[union-attr]


def test_wrong_kinds_are_reported() -> None:
    plan = make_plan(ITEMS, deliverables=[deliverable("D-4", ["G-GROUP", "T-A"], "T-B")])
    links = attach_deliverables(plan)
    by_field = {p.field: p for p in links.problems}
    assert by_field["produced_by"].code == ProblemCode.WRONG_REF_KIND
    assert by_field["milestone"].code == ProblemCode.WRONG_REF_KIND
    item = links.items[0]
    assert item.task_ids == ("T-A",) and item.milestone_id is None


def test_unknown_milestone_falls_back_to_the_work() -> None:
    plan = make_plan(ITEMS, deliverables=[deliverable("D-5", ["T-B"], "M-NOPE")])
    result = schedule(plan.project)
    links = attach_deliverables(plan)
    assert [p.field for p in links.problems] == ["milestone"]
    assert deliverable_dates(links, result)["D-5"] == result.node("T-B").finish


def test_by_task_lists_the_deliverables_a_task_produces() -> None:
    plan = make_plan(
        ITEMS,
        deliverables=[deliverable("D-1", ["T-A", "T-B"]), deliverable("D-2", ["T-B"])],
    )
    links = attach_deliverables(plan)
    assert links.by_task["T-A"] == ("D-1",)
    assert links.by_task["T-B"] == ("D-1", "D-2")
