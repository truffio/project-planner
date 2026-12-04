"""Structures: effective tags, inheritance, counted once (TO 70)."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from project_planner.engine.schedule import schedule
from project_planner.links import attach_structures
from project_planner.planfiles.model import (
    Fallback,
    ProblemCode,
    SourceLocation,
    Structure,
    WbsItemInfo,
)

from .conftest import Item, make_plan

pytestmark = pytest.mark.unit

LOC = SourceLocation("plan.yaml", 20)
STRUCTURES = [
    Structure("technical", "Trade", LOC, tags=("Building", "Electrical")),
    Structure("contractual", "Contract lot", LOC, tags=("Lot 1", "Lot 2")),
    Structure("management", "Management", LOC),  # any text allowed
]

ITEMS = [
    Item("G-PREP", "group", structure={"management": "Permits"}),
    Item("T-SURVEY", parent="G-PREP", days=2, person="P-1"),
    Item(
        "T-REWIRE",
        parent="G-PREP",
        days=4,
        person="P-1",
        structure={"technical": "Electrical", "contractual": "Lot 2"},
    ),
    Item("G-WORKS", "group", structure={"management": "Site works"}),
    Item(
        "T-DEMO",
        parent="G-WORKS",
        days=3,
        structure={"technical": "Building", "contractual": "Lot 1"},
    ),
    Item("T-PLASTER", parent="G-WORKS", days=1, structure={"management": "Handover"}),
    Item("M-DONE", "milestone", parent="G-WORKS"),
    Item("T-TOP", days=2),
]


def plan():  # type: ignore[no-untyped-def]
    return make_plan(ITEMS, structures=STRUCTURES, people=["P-1"])


def test_tags_are_inherited_from_the_nearest_ancestor() -> None:
    links = attach_structures(plan())
    assert links.problems == ()
    assert links.tags("T-SURVEY") == {"management": "Permits"}  # from G-PREP
    assert links.tags("T-REWIRE") == {
        "management": "Permits",
        "technical": "Electrical",
        "contractual": "Lot 2",
    }
    assert links.tag("T-PLASTER", "management") == "Handover"  # own tag beats the group's
    assert links.tag("T-DEMO", "management") == "Site works"
    assert links.tag("M-DONE", "management") == "Site works"
    assert links.tag("T-TOP", "management") is None
    assert links.tags("T-TOP") == {}


def test_at_most_one_tag_per_structure() -> None:
    links = attach_structures(plan())
    for node_id, tags in links.by_node.items():
        assert len(tags) == len(set(tags)), node_id
        assert set(tags) <= {"technical", "contractual", "management"}


def test_every_task_is_counted_once_in_each_structure() -> None:
    p = plan()
    links = attach_structures(p)
    tasks = ["T-SURVEY", "T-REWIRE", "T-DEMO", "T-PLASTER", "T-TOP"]
    for sid in ("technical", "contractual", "management"):
        groups = links.task_ids_by_tag(sid)
        flat = [t for ids in groups.values() for t in ids]
        assert sorted(flat) == sorted(tasks), sid  # once each, no more, no fewer
    technical = links.task_ids_by_tag("technical")
    assert list(technical) == ["Building", "Electrical", None]  # declared order, then no tag
    assert technical["Building"] == ("T-DEMO",)
    assert technical[None] == ("T-SURVEY", "T-PLASTER", "T-TOP")


def test_totals_by_structure_add_up_to_the_project_totals() -> None:
    p = plan()
    result = schedule(p.project)
    links = attach_structures(p)
    for sid in ("technical", "contractual", "management"):
        totals = links.totals(sid, result)
        assert sum((t.effort_days for t in totals), Decimal(0)) == result.effort_days
        assert sum((t.cost for t in totals), Decimal(0)) == result.total_cost
        assert all(t.complete for t in totals)
    assert result.effort_days == Decimal(6)  # T-SURVEY 2 + T-REWIRE 4 (assigned work only)


def test_tags_change_neither_schedule_nor_totals() -> None:
    tagged = plan()
    bare_infos = {
        k: WbsItemInfo(v.id, v.kind, v.location, requirement_ids=v.requirement_ids)
        for k, v in tagged.wbs.items()
    }
    bare = replace(tagged, wbs=bare_infos, structures=())
    a, b = schedule(tagged.project), schedule(bare.project)
    assert a.schedule_fp == b.schedule_fp and a.cost_fp == b.cost_fp
    assert (a.total_cost, a.effort_days, a.project_finish) == (
        b.total_cost,
        b.effort_days,
        b.project_finish,
    )
    assert attach_structures(bare).by_node == {}


def test_unknown_structure_and_tag_outside_tags_are_problems() -> None:
    items = [
        Item("G-A", "group", structure={"technical": "Building"}),
        Item("T-1", parent="G-A", days=1, structure={"technical": "Plumbing", "nope": "x"}, line=9),
    ]
    p = make_plan(items, structures=STRUCTURES)
    links = attach_structures(p)
    assert {(x.code, x.item_id, x.field) for x in links.problems} == {
        (ProblemCode.UNKNOWN_REF, "T-1", "structure"),
        (ProblemCode.BAD_VALUE, "T-1", "structure"),
    }
    for problem in links.problems:
        assert (problem.file, problem.line) == ("wbs/T-1.yaml", 9)
        assert problem.fallback is Fallback.LEFT_OUT
    assert "Plumbing" in next(x.message for x in links.problems if x.code == ProblemCode.BAD_VALUE)
    # the bad tag is left out, so T-1 inherits the group's tag
    assert links.tags("T-1") == {"technical": "Building"}
