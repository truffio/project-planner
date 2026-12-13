"""The driving chain against chains computed by hand (M06 #328, TO #269).

Every expected date below is worked out by hand on the plan's calendar (Mon-Fri, 8 h from 08:00,
start Mon 2027-03-01; working day k covers axis minutes [480k, 480k + 480)), not read from the
engine. Each case checks the answer of ``explain_date`` on the snapshot and, for tasks, that the
engine-level network (``engine.driving.network_from_schedule``) gives the same chain.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from project_planner.engine.driving import Driver, Link, Network, Timing, network_from_schedule
from project_planner.engine.model import DependencyType
from project_planner.engine.schedule import schedule
from project_planner.planfiles.loader import load_folder
from project_planner.queries import answer, explain_date

TYPES_PLAN = """\
format: "0.2"
project: {id: DRV, name: Driving, start: 2027-03-01}
calendar:
  hours_per_day: 8
  working_days_per_year: 220
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:00"
  holidays:
    - {date: 2027-03-09, name: Spring holiday}
wbs:
  - {id: T-A, name: Base, duration: 2d}
  - {id: T-X, name: Other base, duration: 2d}
  - {id: T-B, name: Week, duration: 5d}
  - id: G-TYPES
    name: Types
    items:
      - {id: T-FS, name: FS plus lag, duration: 1d, after: [{item: T-A, lag: 1d}]}
      - {id: T-SS, name: SS plus lag, duration: 3d, after: [{item: T-A, type: SS, lag: 1d}]}
      - {id: T-FF, name: FF plus lag, duration: 1d, after: [{item: T-A, type: FF, lag: 2d}]}
      - {id: T-SF, name: SF plus lag, duration: 2d, after: [{item: T-A, type: SF, lag: 3d}]}
      - {id: T-LEAD, name: FS lead, duration: 1d, after: [{item: T-A, lag: -1d}]}
      - {id: T-CLAMP, name: SS lead before the start, duration: 1d,
         after: [{item: T-A, type: SS, lag: -2d}]}
      - {id: T-HOURS, name: Hours, duration: 4h, after: [{item: T-A, lag: 4h}]}
  - id: G-CAL
    name: Calendar
    items:
      - {id: T-WEEK, name: After the weekend, duration: 1d, after: [T-B]}
      - {id: T-HOL, name: After the holiday, duration: 1d, after: [T-WEEK]}
  - id: G-TIES
    name: Ties
    items:
      - {id: T-TIE, name: Two equal predecessors, duration: 1d, after: [T-A, T-X]}
      - {id: T-ZERO, name: Starts with T-A, duration: 1d, after: [{item: T-A, type: SS}]}
  - {id: M-END, name: End, type: milestone, after: [T-HOL, T-FS]}
"""

SERIES_PLAN = {
    "plan.yaml": """\
format: "0.2"
project: {id: SER, name: Series, start: 2027-03-01}
calendar:
  hours_per_day: 8
  working_days_per_year: 220
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:00"
people:
  - {id: P-X, name: Xavi, hourly_rate: 50}
  - {id: P-Y, name: Yara, hourly_rate: 50}
wbs:
  - {id: T-PRE, name: Preparation, duration: 3d}
  - {id: T-LONG, name: Long task, duration: 15d}
  - {id: T-AFTER, name: After the fixed series, duration: 1d, after: [S-FIX]}
""",
    "sprints.yaml": """\
sprint_series:
  - id: S-FIX
    name: Fixed series
    sprint_length: 1w
    start: 2027-03-15
    tracks:
      - id: A
        name: Team A
        members:
          - {person: P-X, percent: 100}
  - id: S-DEP
    name: Pushed series
    sprint_length: 1w
    after:
      - T-PRE
      - {item: T-LONG, type: FF}
    tracks:
      - id: B
        name: Team B
        members:
          - {person: P-Y, percent: 100}
""",
    "backlog.yaml": """\
backlog:
  - {id: F-ONE, name: One, track: A, estimate: 3pd}
  - {id: F-TWO, name: Two, track: B, estimate: 3pd}
""",
}


@pytest.fixture
def types_snap(plan: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    return plan({"plan.yaml": TYPES_PLAN})


def _ids(answer_: dict[str, Any]) -> list[str]:
    return [e["id"] for e in answer_["chain"]]


def _links(answer_: dict[str, Any]) -> list[tuple[str, str | None] | None]:
    out: list[tuple[str, str | None] | None] = []
    for e in answer_["chain"][:-1]:
        link = e["link"]
        out.append((link["type"], link["lag"]) if link["kind"] == "dependency" else None)
    return out


# --------------------------------------------------------- dependency types and lags


@pytest.mark.parametrize(
    ("task", "start", "finish", "type_", "lag", "driven", "uses"),
    [
        # FS +1d: T-A ends at minute 960 (Tue 16:00); +480 -> 1440, Thu 08:00.
        ("T-FS", "2027-03-04T08:00", "2027-03-04T16:00", "FS", "1d", "start", "finish"),
        # SS +1d: T-A starts at 0; +480 -> Tue 08:00; 3 days -> Thu 16:00.
        ("T-SS", "2027-03-02T08:00", "2027-03-04T16:00", "SS", "1d", "start", "start"),
        # FF +2d: finish = 960 + 960 = 1920 (Thu 16:00); 1 day -> starts Thu 08:00.
        ("T-FF", "2027-03-04T08:00", "2027-03-04T16:00", "FF", "2d", "finish", "finish"),
        # SF +3d: finish = 0 + 1440 (Wed 16:00); 2 days -> starts Tue 08:00.
        ("T-SF", "2027-03-02T08:00", "2027-03-03T16:00", "SF", "3d", "finish", "start"),
        # FS -1d (a lead): 960 - 480 = 480, Tue 08:00, overlapping T-A by a day.
        ("T-LEAD", "2027-03-02T08:00", "2027-03-02T16:00", "FS", "-1d", "start", "finish"),
        # FS +4h: 960 + 240 = 1200, Wed 12:00; 4 hours -> Wed 16:00.
        ("T-HOURS", "2027-03-03T12:00", "2027-03-03T16:00", "FS", "4h", "start", "finish"),
    ],
)
def test_each_dependency_type_and_lag(
    types_snap: dict[str, Any],
    task: str,
    start: str,
    finish: str,
    type_: str,
    lag: str,
    driven: str,
    uses: str,
) -> None:
    for which, date in (("start", start), ("finish", finish)):
        a = explain_date(types_snap, task, which)
        assert a["ok"] and a["complete"] and a["date"] == date
        assert _ids(a) == ["T-A", task]
        first, last = a["chain"]
        assert first["starts_at"] == {"kind": "plan_start", "date": "2027-03-01T08:00"}
        assert (first["start"], first["finish"]) == ("2027-03-01T08:00", "2027-03-02T16:00")
        link = first["link"]
        assert link["kind"] == "dependency" and link["id"] == f"T-A->{task}"
        assert (link["type"], link["lag"], link["from"], link["sets"]) == (type_, lag, uses, driven)
        assert (last["start"], last["finish"], last["driven"]) == (start, finish, driven)
        assert last["link"] is None


def test_a_lead_before_the_plan_start_is_not_a_driver(types_snap: dict[str, Any]) -> None:
    # SS -2d asks for minute -960: the plan start (0) wins and drives alone.
    a = explain_date(types_snap, "T-CLAMP", "start")
    assert a["date"] == "2027-03-01T08:00"
    assert _ids(a) == ["T-CLAMP"]
    assert a["chain"][0]["starts_at"]["kind"] == "plan_start"
    assert "also" not in a["chain"][0]


def test_non_working_days_are_named_on_the_link(types_snap: dict[str, Any]) -> None:
    # T-B: 5 days, Mon 03-01 to Fri 03-05; T-WEEK Mon 03-08 (weekend skipped); T-HOL Wed 03-10
    # (the holiday Tue 03-09 skipped).
    a = explain_date(types_snap, "T-HOL", "finish")
    assert a["date"] == "2027-03-10T16:00"
    assert _ids(a) == ["T-B", "T-WEEK", "T-HOL"]
    week, hol = a["chain"][0]["link"], a["chain"][1]["link"]
    assert week["skipped"] == [{"start": "2027-03-06", "end": "2027-03-07", "kind": "weekend"}]
    assert hol["skipped"] == [
        {"start": "2027-03-09", "end": "2027-03-09", "kind": "holiday", "name": "Spring holiday"}
    ]
    assert a["chain"][1]["start"] == "2027-03-08T08:00"
    assert a["chain"][2]["start"] == "2027-03-10T08:00"


def test_ties_name_every_driver(types_snap: dict[str, Any]) -> None:
    # T-A and T-X both end Tue 16:00: both drive T-TIE (Wed 08:00); the first entered leads.
    a = explain_date(types_snap, "T-TIE", "start")
    assert a["date"] == "2027-03-03T08:00"
    assert _ids(a) == ["T-A", "T-TIE"]
    assert a["chain"][1]["also"] == [
        {"id": "T-X", "name": "Other base", "type": "FS", "lag": None, "sets": "start"}
    ]
    # SS without lag from a task at the plan start: the dependency leads, the plan start ties.
    z = explain_date(types_snap, "T-ZERO", "start")
    assert _ids(z) == ["T-A", "T-ZERO"]
    assert z["chain"][1]["also"] == [{"kind": "plan_start"}]


def test_plan_finish_ends_with_the_last_item(types_snap: dict[str, Any]) -> None:
    # M-END (Wed 03-10 16:00) and T-HOL end together; the milestone, after T-HOL, closes it.
    a = explain_date(types_snap)
    assert a["item"] is None and a["which"] == "finish"
    assert a["date"] == "2027-03-10T16:00" and a["complete"]
    assert _ids(a) == ["T-B", "T-WEEK", "T-HOL", "M-END"]
    assert _links(a) == [("FS", None)] * 3
    assert "ties" not in a  # T-HOL is on the chain


def test_group_dates_come_from_the_item_that_sets_them(types_snap: dict[str, Any]) -> None:
    # G-CAL ends with T-HOL. G-TYPES starts at 0 with T-CLAMP, its only item starting then.
    # G-TIES starts at 0 with T-ZERO, which follows T-A (SS).
    a = explain_date(types_snap, "G-CAL", "finish")
    assert _ids(a) == ["T-B", "T-WEEK", "T-HOL", "G-CAL"]
    assert a["chain"][-2]["link"] == {"kind": "within"}
    assert a["chain"][-1]["finish"] == "2027-03-10T16:00"
    s = explain_date(types_snap, "G-TYPES", "start")
    assert s["date"] == "2027-03-01T08:00"
    assert _ids(s) == ["T-CLAMP", "G-TYPES"]
    t = explain_date(types_snap, "G-TIES", "start")
    assert _ids(t) == ["T-A", "T-ZERO", "G-TIES"]


def test_the_engine_network_gives_the_same_chains(tmp_path: Path) -> None:
    (tmp_path / "plan.yaml").write_text(TYPES_PLAN, encoding="utf-8")
    from project_planner.snapshot import build_snapshot

    snap = build_snapshot(tmp_path)
    loaded = load_folder(tmp_path)
    net = network_from_schedule(loaded.project, schedule(loaded.project))
    for row in snap["rows"]:
        if row["kind"] not in ("task", "milestone"):
            continue
        steps = net.chain(row["id"], "finish")
        a = explain_date(snap, row["id"], "finish")
        assert [s.node for s in steps] == _ids(a), row["id"]


# ------------------------------------------------------------------ sprint series


@pytest.fixture
def series_snap(plan: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    return plan(SERIES_PLAN)


def test_a_fixed_start_and_the_sprints_drive_a_series(series_snap: dict[str, Any]) -> None:
    # S-FIX starts on its fixed date Mon 03-15, one weekly sprint to Fri 03-19; T-AFTER is FS.
    a = explain_date(series_snap, "T-AFTER")
    assert a["date"] == "2027-03-22T16:00"
    assert _ids(a) == ["S-FIX", "T-AFTER"]
    s = a["chain"][0]
    assert s["starts_at"] == {"kind": "fixed_start", "date": "2027-03-15T08:00"}
    assert s["through"] == "sprints"
    assert s["link"]["skipped"] == [{"start": "2027-03-20", "end": "2027-03-21", "kind": "weekend"}]


def test_a_series_start_and_finish_have_their_own_drivers(series_snap: dict[str, Any]) -> None:
    # S-DEP starts after T-PRE (Wed 03-03 16:00 -> Thu 03-04), its sprint ends Wed 03-10, but
    # FF from T-LONG (15 days, Fri 03-19) holds its finish.
    start = explain_date(series_snap, "S-DEP", "start")
    assert start["date"] == "2027-03-04T08:00"
    assert _ids(start) == ["T-PRE", "S-DEP"]
    assert start["chain"][-1]["driven"] == "start"
    finish = explain_date(series_snap, "S-DEP", "finish")
    assert finish["date"] == "2027-03-19T16:00"
    assert _ids(finish) == ["T-LONG", "S-DEP"]
    link = finish["chain"][0]["link"]
    assert (link["type"], link["from"], link["sets"]) == ("FF", "finish", "finish")
    assert finish["chain"][-1]["driven"] == "finish"
    assert "through" not in finish["chain"][-1]


def test_a_track_follows_its_series(series_snap: dict[str, Any]) -> None:
    a = explain_date(series_snap, "A", "finish")
    assert a["date"] == "2027-03-19T16:00"
    assert _ids(a) == ["S-FIX", "A"]
    assert a["chain"][0]["link"] == {"kind": "series"}
    assert a["chain"][1]["through"] == "sprints"


# ------------------------------------------------------------- the assistant fixture


CRITICAL = [
    "T-SURVEY",
    "T-DESIGN",
    "T-PERMIT-APP",
    "T-PERMIT-WAIT",
    "M-PERMIT",
    "T-DEMO",
    "T-REWIRE",
    "T-PLASTER",
    "T-PAINT",
    "T-INSTALL",
    "T-CLEAN",
    "M-HANDOVER",
]


def test_fixture_critical_chain(assistant_snapshot: dict[str, Any]) -> None:
    """TO #269: the chain computed by hand in the fixture README, all FS without lag."""
    a = answer("explain_date", assistant_snapshot, {})
    assert a["ok"] and a["date"] == "2027-05-05T16:00" and a["complete"]
    assert _ids(a) == CRITICAL
    assert _links(a) == [("FS", None)] * (len(CRITICAL) - 1)
    assert a["chain"][0]["starts_at"]["kind"] == "plan_start"
    demo = a["chain"][CRITICAL.index("T-DEMO")]
    assert {"start": "2027-04-05", "end": "2027-04-05", "kind": "holiday",
            "name": "Easter Monday"} in demo["link"]["skipped"]  # fmt: skip


def test_fixture_lag_and_ss_links(assistant_snapshot: dict[str, Any]) -> None:
    plumb = explain_date(assistant_snapshot, "T-PLUMB", "start")
    assert plumb["date"] == "2027-04-01T08:00"
    assert _ids(plumb)[-2:] == ["T-DEMO", "T-PLUMB"]
    assert _links(plumb)[-1] == ("SS", "1d")
    inspect = explain_date(assistant_snapshot, "T-INSPECT", "start")
    assert inspect["date"] == "2027-04-23T08:00"
    assert _ids(inspect)[-2:] == ["T-REWIRE", "T-INSPECT"]
    assert _links(inspect)[-1] == ("FS", "2d")
    jobs = explain_date(assistant_snapshot, "S-JOBS", "finish")
    assert jobs["date"] == "2027-04-19T16:00"
    assert _ids(jobs)[-2:] == ["T-DEMO", "S-JOBS"]
    assert jobs["chain"][-1]["through"] == "sprints"


def test_slack_does_not_appear_on_the_chain(assistant_snapshot: dict[str, Any]) -> None:
    # T-PLUMB (ends 04-09) has slack before T-PLASTER (waits for T-REWIRE, 04-20).
    a = explain_date(assistant_snapshot, "T-PLASTER", "start")
    assert "T-PLUMB" not in _ids(a)
    assert "also" not in a["chain"][-1]


def test_lengthening_the_chain_moves_the_end(assistant_copy: Path) -> None:
    """TO #269 steps 2: +2d on T-REWIRE moves the end to Fri 05-07; +1d on T-PLUMB does not."""
    from project_planner.snapshot import build_snapshot

    works = assistant_copy / "wbs" / "20-works.yaml"
    text = works.read_text(encoding="utf-8")
    works.write_text(text.replace("effort: 12d", "effort: 14d"), encoding="utf-8")
    snap = build_snapshot(assistant_copy)
    a = explain_date(snap)
    assert a["date"] == "2027-05-07T16:00"
    assert _ids(a) == CRITICAL
    works.write_text(text.replace("effort: 6d", "effort: 7d"), encoding="utf-8")
    snap = build_snapshot(assistant_copy)
    assert explain_date(snap)["date"] == "2027-05-05T16:00"


# ----------------------------------------------------------------- incomplete dates


def test_an_unscheduled_item_says_what_is_missing(assistant_copy: Path) -> None:
    from project_planner.snapshot import build_snapshot

    finishing = assistant_copy / "wbs" / "30-finishing.yaml"
    text = finishing.read_text(encoding="utf-8")
    text = text.replace("    effort: 6d\n", "", 1)
    text = text.replace("      effort: {kind: owner, by: owner, date: 2026-12-04}\n", "", 1)
    finishing.write_text(text, encoding="utf-8")
    snap = build_snapshot(assistant_copy)
    a = explain_date(snap, "M-HANDOVER")
    assert a["ok"] and a["date"] is None and a["chain"] == [] and not a["complete"]
    assert [m["id"] for m in a["missing"]] == ["T-PAINT"]
    assert a["missing"][0]["missing"] == ["sizing"]
    plan_end = explain_date(snap)
    assert not plan_end["complete"]
    assert [m["id"] for m in plan_end["missing"]] == ["T-PAINT"]


def test_refusals(assistant_snapshot: dict[str, Any]) -> None:
    assert answer("explain_date", assistant_snapshot, {"id": "T-NONE"})["refused"]["code"] == (
        "NOT_FOUND"
    )
    for args in ({"id": "P-ANA"}, {"id": "REQ-001"}, {"which": "middle"}):
        assert answer("explain_date", assistant_snapshot, args)["refused"]["code"] == (
            "INVALID_VALUE"
        )


# ------------------------------------------------------------- the network itself


def _net(timings: list[Timing], links: list[Link]) -> Network:
    return Network({t.id: t for t in timings}, links)


def test_network_drivers_directly() -> None:
    fs = Link("A->C", "A", "C", DependencyType.FS, 60)
    ff = Link("B->C", "B", "C", DependencyType.FF, 0)
    net = _net([Timing("A", 0, 100), Timing("B", 0, 260), Timing("C", 160, 260)], [fs, ff])
    # FS: 100 + 60 = 160 = C's start; FF: 260 = C's finish. Both drive (a tie).
    assert net.drivers("C") == (
        Driver("dependency", "start", 160, fs),
        Driver("dependency", "finish", 260, ff),
    )
    steps = net.chain("C")
    assert [s.node for s in steps] == ["A", "C"]
    assert steps[0].driver == Driver("plan_start", "start", 0)
    assert steps[1].ties == (Driver("dependency", "finish", 260, ff),)


def test_network_elastic_node_and_unexplained_date() -> None:
    link = Link("A->S", "A", "S", DependencyType.FS, 0)
    net = _net(
        [
            Timing("A", 0, 100),
            Timing("S", 100, 500, elastic=True, own_finish=500),
            Timing("L", 300, 400),
        ],  # fmt: skip
        [link],
    )
    steps = net.chain("S", "finish")
    assert [(s.node, s.date, s.driver.kind if s.driver else None) for s in steps] == [
        ("A", "start", "plan_start"),
        ("S", "start", "dependency"),
        ("S", "finish", "own_work"),
    ]
    # L starts at 300 with nothing to explain it (as after a leveling delay).
    (only,) = net.chain("L")
    assert only.driver is None
