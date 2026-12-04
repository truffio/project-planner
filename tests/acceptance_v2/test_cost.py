"""Estimate labour cost per task, group and project (feature #19): TO #82, #83, #84, #85."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from .helpers import (
    D,
    build,
    calculated,
    check,
    codes,
    copy_fixture,
    dates,
    edit_text,
    oct26,
    person,
    row,
    write_plan,
)


def _cost(snap: dict, task: str) -> str | None:
    return row(snap, task)["results"]["cost"]


def _by_person(snap: dict, task: str) -> dict[str, dict]:
    return {p["person"]: p for p in row(snap, task)["results"]["people"]}


def test_A16_A17_A21(tmp_path: Path) -> None:
    """TO #82: costs follow each person's own hours and rate; groups and the project are the sum
    of their leaf tasks; milestones cost nothing; amounts to 2 decimals, totals from unrounded
    contributions."""
    # A16: 40 h effort, Alice 80% at 100/h and Bob 20% at 50/h: 3,200 + 400 = 3,600.
    a16 = build("calc/A16")
    parts = _by_person(a16, "T-WORK")
    assert (parts["P-ALICE"]["cost"], parts["P-BOB"]["cost"]) == ("3200", "400")
    assert (parts["P-ALICE"]["work"], parts["P-BOB"]["work"]) == ("4", "1")  # person-days
    assert _cost(a16, "T-WORK") == "3600" and a16["totals"]["cost"] == "3600"
    assert dates(a16, "T-WORK") == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert a16["project"]["settings"]["currency"]["value"] == "USD"
    # Not the average rate: 40 h x 75 would be 3,000.
    assert a16["totals"]["cost_complete"] is True and a16["problems"] == []

    # A21: a 16 h duration task, Alice 75% at 100/h and Bob 25% at 60/h: 1,200 + 240 = 1,440.
    a21 = build("calc/A21")
    parts = _by_person(a21, "T-WORK")
    assert (parts["P-ALICE"]["cost"], parts["P-BOB"]["cost"]) == ("1200", "240")
    assert (parts["P-ALICE"]["work"], parts["P-BOB"]["work"]) == ("1.5", "0.5")
    assert _cost(a21, "T-WORK") == "1440" and row(a21, "T-WORK")["results"]["effort_days"] == "2"
    assert row(a21, "T-WORK")["results"]["duration_days"] == "2"
    assert dates(a21, "T-WORK") == (oct26(5, "09:00"), oct26(6, "17:00"))

    # A17: group and project costs equal the sum of the leaf tasks, milestones cost nothing.
    a17 = build("calc/A17")
    expected = {
        "T1": "1600",
        "T2": "400",
        "T3": "200",
        "T4": "600",
        "M1": "0",
        "G11": "600",
        "G1": "2200",
        "G2": "600",
    }
    for node, cost in expected.items():
        assert _cost(a17, node) == cost, node
    leaves = sum(D(_cost(a17, t)) for t in ("T1", "T2", "T3", "T4", "M1"))
    assert leaves == D(a17["totals"]["cost"]) == D(2800)
    assert D(_cost(a17, "G1")) == sum(D(_cost(a17, t)) for t in ("T1", "T2", "T3"))  # G11 once
    assert D(_cost(a17, "G1")) + D(_cost(a17, "G2")) == D(2800)
    assert row(a17, "G1")["results"]["effort_days"] == "3.25"
    assert row(a17, "M1")["results"]["cost"] == "0" and "people" not in row(a17, "M1")["results"]
    assert a17["totals"]["effort_days"] == "4.75"

    # Rounding: amounts to 2 decimals (half-even), totals from the unrounded contributions.
    # Each 1 h task costs 10.005, which shows as 10.00; two of them cost 20.01, not 20.00.
    folder = write_plan(
        tmp_path / "rounding",
        [
            {"id": "T-A", "name": "A", "duration": "1h", "people": ["P1"]},
            {"id": "T-B", "name": "B", "duration": "1h", "people": ["P1"], "after": ["T-A"]},
            {"id": "T-C", "name": "C", "duration": "1h", "people": ["P1"], "after": ["T-B"]},
        ],
        people=[{"id": "P1", "name": "Pat", "hourly_rate": 10.005}],
    )
    rounded = build(folder)
    for t in ("T-A", "T-B", "T-C"):
        cost = _cost(rounded, t)
        assert cost == "10"  # 10.005 to two decimals, half to even
        assert len(cost.partition(".")[2]) <= 2
    assert rounded["totals"]["cost"] == "30.02"  # 30.015 unrounded: not the sum of the 3 x 10.00
    assert rounded["totals"]["cost"] != str(
        sum(D(_cost(rounded, t)) for t in ("T-A", "T-B", "T-C"))
    )


def test_A18_rate_change(tmp_path: Path) -> None:
    """TO #83: raising one person's rate changes the affected costs and totals; no start or
    finish moves."""
    before = build("calc/A18")
    assert (_cost(before, "T1"), _cost(before, "T2"), before["totals"]["cost"]) == (
        "4000",
        "960",
        "4960",
    )
    folder = copy_fixture("calc/A18", tmp_path)
    edit_text(folder, "plan.yaml", "hourly_rate: 100", "hourly_rate: 120")
    after = build(folder)
    assert (_cost(after, "T1"), _cost(after, "T2"), after["totals"]["cost"]) == (
        "4800",
        "960",
        "5760",
    )
    assert (
        person(after, "P-ALICE")["hourly_rate"] == "120"
        and person(after, "P-ALICE")["rate"] == "960"
    )
    # Dates and durations are untouched, row by row, and so is everything else that is not cost.
    for b, a in zip(before["rows"], after["rows"], strict=True):
        assert (
            a["id"],
            a["results"]["start"],
            a["results"]["finish"],
            a["results"]["duration_days"],
        ) == (b["id"], b["results"]["start"], b["results"]["finish"], b["results"]["duration_days"])
        assert a["results"]["effort_days"] == b["results"]["effort_days"]
    assert after["totals"]["finish"] == before["totals"]["finish"] == oct26(13, "17:00")
    assert after["totals"]["start"] == before["totals"]["start"]
    assert after["totals"]["working_span_days"] == before["totals"]["working_span_days"]
    assert after["loading"] == before["loading"] and after["calendar"] == before["calendar"]


def test_A20_missing_and_zero_rate(tmp_path: Path) -> None:
    """TO #84: a person with no rate makes the project total incomplete, naming the missing rate;
    a rate of 0 gives zero cost and no warning."""
    snap = build("calc/A20")
    assert _cost(snap, "T1") == "1600"
    t2 = row(snap, "T2")
    assert t2["results"]["cost"] is None and t2["results"]["cost_complete"] is False
    assert t2["results"]["people"] == [{"person": "P-BOB", "work": "1", "cost": None}]
    assert codes(t2["flags"]) == ["incomplete"]  # on the task: its cost is incomplete, and why
    assert "no hourly rate for Bob" in t2["flags"][0]["text"]
    t = snap["totals"]
    assert t["cost_complete"] is False and t["missing_rates"] == ["P-BOB"]
    assert t["cost"] == "1600"  # the known part, marked incomplete
    assert t["finish_complete"] is True and t["finish"] == oct26(6, "17:00")  # dates are complete
    bob = person(snap, "P-BOB")
    assert bob["hourly_rate"] is None and bob["rate"] is None
    assert codes(bob["flags"]) == ["missing_rate"] and "Bob" in bob["flags"][0]["text"]
    assert [(g["item"], g["item_kind"], codes(g["missing"])) for g in snap["gaps"]] == [
        ("P-BOB", "person", ["missing_rate"])
    ]
    assert snap["meta"]["state"] == "incomplete" and snap["problems"] == []

    # Variant: a rate of 0 is a rate. Zero cost, complete, no warning.
    zero = copy_fixture("calc/A20", tmp_path)
    edit_text(zero, "plan.yaml", "{id: P-BOB, name: Bob}", "{id: P-BOB, name: Bob, hourly_rate: 0}")
    z = build(zero)
    assert _cost(z, "T2") == "0" and row(z, "T2")["results"]["cost_complete"] is True
    assert "flags" not in row(z, "T2") and "flags" not in person(z, "P-BOB")
    assert z["totals"]["cost"] == "1600" and z["totals"]["cost_complete"] is True
    assert z["totals"]["missing_rates"] == [] and z["gaps"] == []
    assert z["meta"]["state"] == "ready" and check(zero) == []


@pytest.mark.parametrize(
    ("unit", "work", "rate", "total_work"),
    [
        ("person_days", "5", "800", "5"),
        ("person_hours", "40", "100", "40"),
        ("person_years", "0.022727", "176000", "0.022727"),  # 5 / 220, six decimals
    ],
)
def test_A25_report_unit(unit: str, work: str, rate: str, total_work: str, tmp_path: Path) -> None:
    """TO #85: switching the unit changes the work quantities and rates shown, while every cost
    amount and date stays the same."""
    base = build("calc/A25")  # written as person_days
    folder = copy_fixture("calc/A25", tmp_path)
    edit_text(folder, "plan.yaml", "cost_report_unit: person_days", f"cost_report_unit: {unit}")
    snap = build(folder)
    assert snap["project"]["settings"]["cost_report_unit"]["value"] == unit
    part = row(snap, "T1")["results"]["people"][0]
    assert part["work"] == work
    assert (
        person(snap, "P-ALICE")["rate"] == rate and person(snap, "P-ALICE")["hourly_rate"] == "100"
    )
    assert snap["totals"]["work"] == total_work
    # Cost amounts and dates are identical in every unit.
    assert (
        part["cost"] == "4000" and _cost(snap, "T1") == "4000" and snap["totals"]["cost"] == "4000"
    )
    assert dates(snap, "T1") == dates(base, "T1") == (oct26(5, "09:00"), oct26(9, "17:00"))
    assert row(snap, "T1")["results"]["effort_days"] == "5"  # effort stays in person-days
    assert snap["totals"]["effort_days"] == "5" and snap["problems"] == []

    # Nothing else moved: compare with the person-day plan after removing the unit-bound figures.
    def neutral(s: dict) -> dict:
        data = calculated(s)
        data["project"]["settings"]["cost_report_unit"] = None
        data["totals"]["work"] = None
        for p in data["people"]:
            p["rate"] = None
        for r in data["rows"]:
            for x in r["results"].get("people", []):
                x["work"] = None
        return data

    assert neutral(snap) == neutral(base)
    # Money is never in the unit: work x rate gives the same amount, to the precision shown.
    assert abs(Decimal(part["work"]) * Decimal(person(snap, "P-ALICE")["rate"]) - 4000) < Decimal(
        "0.1"
    )
