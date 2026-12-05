"""Contract tests: every fixture's snapshot validates; golden files; key fixture figures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from project_planner.planfiles import load_folder
from project_planner.snapshot.build import build_snapshot
from tests.snapshot.make_golden import GOLDEN_FIXTURES, golden_text

from .conftest import GOLDEN, PLANS, build, codes, fixture_names, normalised, row, schema_errors

ALL = fixture_names()


def test_every_fixture_is_listed() -> None:
    assert {"renovation", "sprints", "empty", "gaps", "calc/A01", "calc/A27"} <= set(ALL)


@pytest.mark.parametrize("name", ALL)
def test_fixture_snapshot_validates(name: str) -> None:
    snapshot = build(name)
    assert schema_errors(snapshot) == []


@pytest.mark.parametrize("name", ALL)
def test_snapshot_is_deterministic(name: str) -> None:
    assert normalised(build(name)) == normalised(build(name))


def loader_reads_requirements() -> bool:
    """True once the loader fills ``requirement_records`` (R03): the golden files are then made
    from its result with ``python tests/snapshot/make_golden.py``."""
    return bool(load_folder(PLANS / "register").requirement_records)


@pytest.mark.xfail(
    not loader_reads_requirements(),
    strict=False,
    reason="regenerate the golden files after the R03 loader is merged "
    "(they were made with tests/snapshot/standin.py)",
)
@pytest.mark.parametrize("name", GOLDEN_FIXTURES)
def test_golden(name: str) -> None:
    expected = (GOLDEN / f"{name}.json").read_text(encoding="utf-8")
    assert golden_text(name) == expected, (
        f"snapshot of {name} differs from tests/snapshot/golden/{name}.json; if the change is "
        "intended, run `python tests/snapshot/make_golden.py` and review the diff"
    )


def test_cross_references_resolve() -> None:
    for name in ALL:
        s = build(name)
        rows = {r["id"] for r in s["rows"]}
        people = {p["id"] for p in s["people"]}
        for r in s["rows"]:
            assert r["parent"] is None or r["parent"] in rows
            for a in r.get("inputs", {}).get("assignments", []):
                assert a["person"] in people
        for d in s["dependencies"]:
            assert d["pred"] in rows and d["succ"] in rows
        for b in s["bars"]:
            assert b["row"] in rows
        for p in s["loading"]["people"]:
            assert p["person"] in people
            assert set(p["tasks"]) <= rows
            for o in p["overloads"]:
                assert {t["task"] for t in o["tasks"]} <= rows
        n = len(s["team"]["named"])
        assert len(s["team"]["needs"]) == n
        assert all(len(p["avg"]) == n for p in s["loading"]["people"])
        for g in s["gaps"]:
            assert all(f["severity"] == "gap" for f in g["missing"])
        assert s["totals"]["counts"]["gaps"] == sum(len(g["missing"]) for g in s["gaps"])
        # Report-only problems (fallback "reported", e.g. the legacy warnings) are listed but
        # hide nothing, so they don't count as not shown.
        hidden = [p for p in s["problems"] if p["fallback"] != "reported"]
        assert s["totals"]["counts"]["not_shown"] == len(hidden)


# ------------------------------------------------------------------ renovation


def test_renovation_key_figures() -> None:
    s = build("renovation")
    t = s["totals"]
    assert s["meta"]["state"] == "ready"
    assert t["finish"] == "2027-04-28T16:00" and t["finish_complete"]
    assert t["cost"] == "12800" and t["cost_complete"]
    assert s["project"] is not None
    assert s["project"]["settings"]["currency"]["value"] == "EUR"
    assert t["working_span_days"] == "43"
    assert t["calendar_span_days"] == "59"
    assert t["effort_days"] == "31.5"
    assert s["problems"] == [] and s["gaps"] == []
    assert row(s, "G-PREP")["results"]["finish"] == "2027-03-25T16:00"
    assert row(s, "G-WORKS")["results"]["cost"] == "8760"
    assert row(s, "T-INSPECT")["results"]["start"] == "2027-04-20T08:00"
    assert row(s, "T-INSPECT")["results"]["finish"] == "2027-04-20T12:00"
    paint = row(s, "T-PAINT")["results"]["people"]
    assert paint == [
        {"person": "P-EVA", "work": "4", "cost": "1280"},
        {"person": "P-CARA", "work": "2", "cost": "720"},
    ]
    # Waiting task: no people, never flagged.
    assert "flags" not in row(s, "T-PERMIT-WAIT")
    # Need shown on the task, not as an assignment, not in anyone's loading.
    plaster = row(s, "T-PLASTER")
    assert plaster["inputs"]["needs"][0]["role"] == "Plasterer"
    assert "assignments" not in plaster["inputs"]
    assert s["loading"]["needs"] == [{"role": "Plasterer", "count": "2", "tasks": ["T-PLASTER"]}]


def test_renovation_deliverables() -> None:
    s = build("renovation")
    assert all("requirements" not in r for r in s["rows"])
    dels = {d["id"]: d for d in s["deliverables"]}
    assert dels["D-PERMIT"]["date"] == "2027-03-25T16:00"
    assert dels["D-ELEC-CERT"]["date"] == "2027-04-28T16:00"


def test_renovation_calendar_axis() -> None:
    s = build("renovation")
    cal = s["calendar"]
    assert cal["start"] == "2027-03-01" and cal["end"] == "2027-05-02"
    spans = {(n["start"], n["kind"]) for n in cal["non_working"]}
    assert ("2027-04-05", "holiday") in spans
    # The working Saturday 2027-04-10 is not shaded; Sunday 11 is.
    assert ("2027-04-11", "weekend") in spans
    assert all(n["start"] != "2027-04-10" for n in cal["non_working"])


# --------------------------------------------------------------------- sprints


def test_sprints_b11_b12() -> None:
    s = build("sprints")
    assert s["meta"]["state"] == "ready"
    series = s["sprints"]["series"][0]
    cells = {c["id"]: c for c in series["sprints"]}
    assert [
        (cells[i]["load"], cells[i]["capacity"], cells[i]["state"]) for i in ("A1", "A2", "A3")
    ] == [
        ("22", "24", "room"),
        ("24", "24", "full"),
        ("26.5", "24", "over"),
    ]
    assert cells["A1"]["room"] == "2"
    assert cells["A5"]["capacity"] == "21.6" and cells["A5"]["working_days"] == "9"
    assert cells["B5"]["capacity"] == "14.4"
    assert [t["sprints_needed"] for t in series["tracks"]] == [7, 7]
    assert series["finish"] == "2027-06-11T17:00"
    assert series["backlog_days"] == "274"
    assert series["focus_factor"] == "0.8"
    assert [t["capacity_per_sprint"] for t in series["tracks"]] == ["24", "16"]
    assert row(s, "T-INTEGRATION")["results"]["start"] == "2027-06-14T09:00"
    assert row(s, "M-GOLIVE")["results"]["finish"] == "2027-07-02T17:00"
    # Explicit placements stay, the rest is forecast.
    backlog = {b["id"]: b for b in s["sprints"]["backlog"]}
    assert backlog["SF-A01"]["placement"] == "explicit" and backlog["SF-A01"]["sprint"] == "A1"
    assert backlog["SF-A07"]["placement"] == "forecast" and backlog["SF-A07"]["sprint"] == "A4"
    assert cells["A4"]["forecast"] and not cells["A3"]["forecast"]
    # Sprint ids are the plan's: A1, not DEV/A1; bars only on track rows.
    assert {b["row"] for b in s["bars"]} == {"A", "B"}
    assert len(s["bars"]) == 14
    # Backlog items are never rows; series milestones and sprint tasks are hidden.
    rows = {r["id"] for r in s["rows"]}
    assert not rows & set(backlog)
    assert not {i for i in rows if "#" in i} and "A1" not in rows
    assert row(s, "A")["wbs"] == "2.1.A" and row(s, "A")["kind"] == "track"
    assert row(s, "DEV")["kind"] == "sprint_series"
    assert "over_capacity" in codes(row(s, "A").get("flags"))


def test_sprints_team_counts_track_members_during_sprints() -> None:
    s = build("sprints")
    named = s["team"]["named"]
    start = s["calendar"]["start"]
    assert start == "2027-03-01"
    assert named[0] == "1"  # workshop week: Priya only
    # 3 + 2 track members during the first sprint (Mon 2027-03-08).
    assert named[7] == "5"


def test_dependencies_as_written() -> None:
    s = build("renovation")
    deps = {d["id"]: d for d in s["dependencies"]}
    plumb = deps["T-DEMO->T-PLUMB"]
    assert plumb["type"] == "SS" and plumb["lag"] == {"value": "1", "unit": "d"}
    assert plumb["lag_days"] == "1"
    assert plumb["provenance"]["kind"] == "proposed"
    s2 = build("sprints")
    assert {(d["pred"], d["succ"]) for d in s2["dependencies"]} >= {
        ("M-BACKLOG", "DEV"),
        ("DEV", "T-INTEGRATION"),
    }


# ----------------------------------------------------------------------- empty


def test_empty_folder(tmp_path: Path) -> None:
    s = build("empty")
    assert s["meta"]["state"] == "empty" and s["project"] is None
    assert schema_errors(s) == []
    missing = build_snapshot(tmp_path / "does-not-exist")
    assert missing["meta"]["state"] == "empty" and schema_errors(missing) == []


def test_meta_defaults_and_extra(tmp_path: Path) -> None:
    s = build_snapshot(PLANS / "calc" / "A01")
    meta = s["meta"]
    assert meta["branch"] is None and meta["last_change"] is None
    assert Path(meta["folder"]).is_absolute()
    assert meta["fingerprint"].startswith("sha256:")
    assert meta["plan_format"] == "0.2"
    assert schema_errors(s) == []
    s2 = build(
        "calc/A01",
        last_change={"file": "plan.yaml", "time": "2026-12-04T09:59:00+01:00", "author": "owner"},
    )
    assert s2["meta"]["last_change"] == {
        "file": "plan.yaml",
        "time": "2026-12-04T09:59:00+01:00",
        "author": "owner",
    }
    assert s2["meta"]["branch"] == "main" and s2["meta"]["generated_at"].startswith("2026-12-04")
    json.dumps(s2)  # plain JSON data
