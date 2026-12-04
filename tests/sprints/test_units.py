"""Unit tests: forecast rules, windows and capacity, placements, expansion edge cases."""

from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal
from fractions import Fraction

import pytest

from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.model import (
    Calendar,
    Dependency,
    DependencyType,
    NodeKind,
    SizingMode,
    WbsNode,
    hours,
)
from project_planner.planfiles.model import SprintSeries, Track, dependency_id
from project_planner.sprints import PlacementKind, SprintState, plan_sprints
from project_planner.sprints.backlog import parse_sprint_id
from project_planner.sprints.expand import minutes_qty
from project_planner.sprints.forecast import ForecastItem, forecast
from project_planner.sprints.windows import SprintClock, capacity
from tests.sprints.helpers import LOC, at, members, sprints_plan

pytestmark = pytest.mark.unit
F = Fraction


def _run(items, caps, explicit=frozenset(), usable=frozenset({"A", "B"})):  # type: ignore[no-untyped-def]
    return forecast(
        [ForecastItem(i, F(e), tuple(t)) for i, e, t in items],
        capacity=lambda t, n: F(caps[t](n)) if callable(caps[t]) else F(caps[t]),
        explicit=lambda t, n: (t, n) in explicit,
        usable_tracks=usable,
    )


# --- forecast -------------------------------------------------------------------------


def test_forecast_next_fit_keeps_backlog_order() -> None:
    r = _run([("x", 6, "A"), ("y", 6, "A"), ("z", 2, "A")], {"A": 10})
    # y does not fit next to x; z would fit in sprint 1 but next-fit never goes back.
    assert r.placed == {"x": ("A", 1), "y": ("A", 2), "z": ("A", 2)}
    assert r.loads == {("A", 1): 6, ("A", 2): 8}


def test_forecast_skips_explicit_sprints_and_zero_capacity() -> None:
    r = _run(
        [("x", 1, "A"), ("y", 1, "A")],
        {"A": lambda n: 0 if n == 2 else 1},
        explicit=frozenset({("A", 1)}),
    )
    assert r.placed == {"x": ("A", 3), "y": ("A", 4)}


def test_forecast_oversized_item_takes_an_empty_sprint_alone() -> None:
    r = _run([("a", 3, "A"), ("big", 25, "A"), ("c", 3, "A")], {"A": 10})
    assert r.placed == {"a": ("A", 1), "big": ("A", 2), "c": ("A", 3)}
    assert r.loads[("A", 2)] == 25


def test_forecast_several_tracks_earliest_sprint_then_written_order() -> None:
    r = _run([("a", 8, "AB"), ("b", 8, "AB"), ("c", 8, "AB")], {"A": 10, "B": 10})
    assert r.placed == {"a": ("A", 1), "b": ("B", 1), "c": ("A", 2)}


def test_forecast_unusable_track_not_forecast() -> None:
    r = _run([("a", 1, "B")], {"A": 10, "B": 10}, usable=frozenset({"A"}))
    assert r.placed == {} and r.not_forecast == ["a"]


def test_forecast_zero_estimate_fits_a_full_sprint() -> None:
    r = _run([("a", 10, "A"), ("z", 0, "A")], {"A": 10})
    assert r.placed["z"] == ("A", 1)


# --- windows and capacity --------------------------------------------------------------


def test_capacity_people_allocation_focus() -> None:
    assert capacity(F(10), [F(100)] * 3, F(1)) == 30
    assert capacity(F(10), [F(100)] * 3, F(8, 10)) == 24
    assert capacity(F(10), [F(50), F(100)], F(1)) == 15
    assert capacity(F(9), [F(100)] * 2, F(8, 10)) == F(144, 10)


def test_windows_mid_day_start_keep_calendar_weeks() -> None:
    cal = Calendar()
    axis = WorkingAxis(cal, dt.date(2027, 3, 1))
    m0 = 2 * 480 + 240  # Wed 13:00
    clock = SprintClock(axis, cal, 1, m0)
    assert clock.window(1) == (m0, m0 + 5 * 480)
    assert clock.working_days(2) == 5
    assert axis.to_datetime(clock.window(2)[0], "start") == at("2027-03-10T13:00")  # type: ignore[index]


def test_windows_without_dates_are_nominal() -> None:
    cal = Calendar(working_weekdays="Mon-Thu")
    clock = SprintClock(WorkingAxis(cal, dt.date(2027, 3, 1)), cal, 3, None)
    assert clock.window(1) is None
    assert clock.working_days(1) == 12


def test_minutes_qty_round_trips() -> None:
    for m in (0, 480, 4800, 60, 61, 241, 1000003):
        assert minutes_qty(m, 480).to_minutes(480) == m
        assert minutes_qty(m, 450).to_minutes(450) == m


def test_allocation_and_focus_in_plan() -> None:
    sp = plan_sprints(
        sprints_plan(track_a=members(("P-A1", 50), "P-A2"), focus_factor=None, holidays=())
    )
    a = sp.track("A")
    assert a.team_fte == Decimal("1.5") and a.capacity_per_sprint == 15
    assert sp.series[0].focus_factor is None
    assert {(x.resource_id, x.percent) for x in sp.project.assignments_for("A1")} == {
        ("P-A1", 50),
        ("P-A2", 100),
    }


def test_one_week_sprints() -> None:
    sp = plan_sprints(sprints_plan(sprint_weeks=1, holidays=()))
    assert sp.sprint("A1").finish == at("2027-03-12T17:00")
    assert sp.sprint("A1").capacity == 12


# --- placements ------------------------------------------------------------------------


def test_parse_sprint_id() -> None:
    s = SprintSeries("S", "S", LOC, 2, "2w", tracks=(Track("A", "a", "S", LOC),
                     Track("A1", "a1", "S", LOC)))  # fmt: skip
    assert parse_sprint_id(s, "A3") == ("A", 3)
    assert parse_sprint_id(s, "A12") == ("A1", 2)
    assert parse_sprint_id(s, "A0") is None
    assert parse_sprint_id(s, "A03") is None  # no leading zeros
    assert parse_sprint_id(s, "C1") is None
    assert parse_sprint_id(s, "A") is None


def test_bad_placements_are_left_out_and_reported() -> None:
    sp = plan_sprints(
        sprints_plan(
            placements={
                "A1": ["SF-A01", "SF-A01", "F-BOOKING", "NOPE"],
                "C1": ["SF-A02"],
                "A2000": ["SF-A03"],
            }
        )
    )
    codes = sorted((p.code, p.item_id) for p in sp.problems)
    assert codes == [
        ("DUPLICATE_ENTRY", "SF-A01"),
        ("OUT_OF_RANGE", "SF-A03"),
        ("UNKNOWN_REF", "DEV"),
        ("UNKNOWN_REF", "NOPE"),
        ("WRONG_REF_KIND", "F-BOOKING"),
    ]
    assert [c.item_id for c in sp.sprint("A1").cards] == ["SF-A01"]
    assert sp.backlog["SF-A02"].placement is PlacementKind.FORECAST


def test_explicit_gap_sprints_are_forecast_into() -> None:
    sp = plan_sprints(sprints_plan(placements={"A3": ["SF-A01"]}, holidays=()))
    assert sp.sprint("A3").cards[0].item_id == "SF-A01" and not sp.sprint("A3").forecast
    assert sp.sprint("A1").forecast and sp.sprint("A1").cards[0].item_id == "SF-A02"
    # SF-A02 (16) then SF-A03 (16) do not share A1; A2 holds SF-A03 + SF-A04; A3 skipped.
    assert [c.item_id for c in sp.sprint("A2").cards] == ["SF-A03", "SF-A04"]
    assert [c.item_id for c in sp.sprint("A4").cards][:1] == ["SF-A05"]


def test_items_without_track_go_to_first_series_tracks() -> None:
    entries = [
        {"id": "E", "name": "E", "items": [
            {"id": f"X{n}", "name": "x", "estimate": "16pd"} for n in range(4)]},
    ]  # fmt: skip
    sp = plan_sprints(sprints_plan(backlog_entries=entries, placements={}, holidays=()))
    assert [sp.backlog[f"X{n}"].sprint_id for n in range(4)] == ["A1", "B1", "A2", "B2"]


def test_member_problems() -> None:
    sp = plan_sprints(sprints_plan(track_a=members("P-A1", "P-A1", "P-ZZ", ("P-A2", 150))))
    assert sorted(p.code for p in sp.problems) == [
        "ASSIGN_PERCENT_RANGE",
        "DUPLICATE_ENTRY",
        "UNKNOWN_REF",
    ]
    assert [m.person_id for m in sp.track("A").members] == ["P-A1"]


def test_empty_backlog_series_ends_where_it_starts() -> None:
    sp = plan_sprints(sprints_plan(backlog_entries=[], placements={}))
    s = sp.series[0]
    assert [t.sprints_needed for t in s.tracks] == [0, 0]
    assert s.start_minutes == s.finish_minutes == 5 * 480
    assert sp.schedule.node("T-INTEGRATION").start == at("2027-03-08T09:00")
    assert not s.finish_forecast


# --- dependencies ----------------------------------------------------------------------


def test_ss_dependant_hangs_on_series_start() -> None:
    plan = sprints_plan()
    extra = WbsNode("T-DOCS", "Docs", NodeKind.TASK, "G-RELEASE", 9, SizingMode.DURATION,
                    hours(8))  # fmt: skip
    dep = Dependency(dependency_id("DEV", "T-DOCS"), "DEV", "T-DOCS", DependencyType.SS)
    plan = dataclasses.replace(
        plan,
        project=dataclasses.replace(plan.project, nodes=(*plan.project.nodes, extra)),
        series_dependencies=(*plan.series_dependencies, dep),
    )
    sp = plan_sprints(plan)
    assert sp.project.dependency("DEV->T-DOCS").pred_id == "DEV#start"
    assert sp.schedule.node("T-DOCS").start == at("2027-03-08T09:00")


def test_mid_day_predecessor_starts_series_mid_day() -> None:
    plan = sprints_plan(holidays=())
    nodes = tuple(
        dataclasses.replace(n, sizing=hours(36)) if n.id == "T-WORKSHOP" else n
        for n in plan.project.nodes
    )
    sp = plan_sprints(
        dataclasses.replace(plan, project=dataclasses.replace(plan.project, nodes=nodes))
    )
    a1 = sp.sprint("A1")
    assert a1.start == at("2027-03-05T13:00")
    assert a1.working_days == 10 and a1.capacity == 24
    assert sp.sprint("A2").start == at("2027-03-19T13:00")


def test_loop_through_series_is_broken_and_reported() -> None:
    loop = Dependency(dependency_id("T-INTEGRATION", "DEV"), "T-INTEGRATION", "DEV")
    sp = plan_sprints(sprints_plan(extra_series_deps=[loop]))
    assert [(p.code, p.item_id) for p in sp.problems] == [("DEP_CYCLE", "DEV")]
    assert "T-INTEGRATION->DEV" not in sp.rewired
    assert sp.series[0].start == at("2027-03-08T09:00")


def test_chained_series_resolve_in_rounds() -> None:
    plan = sprints_plan(holidays=())
    second = SprintSeries(
        "QA", "QA sprints", LOC, 1, "1w", parent_id="G-RELEASE",
        tracks=(Track("Q", "QA team", "QA", LOC, members("P-QA")),),
    )  # fmt: skip
    entries_items = [*plan.backlog]
    from tests.sprints.helpers import backlog_from

    qa_items = backlog_from([{"id": "E-QA", "name": "QA", "track": "Q", "items": [
        {"id": "QA-1", "name": "q", "estimate": "5pd"},
        {"id": "QA-2", "name": "q", "estimate": "4pd"}]}])  # fmt: skip
    qa_items = tuple(dataclasses.replace(b, order=b.order + len(entries_items)) for b in qa_items)
    nodes = (
        *plan.project.nodes,
        WbsNode("QA", "QA sprints", NodeKind.GROUP, "G-RELEASE", 5),
        WbsNode("Q", "QA team", NodeKind.GROUP, "QA", 0),
    )
    plan = dataclasses.replace(
        plan,
        project=dataclasses.replace(plan.project, nodes=nodes),
        sprint_series=(*plan.sprint_series, second),
        backlog=(*entries_items, *qa_items),
        series_dependencies=(
            *plan.series_dependencies,
            Dependency(dependency_id("DEV", "QA"), "DEV", "QA"),
        ),
    )
    sp = plan_sprints(plan)
    qa = sp.series_result("QA")
    assert qa.start == at("2027-06-14T09:00")
    assert sp.track("Q").sprints_needed == 2
    assert qa.finish == at("2027-06-25T17:00")
    assert sp.schedules_run == 3  # DEV start, QA start, final
    assert sp.sprint("Q1").state is SprintState.FULL
