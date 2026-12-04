"""Plan technical work in sprints (feature #36): TO #115-#125.

Fixture ``sprints``: series ``DEV`` (2-week sprints, focus factor 0.8) with tracks A (3 people)
and B (2 people), a 40-item backlog of 274 pd, explicit placements A1-A3, a holiday on
2027-05-06. Expected figures are those of its README.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path
from typing import Any

from .helpers import (
    D,
    build,
    check,
    codes,
    copy_fixture,
    dates,
    edit_yaml,
    find_item,
    row,
)


def series(snap: dict) -> dict[str, Any]:
    (only,) = snap["sprints"]["series"]
    return only  # type: ignore[no-any-return]


def sprints_of(snap: dict) -> dict[str, dict]:
    return {s["id"]: s for s in series(snap)["sprints"]}


def backlog(snap: dict) -> dict[str, dict]:
    return {b["id"]: b for b in snap["sprints"]["backlog"]}


def track(snap: dict, track_id: str) -> dict[str, Any]:
    return next(t for t in series(snap)["tracks"] if t["id"] == track_id)


def add_items(folder: Path, parent: str, ids: list[str], estimate: str) -> None:
    """Add backlog items of ``estimate`` each at the end of ``parent`` (feature) in the file."""

    def change(data: list) -> None:
        feature = find_item(data["backlog"], parent)
        for i in ids:
            feature["items"].append({"id": i, "name": f"Extra {i}", "estimate": estimate})

    edit_yaml(folder, "backlog.yaml", change)


EPIC_TOTALS = {"E-PORTAL": "164.5", "E-OPS": "109.5"}
FEATURE_TOTALS = {
    "F-ACCOUNT": "72.5",
    "F-BOOKING": "44",
    "F-PAYMENT": "48",
    "F-SCHED": "40",
    "F-REPORTS": "37.5",
    "F-ADMIN": "32",
}

# ------------------------------------------------------------------------------ TO #115


def test_backlog_totals() -> None:
    """TO #115: the technical backlog shows each estimate as entered; each epic's and feature's
    total is the sum of its smallest items counted once; each estimate says where it comes from.

    Adapted: the TO says 2 epics, 6 features and 4 sub-features; the fixture has 32
    sub-features (README: 40 items, 274 pd).
    """
    snap = build("sprints")
    items = backlog(snap)
    assert Counter(b["kind"] for b in items.values()) == {
        "epic": 2,
        "feature": 6,
        "sub_feature": 32,
    }
    assert len(snap["sprints"]["backlog"]) == 40
    # Estimates as entered, in person-days and in hours.
    assert items["SF-A01"]["estimate"] == {"value": "6", "unit": "d"}  # 6pd
    assert items["SF-A06"]["estimate"] == {"value": "84", "unit": "h"}  # 84h
    assert items["SF-A06"]["estimate_days"] == "10.5"
    assert (
        items["SF-A09"]["estimate"] == {"value": "64", "unit": "h"}
        and items["SF-A09"]["estimate_days"] == "8"
    )
    assert items["SF-A16"]["estimate"] == {"value": "64", "unit": "h"}
    units = {b["estimate"]["unit"] for b in items.values() if b["estimate"]}
    assert units == {"d", "h"}
    # Totals: epics and features are the sum of their smallest items, counted once.
    for epic, total in EPIC_TOTALS.items():
        assert items[epic]["total_days"] == total
    for feature, total in FEATURE_TOTALS.items():
        assert items[feature]["total_days"] == total
    leaves = [b for b in items.values() if b["kind"] == "sub_feature"]
    assert all(b["total_days"] == b["estimate_days"] for b in leaves)
    for parent in (b for b in items.values() if b["kind"] != "sub_feature"):
        assert parent["estimate"] is None  # an estimate lives on the smallest items only
        under = [b for b in leaves if _is_below(items, b["id"], parent["id"])]
        assert sum(D(b["estimate_days"]) for b in under) == D(parent["total_days"]), parent["id"]
    assert (
        sum(D(items[e]["total_days"]) for e in EPIC_TOTALS)
        == D(274)
        == D(series(snap)["backlog_days"])
    )
    assert sum(D(items[f]["total_days"]) for f in FEATURE_TOTALS) == D(274)
    assert series(snap)["unestimated"] == 0
    # Provenance: 4 estimates from the source, 28 proposed by the tech lead.
    kinds = Counter(
        (b["provenance"]["kind"], b["provenance"].get("ref") or b["provenance"].get("by"))
        for b in leaves
    )
    assert kinds == {("source", "rfp.md §4"): 4, ("proposed", "tech-lead-agent"): 28}
    assert snap["problems"] == [] and check("sprints") == []


def _is_below(items: dict[str, dict], item: str, ancestor: str) -> bool:
    parent = items[item]["parent"]
    while parent is not None:
        if parent == ancestor:
            return True
        parent = items[parent]["parent"]
    return False


# ------------------------------------------------------------------------------ TO #116


def test_unestimated(tmp_path: Path) -> None:
    """TO #116: an item without an estimate is flagged and the backlog total excludes it while
    saying one item is unestimated."""
    folder = copy_fixture("sprints", tmp_path)

    def drop(data: dict) -> None:
        item = find_item(data["backlog"], "SF-A10")
        del item["estimate"]
        item.pop("provenance", None)

    edit_yaml(folder, "backlog.yaml", drop)
    snap = build(folder)
    item = backlog(snap)["SF-A10"]
    assert item["estimate"] is None and item["estimate_days"] is None and item["total_days"] == "0"
    assert codes(item["flags"]) == ["missing_estimate"] and item["flags"][0]["severity"] == "gap"
    assert "no estimate" in item["flags"][0]["text"] and "not counted" in item["flags"][0]["text"]
    assert item["placement"] == "none"  # left out of the forecast: it stays in the backlog column
    ser = series(snap)
    assert ser["unestimated"] == 1
    assert ser["backlog_days"] == "266"  # 274 - 8: the unestimated item is excluded
    assert (
        backlog(snap)["F-BOOKING"]["total_days"] == "36"
        and backlog(snap)["E-PORTAL"]["total_days"] == "156.5"
    )
    assert [(g["item"], g["item_kind"], codes(g["missing"])) for g in snap["gaps"]] == [
        ("SF-A10", "backlog_item", ["missing_estimate"])
    ]
    assert snap["meta"]["state"] == "incomplete"
    assert all(c["item"] != "SF-A10" for s in series(snap)["sprints"] for c in s["cards"])
    assert snap["problems"] == [] and check(folder) == []


# ------------------------------------------------------------------------------ TO #118


def test_series_layout() -> None:
    """TO #118: a series of 2-week sprints with tracks A and B, starting after a milestone, gives
    sprints A1, A2 ... and B1, B2 ... starting together, each 10 working days, without gaps; each
    track shows its team."""
    snap = build("sprints")
    ser = series(snap)
    assert ser["sprint_length"] == {"value": "2", "unit": "w"} and ser["focus_factor"] == "0.8"
    # It starts after the milestone M-BACKLOG (Friday 2027-03-05 17:00): the next working morning.
    assert dates(snap, "M-BACKLOG") == ("2027-03-05T17:00", "2027-03-05T17:00")
    assert ser["start"] == "2027-03-08T09:00"
    sp = sprints_of(snap)
    assert [i for i in sp if i.startswith("A")] == [f"A{n}" for n in range(1, 8)]
    assert [i for i in sp if i.startswith("B")] == [f"B{n}" for n in range(1, 8)]
    assert len(sp) == 14 == snap["totals"]["counts"]["sprints"]
    first = dt.datetime.fromisoformat("2027-03-08T09:00")
    for tid in ("A", "B"):
        previous_finish: dt.datetime | None = None
        for n in range(1, 8):
            s = sp[f"{tid}{n}"]
            assert (s["track"], s["index"], s["label"]) == (tid, n, f"{tid}{n}")
            start, finish = (
                dt.datetime.fromisoformat(s["start"]),
                dt.datetime.fromisoformat(s["finish"]),
            )
            assert start == first + dt.timedelta(
                weeks=2 * (n - 1)
            )  # sprint n: (n-1) x 2 weeks later
            assert start.weekday() == 0 and finish.weekday() == 4 and (finish - start).days == 11
            assert (start.hour, finish.hour) == (9, 17)
            # Ten working days; the one sprint with the 2027-05-06 holiday has nine.
            assert s["working_days"] == ("9" if n == 5 else "10")
            if (
                previous_finish is not None
            ):  # no gap: the next working morning after the last finish
                assert start == (previous_finish + dt.timedelta(days=3)).replace(hour=9)
            previous_finish = finish
    for n in range(1, 8):  # the tracks run together
        assert (sp[f"A{n}"]["start"], sp[f"A{n}"]["finish"]) == (
            sp[f"B{n}"]["start"],
            sp[f"B{n}"]["finish"],
        )
    assert sp["A1"]["start"] == sp["B1"]["start"] == "2027-03-08T09:00"
    assert ser["finish"] == sp["A7"]["finish"] == "2027-06-11T17:00"
    # Each track shows its team.
    assert [(m["person"], m["percent"]) for m in track(snap, "A")["team"]] == [
        ("P-A1", "100"),
        ("P-A2", "100"),
        ("P-A3", "100"),
    ]
    assert [(m["person"], m["percent"]) for m in track(snap, "B")["team"]] == [
        ("P-B1", "100"),
        ("P-B2", "100"),
    ]
    assert (track(snap, "A")["team_fte"], track(snap, "B")["team_fte"]) == ("3", "2")
    assert (
        track(snap, "A")["name"] == "Portal team" and track(snap, "B")["name"] == "Back-office team"
    )
    # The series is a WBS group with one row per track; backlog items are not rows.
    kinds = {r["id"]: r["kind"] for r in snap["rows"]}
    assert (kinds["DEV"], kinds["A"], kinds["B"]) == ("sprint_series", "track", "track")
    assert row(snap, "DEV")["parent"] == "G-DEV" and row(snap, "A")["wbs"] == "2.1.A"
    assert not any(r["id"].startswith(("SF-", "F-", "E-")) for r in snap["rows"])
    assert snap["problems"] == []


# ------------------------------------------------------------------------------ TO #119


def test_phase_after_series(tmp_path: Path) -> None:
    """TO #119: integration testing set to follow the series end starts the working day after the
    last sprint ends; adding a sprint's worth of backlog moves it later by one sprint."""
    snap = build("sprints")
    assert dates(snap, "DEV")[1] == "2027-06-11T17:00"  # Friday: the last sprint ends
    assert dates(snap, "T-INTEGRATION")[0] == "2027-06-14T09:00"  # the next working day, Monday
    assert dates(snap, "T-INTEGRATION")[1] == "2027-06-25T17:00"

    folder = copy_fixture("sprints", tmp_path)
    add_items(folder, "F-PAYMENT", ["SF-A19", "SF-A20", "SF-A21"], "8pd")  # 24 pd: one sprint of A
    grown = build(folder)
    assert dates(grown, "DEV")[1] == "2027-06-25T17:00"
    assert dates(grown, "T-INTEGRATION") == (
        "2027-06-28T09:00",
        "2027-07-09T17:00",
    )  # one sprint later
    delay = dt.date.fromisoformat("2027-06-28") - dt.date.fromisoformat("2027-06-14")
    assert delay == dt.timedelta(days=14)
    assert check(folder) == [] and grown["problems"] == []


# ------------------------------------------------------------------------------ TO #120


def test_capacity(tmp_path: Path) -> None:
    """TO #120: a track of 3 people at 100% in a 10-day sprint has 30 pd, 24 pd with an 80% focus
    factor (shown); a sprint containing a holiday has one day less per person."""
    snap = build("sprints")
    sp = sprints_of(snap)
    ser = series(snap)
    assert ser["focus_factor"] == "0.8"  # the factor is shown
    assert track(snap, "A")["capacity_per_sprint"] == "24"  # 3 x 10 x 0.8
    assert track(snap, "B")["capacity_per_sprint"] == "16"  # 2 x 10 x 0.8
    for n in (1, 2, 3, 4, 6, 7):
        assert sp[f"A{n}"]["capacity"] == "24" and sp[f"B{n}"]["capacity"] == "16"
    # The holiday (Thu 2027-05-06) is in sprint 5: 3 x 9 x 0.8 and 2 x 9 x 0.8.
    assert sp["A5"]["working_days"] == "9" and sp["A5"]["capacity"] == "21.6"
    assert sp["B5"]["capacity"] == "14.4"
    assert snap["project"]["settings"]["holidays"]["value"] == [
        {"date": "2027-05-06", "name": "Spring holiday"}
    ]

    # Without a focus factor (1): the same 3 people x 10 days are 30 pd.
    folder = copy_fixture("sprints", tmp_path)
    edit_yaml(folder, "sprints.yaml", lambda d: d["sprint_series"][0].update(focus_factor=1))
    full = build(folder)
    assert series(full)["focus_factor"] == "1"
    assert track(full, "A")["capacity_per_sprint"] == "30"
    assert sprints_of(full)["A1"]["capacity"] == "30" and sprints_of(full)["A5"]["capacity"] == "27"


# ------------------------------------------------------------------------------ TO #121


def test_track_without_people(tmp_path: Path) -> None:
    """TO #121: a track with nobody on it shows no capacity and a flag; no default team size is
    assumed."""
    folder = copy_fixture("sprints", tmp_path)

    def empty_b(data: dict) -> None:
        next(t for t in data["sprint_series"][0]["tracks"] if t["id"] == "B")["members"] = []

    edit_yaml(folder, "sprints.yaml", empty_b)
    snap = build(folder)
    b = track(snap, "B")
    assert b["team"] == [] and b["team_fte"] == "0"  # no team size assumed
    assert b["capacity_per_sprint"] is None  # no capacity
    assert b["sprints_needed"] == 0 and b["finish"] is None  # nothing forecast into it
    assert codes(b["flags"]) == ["no_team"] and b["flags"][0]["severity"] == "gap"
    assert (
        "no people" in b["flags"][0]["text"] and "No team size is assumed" in b["flags"][0]["text"]
    )
    assert not any(s["capacity"] for s in series(snap)["sprints"] if s["track"] == "B")
    assert [(g["item"], g["item_kind"], codes(g["missing"])) for g in snap["gaps"]] == [
        ("B", "track", ["no_team"])
    ]
    assert snap["meta"]["state"] == "incomplete"
    assert snap["team"]["team_size"] == "7"  # the 7 named people; no one is invented for the track
    # Track A is untouched.
    assert (
        track(snap, "A")["capacity_per_sprint"] == "24" and track(snap, "A")["sprints_needed"] == 7
    )
    assert "no_team" not in codes(track(snap, "A").get("flags"))


# ------------------------------------------------------------------------------ TO #122


def test_B11_loads() -> None:
    """TO #122 (B11): sprints holding 22, 24 and 26.5 pd against 24 pd read 'room for 2 pd',
    'full' and 'over capacity'; the overloaded sprint is flagged on the board and on its Gantt
    bar; items not placed stay in the backlog column."""
    snap = build("sprints")
    sp = sprints_of(snap)
    a1, a2, a3 = sp["A1"], sp["A2"], sp["A3"]
    assert (a1["load"], a1["capacity"], a1["room"], a1["state"]) == ("22", "24", "2", "room")
    assert (a2["load"], a2["capacity"], a2["room"], a2["state"]) == ("24", "24", "0", "full")
    assert (a3["load"], a3["capacity"], a3["room"], a3["state"]) == ("26.5", "24", "-2.5", "over")
    assert not (a1["forecast"] or a2["forecast"] or a3["forecast"])  # explicit placements
    # Flagged on the board (the track) and on the sprint's Gantt bar.
    flags = track(snap, "A")["flags"]
    assert (
        codes(flags) == ["over_capacity"]
        and "A3" in flags[0]["text"]
        and "26.5" in flags[0]["text"]
    )
    assert codes(row(snap, "A")["flags"]) == ["over_capacity"]
    bars = {b["sprint"]: b for b in snap["bars"]}
    assert (bars["A3"]["state"], bars["A3"]["load"], bars["A3"]["capacity"]) == (
        "over",
        "26.5",
        "24",
    )
    assert bars["A3"]["row"] == "A" and bars["A3"]["forecast"] is False
    assert bars["A1"]["state"] == "room" and bars["A2"]["state"] == "full"
    assert [s for s, b in bars.items() if b["state"] == "over"] == ["A3"]  # only that one is marked
    # Items not placed stay in the backlog column: everything but the six explicit items.
    items = backlog(snap)
    column = [
        b["id"]
        for b in snap["sprints"]["backlog"]
        if b["kind"] == "sub_feature" and b["placement"] != "explicit"
    ]
    assert len(column) == 26 and not set(column) & {
        "SF-A01",
        "SF-A02",
        "SF-A03",
        "SF-A04",
        "SF-A05",
        "SF-A06",
    }
    assert {items[i]["placement"] for i in ("SF-A01", "SF-A06")} == {"explicit"}
    assert items["SF-A01"]["sprint"] == "A1" and items["SF-A06"]["sprint"] == "A3"
    assert series(snap)["unplaced_days"] == "201.5"  # 274 - 22 - 24 - 26.5
    assert D(series(snap)["unplaced_days"]) == D(274) - D(a1["load"]) - D(a2["load"]) - D(
        a3["load"]
    )


# ------------------------------------------------------------------------------ TO #123


def test_placed_twice(tmp_path: Path) -> None:
    """TO #123: an item placed in A2 and B3 is reported, naming both sprints, and counted in
    neither total until fixed."""
    folder = copy_fixture("sprints", tmp_path)
    edit_yaml(
        folder, "sprints.yaml", lambda d: d["sprint_series"][0]["placements"].update(B3=["SF-A04"])
    )
    problems = [p for p in check(folder) if p.code == "MULTIPLE_PLACEMENTS"]
    assert len(problems) == 1
    assert (
        "SF-A04" in problems[0].message
        and "A2" in problems[0].message
        and "B3" in problems[0].message
    )
    assert problems[0].file == "sprints.yaml" and problems[0].field == "placements"

    snap = build(folder)
    shown = [p for p in snap["problems"] if p["code"] == "MULTIPLE_PLACEMENTS"]
    assert shown and all("A2" in p["message"] and "B3" in p["message"] for p in shown)
    assert all(p["fallback"] == "left_out" for p in shown)
    sp = sprints_of(snap)
    # Counted in neither: A2 loses SF-A04's 8 pd, B3 does not gain it.
    assert sp["A2"]["load"] == "16" and "SF-A04" not in [c["item"] for c in sp["A2"]["cards"]]
    assert sp["B3"]["load"] == "16" and "SF-A04" not in [c["item"] for c in sp["B3"]["cards"]]
    assert all("SF-A04" not in [c["item"] for c in s["cards"]] for s in sp.values())
    assert backlog(snap)["SF-A04"]["placement"] != "explicit"
    # Fixed (placed once): back to the clean figures.
    edit_yaml(folder, "sprints.yaml", lambda d: d["sprint_series"][0]["placements"].pop("B3"))
    fixed = build(folder)
    assert [p for p in check(folder) if p.code == "MULTIPLE_PLACEMENTS"] == []
    assert sprints_of(fixed)["A2"]["load"] == "24" and sprints_of(fixed)["A2"]["state"] == "full"


# ------------------------------------------------------------------------------ TO #124


def test_B12_forecast() -> None:
    """TO #124 (B12): with 274 pd of estimated backlog and capacities of 24 and 16 pd per sprint,
    the toolkit tells the number of sprints needed per track and the end date; explicit placements
    stay and the rest fills the following sprints in backlog order; forecast sprints and
    placements are marked as such."""
    snap = build("sprints")
    ser = series(snap)
    assert ser["backlog_days"] == "274"
    assert (track(snap, "A")["sprints_needed"], track(snap, "B")["sprints_needed"]) == (7, 7)
    assert (track(snap, "A")["finish"], track(snap, "B")["finish"]) == ("2027-06-11T17:00",) * 2
    assert ser["finish"] == "2027-06-11T17:00" and ser["finish_forecast"] is True
    assert dates(snap, "DEV")[1] == "2027-06-11T17:00"
    sp = sprints_of(snap)

    def cards(sprint: str) -> list[str]:
        return [c["item"] for c in sp[sprint]["cards"]]

    # Explicit placements stay where they are.
    assert cards("A1") == ["SF-A01", "SF-A02"] and cards("A2") == ["SF-A03", "SF-A04"]
    assert cards("A3") == ["SF-A05", "SF-A06"]
    # The rest fills the following sprints in backlog order, each item into its epic's track.
    assert [cards(f"A{n}") for n in range(4, 8)] == [
        ["SF-A07", "SF-A08", "SF-A09"],
        ["SF-A10", "SF-A11", "SF-A12"],
        ["SF-A13", "SF-A14", "SF-A15"],
        ["SF-A16", "SF-A17", "SF-A18"],
    ]
    assert [cards(f"B{n}") for n in range(1, 8)] == [
        ["SF-B01", "SF-B02"],
        ["SF-B03", "SF-B04"],
        ["SF-B05", "SF-B06"],
        ["SF-B07", "SF-B08"],
        ["SF-B09", "SF-B10"],
        ["SF-B11", "SF-B12"],
        ["SF-B13", "SF-B14"],
    ]
    loads = {s: (sp[s]["load"], sp[s]["capacity"], sp[s]["state"]) for s in sp}
    assert loads["A4"] == ("24", "24", "full") and loads["A5"] == ("20", "21.6", "room")
    assert loads["B5"] == ("13.5", "14.4", "room") and loads["B1"] == ("16", "16", "full")
    order = [b["id"] for b in snap["sprints"]["backlog"] if b["kind"] == "sub_feature"]
    for tid in ("A", "B"):  # backlog order is respected along each track
        placed = [
            i
            for n in range(1, 8)
            for i in cards(f"{tid}{n}")
            if i not in cards("A1") + cards("A2") + cards("A3")
        ]
        assert placed == sorted(placed, key=order.index)
    # Forecast sprints and placements are marked as such; explicit ones are not.
    assert [s for s in sp if sp[s]["forecast"]] == [f"A{n}" for n in range(4, 8)] + [
        f"B{n}" for n in range(1, 8)
    ]
    assert all(c["forecast"] is False for s in ("A1", "A2", "A3") for c in sp[s]["cards"])
    assert all(c["forecast"] is True for s in ("A4", "A7", "B1", "B7") for c in sp[s]["cards"])
    bars = {b["sprint"]: b for b in snap["bars"]}
    assert not bars["A3"]["forecast"] and bars["A4"]["forecast"] and bars["B1"]["forecast"]
    items = backlog(snap)
    assert (items["SF-A02"]["placement"], items["SF-A07"]["placement"]) == ("explicit", "forecast")
    assert items["SF-A07"]["sprint"] == "A4" and items["SF-B14"]["sprint"] == "B7"
    assert "forecast" in codes(row(snap, "DEV")["flags"])
    assert all(
        b["placement"] in ("explicit", "forecast")
        for b in items.values()
        if b["kind"] == "sub_feature"
    )


# ------------------------------------------------------------------------------ TO #125


def test_backlog_growth_moves_dependants(tmp_path: Path) -> None:
    """TO #125: adding items worth one more sprint on the track that finishes last adds one sprint
    to its forecast, moves the series end by one sprint length, and moves integration testing,
    acceptance and go-live by the same amount."""
    before = build("sprints")
    folder = copy_fixture("sprints", tmp_path)
    add_items(folder, "F-PAYMENT", ["SF-A19", "SF-A20", "SF-A21"], "8pd")  # 24 pd = one sprint of A
    after = build(folder)
    assert (track(before, "A")["sprints_needed"], track(after, "A")["sprints_needed"]) == (7, 8)
    assert track(after, "B")["sprints_needed"] == 7  # the other track is untouched
    assert series(after)["backlog_days"] == "298"
    assert (
        sprints_of(after)["A8"]["start"] == "2027-06-14T09:00"
        and sprints_of(after)["A8"]["forecast"]
    )
    assert [c["item"] for c in sprints_of(after)["A8"]["cards"]] == ["SF-A19", "SF-A20", "SF-A21"]
    assert track(after, "A")["finish"] == series(after)["finish"] == "2027-06-25T17:00"
    # One sprint length (10 working days) later: the series end and everything that follows.
    expected = {
        "DEV": ("2027-03-08T09:00", "2027-06-25T17:00"),
        "T-INTEGRATION": ("2027-06-28T09:00", "2027-07-09T17:00"),
        "T-ACCEPT": ("2027-07-12T09:00", "2027-07-16T17:00"),
        "M-GOLIVE": ("2027-07-16T17:00", "2027-07-16T17:00"),
    }
    for row_id, want in expected.items():
        assert dates(after, row_id) == want, row_id
    for row_id in ("T-INTEGRATION", "T-ACCEPT", "M-GOLIVE"):
        shift = dt.datetime.fromisoformat(dates(after, row_id)[1]) - dt.datetime.fromisoformat(
            dates(before, row_id)[1]
        )
        assert shift == dt.timedelta(days=14), row_id  # 10 working days
    assert (
        after["totals"]["finish"] == "2027-07-16T17:00"
        and before["totals"]["finish"] == "2027-07-02T17:00"
    )
    # What was before the series does not move.
    assert dates(after, "T-WORKSHOP") == dates(before, "T-WORKSHOP")
    assert after["problems"] == [] and check(folder) == []
