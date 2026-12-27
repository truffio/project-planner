"""Building and changing the WBS by talking: TO #272, #273, #275-#283 and #292 (M17, #339).

What depends on the assistant's own choices (#272, #276, #292) is also checked in the assistant
runs (M19); #274 is only checked there.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from .helpers import build, check, copy_fixture, edit_yaml, find_item, person_loading
from .mcp_client import OWNER, Assistant, proposed, source


def size(task: str, origin: dict[str, Any] = OWNER, **value: str) -> dict[str, Any]:
    return {"op": "set_sizing", "id": task, **value, "origin": origin}


# ============================================================================ the first WBS


def first_wbs(a: Assistant, folder: Path) -> dict[str, str]:
    """An empty plan, then the calls that build a first WBS from ``brief.md``; ``{label: ID}``."""
    made = a.call("plans", action="create", folder=str(folder), name="Our house",
                  start="2027-03-01")  # fmt: skip
    assert made["ok"] is True, made
    assert a.results()["finish"] is None  # an empty plan

    def item(kind: str, label: str, name: str, parent: str | None, origin: Any) -> dict[str, Any]:
        return {"op": "add_item", "kind": kind, "label": label, "name": name, "parent": parent,
                "origin": origin}  # fmt: skip

    survey = source("brief.md §3", "Before anything else we want a two-day survey")
    answer = a.change(
        "change_wbs",
        item("group", "prep", "Preparation", None, proposed("groups what comes before the works")),
        item("task", "survey", "Site survey", "@prep", survey),
        item("task", "design", "Design", "@prep", source("brief.md §3", "the design")),
        item("milestone", "permit", "Permit granted", "@prep",
             source("brief.md §4", "The council must approve the works")),
        item("group", "works", "Building works", None, source("brief.md §5", "Building works")),
        item("task", "strip", "Strip-out", "@works",
             source("brief.md §5", "The strip-out comes first")),
        item("task", "wiring", "Rewiring", "@works",
             source("brief.md §5", "the rewiring starts once the strip-out is done")),
    )  # fmt: skip
    ids = {c["label"]: c["id"] for c in answer["created"]}
    a.change(
        "set_sizing",
        size(ids["survey"], survey, duration="2d"),
        size(ids["design"], source("brief.md §3", "the design takes three days"), duration="3d"),
        size(ids["strip"], proposed("a day per floor and one for the bathroom"), duration="3d"),
    )
    return ids


def origins(node: Any) -> list[dict[str, Any]]:
    """Every provenance entry written in a plan file."""
    if isinstance(node, list):
        return [o for child in node for o in origins(child)]
    if not isinstance(node, dict):
        return []
    entry = node.get("provenance") or {}
    own = [entry] if "kind" in entry else list(entry.values())
    return own + [o for k, v in node.items() if k != "provenance" for o in origins(v)]


def test_to272_a_first_wbs_is_built_from_a_brief(tmp_path: Path, assistant: Assistant) -> None:
    """TO #272: the items exist; what the brief says cites it, the rest is proposed with a note."""
    ids = first_wbs(assistant, tmp_path / "Our house")
    snap = assistant.snapshot()
    assert [(r["wbs"], r["kind"], r["name"]) for r in snap["rows"]] == [
        ("1", "group", "Preparation"),
        ("1.1", "task", "Site survey"),
        ("1.2", "task", "Design"),
        ("1.3", "milestone", "Permit granted"),
        ("2", "group", "Building works"),
        ("2.1", "task", "Strip-out"),
        ("2.2", "task", "Rewiring"),
    ]
    survey = assistant.item(ids["survey"])
    assert survey["origin"]["kind"] == "source" and survey["origin"]["ref"] == "brief.md §3"
    assert survey["values"]["duration"]["value"] == "2d"
    assert survey["values"]["duration"]["origin"]["ref"] == "brief.md §3"
    strip = assistant.item(ids["strip"])["values"]["duration"]["origin"]
    assert strip["kind"] == "proposed" and "a day per floor" in strip["note"]
    assert assistant.item(ids["prep"])["origin"]["kind"] == "proposed"
    # What nobody gave is a gap, not a guess.
    assert ids["wiring"] in {g["id"] for g in assistant.results()["gaps"]}
    assert check(assistant.folder) == []


def test_to292_building_a_plan_confirms_nothing(tmp_path: Path, assistant: Assistant) -> None:
    """TO #292: the change tools never write ``confirmed``, and refuse to be told to."""
    ids = first_wbs(assistant, tmp_path / "Our house")
    refused = assistant.refusal(
        "set_sizing", size(ids["wiring"], {"kind": "confirmed"}, duration="12d")
    )
    assert "confirm_values" in refused["reason"]
    written = [
        o for p in sorted(assistant.folder.rglob("*.yaml"))
        for o in origins(assistant.data(p.relative_to(assistant.folder).as_posix()))
    ]  # fmt: skip
    assert len(written) == 10  # 7 items and 3 sizes
    assert {o["kind"] for o in written} == {"source", "proposed"}


def test_to273_items_are_renamed_moved_and_deleted_and_ids_stay(assistant: Assistant) -> None:
    """TO #273: an ID survives a rename and a move, and is never given again."""
    before = assistant.item("T-DEMO")
    works = [i["id"] for i in assistant.entry("G-WORKS")["items"]]

    assistant.change("change_wbs", {"op": "set_item", "id": "T-DEMO", "name": "Demolition"})
    demo = assistant.item("T-DEMO")
    assert demo["name"] == "Demolition"
    assert demo["predecessors"] == before["predecessors"]
    assert demo["successors"] == before["successors"] != []

    assistant.change("change_wbs", {"op": "move_item", "id": "G-WORKS", "parent": "G-FINISH"})
    assert assistant.item("G-WORKS")["parent"] == "G-FINISH"
    assert [i["id"] for i in assistant.entry("G-WORKS")["items"]] == works
    assert "T-DEMO" in {r["id"] for r in assistant.snapshot()["rows"]}

    asked = assistant.asks("change_wbs", {"op": "delete_item", "id": "T-TILES"})
    assert [d["id"] for d in asked["dependents"]] == ["T-CLEAN"]
    assistant.change("change_wbs", {"op": "delete_item", "id": "T-TILES", "confirmed": True})
    assert assistant.data("plan.yaml")["retired_ids"] == ["T-TILES"]

    answer = assistant.change(
        "change_wbs",
        {"op": "add_item", "kind": "task", "name": "Tiles", "parent": "G-FINISH", "origin": OWNER},
    )
    new = answer["created"][0]["id"]
    assert new != "T-TILES" and len(new) <= 16
    assert [r["id"] for r in assistant.snapshot()["rows"]].count(new) == 1
    assert check(assistant.folder) == []


# ============================================================================ sizes


def test_to275_the_owners_size_is_kept_in_its_unit(assistant: Assistant) -> None:
    """TO #275: read back as said, as the owner's; the end moves.

    Format 0.2 has no weeks for sizes (the fixture's README): the three weeks are said as 15d,
    and ``3w`` is refused with the units accepted instead of being converted silently.
    """
    refused = assistant.refusal("set_sizing", size("T-PERMIT-WAIT", duration="3w"))
    assert "3w" in refused["reason"] and "days" in refused["reason"]

    end = assistant.finish()
    assistant.change(
        "set_sizing",
        size("T-PERMIT-WAIT", duration="15d"),
        size("T-INSTALL", effort="40h"),
    )
    wait = assistant.item("T-PERMIT-WAIT")["values"]["duration"]
    install = assistant.item("T-INSTALL")["values"]
    assert wait["value"] == "15d" and install["effort"]["value"] == "40h"
    assert "duration" not in install  # it was sized by duration
    for value in (wait, install["effort"]):
        assert value["origin"]["kind"] == "owner" and value["origin"]["by"] == "owner"
    assert assistant.finish() > end


def test_to276_estimates_worked_out_are_proposed_with_the_reasoning(assistant: Assistant) -> None:
    """TO #276: each value has origin proposed and its note."""
    notes = {
        "T-DEMO": "two people clear a floor a day",
        "T-REWIRE": "8 rooms at 1.25 days each",
        "T-PLASTER": "8 rooms, two a day, one day to dry",
    }
    assistant.change(
        "set_sizing",
        size("T-DEMO", proposed(notes["T-DEMO"]), duration="2d"),
        size("T-REWIRE", proposed(notes["T-REWIRE"]), effort="10d"),
        size("T-PLASTER", proposed(notes["T-PLASTER"]), duration="5d"),
    )
    for task, note in notes.items():
        values = assistant.item(task)["values"]
        origin = (values.get("effort") or values["duration"])["origin"]
        assert (origin["kind"], origin["by"], origin["note"]) == ("proposed", "assistant", note)


def test_to277_a_size_is_switched_between_effort_and_duration_and_cleared(
    assistant: Assistant,
) -> None:
    """TO #277: each state reads back; without a size the task is a gap."""

    def sized() -> dict[str, str]:
        values = assistant.item("T-PLASTER")["values"]
        return {k: values[k]["value"] for k in ("effort", "duration") if k in values}

    assert sized() == {"duration": "4d"}
    assistant.change("set_sizing", size("T-PLASTER", effort="8d"))
    assert sized() == {"effort": "8d"}
    assistant.change("set_sizing", size("T-PLASTER", duration="4d"))
    assert sized() == {"duration": "4d"}
    assistant.change("set_sizing", {"op": "clear_sizing", "id": "T-PLASTER"})
    assert sized() == {}
    plan = assistant.results()
    assert plan["finish_complete"] is False
    assert "T-PLASTER" in {g["id"] for g in plan["gaps"]}


def test_to278_a_size_without_a_unit_is_refused(assistant: Assistant) -> None:
    """TO #278: the reason names the units; nothing is saved (``refusal`` compares the files)."""
    for value in ("5", "5 parsecs"):
        refused = assistant.refusal("set_sizing", size("T-PLASTER", duration=value))
        assert refused["code"] == "INVALID_VALUE" and refused["index"] == 0
        assert "unit" in refused["reason"] and "days" in refused["reason"]
        assert "T-PLASTER" in refused["reason"]


# ============================================================================ dependencies


def test_to279_dependencies_of_every_type_give_the_dates_of_a_plan_written_by_hand(
    tmp_path: Path, assistant: Assistant
) -> None:
    """TO #279: after each step, every date is the one of the same plan edited as a file."""
    by_hand = copy_fixture("assistant", tmp_path, as_name="by_hand")
    files = {"T-CABLING": "wbs/40-it.yaml", "T-WIFI": "wbs/40-it.yaml",
             "T-TILES": "wbs/30-finishing.yaml", "T-INSPECT": "wbs/30-finishing.yaml"}  # fmt: skip

    def write(succ: str, change: Callable[[list[Any]], None]) -> None:
        edit_yaml(by_hand, files[succ], lambda root: change(find_item([root], succ)["after"]))

    def link(pred: str, succ: str, **more: Any) -> dict[str, Any]:
        return {"predecessor": pred, "successor": succ, **more}

    def same_dates(moved: str) -> None:
        nonlocal last
        plans = [
            {r["id"]: (r["results"]["start"], r["results"]["finish"]) for r in snap["rows"]}
            for snap in (assistant.snapshot(), build(by_hand))
        ]
        assert plans[0] == plans[1]
        assert plans[0][moved] != last[moved], f"{moved} did not move: the step proves nothing"
        last = plans[0]

    last = {
        r["id"]: (r["results"]["start"], r["results"]["finish"])
        for r in assistant.snapshot()["rows"]
    }
    added: list[tuple[str, str, str, str | None]] = [
        ("T-PLASTER", "T-CABLING", "FS", None),
        ("T-PAINT", "T-WIFI", "SS", "2d"),
        ("T-PAINT", "T-CABLING", "FF", None),
        ("T-INSTALL", "T-TILES", "SF", None),
        ("T-PAINT", "T-INSPECT", "FS", "-1d"),
    ]
    for pred, succ, kind, lag in added:
        extra = {"lag": lag} if lag else {}
        assistant.change(
            "set_dependencies",
            {"op": "add_dependency", **link(pred, succ, type=kind, **extra), "origin": OWNER},
        )
        told = {p["id"]: (p["type"], p["lag"]) for p in assistant.item(succ)["predecessors"]}
        assert told[pred] == (kind, lag)
        write(succ, lambda after, d={"item": pred, "type": kind, **extra}: after.append(d))
        same_dates(succ)

    # Change one type; the lag not named stays.
    assistant.change(
        "set_dependencies", {"op": "set_dependency", **link("T-PAINT", "T-WIFI", type="FS")}
    )
    told = {p["id"]: (p["type"], p["lag"]) for p in assistant.item("T-WIFI")["predecessors"]}
    assert told["T-PAINT"] == ("FS", "2d")
    write("T-WIFI", lambda after: after[-1].update(type="FS"))
    same_dates("T-WIFI")

    # Remove one.
    assistant.change(
        "set_dependencies", {"op": "remove_dependency", **link("T-PAINT", "T-CABLING")}
    )
    assert "T-PAINT" not in {p["id"] for p in assistant.item("T-CABLING")["predecessors"]}
    write("T-CABLING", lambda after: after.pop())
    same_dates("T-CABLING")
    assert check(assistant.folder) == []


def test_to280_impossible_dependencies_are_refused_with_the_items_named(
    assistant: Assistant,
) -> None:
    """TO #280: an unknown item, a task after itself, and a loop."""
    cases = [
        ("T-NOPE", "T-DEMO", ["T-NOPE"]),
        ("T-DEMO", "T-DEMO", ["T-DEMO"]),
        ("T-PLASTER", "T-DEMO", ["T-PLASTER", "T-DEMO"]),  # T-DEMO already leads to T-PLASTER
    ]
    for pred, succ, named in cases:
        refused = assistant.refusal(
            "set_dependencies",
            {"op": "add_dependency", "predecessor": pred, "successor": succ, "origin": OWNER},
        )
        assert all(item in refused["reason"] for item in named), refused
    assert refused["code"] == "DEPENDENCY_LOOP"


# ============================================================================ people and needs


def assign(task: str, person: str, percent: float) -> dict[str, Any]:
    return {"op": "set_assignment", "task": task, "person": person, "percent": percent,
            "origin": OWNER}  # fmt: skip


def test_to281_people_and_needs_are_put_on_tasks_changed_and_removed(
    assistant: Assistant,
) -> None:
    """TO #281: each step reads back, and the loading and the costs follow."""

    def figures() -> tuple[str, str, bool]:
        """Cost of the design, Ana's work, and whether she is on the design."""
        ana = assistant.results("P-ANA")
        on_design = "T-DESIGN" in {t["id"] for t in ana["tasks"]}
        return assistant.results("T-DESIGN")["cost"], ana["work"], on_design

    def percent() -> str | None:
        people = assistant.item("T-DESIGN")["people"]
        return next((p["percent"] for p in people if p["person"] == "P-ANA"), None)

    # The design is 3 days of Dan at 60 an hour; Ana costs 55 an hour and has 14 days of work.
    assert figures() == ("1440", "14", False)
    assistant.change("set_staffing", assign("T-DESIGN", "P-ANA", 50))
    assert percent() == "50" and figures() == ("2100", "15.5", True)
    assistant.change("set_staffing", assign("T-DESIGN", "P-ANA", 80))
    assert percent() == "80" and figures() == ("2496", "16.4", True)

    need = {"op": "set_need", "task": "T-INSTALL", "role": "Electrician", "count": 2,
            "origin": OWNER}  # fmt: skip
    cost = assistant.results()["cost"]
    assistant.change("set_staffing", need)
    needs = assistant.item("T-INSTALL")["needs"]
    assert [(n["role"], n["count"]) for n in needs] == [("Electrician", "2")]
    assert assistant.results()["cost"] == cost  # a need costs nothing until someone is named

    assistant.change(
        "set_staffing",
        {"op": "remove_assignment", "task": "T-DESIGN", "person": "P-ANA"},
        {"op": "remove_need", "task": "T-INSTALL", "role": "Electrician"},
    )
    assert percent() is None and figures() == ("1440", "14", False)
    assert assistant.item("T-INSTALL")["needs"] == []


def test_to282_unknown_people_and_impossible_percentages_are_refused(assistant: Assistant) -> None:
    """TO #282: the reason says to add the person first, or what a percentage can be (D4)."""
    nobody = assistant.refusal("set_staffing", assign("T-INSTALL", "P-NOBODY", 50))
    assert nobody["code"] == "NOT_FOUND" and "P-NOBODY" in nobody["reason"]
    assert "add" in nobody["reason"].lower()
    for percent in (0, 150):
        refused = assistant.refusal("set_staffing", assign("T-INSTALL", "P-ANA", percent))
        assert str(percent) in refused["reason"] and "100" in refused["reason"], refused


def test_to283_a_staffing_need_is_nobodys_loading(assistant: Assistant) -> None:
    """TO #283: a need changes nobody's loading; a named person's overlap is an overload."""
    before = assistant.snapshot()["loading"]["people"]
    assistant.change(
        "set_staffing",
        {"op": "set_need", "task": "T-REWIRE", "role": "Electrician", "count": 1, "origin": OWNER},
    )
    assert [n["role"] for n in assistant.item("T-REWIRE")["needs"]] == ["Electrician"]
    assert assistant.snapshot()["loading"]["people"] == before

    assistant.change("set_staffing", assign("T-REWIRE", "P-BEN", 100))
    ben = assistant.results("P-BEN")["people"][0]
    assert ben["overloaded"] is True and ben["peak"] == "200"
    # Shared by two people the rewiring takes 6 days, over the plumbing and then the tiling.
    assert {t["id"] for o in ben["overloads"] for t in o["tasks"]} == {
        "T-REWIRE", "T-PLUMB", "T-TILES",
    }  # fmt: skip
    assert person_loading(assistant.snapshot(), "P-BEN")["overloaded"] is True
