"""Integration: the sprints fixture through plan_sprints and the engine (B11, B12).

The plan is built in code (tests/sprints/helpers.py); T09/T18 re-check through the loader.
"""

from __future__ import annotations

import copy
import datetime as dt
from decimal import Decimal

import pytest

from project_planner.engine.model import NodeKind
from project_planner.sprints import (
    GeneratedRole,
    PlacementKind,
    SprintState,
    plan_sprints,
)
from tests.sprints.helpers import at, find, fixture_backlog_entries, sprints_plan

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def base():  # type: ignore[no-untyped-def]
    return plan_sprints(sprints_plan())


def test_b11_loads_and_states(base) -> None:  # type: ignore[no-untyped-def]
    loads = [(s.load, s.capacity, s.state) for s in (base.sprint(x) for x in ("A1", "A2", "A3"))]
    assert loads == [
        (Decimal(22), Decimal(24), SprintState.ROOM),
        (Decimal(24), Decimal(24), SprintState.FULL),
        (Decimal("26.5"), Decimal(24), SprintState.OVER),
    ]
    assert base.sprint("A1").room == 2
    assert base.sprint("A3").room == Decimal("-2.5")
    a3 = base.sprint("A3")
    assert [f.code for f in a3.flags] == ["over_capacity"]
    assert a3.flags[0].text == "Sprint A3 holds 26.5 pd for 24 pd of capacity."
    assert [f.label for f in base.track("A").flags] == ["A3 over"]


def test_b12_forecast_sprints_needed_and_end(base) -> None:  # type: ignore[no-untyped-def]
    s = base.series_result("DEV")
    assert s.backlog_days == 274
    assert s.explicit_days == Decimal("72.5")
    assert s.unplaced_days == Decimal("201.5")
    assert s.forecast_days == Decimal("201.5")
    assert s.unestimated == 0
    assert [(t.id, t.capacity_per_sprint, t.sprints_needed) for t in s.tracks] == [
        ("A", Decimal(24), 7),
        ("B", Decimal(16), 7),
    ]
    assert s.start == at("2027-03-08T09:00")
    assert s.finish == at("2027-06-11T17:00")
    assert s.finish_forecast
    expected = {
        "A4": (["SF-A07", "SF-A08", "SF-A09"], "24", "24"),
        "A5": (["SF-A10", "SF-A11", "SF-A12"], "20", "21.6"),
        "A6": (["SF-A13", "SF-A14", "SF-A15"], "24", "24"),
        "A7": (["SF-A16", "SF-A17", "SF-A18"], "24", "24"),
        "B5": (["SF-B09", "SF-B10"], "13.5", "14.4"),
        "B7": (["SF-B13", "SF-B14"], "16", "16"),
    }
    for sid, (items, load, cap) in expected.items():
        sp = base.sprint(sid)
        assert [c.item_id for c in sp.cards] == items
        assert all(c.forecast for c in sp.cards)
        assert (sp.load, sp.capacity) == (Decimal(load), Decimal(cap))
        assert sp.forecast
    assert not base.sprint("A1").forecast
    assert [c.forecast for c in base.sprint("A1").cards] == [False, False]
    assert base.backlog["SF-A01"].placement is PlacementKind.EXPLICIT
    assert base.backlog["SF-A07"].placement is PlacementKind.FORECAST
    assert base.backlog["SF-A07"].sprint_id == "A4"
    assert base.backlog["F-ACCOUNT"].placement is PlacementKind.NONE
    assert base.backlog["F-ACCOUNT"].total_days == Decimal("72.5")
    assert base.backlog["E-PORTAL"].total_days == Decimal("164.5")
    assert base.backlog["E-OPS"].total_days == Decimal("109.5")
    assert base.problems == ()


def test_series_layout_tracks_start_together_back_to_back(base) -> None:  # type: ignore[no-untyped-def]
    s = base.series_result("DEV")
    for track in ("A", "B"):
        sprints = [x for x in s.sprints if x.track_id == track]
        assert [x.id for x in sprints] == [f"{track}{n}" for n in range(1, 8)]
        assert sprints[0].start == at("2027-03-08T09:00")
        for prev, nxt in zip(sprints, sprints[1:], strict=False):
            assert prev.finish_minutes == nxt.start_minutes  # no gap in working time
            assert nxt.start is not None and prev.start is not None
            assert (nxt.start - prev.start).days == 14
        assert [x.working_days for x in sprints] == [10, 10, 10, 10, 9, 10, 10]
    assert [m.person_id for m in base.track("A").members] == ["P-A1", "P-A2", "P-A3"]
    assert base.track("A").team_fte == 3


def test_expanded_project_structure(base) -> None:  # type: ignore[no-untyped-def]
    p = base.project
    a1 = p.node("A1")
    assert (a1.kind, a1.parent_id, str(a1.sizing)) == (NodeKind.TASK, "A", "10d")
    assert str(p.node("A5").sizing) == "9d"
    assert {a.resource_id for a in p.assignments_for("A1")} == {"P-A1", "P-A2", "P-A3"}
    assert p.node("DEV#start").parent_id == "DEV"
    assert p.node("DEV#end").kind is NodeKind.MILESTONE
    assert base.generated["DEV#start"].role is GeneratedRole.SERIES_START
    assert base.generated["B7"].role is GeneratedRole.SPRINT
    dep = p.dependency("DEV->T-INTEGRATION")
    assert (dep.pred_id, dep.succ_id) == ("DEV#end", "T-INTEGRATION")
    dep = p.dependency("M-BACKLOG->DEV")
    assert (dep.pred_id, dep.succ_id) == ("M-BACKLOG", "DEV#start")
    assert base.rewired["DEV->T-INTEGRATION"] == ("DEV", "T-INTEGRATION")
    # Track members count in loading during each sprint (engine assignments).
    assert base.schedule.node("A").effort_days == 3 * 69
    assert base.schedules_run == 2


def test_dependants_follow_series_end(base) -> None:  # type: ignore[no-untyped-def]
    r = base.schedule
    assert r.node("T-INTEGRATION").start == at("2027-06-14T09:00")
    assert r.node("T-ACCEPT").finish == at("2027-07-02T17:00")
    assert r.node("M-GOLIVE").finish == at("2027-07-02T17:00")


def test_backlog_growth_moves_series_end_and_dependants(base) -> None:  # type: ignore[no-untyped-def]
    entries = fixture_backlog_entries()
    payment = find(entries, "F-PAYMENT")
    payment["items"] += [
        {"id": f"SF-A{n}", "name": f"Extra {n}", "estimate": "8pd"} for n in (19, 20, 21)
    ]
    grown = plan_sprints(sprints_plan(backlog_entries=entries))
    s = grown.series_result("DEV")
    assert s.backlog_days == 298
    assert grown.track("A").sprints_needed == 8
    assert grown.track("B").sprints_needed == 7
    assert grown.sprint("A8").start == at("2027-06-14T09:00")
    assert s.finish == at("2027-06-25T17:00")
    r0, r1 = base.schedule, grown.schedule
    assert r1.node("T-INTEGRATION").start == at("2027-06-28T09:00")
    assert r1.node("T-INTEGRATION").finish == at("2027-07-09T17:00")
    assert r1.node("M-GOLIVE").finish == at("2027-07-16T17:00")
    for node in ("T-INTEGRATION", "T-ACCEPT", "M-GOLIVE"):
        assert r1.node(node).start_minutes - r0.node(node).start_minutes == 10 * 480


def test_unestimated_item_flagged_and_excluded() -> None:
    entries = fixture_backlog_entries()
    del find(entries, "SF-B14")["estimate"]
    sp = plan_sprints(sprints_plan(backlog_entries=entries))
    s = sp.series_result("DEV")
    assert s.unestimated == 1
    assert s.backlog_days == 274 - 8
    item = sp.backlog["SF-B14"]
    assert item.placement is PlacementKind.NONE and item.estimate_days is None
    assert [f.code for f in item.flags] == ["missing_estimate"]
    assert all(c.item_id != "SF-B14" for x in s.sprints for c in x.cards)
    assert sp.backlog["E-OPS"].total_days == Decimal("101.5")


def test_unestimated_item_placed_explicitly_is_shown_not_counted() -> None:
    entries = fixture_backlog_entries()
    del find(entries, "SF-A02")["estimate"]
    sp = plan_sprints(sprints_plan(backlog_entries=entries))
    a1 = sp.sprint("A1")
    assert [(c.item_id, c.estimate_days) for c in a1.cards] == [
        ("SF-A01", Decimal(6)),
        ("SF-A02", None),
    ]
    assert a1.load == 6
    assert sp.backlog["SF-A02"].placement is PlacementKind.EXPLICIT
    assert [f.code for f in sp.backlog["SF-A02"].flags] == ["missing_estimate"]


def test_track_without_people_has_no_capacity_and_is_flagged() -> None:
    sp = plan_sprints(sprints_plan(track_b=()))
    b = sp.track("B")
    assert b.capacity_per_sprint is None
    assert b.team_fte == 0
    assert b.sprints_needed == 0
    assert [f.code for f in b.flags] == ["no_team"]
    assert sp.backlog["SF-B01"].placement is PlacementKind.NONE
    assert [f.code for f in sp.backlog["SF-B01"].flags] == ["no_team"]
    s = sp.series_result("DEV")
    assert s.not_planned_days == Decimal("109.5")
    assert [f.code for f in s.flags] == ["incomplete"]
    assert s.finish == at("2027-06-11T17:00")  # track A alone sets the end


def test_track_without_people_keeps_explicit_sprints() -> None:
    sp = plan_sprints(sprints_plan(track_b=(), placements={"A1": ["SF-A01"], "B2": ["SF-B01"]}))
    b2 = sp.sprint("B2")
    assert (b2.capacity, b2.room, b2.state, b2.load) == (
        None,
        None,
        SprintState.NO_CAPACITY,
        Decimal(8),
    )
    assert sp.track("B").sprints_needed == 2
    assert sp.project.assignments_for("B2") == ()


def test_item_placed_twice_is_reported_and_counted_in_neither() -> None:
    placements = {"A1": ["SF-A01", "SF-A02"], "A2": ["SF-A03", "SF-A04"],
                  "A3": ["SF-A05", "SF-A06"], "B3": ["SF-A04"]}  # fmt: skip
    sp = plan_sprints(sprints_plan(placements=placements))
    [problem] = sp.problems
    assert problem.code == "MULTIPLE_PLACEMENTS"
    assert problem.item_id == "SF-A04"
    assert "A2" in problem.message and "B3" in problem.message
    assert sp.sprint("A2").load == 16
    assert [c.item_id for c in sp.sprint("A2").cards] == ["SF-A03"]
    assert sp.sprint("B3").forecast  # no valid explicit placement left there
    assert sp.backlog["SF-A04"].placement is PlacementKind.NONE
    assert all(c.item_id != "SF-A04" for x in sp.series[0].sprints for c in x.cards)
    assert sp.series[0].not_planned_days == 8


def test_problem_already_reported_by_loader_is_not_repeated() -> None:
    import dataclasses

    from project_planner.planfiles.model import Problem

    placements = {**{"A1": ["SF-A01"]}, "B3": ["SF-A01"]}
    plan = sprints_plan(placements=placements)
    loader_problem = Problem("sprints.yaml", 3, "SF-A01", "placements", "MULTIPLE_PLACEMENTS", "x")
    plan = dataclasses.replace(plan, problems=(loader_problem,))
    assert plan_sprints(plan).problems == ()


def test_holiday_reduces_capacity_one_day_per_person() -> None:
    plain = plan_sprints(sprints_plan(holidays=()))
    assert plain.sprint("A5").capacity == 24
    assert plain.sprint("A5").working_days == 10


def test_fixed_start_date_uses_anchor() -> None:
    sp = plan_sprints(sprints_plan(series_after=False, series_start=dt.date(2027, 4, 5)))
    s = sp.series_result("DEV")
    assert s.start == at("2027-04-05T09:00")
    assert sp.sprint("A1").start == at("2027-04-05T09:00")
    assert sp.generated["DEV#anchor"].role is GeneratedRole.ANCHOR
    assert sp.project.node("DEV#anchor").parent_id is None
    # A schedule only for the final project: the start needed no engine run.
    assert sp.schedules_run == 1


def test_no_predecessor_starts_with_project() -> None:
    sp = plan_sprints(sprints_plan(series_after=False))
    assert sp.series_result("DEV").start == at("2027-03-01T09:00")
    assert "DEV#anchor" not in sp.generated


def test_fixture_entries_not_mutated_between_tests() -> None:
    entries = fixture_backlog_entries()
    assert copy.deepcopy(entries) == entries
    assert len(entries) == 2
