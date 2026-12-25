"""The read layer answers from the snapshot only, with the snapshot's values (M06 #328).

TO #268 (figures equal the viewer's), #270 (a change shows at once), #271 (incomplete results
say so and name what is missing), #294 (the proposed list).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from project_planner.queries import (
    READ_TOOLS,
    PlanView,
    Refused,
    answer,
    find,
    get_item,
    list_proposed,
    plan_overview,
    results,
    view_of,
)
from project_planner.snapshot import build_snapshot

from .conftest import ROOT

EXAMPLE = ROOT / "contract" / "examples" / "assistant.json"


def _to271(folder: Path) -> dict[str, Any]:
    """The state of TO #271: T-PAINT without a size, T-TILES without people."""
    finishing = folder / "wbs" / "30-finishing.yaml"
    text = finishing.read_text(encoding="utf-8")
    text = text.replace("    effort: 6d\n", "", 1)
    text = text.replace("      effort: {kind: owner, by: owner, date: 2026-12-04}\n", "", 1)
    text = text.replace("    people: [P-BEN]\n", "", 1)
    finishing.write_text(text, encoding="utf-8")
    return dict(build_snapshot(folder))


# ------------------------------------------------------------------------ results


def test_plan_results_equal_the_snapshot(assistant_snapshot: dict[str, Any]) -> None:
    """TO #268: dates, effort and cost of the whole plan are the snapshot's totals."""
    r = results(assistant_snapshot)
    t = assistant_snapshot["totals"]
    assert r["ok"] and r["of"] is None and r["complete"]
    for key in ("start", "finish", "finish_complete", "effort_days", "cost", "cost_complete"):
        assert r[key] == t[key], key
    assert (r["finish"], r["cost"], r["effort_days"]) == ("2027-05-05T16:00", "20280", "50.5")
    assert r["currency"] == "USD"
    assert r["missing"] == [] and r["gaps"] == []
    assert [p["id"] for p in r["people"]] == [p["id"] for p in assistant_snapshot["people"]]
    by_id = {p["person"]: p for p in assistant_snapshot["loading"]["people"]}
    for p in r["people"]:
        assert p["peak"] == by_id[p["id"]]["peak_percent"]
        assert p["overloaded"] is by_id[p["id"]]["overloaded"] is False
        assert p["overloads"] == []
        assert p["tasks"] == by_id[p["id"]]["tasks"]


def test_row_results_equal_the_snapshot(assistant_snapshot: dict[str, Any]) -> None:
    """TO #268: every row's results are the snapshot's row results."""
    for row in assistant_snapshot["rows"]:
        r = results(assistant_snapshot, row["id"])
        res = row["results"]
        for key in ("start", "finish", "duration_days", "effort_days", "cost", "cost_complete"):
            assert r[key] == res[key], (row["id"], key)
        assert r["status"] == res["status"]
        assert r["complete"] and r["missing"] == []
        people = [(a["id"], a["work"], a["cost"]) for a in r["assignments"]]
        assert people == [(p["person"], p["work"], p["cost"]) for p in res.get("people", ())]


def test_person_results_add_up_the_snapshot(assistant_snapshot: dict[str, Any]) -> None:
    """Ben: T-PLUMB (6 pd, 2,400) and T-TILES (3 pd, 1,200), at 50 an hour, never overloaded."""
    r = results(assistant_snapshot, "P-BEN")
    assert r["complete"] and r["cost_complete"]
    assert [t["id"] for t in r["tasks"]] == ["T-PLUMB", "T-TILES"]
    assert (r["work"], r["cost"], r["hourly_rate"]) == ("9", "3600", "50")
    assert (r["start"], r["finish"]) == ("2027-04-01T08:00", "2027-04-13T16:00")
    (loading,) = r["people"]
    assert loading["peak"] == "100" and loading["overloads"] == []
    # Cara is on T-DEMO, the track C, T-PAINT at 50 % and T-CLEAN.
    cara = results(assistant_snapshot, "P-CARA")
    assert [t["id"] for t in cara["tasks"]] == ["T-DEMO", "C", "T-PAINT", "T-CLEAN"]
    total = sum(Decimal(t["cost"]) for t in cara["tasks"])
    assert Decimal(cara["cost"]) == total == Decimal("1080") + 3960 + 720 + 360


def test_loading_over_a_period(assistant_snapshot: dict[str, Any]) -> None:
    # Ana works 100 % on T-REWIRE (04-06 to 04-20) and is free before: in the week of 03-01
    # her average is 0; over 04-06..04-09 it is 100.
    before = results(assistant_snapshot, "P-ANA", "2027-03-01", "2027-03-05")
    assert before["people"][0]["average"] == "0" and before["people"][0]["peak"] == "0"
    during = results(assistant_snapshot, "P-ANA", "2027-04-06", "2027-04-09")
    assert during["people"][0]["average"] == "100" and during["people"][0]["peak"] == "100"
    # Mon 04-05 is a holiday: no capacity, not counted in the average.
    holiday = results(assistant_snapshot, "P-ANA", "2027-04-05", "2027-04-06")
    assert holiday["people"][0]["average"] == "100"
    assert during["period"] == {"from": "2027-04-06", "to": "2027-04-09"}


def test_overloads_are_the_snapshots(assistant_copy: Path) -> None:
    """Putting Ben on T-REWIRE too overloads him (fixture README): the overloads are listed."""
    works = assistant_copy / "wbs" / "20-works.yaml"
    text = works.read_text(encoding="utf-8")
    text = text.replace(
        "      - {person: P-ANA, percent: 100, provenance: {kind: confirmed, by: owner, date: "
        "2026-12-03}}\n",
        "      - {person: P-ANA, percent: 100, provenance: {kind: confirmed, by: owner, date: "
        "2026-12-03}}\n      - {person: P-BEN, percent: 100}\n",
    )
    works.write_text(text, encoding="utf-8")
    snap = build_snapshot(assistant_copy)
    ben = next(p for p in snap["loading"]["people"] if p["person"] == "P-BEN")
    assert ben["overloaded"]
    r = results(snap, "P-BEN")
    (loading,) = r["people"]
    assert loading["overloaded"] and loading["peak"] == ben["peak_percent"]
    assert [(o["from"], o["to"], o["percent"]) for o in loading["overloads"]] == [
        (o["start"], o["finish"], o["peak"]) for o in ben["overloads"]
    ]
    assert {t["id"] for o in loading["overloads"] for t in o["tasks"]} >= {"T-REWIRE"}
    plan = results(snap)
    assert any(p["id"] == "P-BEN" and p["overloaded"] for p in plan["people"])
    # A period after the overloads has none.
    late = results(snap, "P-BEN", "2027-05-01", "2027-05-05")
    assert late["people"][0]["overloads"] == [] and not late["people"][0]["overloaded"]


def test_incomplete_results_name_what_is_missing(assistant_copy: Path) -> None:
    """TO #271: the end date and the cost are incomplete and name T-PAINT and T-TILES."""
    snap = _to271(assistant_copy)
    r = results(snap)
    assert not r["complete"]
    assert not r["finish_complete"] and not r["cost_complete"]
    assert r["finish"] == snap["totals"]["finish"] and r["cost"] == snap["totals"]["cost"]
    assert [(m["id"], m["missing"]) for m in r["missing"]] == [
        ("T-PAINT", ["sizing"]),
        ("T-TILES", ["people"]),
    ]
    assert [g["id"] for g in r["gaps"]] == [g["item"] for g in snap["gaps"]]
    # A task waiting for them names them, not itself.
    clean = results(snap, "T-CLEAN")
    assert not clean["complete"] and clean["start"] is None
    assert [m["id"] for m in clean["missing"]] == ["T-PAINT", "T-TILES"]
    group = results(snap, "G-FINISH")
    assert not group["complete"] and group["cost"] == "240"
    assert [m["id"] for m in group["missing"]] == ["T-PAINT", "T-TILES"]
    # Groups that are not affected stay complete.
    assert results(snap, "G-WORKS")["complete"]


def test_a_missing_rate_makes_costs_incomplete(assistant_copy: Path) -> None:
    plan_file = assistant_copy / "plan.yaml"
    text = plan_file.read_text(encoding="utf-8")
    plan_file.write_text(text.replace("    hourly_rate: 40\n", ""), encoding="utf-8")
    snap = build_snapshot(assistant_copy)
    r = results(snap, "T-PAINT")
    assert not r["complete"] and not r["cost_complete"]
    assert [(m["id"], m["missing"]) for m in r["missing"]] == [("P-EVA", ["rate"])]
    eva = results(snap, "P-EVA")
    assert not eva["complete"] and eva["missing"][0]["id"] == "P-EVA"
    assert [m["id"] for m in results(snap)["missing"]] == ["P-EVA"]


def test_answers_follow_a_change_at_once(assistant_copy: Path) -> None:
    """TO #270: a new snapshot gives new answers (the view is rebuilt for a new object)."""
    snap = build_snapshot(assistant_copy)
    assert results(snap)["finish"] == "2027-05-05T16:00"
    works = assistant_copy / "wbs" / "20-works.yaml"
    text = works.read_text(encoding="utf-8")
    works.write_text(text.replace("duration: 4d", "duration: 6d"), encoding="utf-8")
    snap2 = build_snapshot(assistant_copy)
    assert results(snap2)["finish"] == "2027-05-07T16:00"
    assert results(snap2, "T-PLASTER")["finish"] == "2027-04-28T16:00"
    assert results(snap)["finish"] == "2027-05-05T16:00"  # the old object is not mixed in


# ----------------------------------------------------------------- overview, find


def test_overview(assistant_snapshot: dict[str, Any]) -> None:
    o = plan_overview(assistant_snapshot)
    assert o["ok"] and o["state"] == "ready"
    p = o["project"]
    assert (p["id"], p["name"], p["start"], p["finish"]) == (
        "RENO",
        "House renovation",
        "2027-03-01",
        "2027-05-05T16:00",
    )
    assert p["calendar"]["holidays"] == [{"date": "2027-04-05", "name": "Easter Monday"}]
    assert o["counts"] == {
        "groups": 5,
        "tasks": 15,
        "milestones": 2,
        "people": 5,
        "requirements": 8,
        "assumptions": 1,
        "sprint_series": 1,
        "backlog_items": 4,
    }
    assert o["counts"]["tasks"] == assistant_snapshot["totals"]["counts"]["tasks"]
    assert o["gaps"] == {"count": 0, "first": []}
    assert o["problems"] == {"count": 0, "first": []}


def test_find(assistant_snapshot: dict[str, Any]) -> None:
    assert [i["id"] for i in find(assistant_snapshot, "PLASTER")["items"]] == ["T-PLASTER"]
    works = find(assistant_snapshot, kind=["task"], within="G-WORKS")
    assert [i["id"] for i in works["items"]] == ["T-DEMO", "T-REWIRE", "T-PLUMB", "T-PLASTER"]
    people = find(assistant_snapshot, kind=["person"])["items"]
    assert [i["id"] for i in people] == ["P-ANA", "P-BEN", "P-CARA", "P-DAN", "P-EVA"]
    assert find(assistant_snapshot, "electrician", kind=["person"])["items"][0]["id"] == "P-ANA"
    reqs = find(assistant_snapshot, "inspector", kind=["requirement"])["items"]
    assert "REQ-021" in [i["id"] for i in reqs]
    assert [i["id"] for i in find(assistant_snapshot, kind=["assumption"])["items"]] == ["ASM-001"]
    limited = find(assistant_snapshot, limit=3)
    assert len(limited["items"]) == 3 and limited["more"]
    everything = find(assistant_snapshot, limit=1000)
    assert not everything["more"]
    assert len(everything["items"]) == (
        len(assistant_snapshot["rows"])
        + len(assistant_snapshot["people"])
        + len(assistant_snapshot["sprints"]["backlog"])
        + len(assistant_snapshot["requirements"]["records"])
    )
    backlog = find(assistant_snapshot, kind=["backlog_item"], within="S-JOBS")["items"]
    assert [i["id"] for i in backlog] == ["E-JOBS", "F-DOORS", "F-SHELVES", "F-SKIRTING"]


# ------------------------------------------------------------------------ get_item


def test_get_item_has_every_origin(assistant_snapshot: dict[str, Any]) -> None:
    """T-REWIRE has four origins (TO #298): proposed effort, confirmed Ana, source dependency."""
    item = get_item(assistant_snapshot, "T-REWIRE")["item"]
    assert item["values"]["effort"] == {
        "value": "12d",
        "origin": {
            "kind": "proposed",
            "by": "assistant",
            "date": "2026-12-02",
            "note": "about 1.5 days per room, 8 rooms",
        },
    }
    assert item["people"] == [
        {
            "person": "P-ANA",
            "name": "Ana",
            "percent": "100",
            "origin": {"kind": "confirmed", "by": "owner", "date": "2026-12-03"},
        }
    ]
    (pred,) = item["predecessors"]
    assert (pred["id"], pred["type"], pred["lag"]) == ("T-DEMO", "FS", None)
    assert pred["origin"]["kind"] == "source" and pred["origin"]["ref"] == "brief.md §5"
    assert [s["id"] for s in item["successors"]] == ["T-PLASTER", "T-INSPECT", "T-CABLING"]
    inspect = next(s for s in item["successors"] if s["id"] == "T-INSPECT")
    assert inspect["lag"] == "2d"
    row = next(r for r in assistant_snapshot["rows"] if r["id"] == "T-REWIRE")
    assert item["results"]["start"] == row["results"]["start"]
    assert item["results"]["complete"]


def test_get_item_of_a_sow_item_and_a_standard_record(assistant_copy: Path) -> None:
    """#377: a record of the statement of work or of the industry standards is a record too,
    with its row in its own register (get_item crashed with KeyError)."""
    with open(assistant_copy / "requirements.yaml", "a", encoding="utf-8") as fh:
        fh.write(
            "\n  - id: SOW-001\n    kind: sow\n    statement: The customer wants a new kitchen.\n"
            "\n  - id: STD-001\n    kind: standard\n    statement: Outlets sit 30 cm up.\n"
        )
    with open(assistant_copy / "register.yaml", "a", encoding="utf-8") as fh:
        fh.write("sow_rows:\n  - {title: Customer}\n  - {req: SOW-001, indent: 1}\n")
    snap = build_snapshot(assistant_copy)
    sow = get_item(snap, "SOW-001")["item"]
    assert (sow["kind"], sow["register"]) == ("sow", "sow")
    assert sow["statement"] == "The customer wants a new kitchen."
    assert sow["register_row"] == {"index": 1, "indent": 1, "tags": {}}
    std = get_item(snap, "STD-001")["item"]  # not arranged yet
    assert (std["kind"], std["register"], std["register_row"]) == ("standard", "standards", None)
    assert get_item(snap, "REQ-012")["item"]["register"] == "requirements"


def test_get_item_of_each_kind(assistant_snapshot: dict[str, Any]) -> None:
    ben = get_item(assistant_snapshot, "P-BEN")["item"]
    assert ben["values"]["hourly_rate"] == {
        "value": "50",
        "origin": {"kind": "owner", "by": "owner", "date": "2026-12-01"},
    }
    assert [t["id"] for t in ben["tasks"]] == ["T-PLUMB", "T-TILES"]
    eva = get_item(assistant_snapshot, "P-EVA")["item"]
    assert eva["values"]["hourly_rate"]["origin"] is None
    req = get_item(assistant_snapshot, "REQ-012")["item"]
    assert req["kind"] == "requirement" and req["level"] == "L1"
    assert req["origin"]["kind"] == "source"
    assert req["register_row"] == {"index": 2, "indent": 2, "tags": {}}
    assert get_item(assistant_snapshot, "REQ-021")["item"]["register_row"] is None
    asm = get_item(assistant_snapshot, "ASM-001")["item"]
    assert asm["kind"] == "assumption" and asm["origin"]["kind"] == "proposed"
    group = get_item(assistant_snapshot, "G-PREP")["item"]
    assert group["children"] == ["T-SURVEY", "G-DESIGN", "T-PERMIT-APP", "T-PERMIT-WAIT",
                                 "M-PERMIT"]  # fmt: skip
    plaster = get_item(assistant_snapshot, "T-PLASTER")["item"]
    assert plaster["needs"] == [
        {"role": "Plasterer", "count": "2", "percent": "100", "origin": None}
    ]
    series = get_item(assistant_snapshot, "S-JOBS")["item"]
    assert series["values"]["sprint_length"]["value"] == "1w"
    assert series["values"]["focus_factor"]["value"] == "0.8"
    track = get_item(assistant_snapshot, "C")["item"]
    assert [p["person"] for p in track["people"]] == ["P-CARA"]
    doors = get_item(assistant_snapshot, "F-DOORS")["item"]
    assert doors["values"]["estimate"]["value"] == "3d" and doors["sprint"] == "C1"
    assert doors["origin"]["kind"] == "owner"


def test_get_item_reads_row_provenance_and_fingerprints() -> None:
    """With M08's fields (``Row.provenance``, fingerprints): the example of the contract."""
    snap = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    item = get_item(snap, "T-SURVEY")["item"]
    row = next(r for r in snap["rows"] if r["id"] == "T-SURVEY")
    assert item["fingerprint"] == row["fingerprint"]
    assert item["origin"] == {
        "kind": "source",
        "ref": row["provenance"]["item"]["ref"],
        "by": "assistant",
        "date": "2026-12-12",
    }
    assert item["values"]["objective"]["origin"] == {
        "kind": "owner",
        "by": "owner",
        "date": "2026-12-12",
    }


# --------------------------------------------------------------------- proposed


def test_list_proposed_is_the_snapshots_list() -> None:
    """TO #294: the same items and fields as the snapshot's ``proposed`` (contract example)."""
    snap = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    got = list_proposed(snap)["proposed"]
    assert [(p["item"], p["field"], p["value"]) for p in got] == [
        (p["item"], p["field"], p["value"]) for p in snap["proposed"]
    ]
    assert all(p["date"] == s["on"] and p["by"] == s["by"] for p, s in
               zip(got, snap["proposed"], strict=True))  # fmt: skip
    groups = [r["id"] for r in snap["rows"] if r["kind"] == "group" and r["parent"] is not None]
    within = groups[0]
    below = {r["id"] for r in snap["rows"]} & set(view_of(snap).below(within))
    scoped = list_proposed(snap, within)["proposed"]
    assert scoped == [p for p in got if p["item"] in below]
    assert plan_overview(snap)["proposed"] == len(snap["proposed"])


def test_list_proposed_without_the_list_is_empty(assistant_snapshot: dict[str, Any]) -> None:
    # Until the builder writes ``proposed`` (M08) the list is absent: nothing is guessed.
    if "proposed" in assistant_snapshot:
        pytest.skip("the builder writes proposed now; covered by the next test")
    assert list_proposed(assistant_snapshot)["proposed"] == []


def test_list_proposed_on_the_fixture(assistant_snapshot: dict[str, Any]) -> None:
    """With M08 merged: the seven proposed values of the fixture README."""
    if "proposed" not in assistant_snapshot:
        pytest.skip("the snapshot builder does not write proposed yet (M08)")
    got = [(p["item"], p["field"]) for p in list_proposed(assistant_snapshot)["proposed"]]
    assert got == [(p["item"], p["field"]) for p in assistant_snapshot["proposed"]]
    assert len(got) == 7
    works = list_proposed(assistant_snapshot, "G-WORKS")["proposed"]
    assert [p["item"] for p in works] == ["T-DEMO", "T-REWIRE", "T-PLASTER", "F-SHELVES"]


# ----------------------------------------------------------------------- refusals


def test_refusals(assistant_snapshot: dict[str, Any]) -> None:
    def code(tool: str, args: dict[str, Any]) -> str:
        a = answer(tool, assistant_snapshot, args)
        assert a["ok"] is False
        return str(a["refused"]["code"])

    assert code("get_item", {"id": "T-NOPE"}) == "NOT_FOUND"
    assert code("get_item", {}) == "INVALID_REQUEST"
    assert code("results", {"of": "REQ-001"}) == "INVALID_VALUE"
    assert code("results", {"from": "2027-04-30", "to": "2027-04-01"}) == "INVALID_VALUE"
    assert code("results", {"from": "April"}) == "INVALID_VALUE"
    assert code("find", {"within": "T-DEMO"}) == "INVALID_VALUE"
    assert code("find", {"kind": ["sprint"]}) == "INVALID_VALUE"
    assert code("list_proposed", {"within": "G-NONE"}) == "NOT_FOUND"
    assert code("plan_overview", {"x": 1}) == "INVALID_REQUEST"
    assert code("change_wbs", {}) == "UNKNOWN_TOOL"
    reason = answer("get_item", assistant_snapshot, {"id": "T-NOPE"})["refused"]["reason"]
    assert "T-NOPE" in reason


def test_no_project() -> None:
    empty = json.loads((ROOT / "contract" / "examples" / "empty.json").read_text("utf-8"))
    for tool in READ_TOOLS:
        a = answer(tool, empty, {})
        assert a["ok"] is False and a["refused"]["code"] == "NO_PROJECT", tool
    with pytest.raises(Refused):
        PlanView(empty)


def test_every_read_tool_of_the_catalogue_is_answered(assistant_snapshot: dict[str, Any]) -> None:
    """The examples of ``contract/mcp-tools.json`` all get an ``ok`` answer with its keys."""
    catalogue = json.loads((ROOT / "contract" / "mcp-tools.json").read_text("utf-8"))
    read = [t for t in catalogue["tools"] if t["kind"] == "read"]
    assert {t["name"] for t in read} == set(READ_TOOLS)
    for tool in read:
        for example in tool["examples"]:
            a = answer(tool["name"], assistant_snapshot, example)
            assert a["ok"], (tool["name"], example, a)
            assert set(tool["answer"]["required"]) <= set(a), tool["name"]
            json.dumps(a)  # JSON-ready


def test_the_view_is_built_once_per_snapshot(assistant_snapshot: dict[str, Any]) -> None:
    assert view_of(assistant_snapshot) is view_of(assistant_snapshot)
    copy = dict(assistant_snapshot)
    assert view_of(copy) is not view_of(assistant_snapshot)
