"""Every ``calc/*`` fixture loads and schedules to the figures in its README (T03, #132)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from project_planner.engine.results import ScheduleResult
from project_planner.engine.schedule import schedule
from project_planner.planfiles.model import LoadedPlan

from .conftest import PLANS, load, write

pytestmark = pytest.mark.unit

D = Decimal

# node -> (start, finish, duration days, effort days, cost); None = not checked.
Row = tuple[str | None, str | None, str | None, str | None, str | None]

EXPECTED: dict[str, dict[str, Row]] = {
    "A01": {"T-EFFORT": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "5", "3600")},
    "A02": {
        "T-HALF": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "2.5", "2000"),
        "T-FULL": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "5", "4000"),
    },
    "A03": {
        "T-LONG": ("2026-10-05 09:00", "2026-10-09 17:00", None, None, "3200"),
        "T-SHORT": ("2026-10-05 09:00", "2026-10-07 17:00", None, None, "1200"),
    },
    "A04": {"T-FIVE": ("2026-10-05 09:00", "2026-10-12 17:00", "5", None, "4000")},
    "A05": {
        "P": ("2026-10-07 09:00", "2026-10-08 17:00", None, None, None),
        "S-FS-PLUS": ("2026-10-13 09:00", "2026-10-13 17:00", None, None, None),
        "S-FS-MINUS": ("2026-10-08 09:00", "2026-10-08 17:00", None, None, None),
        "S-SS-PLUS": ("2026-10-09 09:00", "2026-10-09 17:00", None, None, None),
        "S-SS-MINUS": ("2026-10-06 09:00", "2026-10-06 17:00", None, None, None),
        "S-FF-PLUS": ("2026-10-12 09:00", "2026-10-12 17:00", None, None, None),
        "S-FF-MINUS": ("2026-10-07 09:00", "2026-10-07 17:00", None, None, None),
        "S-SF-PLUS": ("2026-10-08 09:00", "2026-10-08 17:00", None, None, None),
        "S-SF-MINUS": ("2026-10-05 09:00", "2026-10-05 17:00", None, None, None),
        "S-SS-CLAMP": ("2026-10-05 09:00", "2026-10-05 17:00", None, None, None),
    },
    "A06": {"S": ("2026-10-08 09:00", "2026-10-08 17:00", None, None, None)},
    "A13": {"T-OK": ("2026-10-05 09:00", "2026-10-06 17:00", None, None, "1600")},
    "A16": {"T-WORK": ("2026-10-05 09:00", "2026-10-09 17:00", "5", None, "3600")},
    "A17": {
        "G1": ("2026-10-05 09:00", "2026-10-07 13:00", None, "3.25", "2200"),
        "T1": ("2026-10-05 09:00", "2026-10-06 17:00", None, "2", "1600"),
        "G11": ("2026-10-05 09:00", "2026-10-07 13:00", None, "1.25", "600"),
        "T2": ("2026-10-05 09:00", "2026-10-05 17:00", None, "1", "400"),
        "T3": ("2026-10-07 09:00", "2026-10-07 13:00", None, "0.25", "200"),
        "M1": (None, "2026-10-06 17:00", None, None, "0"),
        "G2": ("2026-10-06 09:00", "2026-10-08 17:00", None, "1.5", "600"),
        "T4": ("2026-10-06 09:00", "2026-10-08 17:00", None, "1.5", "600"),
    },
    "A18": {
        "T1": ("2026-10-05 09:00", "2026-10-09 17:00", None, None, "4000"),
        "T2": ("2026-10-12 09:00", "2026-10-13 17:00", None, None, "960"),
    },
    "A20": {"T1": ("2026-10-05 09:00", "2026-10-06 17:00", None, None, "1600")},
    "A21": {"T-WORK": ("2026-10-05 09:00", "2026-10-06 17:00", "2", None, "1440")},
    "A24": {
        "T-HOURS": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "5", "4000"),
        "T-DAYS": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "5", "4000"),
    },
    "A25": {"T1": ("2026-10-05 09:00", "2026-10-09 17:00", None, "5", "4000")},
    "A26": {"T1": ("2026-10-05 09:00", "2026-10-09 16:30", "5", None, "3750")},
    "A27": {"T1": ("2026-10-05 09:00", "2026-10-09 17:00", None, None, "4000")},
    "B09": {"T-CODE": ("2026-10-05 09:00", "2026-10-16 17:00", "10", "0", "0")},
    "defaults": {"T1": ("2026-10-05 09:00", "2026-10-05 17:00", None, None, "800")},
    "groups": {
        "G-OUTER": ("2026-10-05 09:00", "2026-10-13 17:00", "7", "11", "6800"),
        "G-A": ("2026-10-05 09:00", "2026-10-09 17:00", "5", "10", "6000"),
        "G-B": ("2026-10-12 09:00", "2026-10-13 17:00", "2", "1", "800"),
        "T3": ("2026-10-12 09:00", "2026-10-13 17:00", "2", "1", None),
        "M-DONE": (None, "2026-10-13 17:00", "0", None, None),
    },
    "start-saturday": {"T1": ("2026-10-05 09:00", "2026-10-05 17:00", None, None, None)},
    "team": {
        "T-BASE": ("2026-10-05 09:00", "2026-10-16 17:00", None, None, None),
        "T-PEAK": ("2026-10-12 09:00", "2026-10-14 17:00", None, None, None),
    },
    "team-needs": {
        "T-DESIGN": ("2026-10-05 09:00", "2026-10-09 17:00", None, None, None),
        "T-BUILD": ("2026-10-12 09:00", "2026-10-16 17:00", None, None, None),
    },
    "week-summary": {
        "T-WEEK": ("2026-10-05 09:00", "2026-10-09 17:00", None, "2.5", None),
        "T-MONDAY": ("2026-10-05 09:00", "2026-10-05 17:00", None, "0.8", None),
    },
}

# project finish (None: incomplete) and total cost (None: not checked)
TOTALS: dict[str, tuple[str | None, str | None]] = {
    "A05": ("2026-10-13 17:00", None),
    "A06": ("2026-10-08 17:00", None),
    "A13": (None, None),
    "A14": (None, None),
    "A16": ("2026-10-09 17:00", "3600"),
    "A17": ("2026-10-08 17:00", "2800"),
    "A18": ("2026-10-13 17:00", "4960"),
    "A03": ("2026-10-09 17:00", "4400"),
    "bad-entries": ("2026-10-07 17:00", "1760"),
    "renovation": ("2027-04-28 16:00", "12800"),
}


def _fmt(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%d %H:%M") if value is not None else None


def _check(result: ScheduleResult, rows: dict[str, Row]) -> None:
    for node, (start, finish, duration, effort, cost) in rows.items():
        r = result.nodes[node]
        assert r.scheduled, node
        if start is not None:
            assert _fmt(r.start) == start, node
        if finish is not None:
            assert _fmt(r.finish) == finish, node
        if duration is not None:
            assert r.duration_days == D(duration), node
        if effort is not None:
            assert r.effort_days == D(effort), node
        if cost is not None:
            assert r.cost == D(cost), node


def _scheduled(name: str) -> tuple[LoadedPlan, ScheduleResult]:
    folder = PLANS / name if (PLANS / name).exists() else PLANS / "calc" / name
    plan = load(folder)
    return plan, schedule(plan.project)


CALC = sorted(p.name for p in (PLANS / "calc").iterdir() if (p / "plan.yaml").exists())


def test_every_calc_fixture_is_covered() -> None:
    assert set(CALC) - {"A14"} == set(EXPECTED)


@pytest.mark.parametrize("name", CALC)
def test_calc_fixture_figures(name: str) -> None:
    plan, result = _scheduled(name)
    _check(result, EXPECTED.get(name, {}))
    if name not in ("A14", "A27"):
        assert plan.problems == ()


@pytest.mark.parametrize("name", sorted(TOTALS))
def test_project_totals(name: str) -> None:
    _, result = _scheduled(name)
    finish, cost = TOTALS[name]
    if finish is None:
        assert not result.complete
    else:
        assert _fmt(result.project_finish) == finish
    if cost is not None:
        assert result.total_cost == D(cost)
        assert result.cost_complete


def test_a01_contributions() -> None:
    _, result = _scheduled("A01")
    alice = result.assignments[("T-EFFORT", "P-ALICE")]
    bob = result.assignments[("T-EFFORT", "P-BOB")]
    assert (alice.assignment_hours, alice.cost) == (D(32), D(3200))
    assert (bob.assignment_hours, bob.cost) == (D(8), D(400))


def test_a13_gap_is_not_a_loader_problem() -> None:
    plan, result = _scheduled("A13")
    assert plan.problems == ()
    assert not result.nodes["T-NOBODY"].scheduled
    assert "TASK_NO_CAPACITY" in {i.code for i in result.issues}


def test_a20_missing_rate() -> None:
    plan, result = _scheduled("A20")
    assert plan.project.resource("P-BOB").hourly_rate is None
    assert not result.cost_complete and result.missing_rate_resources == ("P-BOB",)


def test_a24_entries_kept() -> None:
    plan, _ = _scheduled("A24")
    assert (plan.wbs["T-HOURS"].sizing_text, plan.wbs["T-DAYS"].sizing_text) == ("40h", "5d")
    assert str(plan.project.node("T-HOURS").sizing) == "40h"


def test_a25_a26_settings() -> None:
    plan, _ = _scheduled("A26")
    assert plan.project.calendar.working_days_per_year == 250
    assert {"calendar.working_weekdays", "calendar.workday_start"} <= plan.defaults_used
    assert "calendar.hours_per_day" not in plan.defaults_used
    assert "calendar.working_days_per_year" not in plan.defaults_used


def test_defaults_used() -> None:
    plan, _ = _scheduled("defaults")
    assert plan.defaults_used == {
        "project.currency",
        "project.cost_report_unit",
        "calendar.hours_per_day",
        "calendar.working_days_per_year",
        "calendar.working_weekdays",
        "calendar.workday_start",
    }


def test_start_saturday_is_engine_info() -> None:
    plan, result = _scheduled("start-saturday")
    assert plan.problems == ()
    assert "CAL_START_MOVED" in {i.code for i in result.issues}


def test_b09_need_then_people(tmp_path: Path) -> None:
    plan, result = _scheduled("B09")
    assert plan.project.assignments == () and len(plan.needs) == 1
    text = (PLANS / "calc" / "B09" / "plan.yaml").read_text(encoding="utf-8")
    text += (
        "    people:\n"
        "      - {person: P-DEV1, percent: 60}\n"
        "      - {person: P-DEV2, percent: 40}\n"
    )
    write(tmp_path, {"plan.yaml": text})
    plan = load(tmp_path)
    result = schedule(plan.project)
    assert plan.problems == ()
    assert result.nodes["T-CODE"].effort_days == 10
    assert result.total_cost == D("6560")
    assert len(plan.needs) == 1


def test_renovation_matches_its_readme() -> None:
    plan, result = _scheduled("renovation")
    assert plan.problems == ()
    rows: dict[str, Row] = {
        "T-REWIRE": ("2027-03-31 08:00", "2027-04-15 16:00", None, "12", "5280"),
        "T-PLUMB": ("2027-03-29 08:00", "2027-04-06 16:00", None, "6", "2400"),
        "T-PAINT": ("2027-04-22 08:00", "2027-04-27 16:00", "4", "6", "2000"),
        "T-INSPECT": ("2027-04-20 08:00", "2027-04-20 12:00", None, "0.5", "240"),
        "G-WORKS": ("2027-03-26 08:00", "2027-04-21 16:00", None, "21", "8760"),
    }
    _check(result, rows)
    assert result.effort_days == D("31.5")
