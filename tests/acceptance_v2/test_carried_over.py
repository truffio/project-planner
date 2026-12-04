"""Scenarios of the old engine acceptance suite (A01-A27) that the test procedures do not cover.

The old suite (``git show 06a50cb:tests/acceptance/<file>``) drove an in-memory workspace; every
scenario it checked is checked again here through ``load_folder`` / ``build_snapshot`` on plan
files (fixtures or small plans written in a temporary folder). Scenarios the procedures already
cover are listed so nothing is lost:

* A01, A02, A13, A24: TO #63-#65, #77 (``test_calc.py``); A03: TO #77/#81; A04, A26: TO #72;
  A05, A06: TO #66; A14: TO #67 and #61; A16, A17, A18, A20, A21, A25: TO #82-#85
  (``test_cost.py``);
  A27: TO #73 (``test_check.py``).
* Here: the rest of A04/A05/A06/A26/A27 (calendar exceptions, lag matrix, middle-binding
  predecessor, 7.5 h days with a 40 h task, every invalid calendar value), the per-unit work and
  rate breakdowns of A16/A21/A25, unit rules (A24, unit-less quantities), the brief overload of A03,
  the blocked successor of A13, the loop types of A14, and the staleness scenarios of A15 in file
  terms (every edit shows in the next build).
* Not carried over, by design: levelling (A07/A08/A19, removed with D25: scheduling ignores
  capacity; the overload stays visible, tested in
  ``test_overload_stays_visible_without_levelling``),
  the levelling and staleness state machines of the workspace (the service rebuilds on every file
  change, TO #75/#76), saving and CSV round trips (the files are the plan, TO #46).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from .helpers import (
    D,
    build,
    by_day,
    check,
    codes,
    dates,
    dependency,
    edit_yaml,
    oct26,
    person,
    person_loading,
    row,
    write_plan,
)

ALICE = {"id": "P-ALICE", "name": "Alice", "hourly_rate": 100}
BOB = {"id": "P-BOB", "name": "Bob", "hourly_rate": 50}


def task(task_id: str, **keys: Any) -> dict[str, Any]:
    return {"id": task_id, "name": task_id, **keys}


# ------------------------------------------------------------------------------ A04


def test_a04_fractional_chain_and_lag_across_holiday(tmp_path: Path) -> None:
    """A04: fractional durations and a lag counted in working time across a holiday."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("A", duration="2.5d"),
            task("B", duration="1.5d", after=["A"]),
            task("C", duration="4h", after=[{"item": "A", "lag": "1d"}]),
        ],
        calendar={"holidays": [{"date": dt.date(2026, 10, 8), "name": "Holiday"}]},
    )
    snap = build(folder)
    assert dates(snap, "A") == (
        oct26(5, "09:00"),
        oct26(7, "13:00"),
    )  # 2.5 d: Mon, Tue, Wed morning
    # B: Wed 13:00-17:00 (0.5 d), Thursday is a holiday, Fri 09:00-17:00 (1 d)
    assert dates(snap, "B") == (oct26(7, "13:00"), oct26(9, "17:00"))
    # C: a lag of 1 working day after Wed 13:00 = Wed 13-17 + Fri 09-13: starts Fri 13:00
    assert dates(snap, "C") == (oct26(9, "13:00"), oct26(9, "17:00"))
    assert row(snap, "A")["results"]["duration_days"] == "2.5"
    assert row(snap, "B")["results"]["duration_days"] == "1.5"
    assert row(snap, "C")["results"]["duration_days"] == "0.5"
    assert check(folder) == []


def test_calendar_exceptions_working_saturday_and_nonworking_weekday(tmp_path: Path) -> None:
    """A04: a working Saturday and a non-working weekday (calendar exceptions)."""
    folder = write_plan(
        tmp_path / "p",
        [task("T", duration="5d")],
        calendar={
            "exceptions": [
                {"date": dt.date(2026, 10, 6), "kind": "nonworking", "name": "Closed"},
                {"date": dt.date(2026, 10, 10), "kind": "working", "name": "Saturday shift"},
            ]
        },
    )
    snap = build(folder)
    # Mon 5, (Tue 6 closed), Wed 7, Thu 8, Fri 9, Sat 10 (working): five days end Saturday 17:00.
    assert dates(snap, "T") == (oct26(5, "09:00"), oct26(10, "17:00"))
    non_working = snap["calendar"]["non_working"]
    assert {
        "start": "2026-10-06",
        "end": "2026-10-06",
        "kind": "nonworking",
        "name": "Closed",
    } in non_working
    assert all(
        not (s["start"] <= "2026-10-10" <= s["end"]) for s in non_working
    )  # Saturday is a work day
    assert check(folder) == []


# ------------------------------------------------------------------------------ A05

#: (type, lag, expected start (day, clock), expected finish). P runs Wed 7 09:00 - Thu 8 17:00.
A05_MATRIX = [
    ("FS", "1d", (12, "09:00"), (12, "17:00")),
    ("FS", "0d", (9, "09:00"), (9, "17:00")),
    ("FS", "-4h", (8, "13:00"), (9, "13:00")),
    ("FS", "4h", (9, "13:00"), (12, "13:00")),
    ("FS", "-0.5d", (8, "13:00"), (9, "13:00")),
    ("SS", "1d", (8, "09:00"), (8, "17:00")),
    ("SS", "0h", (7, "09:00"), (7, "17:00")),
    ("SS", "-4h", (6, "13:00"), (7, "13:00")),
    ("FF", "1d", (9, "09:00"), (9, "17:00")),
    ("FF", "0d", (8, "09:00"), (8, "17:00")),
    ("FF", "-4h", (7, "13:00"), (8, "13:00")),
    ("SF", "1d", (7, "09:00"), (7, "17:00")),
    ("SF", "0h", (6, "09:00"), (6, "17:00")),
    ("SF", "-4h", (5, "13:00"), (6, "13:00")),
    ("SF", "-1d", (5, "09:00"), (5, "17:00")),
]


def _a05_plan(tmp_path: Path, dep_type: str, lag: str) -> Path:
    return write_plan(
        tmp_path / f"{dep_type}{lag}",
        [
            task("P0", duration="2d"),
            task("P", duration="2d", after=["P0"]),
            task("S", duration="1d", after=[{"item": "P", "type": dep_type, "lag": lag}]),
        ],
    )


@pytest.mark.parametrize(("dep_type", "lag", "start", "finish"), A05_MATRIX)
def test_a05_dependency_type_and_lag(
    dep_type: str, lag: str, start: tuple, finish: tuple, tmp_path: Path
) -> None:
    """A05: each dependency type with signed lags in hours and days, counted in working time."""
    snap = build(_a05_plan(tmp_path, dep_type, lag))
    assert dates(snap, "P") == (oct26(7, "09:00"), oct26(8, "17:00"))
    assert dates(snap, "S") == (oct26(*start), oct26(*finish))
    assert row(snap, "S")["results"]["duration_days"] == "1"


@pytest.mark.parametrize(("dep_type", "lag"), [("SS", "-3d"), ("FS", "-5d"), ("SF", "-12h")])
def test_a05_negative_lag_never_precedes_project_start(
    dep_type: str, lag: str, tmp_path: Path
) -> None:
    """A05: a negative lag that would reach before the project start is clamped to it."""
    snap = build(_a05_plan(tmp_path, dep_type, lag))
    assert dates(snap, "S") == (oct26(5, "09:00"), oct26(5, "17:00"))


def test_a05_lag_echoed_in_days_and_kept_as_entered(tmp_path: Path) -> None:
    """A05: a lag of -4 h is -0.5 working days in the results and stays '-4 h' as entered."""
    folder = write_plan(
        tmp_path / "p",
        [task("A", duration="1d"), task("B", duration="1d", after=[{"item": "A", "lag": "-4h"}])],
    )
    snap = build(folder)
    dep = dependency(snap, "A", "B")
    assert (
        dep["lag_days"] == "-0.5"
        and dep["lag"] == {"value": "-4", "unit": "h"}
        and dep["type"] == "FS"
    )
    assert dates(snap, "B") == (oct26(5, "13:00"), oct26(6, "13:00"))


# ------------------------------------------------------------------------------ A06


def test_a06_three_predecessors_middle_one_binds(tmp_path: Path) -> None:
    """A06: with FS, SF +3.5 d and SS +1 d predecessors, the SF one (the middle one) binds."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("A", duration="1d"),
            task("B", duration="2d"),
            task("C", duration="3d"),
            task(
                "S",
                duration="1d",
                after=[
                    "A",
                    {"item": "B", "type": "SF", "lag": "3.5d"},
                    {"item": "C", "type": "SS", "lag": "1d"},
                ],
            ),
        ],
    )
    snap = build(folder)
    assert dates(snap, "S") == (oct26(7, "13:00"), oct26(8, "13:00"))
    assert dates(snap, "S")[0] >= dates(snap, "A")[1]


def test_plan_section_1_2_example(tmp_path: Path) -> None:
    """A05/A06: the plan's worked example: two people on an effort task, a successor with -0.5 d
    lag across a holiday; group cost, working span and elapsed span."""
    folder = write_plan(
        tmp_path / "p",
        [
            {
                "id": "PH1",
                "name": "Phase 1",
                "items": [
                    task(
                        "T1",
                        effort="40h",
                        people=[
                            {"person": "P-ALICE", "percent": 80},
                            {"person": "P-BOB", "percent": 20},
                        ],
                    ),
                    task("T2", duration="2d", after=[{"item": "T1", "lag": "-0.5d"}]),
                ],
            }
        ],
        people=[ALICE, BOB],
        calendar={
            "hours_per_day": 8,
            "working_days_per_year": 220,
            "working_weekdays": "Mon-Fri",
            "workday_start": "09:00",
            "holidays": [{"date": dt.date(2026, 10, 12), "name": "Holiday"}],
        },
        project={"currency": "USD", "cost_report_unit": "person_days"},
    )
    snap = build(folder)
    assert check(folder) == []
    assert dates(snap, "T1") == (oct26(5, "09:00"), oct26(9, "17:00"))
    # T2 starts half a day before T1's end; 2 d: Fri 13-17, (Mon 12 holiday), Tue 13, Wed 14 am.
    assert dates(snap, "T2") == (oct26(9, "13:00"), oct26(14, "13:00"))
    t = snap["totals"]
    assert t["finish_complete"] is True and t["finish"] == oct26(14, "13:00")
    assert t["working_span_days"] == "6.5"
    assert D(t["calendar_span_days"]) > D(
        t["working_span_days"]
    )  # elapsed span exceeds working span
    assert t["cost"] == "3600" and row(snap, "PH1")["results"]["cost"] == "3600"  # T2 has nobody: 0
    assert row(snap, "T2")["results"]["cost"] in ("0", None)


# ------------------------------------------------------------------------------ A26


def _a26_plan(tmp_path: Path, name: str, wdpy: int) -> Path:
    return write_plan(
        tmp_path / name,
        [task("T5D", duration="5d", people=["P-ALICE"]), task("T40H", duration="40h")],
        people=[ALICE],
        calendar={"hours_per_day": 7.5, "working_days_per_year": wdpy},
    )


def test_a26_seven_and_a_half_hour_days_with_hour_and_day_entries(tmp_path: Path) -> None:
    """A26: with 7.5 h days a 5 d task is 5 x 450 min, a 40 h task is 5.33 days; entries are kept;
    person-hours and person-years follow the calendar."""
    snap = build(_a26_plan(tmp_path, "a", 250))
    assert dates(snap, "T5D") == (oct26(5, "09:00"), oct26(9, "16:30"))
    assert row(snap, "T5D")["results"]["duration_days"] == "5"
    # 40 h = 2400 min = 5 days (2250 min) + 150 min: Monday 12 11:30; 40/7.5 = 5.33 working days.
    assert dates(snap, "T40H") == (oct26(5, "09:00"), oct26(12, "11:30"))
    assert row(snap, "T40H")["results"]["duration_days"] == "5.33"
    assert row(snap, "T5D")["inputs"]["sizing"]["qty"] == {"value": "5", "unit": "d"}
    assert row(snap, "T40H")["inputs"]["sizing"]["qty"] == {"value": "40", "unit": "h"}
    assert row(snap, "T5D")["results"]["cost"] == "3750"  # 37.5 h x 100
    for unit, work, rate in (
        ("person_hours", "37.5", "100"),
        ("person_days", "5", "750"),
        ("person_years", "0.02", "187500"),
    ):
        folder = _a26_plan(tmp_path, f"unit-{unit}", 250)
        edit_yaml(folder, "plan.yaml", lambda d, u=unit: d["project"].update(cost_report_unit=u))
        s = build(folder)
        assert row(s, "T5D")["results"]["people"][0]["work"] == work, unit
        assert person(s, "P-ALICE")["rate"] == rate, unit
        assert s["totals"]["cost"] == "3750", unit


def test_a26_working_days_per_year_changes_person_years_only(tmp_path: Path) -> None:
    """A26: 220 vs 250 working days a year changes person-year figures and nothing else."""
    results = {}
    for wdpy in (220, 250):
        folder = _a26_plan(tmp_path, f"y{wdpy}", wdpy)
        edit_yaml(
            folder, "plan.yaml", lambda d: d["project"].update(cost_report_unit="person_years")
        )
        s = build(folder)
        results[wdpy] = s
    s220, s250 = results[220], results[250]
    assert [r["results"]["start"] for r in s220["rows"]] == [
        r["results"]["start"] for r in s250["rows"]
    ]
    assert [r["results"]["finish"] for r in s220["rows"]] == [
        r["results"]["finish"] for r in s250["rows"]
    ]
    assert s220["totals"]["cost"] == s250["totals"]["cost"] == "3750"
    assert row(s220, "T5D")["results"]["people"][0]["work"] == "0.022727"  # 37.5 / (7.5 x 220)
    assert person(s220, "P-ALICE")["rate"] == "165000"
    assert row(s250, "T5D")["results"]["people"][0]["work"] == "0.02"  # 37.5 / (7.5 x 250)
    assert person(s250, "P-ALICE")["rate"] == "187500"
    assert s220["project"]["settings"]["working_days_per_year"]["value"] == 220


def test_hours_per_day_change_8_to_7_5(tmp_path: Path) -> None:
    """A26: the same entries at 8 h: 5 d and 40 h agree (5 days); at 7.5 h they part ways."""
    plan = [task("T5D", duration="5d", people=["P-ALICE"]), task("T40H", duration="40h")]
    eight = build(write_plan(tmp_path / "h8", plan, people=[ALICE]))
    assert (
        row(eight, "T5D")["results"]["duration_days"]
        == row(eight, "T40H")["results"]["duration_days"]
        == "5"
    )
    assert dates(eight, "T40H")[1] == oct26(9, "17:00")
    seven = build(
        write_plan(tmp_path / "h75", plan, people=[ALICE], calendar={"hours_per_day": 7.5})
    )
    assert row(seven, "T5D")["results"]["duration_days"] == "5" and dates(seven, "T5D")[1] == oct26(
        9, "16:30"
    )
    assert row(seven, "T40H")["results"]["duration_days"] == "5.33" and dates(seven, "T40H")[
        1
    ] == oct26(12, "11:30")


def test_calendar_settings_come_from_the_files(tmp_path: Path) -> None:
    """A26: every calendar setting written in plan.yaml is what Project info shows (settings survive
    the files; no calendar at all gives the defaults)."""
    folder = write_plan(
        tmp_path / "p",
        [task("T", duration="1d")],
        calendar={
            "hours_per_day": 7.5,
            "working_days_per_year": 250,
            "workday_start": "08:30",
            "holidays": [{"date": dt.date(2026, 10, 12), "name": "Holiday"}],
            "exceptions": [{"date": dt.date(2026, 10, 10), "kind": "working", "name": "Shift"}],
        },
        project={"cost_report_unit": "person_days"},
    )
    s = build(folder)["project"]["settings"]
    assert s["hours_per_day"] == {"value": "7.5", "default": False, "file": "plan.yaml"}
    assert s["working_days_per_year"]["value"] == 250 and s["workday_start"]["value"] == "08:30"
    assert s["holidays"]["value"] == [{"date": "2026-10-12", "name": "Holiday"}]
    assert s["exceptions"]["value"] == [{"date": "2026-10-10", "kind": "working", "name": "Shift"}]
    assert dates(build(folder), "T") == ("2026-10-05T08:30", "2026-10-05T16:00")
    # No calendar section, and an empty one, both give the documented defaults.
    for name, calendar in (("none", None), ("empty", {})):
        d = build(write_plan(tmp_path / name, [task("T", duration="5d")], calendar=calendar))
        assert dates(d, "T") == (oct26(5, "09:00"), oct26(9, "17:00"))
        st = d["project"]["settings"]
        assert (
            st["hours_per_day"]["value"],
            st["working_days_per_year"]["value"],
            st["workday_start"]["value"],
        ) == ("8", 220, "09:00")
        assert all(
            st[k]["default"]
            for k in (
                "hours_per_day",
                "working_days_per_year",
                "workday_start",
                "working_weekdays",
                "holidays",
                "exceptions",
            )
        )
        assert d["problems"] == []


# ------------------------------------------------------------------------------ A27

A27_CASES = [
    ({"hours_per_day": 0}, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE"),
    ({"hours_per_day": 25}, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE"),
    ({"working_days_per_year": 367}, "working_days_per_year", "CAL_DAYS_PER_YEAR_RANGE"),
    ({"working_days_per_year": 0}, "working_days_per_year", "CAL_DAYS_PER_YEAR_RANGE"),
    ({"working_days_per_year": 220.5}, "working_days_per_year", "CAL_BAD_VALUE"),
    ({"working_weekdays": ""}, "working_weekdays", "CAL_NO_WORKING_WEEKDAYS"),
    ({"working_weekdays": []}, "working_weekdays", "CAL_NO_WORKING_WEEKDAYS"),
    ({"workday_start": "17:00"}, "workday_start", "CAL_WORKDAY_OVERFLOW"),
    ({"workday_start": "25:00"}, "workday_start", "CAL_BAD_VALUE"),
]


@pytest.mark.parametrize(("calendar", "field", "code"), A27_CASES)
def test_a27_single_invalid_calendar_value(
    calendar: dict, field: str, code: str, tmp_path: Path
) -> None:
    """A27: each invalid calendar value is reported naming its field and replaced by its default;
    a valid value written next to it is kept."""
    folder = write_plan(
        tmp_path / "p",
        [task("T", duration="5d")],
        calendar={"holidays": [{"date": dt.date(2026, 10, 12), "name": "H"}], **calendar},
    )
    problems = check(folder)
    assert [(p.code, p.field, p.file) for p in problems] == [(code, field, "plan.yaml")]
    assert (
        problems[0].message
        and problems[0].expected
        and problems[0].fallback.value == "default used"
    )
    snap = build(folder)
    setting = snap["project"]["settings"][field]
    assert setting["default"] is True
    assert [(p["code"], p["field"], p["fallback"]) for p in snap["problems"]] == [
        (code, field, "default_used")
    ]
    assert snap["project"]["settings"]["holidays"]["default"] is False  # the valid value stays
    assert dates(snap, "T") == (oct26(5, "09:00"), oct26(9, "17:00"))  # the plan is still shown


def test_a27_several_independent_bad_fields_all_reported(tmp_path: Path) -> None:
    """A27: several bad calendar values are all reported in one pass (the old facade named
    hours_per_day, working_days_per_year, holidays and exceptions together)."""
    folder = write_plan(
        tmp_path / "p",
        [task("T", duration="5d")],
        calendar={
            "hours_per_day": 0,
            "working_days_per_year": 0,
            "holidays": [
                {"date": dt.date(2026, 10, 12), "name": "A"},
                {"date": dt.date(2026, 10, 12), "name": "B"},
            ],
            "exceptions": [
                {"date": dt.date(2026, 10, 10), "kind": "working", "name": "x"},
                {"date": dt.date(2026, 10, 10), "kind": "nonworking", "name": "y"},
            ],
        },
    )
    assert sorted((p.field, p.code) for p in check(folder)) == [
        ("exceptions", "CAL_DUPLICATE_EXCEPTION"),
        ("holidays", "CAL_DUPLICATE_HOLIDAY"),
        ("hours_per_day", "CAL_HOURS_PER_DAY_RANGE"),
        ("working_days_per_year", "CAL_DAYS_PER_YEAR_RANGE"),
    ]
    snap = build(folder)
    assert snap["totals"]["counts"]["not_shown"] == 4
    assert [h["name"] for h in snap["project"]["settings"]["holidays"]["value"]] == [
        "A"
    ]  # the first stays
    assert [e["kind"] for e in snap["project"]["settings"]["exceptions"]["value"]] == ["working"]


def test_a27_invalid_combination_names_the_cross_field_rule(tmp_path: Path) -> None:
    """A27: a workday from 20:00 with 8 hours (28:00) and 400 days per year are both named."""
    folder = write_plan(
        tmp_path / "p",
        [task("T", duration="1d")],
        calendar={"hours_per_day": 8, "workday_start": "20:00", "working_days_per_year": 400},
    )
    assert sorted(p.field for p in check(folder)) == ["workday_start", "working_days_per_year"]


# ------------------------------------------------------------------------------ A16 / A21 / A25


@pytest.mark.parametrize(
    ("unit", "alice_work", "alice_rate", "bob_work", "bob_rate", "task_work"),
    [
        ("person_hours", "32", "100", "8", "50", "40"),
        ("person_days", "4", "800", "1", "400", "5"),
        ("person_years", "0.018182", "176000", "0.004545", "88000", "0.022727"),
    ],  # 32/1760, 8/1760, 40/1760
)
def test_a16_cost_report_in_every_unit(
    unit: str,
    alice_work: str,
    alice_rate: str,
    bob_work: str,
    bob_rate: str,
    task_work: str,
    tmp_path: Path,
) -> None:
    """A16: work and rate per person in each reporting unit; the money is the same in every unit."""
    from .helpers import copy_fixture

    folder = copy_fixture("calc/A16", tmp_path, unit)
    edit_yaml(folder, "plan.yaml", lambda d: d["project"].update(cost_report_unit=unit))
    snap = build(folder)
    parts = {p["person"]: p for p in row(snap, "T-WORK")["results"]["people"]}
    assert (parts["P-ALICE"]["work"], parts["P-BOB"]["work"]) == (alice_work, bob_work)
    assert (person(snap, "P-ALICE")["rate"], person(snap, "P-BOB")["rate"]) == (
        alice_rate,
        bob_rate,
    )
    assert snap["totals"]["work"] == task_work
    assert (parts["P-ALICE"]["cost"], parts["P-BOB"]["cost"], snap["totals"]["cost"]) == (
        "3200",
        "400",
        "3600",
    )
    # What the details show for each person: percent as entered, work, rate and cost.
    assigned = {a["person"]: a["percent"] for a in row(snap, "T-WORK")["inputs"]["assignments"]}
    assert assigned == {"P-ALICE": "80", "P-BOB": "20"}
    assert snap["totals"]["cost_complete"] is True


@pytest.mark.parametrize(
    ("unit", "alice_work", "alice_rate", "bob_work", "bob_rate"),
    [
        ("person_hours", "12", "100", "4", "60"),
        ("person_days", "1.5", "800", "0.5", "480"),
        ("person_years", "0.006818", "176000", "0.002273", "105600"),
    ],  # 12/1760, 4/1760
)
def test_a21_cost_report_in_every_unit(
    unit: str, alice_work: str, alice_rate: str, bob_work: str, bob_rate: str, tmp_path: Path
) -> None:
    """A21: a duration task shared 75% / 25%: work and rates per unit, money identical."""
    from .helpers import copy_fixture

    folder = copy_fixture("calc/A21", tmp_path, unit)
    edit_yaml(folder, "plan.yaml", lambda d: d["project"].update(cost_report_unit=unit))
    snap = build(folder)
    parts = {p["person"]: p for p in row(snap, "T-WORK")["results"]["people"]}
    assert (parts["P-ALICE"]["work"], parts["P-BOB"]["work"]) == (alice_work, bob_work)
    assert (person(snap, "P-ALICE")["rate"], person(snap, "P-BOB")["rate"]) == (
        alice_rate,
        bob_rate,
    )
    assert (parts["P-ALICE"]["cost"], parts["P-BOB"]["cost"], snap["totals"]["cost"]) == (
        "1200",
        "240",
        "1440",
    )


def test_a25_report_unit_default_and_set_with_the_project(tmp_path: Path) -> None:
    """A25: the default report unit is person_days; written in the project it is used for
    quantities and rates, and the unit never changes dates or amounts."""
    plan = [task("T", duration="1d", people=["P-ALICE"])]
    default = build(write_plan(tmp_path / "d", plan, people=[ALICE]))
    s = default["project"]["settings"]["cost_report_unit"]
    assert (s["value"], s["default"]) == ("person_days", True)
    hours = build(
        write_plan(
            tmp_path / "h", plan, people=[ALICE], project={"cost_report_unit": "person_hours"}
        )
    )
    assert hours["project"]["settings"]["cost_report_unit"]["default"] is False
    assert row(hours, "T")["results"]["people"][0]["work"] == "8"  # 8 person-hours at 100 per hour
    assert person(hours, "P-ALICE")["rate"] == "100" and hours["totals"]["cost"] == "800"
    assert dates(hours, "T") == dates(default, "T") and default["totals"]["cost"] == "800"
    # The task keeps the entry as written whatever the report unit.
    assert row(hours, "T")["inputs"]["sizing"]["qty"] == {"value": "1", "unit": "d"}


# --------------------------------------------------------------------------- A01 / A02 / A13 / A24


def test_a02_loading_follows_the_allocation(tmp_path: Path) -> None:
    """A02: a 5 d task at 50% loads the person 50% over the task; at 100% it loads 100%."""
    from .helpers import copy_fixture

    snap = build("calc/A02")
    alice = by_day(snap, person_loading(snap, "P-ALICE")["avg"])
    assert [alice[f"2026-10-{n:02d}"] for n in range(5, 10)] == ["50"] * 5
    folder = copy_fixture("calc/A02", tmp_path)
    from .helpers import edit_text

    edit_text(folder, "plan.yaml", "percent: 50", "percent: 100")
    after = build(folder)
    assert [
        by_day(after, person_loading(after, "P-ALICE")["avg"])[f"2026-10-{n:02d}"]
        for n in range(5, 10)
    ] == ["100"] * 5
    assert row(after, "T-HALF")["inputs"]["assignments"] == [
        {"person": "P-ALICE", "percent": "100"}
    ]


def test_a13_unassigned_effort_task_blocks_its_successor(tmp_path: Path) -> None:
    """A13: an effort task with nobody cannot be scheduled and neither can what follows it; an
    unrelated task is still scheduled; no project finish is claimed."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("UNASSIGNED", effort="16h"),
            task("SUCCESSOR", duration="1d", after=["UNASSIGNED"]),
            task("INDEPENDENT", duration="1d"),
        ],
    )
    snap = build(folder)
    assert row(snap, "UNASSIGNED")["results"]["status"] == "unschedulable"
    succ = row(snap, "SUCCESSOR")["results"]
    assert succ["status"] == "blocked" and succ["start"] is None and succ["finish"] is None
    assert "blocked" in codes(row(snap, "SUCCESSOR")["flags"])
    assert dates(snap, "INDEPENDENT") == (oct26(5, "09:00"), oct26(5, "17:00"))
    assert snap["totals"]["finish_complete"] is False
    assert [p["code"] for p in snap["problems"]] == []


@pytest.mark.parametrize("mode", ["duration", "effort"])
@pytest.mark.parametrize("entries", [("40h", "5d")])
def test_a24_40h_and_5d_identical_at_8h_per_day(mode: str, entries: tuple, tmp_path: Path) -> None:
    """A24: 40 h and 5 d agree for both duration and effort sizing (two people, 80% / 20%)."""
    outcome = []
    for entry in entries:
        folder = write_plan(
            tmp_path / entry,
            [
                task(
                    "T",
                    **{mode: entry},
                    people=[
                        {"person": "P-ALICE", "percent": 80},
                        {"person": "P-BOB", "percent": 20},
                    ],
                )
            ],
            people=[ALICE, BOB],
        )
        snap = build(folder)
        results = row(snap, "T")["results"]
        outcome.append((results, snap["totals"]["finish"], snap["totals"]["cost"]))
        assert row(snap, "T")["inputs"]["sizing"]["qty"] == {
            "value": entry[:-1],
            "unit": entry[-1],
        }  # as entered
    assert outcome[0] == outcome[1]
    assert outcome[0][0]["duration_days"] == "5"


def test_a24_entries_survive_the_calculation(tmp_path: Path) -> None:
    """A24: the value and unit entered stay as entered (40h, 5d effort, 1.5d, lag -0.5d) while the
    results are in working days."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("H", duration="40h"),
            task("D", effort="5d", people=["P-ALICE"]),
            task("F", duration="1.5d", after=[{"item": "H", "lag": "-0.5d"}]),
        ],
        people=[ALICE],
    )
    snap = build(folder)
    assert row(snap, "H")["inputs"]["sizing"]["qty"] == {"value": "40", "unit": "h"}
    assert row(snap, "D")["inputs"]["sizing"] == {
        "mode": "effort",
        "qty": {"value": "5", "unit": "d"},
    }
    assert row(snap, "F")["inputs"]["sizing"]["qty"] == {"value": "1.5", "unit": "d"}
    assert dependency(snap, "H", "F")["lag"] == {"value": "-0.5", "unit": "d"}
    assert (
        row(snap, "H")["results"]["duration_days"],
        row(snap, "F")["results"]["duration_days"],
    ) == ("5", "1.5")


@pytest.mark.parametrize("field", ["duration", "effort"])
@pytest.mark.parametrize("bad", [40, 2.5, "40"])
def test_unit_less_quantities_are_refused(field: str, bad: Any, tmp_path: Path) -> None:
    """A24/A01: a sizing without a unit is refused (its unit would be a guess); task unsized."""
    folder = write_plan(tmp_path / "p", [task("X", **{field: bad})])
    found = [p for p in check(folder) if p.code == "UNITLESS"]
    assert [(p.item_id, p.field) for p in found] == [("X", field)]
    assert "unit" in found[0].message and found[0].expected
    snap = build(folder)
    x = row(snap, "X")
    assert x["inputs"]["sizing"] is None and x["results"]["start"] is None  # nothing is guessed
    assert codes(x["flags"]) == ["not_used"] and "no unit" in x["flags"][0]["text"]
    assert "could not be used" in x["results"]["reason"]
    assert [p["code"] for p in snap["problems"]] == ["UNITLESS"] and snap["meta"][
        "state"
    ] == "incomplete"


def test_unit_less_lag_is_refused(tmp_path: Path) -> None:
    """A24: a lag without a unit is refused; the dependency is used with the default lag of 0."""
    folder = write_plan(
        tmp_path / "p",
        [task("A", duration="1d"), task("B", duration="1d", after=[{"item": "A", "lag": 0}])],
    )
    found = [p for p in check(folder) if p.code == "UNITLESS"]
    assert [(p.item_id, p.field) for p in found] == [("B", "after")]
    assert dates(build(folder), "B") == (oct26(6, "09:00"), oct26(6, "17:00"))


# ------------------------------------------------------------------------------ A03 / levelling


def test_a03_brief_overload_peak_vs_average(tmp_path: Path) -> None:
    """A03: 130% for two hours on a day shows a peak of 130 and an average of 92.5, not hidden."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("T4", duration="1d", people=[{"person": "P-BOB", "percent": 80}]),
            task("T5", duration="2h", people=[{"person": "P-BOB", "percent": 50}]),
        ],
        people=[BOB],
    )
    snap = build(folder)
    bob = person_loading(snap, "P-BOB")
    assert by_day(snap, bob["avg"])["2026-10-05"] == "92.5"  # (2 h x 130 + 6 h x 80) / 8 h
    assert by_day(snap, bob["peak"])["2026-10-05"] == "130"
    assert bob["peak_percent"] == "130" and bob["overloaded"] is True
    assert D(by_day(snap, bob["avg"])["2026-10-05"]) / 100 == D("0.925")  # assigned person-days
    assert [(o["start"], o["finish"], o["peak"]) for o in bob["overloads"]] == [
        (oct26(5, "09:00"), oct26(5, "11:00"), "130")
    ]
    assert {t["task"] for t in bob["overloads"][0]["tasks"]} == {"T4", "T5"}


def test_overload_stays_visible_without_levelling(tmp_path: Path) -> None:
    """A07/A08/A19: scheduling ignores capacity (no levelling, D25): two 60% tasks of one person
    overlap at 120% with their dependency-only dates, the cost is unchanged (2,880) and the
    successor follows the unlevelled task."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("T1", duration="3d", people=[{"person": "P-ALICE", "percent": 60}]),
            task("T2", duration="3d", people=[{"person": "P-ALICE", "percent": 60}]),
            task("T3", duration="1d", after=["T2"]),
        ],
        people=[ALICE],
    )
    snap = build(folder)
    assert dates(snap, "T1") == (oct26(5, "09:00"), oct26(7, "17:00"))
    assert dates(snap, "T2") == (oct26(5, "09:00"), oct26(7, "17:00"))  # not delayed to Thursday
    assert dates(snap, "T3") == (oct26(8, "09:00"), oct26(8, "17:00"))
    assert snap["totals"]["finish"] == oct26(8, "17:00")
    alice = by_day(snap, person_loading(snap, "P-ALICE")["avg"])
    assert [alice[f"2026-10-{n:02d}"] for n in (5, 6, 7, 8, 9)] == ["120", "120", "120", "0", "0"]
    assert (
        row(snap, "T1")["results"]["cost"],
        row(snap, "T2")["results"]["cost"],
        row(snap, "T3")["results"]["cost"],
    ) == ("1440", "1440", "0")
    assert snap["totals"]["cost"] == "2880"
    assert "overload" in codes(row(snap, "T1")["flags"]) and "overload" in codes(
        row(snap, "T2")["flags"]
    )


# ------------------------------------------------------------------------------ A14 / A15


def test_a14_cycle_of_mixed_dependency_types_names_all_members(tmp_path: Path) -> None:
    """A14: a loop T1 -FS-> T2 -SS-> T3 -FF-> T1 is found whatever the dependency types, and every
    member is named; an unrelated task is not affected."""
    folder = write_plan(
        tmp_path / "p",
        [
            task("T1", duration="1d", after=[{"item": "T3", "type": "FF"}]),
            task("T2", duration="1d", after=["T1"]),
            task("T3", duration="1d", after=[{"item": "T2", "type": "SS"}]),
            task("UNRELATED", duration="1d"),
        ],
    )
    cycles = [p for p in check(folder) if p.code == "DEP_CYCLE"]
    assert cycles and all(all(t in p.message for t in ("T1", "T2", "T3")) for p in cycles)
    assert not any("UNRELATED" in p.message for p in cycles)
    snap = build(folder)
    assert all(row(snap, t)["results"]["start"] is None for t in ("T1", "T2", "T3"))
    assert dates(snap, "UNRELATED") == (oct26(5, "09:00"), oct26(5, "17:00"))


def test_a14_dependency_on_a_group_names_the_group_as_a_predecessor(tmp_path: Path) -> None:
    """A14: a group as the predecessor of a task is refused, naming the group."""
    folder = write_plan(
        tmp_path / "p",
        [
            {"id": "G", "name": "G", "items": [task("CHILD", duration="1d")]},
            task("T", duration="1d", after=["G"]),
        ],
    )
    (problem,) = [p for p in check(folder) if p.code == "DEP_GROUP_ENDPOINT"]
    assert "G" in problem.message and problem.item_id == "T"


def test_a14_unknown_reference_leaves_the_rest_of_the_plan_scheduled(tmp_path: Path) -> None:
    """A14: a dependency on an unknown ID is left out; the plan is still complete otherwise."""
    folder = write_plan(tmp_path / "p", [task("T1", duration="1d", after=["no-such-node"])])
    (problem,) = check(folder)
    assert (problem.code, problem.item_id, problem.field) == ("UNKNOWN_REF", "T1", "after")
    assert "no-such-node" in problem.message
    snap = build(folder)
    assert dates(snap, "T1") == (oct26(5, "09:00"), oct26(5, "17:00"))
    assert (
        snap["totals"]["finish_complete"] is True
    )  # the schedule is complete; the entry is listed


def _figures(snap: dict) -> list[tuple]:
    return [
        (r["id"], r["results"]["start"], r["results"]["finish"], r["results"]["cost"])
        for r in snap["rows"]
    ]


EDITS = ["sizing", "assignment", "dependency", "holiday", "hours_per_day", "new_task"]


@pytest.mark.parametrize("edit", EDITS)
def test_a15_every_edit_shows_in_the_next_build(edit: str, tmp_path: Path) -> None:
    """A15 (in file terms): there is no stale result: after any edit of the files the next build
    shows the new figures and a new fingerprint."""
    folder = write_plan(
        tmp_path / "p",
        [task("A", duration="5d", people=["P-ALICE"]), task("B", duration="1d")],
        people=[ALICE],
    )
    before = build(folder)
    assert dates(before, "A") == (oct26(5, "09:00"), oct26(9, "17:00"))

    def change(plan: dict) -> None:
        if edit == "sizing":
            plan["wbs"][0]["duration"] = "3d"
        elif edit == "assignment":
            plan["wbs"][1]["people"] = [{"person": "P-ALICE", "percent": 50}]
        elif edit == "dependency":
            plan["wbs"][1]["after"] = ["A"]
        elif edit == "holiday":
            plan["calendar"] = {"holidays": [{"date": dt.date(2026, 10, 7), "name": "Holiday"}]}
        elif edit == "hours_per_day":
            plan["calendar"] = {"hours_per_day": 7.5}
        elif edit == "new_task":
            plan["wbs"].append(task("C", duration="1d"))

    edit_yaml(folder, "plan.yaml", change)
    after = build(folder)
    assert after["meta"]["fingerprint"] != before["meta"]["fingerprint"]
    assert _figures(after) != _figures(before) or edit == "assignment"
    if edit == "sizing":
        assert (
            dates(after, "A") == (oct26(5, "09:00"), oct26(7, "17:00"))
            and row(after, "A")["results"]["cost"] == "2400"
        )
    if edit == "assignment":
        assert row(after, "B")["results"]["people"] == [
            {"person": "P-ALICE", "work": "0.5", "cost": "400"}
        ]
        alice = person_loading(after, "P-ALICE")  # A (100%) and B (50%) now overlap on day 1
        assert alice["peak_percent"] == "150" and alice["overloaded"] is True
    if edit == "dependency":
        assert dates(after, "B") == (oct26(12, "09:00"), oct26(12, "17:00"))
    if edit == "holiday":
        assert dates(after, "A")[1] == oct26(12, "17:00")
    if edit == "hours_per_day":
        assert dates(after, "A")[1] == oct26(9, "16:30")
    if edit == "new_task":
        assert row(after, "C")["results"]["start"] == oct26(5, "09:00") and len(after["rows"]) == 3


def test_working_days_per_year_change_does_not_move_dates_or_costs(tmp_path: Path) -> None:
    """A15: working days per year only changes person-year reporting: money and dates stay."""
    folder = write_plan(
        tmp_path / "p",
        [task("A", duration="5d", people=["P-ALICE"])],
        people=[ALICE],
        project={"cost_report_unit": "person_years"},
    )
    before = build(folder)
    edit_yaml(folder, "plan.yaml", lambda p: p.update(calendar={"working_days_per_year": 250}))
    after = build(folder)
    assert (before["totals"]["cost"], after["totals"]["cost"]) == ("4000", "4000")
    assert dates(before, "A") == dates(after, "A")
    assert row(before, "A")["results"]["people"][0]["work"] == "0.022727"  # 40 / (8 x 220)
    assert row(after, "A")["results"]["people"][0]["work"] == "0.02"  # 40 / (8 x 250)
