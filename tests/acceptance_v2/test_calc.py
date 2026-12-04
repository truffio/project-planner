"""Calculate the plan: sizing, dependencies, calendar, loading (features #7, #9, #10, #14-#18).

TO #60, #63, #64, #65, #66, #72, #74, #77, #78, #81. Expected figures are those of the fixture
READMEs (the scenario oracles A01-A27 recovered from the old engine suite).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .helpers import (
    D,
    build,
    by_day,
    check,
    codes,
    copy_fixture,
    dates,
    edit_text,
    edit_yaml,
    oct26,
    period_summary,
    person,
    person_loading,
    row,
    working_days,
)

# ------------------------------------------------------------------------------ TO #60


def test_group_rollups() -> None:
    """TO #60: group figures are derived, never added up naively."""
    snap = build("calc/groups")
    g_a, g_b, outer = (row(snap, i)["results"] for i in ("G-A", "G-B", "G-OUTER"))
    # Two overlapping 5-day tasks: the group spans 5 days, not 10; its effort is both tasks'.
    assert (g_a["start"], g_a["finish"]) == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert g_a["duration_days"] == "5" and g_a["effort_days"] == "10"
    assert (
        row(snap, "T1")["results"]["duration_days"]
        == row(snap, "T2")["results"]["duration_days"]
        == "5"
    )
    # The outer group: from the first start to the last finish (7 working days), effort = sum of
    # the leaf tasks, nested groups not counted twice.
    assert (outer["start"], outer["finish"]) == (oct26(5, "09:00"), oct26(13, "17:00"))
    assert outer["duration_days"] == "7" and outer["calendar_days"] == "9"
    leaves = [row(snap, t)["results"] for t in ("T1", "T2", "T3")]
    assert sum(D(r["effort_days"]) for r in leaves) == D(outer["effort_days"]) == D(11)
    assert D(g_a["effort_days"]) + D(g_b["effort_days"]) == D(outer["effort_days"])
    assert (g_b["start"], g_b["finish"], g_b["duration_days"], g_b["effort_days"]) == (
        oct26(12, "09:00"),
        oct26(13, "17:00"),
        "2",
        "1",
    )
    # Costs follow: G-A 6,000, G-B 800, outer 6,800 (the leaves once).
    assert (g_a["cost"], g_b["cost"], outer["cost"]) == ("6000", "800", "6800")
    assert snap["totals"]["cost"] == "6800" and snap["totals"]["effort_days"] == "11"
    # The milestone has zero duration, finishes the day it is reached and adds no loading or cost.
    done = row(snap, "M-DONE")
    assert done["results"]["start"] == done["results"]["finish"] == oct26(13, "17:00")
    assert done["results"]["duration_days"] == "0" and done["results"]["effort_days"] == "0"
    assert done["results"]["cost"] == "0" and "people" not in done["results"]
    for loading in snap["loading"]["people"]:
        assert "M-DONE" not in loading["tasks"]
    assert snap["totals"]["counts"]["milestones"] == 1
    assert check("calc/groups") == [] and snap["problems"] == []


# ------------------------------------------------------------------------------ TO #63


def test_A01_A02_sizing(tmp_path: Path) -> None:
    """TO #63: effort and duration tasks follow the agreed rules."""
    a01 = build("calc/A01")
    r = row(a01, "T-EFFORT")
    # 40 h of effort, shared 80% / 20% on eight-hour days: 5 working days, 32 h and 8 h.
    assert r["inputs"]["sizing"] == {"mode": "effort", "qty": {"value": "40", "unit": "h"}}
    assert r["inputs"]["assignments"] == [
        {"person": "P-ALICE", "percent": "80"},
        {"person": "P-BOB", "percent": "20"},
    ]
    assert (r["results"]["start"], r["results"]["finish"]) == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert r["results"]["duration_days"] == "5" and r["results"]["effort_days"] == "5"
    assert r["results"]["people"] == [
        {"person": "P-ALICE", "work": "4", "cost": "3200"},  # 32 h = 4 person-days
        {"person": "P-BOB", "work": "1", "cost": "400"},  # 8 h = 1 person-day
    ]
    assert (
        a01["totals"]["finish"] == oct26(9, "17:00") and a01["totals"]["working_span_days"] == "5"
    )
    # In person-hours the contributions read 32 h and 8 h.
    hours = copy_fixture("calc/A01", tmp_path, "A01-hours")
    edit_yaml(hours, "plan.yaml", lambda d: d["project"].update(cost_report_unit="person_hours"))
    works = {x["person"]: x["work"] for x in row(build(hours), "T-EFFORT")["results"]["people"]}
    assert works == {"P-ALICE": "32", "P-BOB": "8"}

    # A02: a duration task keeps its duration when the allocation changes; its effort changes.
    a02 = build("calc/A02")
    half, full = row(a02, "T-HALF")["results"], row(a02, "T-FULL")["results"]
    assert (half["duration_days"], half["effort_days"]) == ("5", "2.5")
    assert (full["duration_days"], full["effort_days"]) == ("5", "5")
    assert (
        (half["start"], half["finish"])
        == (full["start"], full["finish"])
        == (oct26(5, "09:00"), oct26(9, "17:00"))
    )
    folder = copy_fixture("calc/A02", tmp_path, "A02-100")
    edit_text(folder, "plan.yaml", "percent: 50", "percent: 100")
    after = row(build(folder), "T-HALF")["results"]
    assert (after["start"], after["finish"], after["duration_days"]) == (
        half["start"],
        half["finish"],
        "5",
    )
    assert after["effort_days"] == "5" and after["cost"] == "4000"  # effort changed, dates did not
    # Results are in working days and fractions of a day are allowed: 4 h is half a day.
    a17 = build("calc/A17")
    t3 = row(a17, "T3")["results"]
    assert (t3["duration_days"], t3["effort_days"]) == ("0.5", "0.25")
    assert (t3["start"], t3["finish"]) == (oct26(7, "09:00"), oct26(7, "13:00"))


# ------------------------------------------------------------------------------ TO #64


def test_A24_units_kept() -> None:
    """TO #64: '40h' and '5d' (eight-hour days) give identical results, each keeps its entry."""
    snap = build("calc/A24")
    h, d = row(snap, "T-HOURS"), row(snap, "T-DAYS")
    assert h["inputs"]["sizing"]["qty"] == {"value": "40", "unit": "h"}
    assert d["inputs"]["sizing"]["qty"] == {"value": "5", "unit": "d"}
    for key in ("start", "finish", "duration_days", "calendar_days", "effort_days", "cost"):
        assert h["results"][key] == d["results"][key], key
    assert (h["results"]["start"], h["results"]["finish"]) == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert h["results"]["duration_days"] == "5" and h["results"]["effort_days"] == "5"
    assert h["results"]["cost"] == "4000"
    assert snap["problems"] == []


# ------------------------------------------------------------------------------ TO #65


def test_A13_effort_without_people() -> None:
    """TO #65: an effort task with nobody on it has no dates, is flagged and says why; the
    project is marked incomplete."""
    snap = build("calc/A13")
    r = row(snap, "T-NOBODY")
    assert r["results"]["start"] is None and r["results"]["finish"] is None
    assert r["results"]["duration_days"] is None and r["results"]["status"] == "unschedulable"
    assert "people missing" in r["results"]["reason"]
    assert codes(r["flags"]) == ["missing_people"] and r["flags"][0]["severity"] == "gap"
    assert "no named people" in r["flags"][0]["text"]
    assert "assignments" not in r["inputs"]  # nobody is invented
    assert dates(snap, "T-OK") == (oct26(5, "09:00"), oct26(6, "17:00"))
    assert row(snap, "T-OK")["results"]["cost"] == "1600"
    t = snap["totals"]
    assert (
        t["finish_complete"] is False
        and t["cost_complete"] is False
        and t["effort_complete"] is False
    )
    assert snap["meta"]["state"] == "incomplete"
    assert [(g["item"], codes(g["missing"])) for g in snap["gaps"]] == [
        ("T-NOBODY", ["missing_people"])
    ]
    assert snap["problems"] == [] and check("calc/A13") == []


# ------------------------------------------------------------------------------ TO #66

#: ``calc/A05``: P is Wed 7 09:00 - Thu 8 17:00; each S-* lasts 1 d. (start, finish)
A05 = {
    "S-FS-PLUS": (oct26(13, "09:00"), oct26(13, "17:00")),
    "S-FS-MINUS": (oct26(8, "09:00"), oct26(8, "17:00")),
    "S-SS-PLUS": (oct26(9, "09:00"), oct26(9, "17:00")),
    "S-SS-MINUS": (oct26(6, "09:00"), oct26(6, "17:00")),
    "S-FF-PLUS": (oct26(12, "09:00"), oct26(12, "17:00")),
    "S-FF-MINUS": (oct26(7, "09:00"), oct26(7, "17:00")),
    "S-SF-PLUS": (oct26(8, "09:00"), oct26(8, "17:00")),
    "S-SF-MINUS": (oct26(5, "09:00"), oct26(5, "17:00")),
    "S-SS-CLAMP": (oct26(5, "09:00"), oct26(5, "17:00")),
}


def test_A05_A06_dependency_types() -> None:
    """TO #66: FS/SS/FF/SF with +2 d and -1 d honour their lag in working time; a task with
    three predecessors starts no earlier than the latest constraint; a negative lag never moves
    a task before the project start."""
    snap = build("calc/A05")
    assert dates(snap, "P") == (oct26(7, "09:00"), oct26(8, "17:00"))
    for task, expected in A05.items():
        assert dates(snap, task) == expected, task
        assert row(snap, task)["results"]["duration_days"] == "1"
    # The dependency types and signed lags are kept as entered.
    from .helpers import dependency

    assert dependency(snap, "P", "S-FS-PLUS")["type"] == "FS"
    assert dependency(snap, "P", "S-FS-PLUS")["lag"] == {"value": "2", "unit": "d"}
    assert dependency(snap, "P", "S-FS-PLUS")["lag_days"] == "2"
    assert dependency(snap, "P", "S-SF-MINUS")["type"] == "SF"
    assert dependency(snap, "P", "S-SF-MINUS")["lag"] == {"value": "-1", "unit": "d"}
    assert dependency(snap, "P", "S-SF-MINUS")["lag_days"] == "-1"
    assert snap["totals"]["finish"] == oct26(13, "17:00")
    # Negative lag never goes before the project start (SS -3 d would be 2026-10-02).
    assert dependency(snap, "P", "S-SS-CLAMP")["lag"] == {"value": "-3", "unit": "d"}
    start = snap["project"]["schedule_start"]
    assert start == oct26(5, "09:00")
    assert all(r["results"]["start"] >= start for r in snap["rows"])
    assert check("calc/A05") == [] and snap["problems"] == []

    # A06: S has three predecessors, the latest constraint (C, FF) binds.
    a06 = build("calc/A06")
    assert dates(a06, "S") == (oct26(8, "09:00"), oct26(8, "17:00"))
    assert dates(a06, "S")[1] == dates(a06, "C")[1]  # finishes with C
    assert dates(a06, "S")[0] >= dates(a06, "A")[1]  # no earlier than A's finish
    assert dates(a06, "S")[0] >= oct26(5, "13:00")  # no earlier than B's start + 4 h
    assert a06["totals"]["finish"] == oct26(8, "17:00")
    assert check("calc/A06") == []


# ------------------------------------------------------------------------------ TO #72


def test_calendar_A04_A26_and_defaults(tmp_path: Path) -> None:
    """TO #72: the working calendar shapes the dates as defined."""
    # Defaults: 8 h, Monday-Friday, 09:00, 220 days per year; Project info marks them as defaults.
    d = build("calc/defaults")
    s = d["project"]["settings"]
    assert (s["hours_per_day"]["value"], s["hours_per_day"]["default"]) == ("8", True)
    assert (s["working_weekdays"]["value"], s["working_weekdays"]["default"]) == (
        ["Mon", "Tue", "Wed", "Thu", "Fri"],
        True,
    )
    assert (s["workday_start"]["value"], s["workday_start"]["default"]) == ("09:00", True)
    assert (s["working_days_per_year"]["value"], s["working_days_per_year"]["default"]) == (
        220,
        True,
    )
    assert s["currency"]["default"] is True and s["cost_report_unit"]["default"] is True
    assert s["start"]["default"] is False  # the start date is written in the file
    assert s["holidays"]["value"] == [] and s["exceptions"]["value"] == []
    # A finish on a day boundary is the end of that working day (Monday 17:00), never next morning.
    assert dates(d, "T1") == (oct26(5, "09:00"), oct26(5, "17:00"))
    assert row(d, "T1")["results"]["cost"] == "800"

    # A04: a task crossing a holiday finishes one working day later and counts no work on it.
    a04 = build("calc/A04")
    assert a04["project"]["settings"]["holidays"]["value"] == [
        {"date": "2026-10-08", "name": "Holiday"}
    ]
    assert a04["project"]["settings"]["holidays"]["default"] is False
    five = row(a04, "T-FIVE")["results"]
    assert (five["start"], five["finish"]) == (oct26(5, "09:00"), oct26(12, "17:00"))
    assert five["duration_days"] == "5" and five["calendar_days"] == "8"  # working vs elapsed
    assert five["cost"] == "4000"  # 40 h: nothing on the holiday
    alice = by_day(a04, person_loading(a04, "P-ALICE")["avg"])
    assert alice["2026-10-08"] is None  # the holiday is no capacity and carries no work
    assert [alice[f"2026-10-{n:02d}"] for n in (5, 6, 7, 9, 12)] == ["100"] * 5
    assert sum(D(v) for v in alice.values() if v is not None) / 100 == D(5)  # 5 person-days in all
    assert {"start": "2026-10-08", "end": "2026-10-08", "kind": "holiday", "name": "Holiday"} in (
        a04["calendar"]["non_working"]
    )

    # A26: 7.5 h days and 250 days a year: a 5-day task is 37.5 working hours.
    a26 = build("calc/A26")
    s26 = a26["project"]["settings"]
    assert (s26["hours_per_day"]["value"], s26["hours_per_day"]["default"]) == ("7.5", False)
    assert (s26["working_days_per_year"]["value"], s26["working_days_per_year"]["default"]) == (
        250,
        False,
    )
    assert s26["working_weekdays"]["default"] is True and s26["workday_start"]["default"] is True
    t1 = row(a26, "T1")["results"]
    assert (t1["start"], t1["finish"]) == (oct26(5, "09:00"), oct26(9, "16:30"))  # 5 x 7.5 h
    assert t1["duration_days"] == "5" and t1["cost"] == "3750"
    hours = copy_fixture("calc/A26", tmp_path, "A26-hours")
    edit_yaml(hours, "plan.yaml", lambda p: p["project"].update(cost_report_unit="person_hours"))
    assert row(build(hours), "T1")["results"]["people"][0]["work"] == "37.5"
    years = copy_fixture("calc/A26", tmp_path, "A26-years")
    edit_yaml(years, "plan.yaml", lambda p: p["project"].update(cost_report_unit="person_years"))
    ys = build(years)
    assert row(ys, "T1")["results"]["people"][0]["work"] == "0.02"  # 5 / 250
    assert person(ys, "P-ALICE")["rate"] == "187500"  # 100 x 7.5 x 250


# ------------------------------------------------------------------------------ TO #74


def test_start_on_non_working_day() -> None:
    """TO #74: a project starting on a Saturday schedules its first task on Monday 09:00 and
    says so."""
    snap = build("calc/start-saturday")
    assert dates(snap, "T1") == (oct26(5, "09:00"), oct26(5, "17:00"))
    project = snap["project"]
    assert project["settings"]["start"]["value"] == "2026-10-03"  # as written
    assert project["schedule_start"] == oct26(5, "09:00")
    note = project["start_note"]
    assert note is not None
    assert "2026-10-03" in note and "Sat" in note and "not a working day" in note
    assert "Mon 2026-10-05" in note and "09:00" in note
    assert snap["totals"]["start"] == oct26(5, "09:00")
    assert (
        snap["problems"] == [] and check("calc/start-saturday") == []
    )  # information, not a problem
    # A project that starts on a working day has no note.
    assert build("calc/A01")["project"]["start_note"] is None


# ------------------------------------------------------------------------------ TO #77

#: key figures of the carried-over scenarios (fixture READMEs): row -> (start, finish)
CARRIED_OVER: dict[str, dict[str, tuple[str, str]]] = {
    "calc/A01": {"T-EFFORT": (oct26(5, "09:00"), oct26(9, "17:00"))},
    "calc/A02": {
        "T-HALF": (oct26(5, "09:00"), oct26(9, "17:00")),
        "T-FULL": (oct26(5, "09:00"), oct26(9, "17:00")),
    },
    "calc/A03": {
        "T-LONG": (oct26(5, "09:00"), oct26(9, "17:00")),
        "T-SHORT": (oct26(5, "09:00"), oct26(7, "17:00")),
    },
    "calc/A04": {"T-FIVE": (oct26(5, "09:00"), oct26(12, "17:00"))},
    "calc/A05": {k: v for k, v in A05.items()},
    "calc/A06": {"S": (oct26(8, "09:00"), oct26(8, "17:00"))},
    "calc/A13": {"T-OK": (oct26(5, "09:00"), oct26(6, "17:00"))},
    "calc/A14": {"T-OK": (oct26(5, "09:00"), oct26(5, "17:00"))},
    "calc/A24": {
        "T-HOURS": (oct26(5, "09:00"), oct26(9, "17:00")),
        "T-DAYS": (oct26(5, "09:00"), oct26(9, "17:00")),
    },
    "calc/A26": {"T1": (oct26(5, "09:00"), oct26(9, "16:30"))},
}


@pytest.mark.parametrize("fixture_name", sorted(CARRIED_OVER))
def test_carried_over_scenarios_hold(fixture_name: str) -> None:
    """TO #77: the carried-over calculation scenarios A01-A06, A13, A14, A24 and A26 all hold."""
    snap = build(fixture_name)
    for task, expected in CARRIED_OVER[fixture_name].items():
        assert dates(snap, task) == expected, (fixture_name, task)


def test_A03_dependency_only_and_carried_over() -> None:
    """TO #77: two overlapping tasks for one person at 80% and 50% keep their dependency-only
    dates (capacity is never levelled) and 130% is shown."""
    snap = build("calc/A03")
    assert dates(snap, "T-LONG") == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert dates(snap, "T-SHORT") == (oct26(5, "09:00"), oct26(7, "17:00"))  # not delayed
    assert row(snap, "T-SHORT")["results"]["duration_days"] == "3"
    assert snap["totals"]["finish"] == oct26(9, "17:00")
    alice = person_loading(snap, "P-ALICE")
    days = by_day(snap, alice["avg"])
    assert [days[f"2026-10-{n:02d}"] for n in (5, 6, 7)] == [
        "130",
        "130",
        "130",
    ]  # shown, not capped
    assert [days[f"2026-10-{n:02d}"] for n in (8, 9)] == ["80", "80"]
    assert alice["peak_percent"] == "130" and alice["overloaded"] is True
    assert len(alice["overloads"]) == 1
    over = alice["overloads"][0]
    assert (over["start"], over["finish"], over["peak"]) == (
        oct26(5, "09:00"),
        oct26(7, "17:00"),
        "130",
    )
    assert {(t["task"], t["percent"]) for t in over["tasks"]} == {
        ("T-LONG", "80"),
        ("T-SHORT", "50"),
    }
    # The overload is flagged on both tasks; the project cost is the sum (no levelling effect).
    for t in ("T-LONG", "T-SHORT"):
        assert "overload" in codes(row(snap, t)["flags"])
    assert row(snap, "T-LONG")["flags"][0]["label"] == "130%"
    assert snap["totals"]["cost"] == "4400" and snap["problems"] == [] and check("calc/A03") == []
    # An overload is a flag, not a gap and not a problem: the plan is complete.
    assert snap["gaps"] == [] and snap["totals"]["finish_complete"] is True


# ------------------------------------------------------------------------------ TO #78


def test_B09_needs_vs_assignments(tmp_path: Path) -> None:
    """TO #78: staffing needs come first, named people later."""
    before = build("calc/B09")
    r = row(before, "T-CODE")
    assert r["inputs"]["needs"] == [
        {
            "role": "Developer",
            "count": "2",
            "provenance": {"kind": "proposed", "by": "staffing-agent"},
        }
    ]
    assert (
        "assignments" not in r["inputs"] and "people" not in r["results"]
    )  # a need, no assignment
    assert (r["results"]["start"], r["results"]["finish"]) == (
        oct26(5, "09:00"),
        oct26(16, "17:00"),
    )
    assert r["results"]["effort_days"] == "0" and r["results"]["cost"] == "0"
    assert before["loading"]["needs"] == [{"role": "Developer", "count": "2", "tasks": ["T-CODE"]}]
    for p in before["loading"]["people"]:  # the need is nobody's loading
        assert p["tasks"] == [] and set(p["avg"]) <= {None, "0"} and p["peak_percent"] == "0"
    assert before["gaps"] == [] and check("calc/B09") == []

    folder = copy_fixture("calc/B09", tmp_path)
    edit_yaml(
        folder,
        "plan.yaml",
        lambda d: d["wbs"][0].update(
            people=[{"person": "P-DEV1", "percent": 60}, {"person": "P-DEV2", "percent": 40}]
        ),
    )
    after = build(folder)
    r2 = row(after, "T-CODE")
    assert r2["inputs"]["assignments"] == [
        {"person": "P-DEV1", "percent": "60"},
        {"person": "P-DEV2", "percent": "40"},
    ]
    assert (
        person(after, "P-DEV1")["hourly_rate"] == "90"
        and person(after, "P-DEV2")["hourly_rate"] == "70"
    )
    assert r2["results"]["people"] == [
        {"person": "P-DEV1", "work": "6", "cost": "4320"},
        {"person": "P-DEV2", "work": "4", "cost": "2240"},
    ]
    assert (r2["results"]["start"], r2["results"]["finish"]) == (
        r["results"]["start"],
        r["results"]["finish"],
    )
    assert r2["results"]["effort_days"] == "10" and r2["results"]["cost"] == "6560"
    # The need stays what it was: a need, listed apart, never part of a person's loading.
    assert r2["inputs"]["needs"] == r["inputs"]["needs"]
    assert after["loading"]["needs"] == before["loading"]["needs"]
    dev1, dev2 = person_loading(after, "P-DEV1"), person_loading(after, "P-DEV2")
    assert dev1["tasks"] == dev2["tasks"] == ["T-CODE"]
    assert working_days(after, dev1["avg"])["2026-10-05"] == D(60)
    assert working_days(after, dev2["avg"])["2026-10-05"] == D(40)
    assert dev1["peak_percent"] == "60" and dev2["peak_percent"] == "40"
    # The 2 x Developer need adds no capacity: the whole-team named series holds 0.6 + 0.4 only.
    assert working_days(after, after["team"]["named"])["2026-10-05"] == D(1)
    assert working_days(after, after["team"]["needs"])["2026-10-05"] == D(2)


# ------------------------------------------------------------------------------ TO #81


def test_period_summaries() -> None:
    """TO #81: a week with one 130% day and four 50% days shows average 66%, peak 130% and
    assigned work 3.3 person-days, as three separate figures."""
    snap = build("calc/week-summary")
    alice = person_loading(snap, "P-ALICE")
    days = by_day(snap, alice["avg"])
    assert [days[f"2026-10-{n:02d}"] for n in (5, 6, 7, 8, 9)] == ["130", "50", "50", "50", "50"]
    assert days["2026-10-10"] is None and days["2026-10-11"] is None  # weekend: no capacity
    week = period_summary(snap, "P-ALICE", "2026-10-05", "2026-10-11")
    assert week["average"] == D(66)
    assert week["peak"] == D(130)
    assert week["assigned_days"] == D("3.3")
    assert len({week["average"], week["peak"], week["assigned_days"]}) == 3  # never merged
    # The peak is not averaged away: the peak of the loading is the 130 % day.
    assert alice["peak_percent"] == "130" and alice["overloaded"] is True
    # A sub-period summarises on its own: Tue-Fri is four 50% days.
    rest = period_summary(snap, "P-ALICE", "2026-10-06", "2026-10-09")
    assert (rest["average"], rest["peak"], rest["assigned_days"]) == (D(50), D(50), D(2))
