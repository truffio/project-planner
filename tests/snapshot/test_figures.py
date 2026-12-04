"""Calculation scenarios through the whole builder: the figures of the fixture READMEs.

Loading summaries, FTE, the needs part, gaps, incomplete markers, cost roll-up and
report unit, flags, as the viewer receives them.
"""

from __future__ import annotations

import shutil
from decimal import Decimal
from pathlib import Path

from .conftest import PLANS, build, codes, daily, person_loading, row, schema_errors


def _copy(name: str, tmp_path: Path) -> Path:
    dst = tmp_path / name.replace("/", "_")
    shutil.copytree(PLANS / name, dst)
    return dst


def _edit(folder: Path, old: str, new: str, file: str = "plan.yaml") -> None:
    path = folder / file
    text = path.read_text(encoding="utf-8")
    assert old in text, (old, text)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# ------------------------------------------------------------------- sizing (#63)


def test_a01_effort_shared() -> None:
    s = build("calc/A01")
    r = row(s, "T-EFFORT")
    assert r["inputs"]["sizing"]["qty"] == {"value": "40", "unit": "h"}
    assert r["results"]["start"] == "2026-10-05T09:00"
    assert r["results"]["finish"] == "2026-10-09T17:00"
    assert r["results"]["duration_days"] == "5"
    assert r["results"]["people"] == [
        {"person": "P-ALICE", "work": "4", "cost": "3200"},
        {"person": "P-BOB", "work": "1", "cost": "400"},
    ]
    assert r["results"]["cost"] == "3600"


def test_a02_duration_fixed(tmp_path: Path) -> None:
    s = build("calc/A02")
    half = row(s, "T-HALF")["results"]
    assert (half["duration_days"], half["effort_days"], half["cost"]) == ("5", "2.5", "2000")
    folder = _copy("calc/A02", tmp_path)
    _edit(folder, "percent: 50", "percent: 100")
    after = row(build(folder), "T-HALF")["results"]
    assert (after["start"], after["finish"]) == (half["start"], half["finish"])
    assert (after["effort_days"], after["cost"]) == ("5", "4000")


def test_a24_units_kept() -> None:
    s = build("calc/A24")
    h, d = row(s, "T-HOURS"), row(s, "T-DAYS")
    assert h["inputs"]["sizing"]["qty"] == {"value": "40", "unit": "h"}
    assert d["inputs"]["sizing"]["qty"] == {"value": "5", "unit": "d"}
    for key in ("start", "finish", "duration_days", "effort_days", "cost"):
        assert h["results"][key] == d["results"][key]


# ---------------------------------------------------------------- gaps (#65, #68, #69)


def test_a13_effort_without_people() -> None:
    s = build("calc/A13")
    r = row(s, "T-NOBODY")
    assert r["results"]["start"] is None and r["results"]["finish"] is None
    assert r["results"]["status"] == "unschedulable"
    assert "people missing" in r["results"]["reason"]
    assert codes(r["flags"]) == ["missing_people"]
    assert s["totals"]["finish_complete"] is False
    assert s["totals"]["cost_complete"] is False
    assert s["meta"]["state"] == "incomplete"
    assert s["problems"] == []


def test_gaps_listed_and_nothing_invented(tmp_path: Path) -> None:
    s = build("gaps")
    gaps = {g["item"]: (g["item_kind"], codes(g["missing"])) for g in s["gaps"]}
    assert gaps == {
        "T-ORDER": ("row", ["missing_sizing"]),
        "T-FIT": ("row", ["missing_people"]),
        "P-NORATE": ("person", ["missing_rate"]),
    }
    assert s["totals"]["counts"]["gaps"] == 3
    assert s["totals"]["missing_rates"] == ["P-NORATE"]
    # Nothing invented: no sizing, no people, no rate, no cost made up.
    order = row(s, "T-ORDER")
    assert order["inputs"]["sizing"] is None and "assignments" not in order["inputs"]
    assert order["results"]["duration_days"] is None and order["results"]["cost"] is None
    fit = row(s, "T-FIT")
    assert "assignments" not in fit["inputs"] and fit["results"]["start"] is None
    norate = [p for p in s["people"] if p["id"] == "P-NORATE"][0]
    assert norate["hourly_rate"] is None and norate["rate"] is None
    tile = row(s, "T-TILE")["results"]
    assert tile["start"] == "2026-10-06T09:00" and tile["finish"] == "2026-10-07T17:00"
    assert tile["cost"] is None and tile["cost_complete"] is False
    assert tile["people"][0]["cost"] is None
    assert row(s, "T-MEASURE")["results"]["cost"] == "480"
    # Partial plan never looks complete.
    t = s["totals"]
    assert s["meta"]["state"] == "incomplete"
    assert not t["finish_complete"] and not t["cost_complete"] and not t["effort_complete"]
    group = row(s, "G-KITCHEN")
    assert "incomplete" in codes(group["flags"]) and not group["results"]["cost_complete"]
    assert s["problems"] == []


def test_filling_the_gaps_removes_every_incomplete_marker(tmp_path: Path) -> None:
    folder = _copy("gaps", tmp_path)
    _edit(folder, "role: Tiler}", "role: Tiler, hourly_rate: 30}")
    s = build(folder)
    # Two gaps remain; fill them by sizing T-ORDER and staffing T-FIT.
    assert {g["item"] for g in s["gaps"]} == {"T-ORDER", "T-FIT"}
    import yaml

    data = yaml.safe_load((folder / "plan.yaml").read_text(encoding="utf-8"))

    def fix(items: list[dict[str, object]]) -> None:
        for item in items:
            if item.get("id") == "T-ORDER":
                item["duration"] = "1d"
            if item.get("id") == "T-FIT":
                item["people"] = ["P-NORATE"]
            fix(item.get("items", []))  # type: ignore[arg-type]

    fix(data["wbs"])
    (folder / "plan.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    s = build(folder)
    assert s["gaps"] == [] and s["problems"] == []
    assert s["meta"]["state"] == "ready"
    t = s["totals"]
    assert t["finish_complete"] and t["cost_complete"] and t["effort_complete"]
    assert all("incomplete" not in codes(r.get("flags")) for r in s["rows"])
    assert all(r["results"]["cost_complete"] for r in s["rows"])


def test_structure_only_plan() -> None:
    s = build("structure-only")
    assert [r["wbs"] for r in s["rows"]] == [
        "1",
        "1.1",
        "1.2",
        "1.3",
        "2",
        "2.1",
        "2.1.1",
        "2.1.2",
        "2.2",
        "2.2.1",
        "2.2.2",
        "3",
    ]
    tasks = [r for r in s["rows"] if r["kind"] == "task"]
    assert len(tasks) == 6
    assert all(codes(r["flags"]) == ["missing_sizing"] for r in tasks)
    assert all("flags" not in r for r in s["rows"] if r["kind"] == "milestone")
    assert s["problems"] == [] and s["meta"]["state"] == "incomplete"
    brief = row(s, "T-BRIEF")
    assert brief["objective"] and brief["description"]


# ------------------------------------------------------------- not used (D35, #67)


def test_bad_entries_two_problems() -> None:
    s = build("bad-entries")
    probs = [(p["line"], p["item"], p["field"], p["code"], p["fallback"]) for p in s["problems"]]
    assert probs == [
        (6, None, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE", "default_used"),
        (22, "T-INSULATE", "after", "UNKNOWN_REF", "left_out"),
    ]
    assert s["problems"][0]["fallback_text"] == "default of 8 h used until fixed"
    assert s["problems"][1]["fallback_text"] == "dependency left out"
    assert s["totals"]["counts"]["not_shown"] == 2
    assert s["meta"]["state"] == "incomplete"
    assert s["totals"]["cost"] == "1760"
    hpd = s["project"]["settings"]["hours_per_day"]  # type: ignore[index]
    assert hpd == {"value": "8", "default": True, "file": "plan.yaml"}
    assert "not_used" in codes(row(s, "T-INSULATE").get("flags"))


def test_four_problems_each_listed_once() -> None:
    s = build("four-problems")
    assert [p["code"] for p in s["problems"]] == [
        "DUPLICATE_ID",
        "UNKNOWN_REF",
        "NEGATIVE_VALUE",
        "BAD_UNIT",
    ]
    assert s["problems"][2]["value"] == "-2d"
    floor = row(s, "T-FLOOR")
    # Written but unusable sizing: explained by the problem, not counted as a gap.
    assert codes(floor["flags"]) == ["not_used"]
    assert "sizing could not be used" in floor["results"]["reason"]
    assert s["gaps"] == []


def test_a14_loop_explained() -> None:
    s = build("calc/A14")
    for task in ("L1", "L2", "L3"):
        r = row(s, task)
        assert r["results"]["start"] is None
        assert "cycle" in codes(r["flags"])
        assert "missing_sizing" not in codes(r["flags"])
        assert "loop" in r["results"]["reason"]
    assert [p["code"] for p in s["problems"]] == ["DEP_SELF", "UNKNOWN_REF", "DEP_CYCLE"]
    assert s["totals"]["finish_complete"] is False
    assert row(s, "T-OK")["results"]["start"] == "2026-10-05T09:00"


def test_a27_impossible_calendar() -> None:
    s = build("calc/A27")
    assert {p["field"] for p in s["problems"]} == {"hours_per_day", "working_weekdays"}
    assert all(p["fallback"] == "default_used" for p in s["problems"])
    settings = s["project"]["settings"]  # type: ignore[index]
    assert settings["hours_per_day"]["default"] and settings["working_weekdays"]["default"]
    assert row(s, "T1")["results"]["finish"] == "2026-10-09T17:00"
    assert row(s, "T1")["results"]["cost"] == "4000"


# ------------------------------------------------------------- groups and deps


def test_groups_rollups() -> None:
    s = build("calc/groups")
    ga = row(s, "G-A")["results"]
    assert (ga["duration_days"], ga["effort_days"], ga["cost"]) == ("5", "10", "6000")
    outer = row(s, "G-OUTER")["results"]
    assert (outer["start"], outer["finish"]) == ("2026-10-05T09:00", "2026-10-13T17:00")
    assert (outer["duration_days"], outer["effort_days"], outer["cost"]) == ("7", "11", "6800")
    m = row(s, "M-DONE")
    assert m["results"]["duration_days"] == "0" and m["results"]["start"] == m["results"]["finish"]
    assert all("M-DONE" not in p["tasks"] for p in s["loading"]["people"])


def test_a05_a06_dependency_types() -> None:
    s = build("calc/A05")
    expected = {
        "S-FS-PLUS": "2026-10-13T09:00",
        "S-FS-MINUS": "2026-10-08T09:00",
        "S-SS-PLUS": "2026-10-09T09:00",
        "S-SS-MINUS": "2026-10-06T09:00",
        "S-FF-PLUS": "2026-10-12T09:00",
        "S-FF-MINUS": "2026-10-07T09:00",
        "S-SF-PLUS": "2026-10-08T09:00",
        "S-SF-MINUS": "2026-10-05T09:00",
        "S-SS-CLAMP": "2026-10-05T09:00",
    }
    assert {k: row(s, k)["results"]["start"] for k in expected} == expected
    lags = {d["succ"]: d.get("lag_days") for d in s["dependencies"] if d["pred"] == "P"}
    assert lags["S-FS-MINUS"] == "-1" and lags["S-FS-PLUS"] == "2"
    assert s["totals"]["finish"] == "2026-10-13T17:00"
    s6 = build("calc/A06")
    assert row(s6, "S")["results"]["start"] == "2026-10-08T09:00"


# --------------------------------------------------------------- calendar (#72, #74)


def test_calendar_defaults_marked() -> None:
    s = build("calc/defaults")
    settings = s["project"]["settings"]  # type: ignore[index]
    assert settings["hours_per_day"] == {"value": "8", "default": True, "file": "plan.yaml"}
    assert settings["working_weekdays"]["value"] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert settings["workday_start"]["value"] == "09:00" and settings["workday_start"]["default"]
    assert settings["working_days_per_year"] == {"value": 220, "default": True, "file": "plan.yaml"}
    assert settings["currency"] == {"value": "USD", "default": True, "file": "plan.yaml"}
    assert settings["cost_report_unit"]["default"] and not settings["start"]["default"]
    assert row(s, "T1")["results"]["finish"] == "2026-10-05T17:00"


def test_a04_holiday() -> None:
    s = build("calc/A04")
    r = row(s, "T-FIVE")["results"]
    assert r["finish"] == "2026-10-12T17:00"
    assert (r["duration_days"], r["calendar_days"], r["cost"]) == ("5", "8", "4000")
    alice = person_loading(s, "P-ALICE")
    assert daily(s, alice["avg"], "2026-10-08") is None  # holiday: no capacity
    assert [daily(s, alice["avg"], d) for d in ("2026-10-05", "2026-10-09", "2026-10-12")] == [
        "100",
        "100",
        "100",
    ]
    assert any(
        n["kind"] == "holiday" and n["start"] == "2026-10-08" for n in s["calendar"]["non_working"]
    )


def test_a26_short_days() -> None:
    s = build("calc/A26")
    r = row(s, "T1")
    assert r["results"]["finish"] == "2026-10-09T16:30"
    assert r["results"]["cost"] == "3750"
    settings = s["project"]["settings"]  # type: ignore[index]
    assert settings["hours_per_day"] == {"value": "7.5", "default": False, "file": "plan.yaml"}
    assert not settings["working_days_per_year"]["default"]
    assert settings["working_weekdays"]["default"]


def test_start_on_saturday() -> None:
    s = build("calc/start-saturday")
    assert row(s, "T1")["results"]["start"] == "2026-10-05T09:00"
    project = s["project"]
    assert project is not None
    assert project["schedule_start"] == "2026-10-05T09:00"
    assert project["start_note"] and "2026-10-03" in project["start_note"]
    assert "2026-10-05" in project["start_note"]
    assert s["meta"]["state"] == "ready"


# ------------------------------------------------------------------ loading (#77–#81)


def test_a03_overload_at_true_value() -> None:
    s = build("calc/A03")
    alice = person_loading(s, "P-ALICE")
    assert alice["overloaded"] and alice["peak_percent"] == "130"
    assert [daily(s, alice["avg"], d) for d in ("2026-10-05", "2026-10-07", "2026-10-08")] == [
        "130",
        "130",
        "80",
    ]
    assert daily(s, alice["avg"], "2026-10-10") is None  # weekend
    assert "peak" not in alice
    [over] = alice["overloads"]
    assert (over["start"], over["finish"], over["peak"]) == (
        "2026-10-05T09:00",
        "2026-10-07T17:00",
        "130",
    )
    assert [(t["task"], t["percent"]) for t in over["tasks"]] == [
        ("T-LONG", "80"),
        ("T-SHORT", "50"),
    ]
    assert row(s, "T-LONG")["results"]["finish"] == "2026-10-09T17:00"  # not levelled
    assert "overload" in codes(row(s, "T-SHORT")["flags"])
    person = [p for p in s["people"] if p["id"] == "P-ALICE"][0]
    assert codes(person["flags"]) == ["overload"]
    assert s["problems"] == []


def test_week_summary_inputs() -> None:
    """The viewer's week summary: average 66 %, peak 130 %, assigned work 3.3 pd."""
    s = build("calc/week-summary")
    alice = person_loading(s, "P-ALICE")
    week = [daily(s, alice["avg"], f"2026-10-{d:02d}") for d in range(5, 10)]
    peak = [daily(s, alice.get("peak", alice["avg"]), f"2026-10-{d:02d}") for d in range(5, 10)]
    assert week == ["130", "50", "50", "50", "50"]
    values = [Decimal(v) for v in week]
    assert sum(values) / len(values) == Decimal("66")
    assert max(Decimal(v) for v in peak) == Decimal("130")
    assert sum(values) / 100 == Decimal("3.3")


def test_part_day_peak_is_kept() -> None:
    s = build("renovation")
    dan = person_loading(s, "P-DAN")
    assert daily(s, dan["avg"], "2027-04-20") == "50"  # 4 h inspection
    assert daily(s, dan["peak"], "2027-04-20") == "100"


# ------------------------------------------------------------------ costs (#82–#85)


def test_costs_a16_a17_a21() -> None:
    assert row(build("calc/A16"), "T-WORK")["results"]["cost"] == "3600"
    a21 = row(build("calc/A21"), "T-WORK")["results"]
    assert a21["cost"] == "1440"
    assert [p["cost"] for p in a21["people"]] == ["1200", "240"]
    s = build("calc/A17")
    assert row(s, "G1")["results"]["cost"] == "2200"
    assert row(s, "G1")["results"]["effort_days"] == "3.25"
    assert row(s, "G11")["results"]["cost"] == "600"
    assert row(s, "M1")["results"]["cost"] == "0"
    assert s["totals"]["cost"] == "2800" and s["totals"]["effort_days"] == "4.75"


def test_a18_rate_change_moves_costs_not_dates(tmp_path: Path) -> None:
    before = build("calc/A18")
    folder = _copy("calc/A18", tmp_path)
    _edit(folder, "hourly_rate: 100", "hourly_rate: 120")
    after = build(folder)
    assert row(after, "T1")["results"]["cost"] == "4800"
    assert after["totals"]["cost"] == "5760"
    for b, a in zip(before["rows"], after["rows"], strict=True):
        assert (b["results"]["start"], b["results"]["finish"]) == (
            a["results"]["start"],
            a["results"]["finish"],
        )


def test_a20_missing_rate_and_zero_rate(tmp_path: Path) -> None:
    s = build("calc/A20")
    assert s["totals"]["cost_complete"] is False and s["totals"]["missing_rates"] == ["P-BOB"]
    assert s["totals"]["finish_complete"] is True
    assert row(s, "T1")["results"]["cost"] == "1600"
    folder = _copy("calc/A20", tmp_path)
    _edit(folder, "{id: P-BOB, name: Bob}", "{id: P-BOB, name: Bob, hourly_rate: 0}")
    s0 = build(folder)
    assert s0["totals"]["cost"] == "1600" and s0["totals"]["cost_complete"] is True
    assert s0["gaps"] == [] and s0["meta"]["state"] == "ready"
    bob = [p for p in s0["people"] if p["id"] == "P-BOB"][0]
    assert bob["hourly_rate"] == "0" and "flags" not in bob


def test_a25_report_unit_changes_presentation_only(tmp_path: Path) -> None:
    results = {}
    for unit in ("person_days", "person_hours", "person_years"):
        folder = tmp_path / unit
        shutil.copytree(PLANS / "calc" / "A25", folder)
        text = (folder / "plan.yaml").read_text(encoding="utf-8")
        text = text.replace("cost_report_unit: person_days", f"cost_report_unit: {unit}")
        (folder / "plan.yaml").write_text(text, encoding="utf-8")
        results[unit] = build(folder)
    work = {u: row(s, "T1")["results"]["people"][0]["work"] for u, s in results.items()}
    rate = {u: s["people"][0]["rate"] for u, s in results.items()}
    assert work == {"person_days": "5", "person_hours": "40", "person_years": "0.022727"}
    assert rate == {"person_days": "800", "person_hours": "100", "person_years": "176000"}
    costs = {row(s, "T1")["results"]["cost"] for s in results.values()}
    dates = {
        (row(s, "T1")["results"]["start"], row(s, "T1")["results"]["finish"])
        for s in results.values()
    }
    assert costs == {"4000"} and len(dates) == 1
    assert {s["totals"]["work"] for s in results.values()} == {"5", "40", "0.022727"}


# ------------------------------------------------------------ needs and team (#78, #112, #113)


def test_b09_need_is_not_an_assignment(tmp_path: Path) -> None:
    s = build("calc/B09")
    code = row(s, "T-CODE")
    assert code["inputs"]["needs"][0]["role"] == "Developer"
    assert code["inputs"]["needs"][0]["count"] == "2"
    assert "assignments" not in code["inputs"]
    assert all(p["tasks"] == [] and p["peak_percent"] == "0" for p in s["loading"]["people"])
    assert code["results"]["cost"] == "0" and code["results"]["effort_days"] == "0"
    folder = _copy("calc/B09", tmp_path)
    text = (folder / "plan.yaml").read_text(encoding="utf-8")
    import yaml

    data = yaml.safe_load(text)

    def add(items: list[dict[str, object]]) -> None:
        for item in items:
            if item.get("id") == "T-CODE":
                item["people"] = [
                    {"person": "P-DEV1", "percent": 60},
                    {"person": "P-DEV2", "percent": 40},
                ]
            add(item.get("items", []))  # type: ignore[arg-type]

    add(data["wbs"])
    (folder / "plan.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    s2 = build(folder)
    code2 = row(s2, "T-CODE")
    assert [(a["person"], a["percent"]) for a in code2["inputs"]["assignments"]] == [
        ("P-DEV1", "60"),
        ("P-DEV2", "40"),
    ]
    assert code2["inputs"]["needs"][0]["role"] == "Developer"
    assert code2["results"]["cost"] == "6560" and code2["results"]["effort_days"] == "10"
    assert (code2["results"]["start"], code2["results"]["finish"]) == (
        code["results"]["start"],
        code["results"]["finish"],
    )
    dev1 = person_loading(s2, "P-DEV1")
    assert daily(s2, dev1["avg"], "2026-10-05") == "60"  # the need is in nobody's loading


def test_team_fte() -> None:
    s = build("calc/team")
    team = s["team"]
    assert team["team_size"] == "4"
    assert daily(s, team["named"], "2026-10-05") == "1"
    assert daily(s, team["named"], "2026-10-12") == "3"
    assert daily(s, team["named"], "2026-10-15") == "1"
    assert daily(s, team["named"], "2026-10-10") is None
    week2 = [Decimal(daily(s, team["named"], f"2026-10-{d}")) for d in range(12, 17)]
    assert sum(week2) / 5 == Decimal("2.2")
    assert all(v == "0" for v in team["needs"] if v is not None)


def test_team_needs_part_is_separate() -> None:
    s = build("calc/team-needs")
    team = s["team"]
    assert daily(s, team["named"], "2026-10-05") == "1"
    assert daily(s, team["needs"], "2026-10-05") == "0"
    assert daily(s, team["named"], "2026-10-12") == "0.5"
    assert daily(s, team["needs"], "2026-10-12") == "2"
    assert s["loading"]["needs"][0]["role"] == "Developer"
    alice = person_loading(s, "P-ALICE")
    assert daily(s, alice["avg"], "2026-10-12") == "50"
    assert row(s, "T-BUILD")["results"]["finish"] == "2026-10-16T17:00"


# ---------------------------------------------------------------- sprint variants


def test_sprints_track_without_people(tmp_path: Path) -> None:
    folder = _copy("sprints", tmp_path)
    import yaml

    data = yaml.safe_load((folder / "sprints.yaml").read_text(encoding="utf-8"))
    data["sprint_series"][0]["tracks"][1]["members"] = []
    (folder / "sprints.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    s = build(folder)
    assert schema_errors(s) == []
    track = s["sprints"]["series"][0]["tracks"][1]
    assert track["capacity_per_sprint"] is None and "no_team" in codes(track.get("flags"))
    gaps = {g["item"]: g["item_kind"] for g in s["gaps"]}
    assert gaps.get("B") == "track"
    assert s["meta"]["state"] == "incomplete" and not s["totals"]["finish_complete"]
    b_items = [b for b in s["sprints"]["backlog"] if b["id"].startswith("SF-B")]
    assert all(f["severity"] != "gap" for b in b_items for f in b.get("flags", [])), (
        "the missing people are the track's gap, not each item's"
    )


def test_sprints_unestimated_item(tmp_path: Path) -> None:
    folder = _copy("sprints", tmp_path)
    _edit(folder, "Search availability, estimate: 8pd,", "Search availability,", "backlog.yaml")
    s = build(folder)
    assert schema_errors(s) == []
    series = s["sprints"]["series"][0]
    assert series["unestimated"] == 1
    assert any(g["item_kind"] == "backlog_item" for g in s["gaps"])
    assert s["meta"]["state"] == "incomplete"
