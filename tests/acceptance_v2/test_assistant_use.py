"""Using the planner from an assistant, and asking it questions: TO #264-#271 (M17, #339).

What the owner sees in the viewer (#265, #266) is Playwright's (M18) and how a real assistant
behaves (#264, #269, #271) is checked in the assistant runs (M19).
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from .helpers import build, check, fixture, person_loading, planner, row
from .mcp_client import OWNER, TOOLS, Assistant

CHAIN = [
    "T-SURVEY", "T-DESIGN", "T-PERMIT-APP", "T-PERMIT-WAIT", "M-PERMIT", "T-DEMO",
    "T-REWIRE", "T-PLASTER", "T-PAINT", "T-INSTALL", "T-CLEAN", "M-HANDOVER",
]  # fmt: skip


def add_task(name: str, parent: str = "G-WORKS", **more: Any) -> dict[str, Any]:
    return {"op": "add_item", "kind": "task", "name": name, "parent": parent,
            "origin": OWNER, **more}  # fmt: skip


def test_to264_a_plan_is_read_and_changed_with_the_tools_alone(assistant: Assistant) -> None:
    """TO #264: reads answer, a task gets its size, the service writes, the plan is clean."""
    assert assistant.tool_names() == set(TOOLS)
    before = assistant.files()
    with assistant.events() as wait:
        assert assistant.call("plan_overview")["project"]["name"] == "House renovation"
        assert assistant.item("T-REWIRE")["name"] == "Electrical rewiring"
        assert assistant.files() == before  # reading writes nothing

        added = assistant.change("change_wbs", add_task("Skip hire"))
        task = added["created"][0]["id"]
        assistant.change(
            "set_sizing", {"op": "set_sizing", "id": task, "duration": "2d", "origin": OWNER}
        )
        # Each write is one the service announced, as the assistant's.
        first = wait(lambda name, data: name == "changed" and "added" in data["summary"])
        second = wait(lambda name, data: name == "changed" and "sizing" in data["summary"])
    after = assistant.files()
    written = {name for name in after if after[name] != before.get(name)}
    assert written == {"wbs/20-works.yaml"} == {*first["files"], *second["files"]}
    assert {first["author"], second["author"]} == {"owner-chat"}

    duration = assistant.item(task)["values"]["duration"]
    assert duration["value"] == "2d" and duration["origin"]["kind"] == "owner"
    done = planner("check", assistant.folder)
    assert done.returncode == 0 and "No problems found." in done.stdout, done.stdout


def test_to265_a_change_is_pushed_to_the_open_viewer(assistant: Assistant) -> None:
    """TO #265: without a request from the page, it is told of the change and the new snapshot."""
    old = assistant.snapshot()["meta"]["snapshot_id"]
    with assistant.events() as wait:
        answer = assistant.change("change_wbs", add_task("Skip hire"))
        task = answer["created"][0]["id"]
        changed = wait(lambda name, _: name == "changed")
        assert {"kind": "task", "id": task, "change": "added"} in changed["items"]
        ready = wait(lambda name, data: name == "ready" and data["snapshot_id"] != old)
    snap = assistant.snapshot()
    assert snap["meta"]["snapshot_id"] == ready["snapshot_id"]
    assert row(snap, task)["name"] == "Skip hire"


@pytest.mark.perf
def test_to265_a_change_to_10000_tasks_is_pushed_within_5_seconds(
    tmp_path: Path, assistant_on: Callable[[Path], Assistant]
) -> None:
    """TO #265: from the tool's answer to the new snapshot, on the 10,000-task variant."""
    folder = tmp_path / "large"
    script = fixture("assistant") / "make_large.py"
    subprocess.run([sys.executable, str(script), str(folder)], check=True, timeout=120)
    assistant = assistant_on(folder)
    old = assistant.snapshot()["meta"]["snapshot_id"]
    with assistant.events() as wait:
        assistant.change("change_wbs", add_task("Skip hire"))
        answered = time.monotonic()
        wait(lambda name, data: name == "ready" and data["snapshot_id"] != old, 60)
        assert time.monotonic() - answered < 5


def test_to266_the_owner_edits_in_the_viewer_while_the_assistant_works(
    assistant: Assistant,
) -> None:
    """TO #266: every change of both is in the files; neither is refused or reverted."""
    snap = assistant.snapshot()
    title = snap["register"]["rows"][0]
    answers: list[dict[str, Any]] = []
    working, edited = threading.Event(), threading.Event()

    def work() -> None:
        """Add tasks without a pause from before the owner's edits until after them."""
        last = False
        while not last:
            last = edited.is_set()
            answers.append(assistant.send("change_wbs", add_task(f"Extra {len(answers)}")))
            working.set()

    thread = threading.Thread(target=work)
    thread.start()
    try:
        assert working.wait(30)
        renamed = assistant.viewer_edit(
            op="set_row_text",
            row={"index": title["index"], "fingerprint": title["fingerprint"]},
            text="From our brief",
        )
        hours = assistant.viewer_edit(
            op="set_calendar",
            key="hours_per_day",
            value="7",
            fingerprint=snap["project"]["calendar_fingerprint"],
        )
    finally:
        edited.set()
        thread.join(60)
    assert renamed.status_code == 200, renamed.text
    assert hours.status_code == 200, hours.text
    assert len(answers) >= 2 and all(a["ok"] for a in answers), answers

    assert assistant.data("register.yaml")["rows"][0] == {"title": "From our brief"}
    assert assistant.data("plan.yaml")["calendar"]["hours_per_day"] == 7
    works = [i["name"] for i in assistant.entry("G-WORKS")["items"]]
    assert [n for n in works if n.startswith("Extra")] == [
        f"Extra {n}" for n in range(len(answers))
    ]
    assert check(assistant.folder) == []


def test_to267_every_kind_of_plan_data_is_changed_through_the_tools(
    tmp_path: Path, assistant: Assistant
) -> None:
    """TO #267: one change of each kind (M5 and M6) is in the plan; the plan stays clean."""
    a = assistant
    # M5
    task = a.change("change_wbs", add_task("Skip hire"))["created"][0]["id"]
    a.change("set_sizing", {"op": "set_sizing", "id": task, "effort": "2d", "origin": OWNER})
    a.change("set_dependencies", {"op": "add_dependency", "predecessor": "T-DEMO",
                                  "successor": task, "origin": OWNER})  # fmt: skip
    a.change("set_staffing", {"op": "set_assignment", "task": task, "person": "P-DAN",
                              "percent": 50, "origin": OWNER},
             {"op": "set_need", "task": task, "role": "Labourer", "count": 2,
              "origin": OWNER})  # fmt: skip
    req = a.change("change_requirements", {"op": "add_requirement", "origin": OWNER,
                                           "statement": "The skip shall be covered."})  # fmt: skip
    req_id = req["created"][0]["id"]
    a.change("arrange_register", {"op": "add_row", "kind": "title", "text": "Site"},
             {"op": "add_column", "name": "Phase", "label": "phase"},
             {"op": "set_tag", "row": {"id": req_id}, "column": "@phase",
              "value": "Works"})  # fmt: skip
    entry = a.entry(task)
    assert entry["name"] == "Skip hire" and entry["effort"] == "2d"
    assert [d["item"] for d in entry["after"]] == ["T-DEMO"]
    assert [(p["person"], p["percent"]) for p in entry["people"]] == [("P-DAN", 50)]
    assert [(n["role"], n["count"]) for n in entry["needs"]] == [("Labourer", 2)]
    assert a.record(req_id)["statement"] == "The skip shall be covered."
    register = a.data("register.yaml")
    assert {"title": "Site"} in register["rows"]
    assert register["columns"] == [{"id": "phase", "name": "Phase"}]
    assert next(r for r in register["rows"] if r.get("req") == req_id)["tags"] == {"phase": "Works"}

    # M6
    a.change("change_people", {"op": "add_person", "name": "Marie", "origin": OWNER},
             {"op": "set_person", "id": "P-EVA", "field": "hourly_rate", "value": "42",
              "origin": OWNER})  # fmt: skip
    a.change("change_sprints",
             {"op": "add_series", "name": "Network sprints", "sprint_length": "1w",
              "parent": "G-IT", "start": "2027-06-07", "label": "net", "origin": OWNER},
             {"op": "add_track", "series": "@net", "name": "Network", "label": "team",
              "members": [{"person": "P-ANA"}], "origin": OWNER},
             {"op": "add_backlog_item", "name": "Test the sockets", "estimate": "2pd",
              "track": "@team", "label": "test", "origin": OWNER},
             {"op": "place_item", "item": "@test", "sprint": "A1"})  # fmt: skip
    a.change("change_calendar", {"op": "set_calendar", "key": "hours_per_day", "value": "7"})
    a.change("change_settings", {"op": "set_setting", "key": "currency", "value": "GBP"})
    assert a.person("P-MARIE")["name"] == "Marie" and a.person("P-EVA")["hourly_rate"] == 42
    series = a.data("sprints.yaml")["sprint_series"][-1]
    assert series["name"] == "Network sprints" and series["tracks"][0]["name"] == "Network"
    backlog = a.data("backlog.yaml")["backlog"][-1]
    assert backlog["name"] == "Test the sockets"
    assert series["placements"] == {"A1": [backlog["id"]]}
    plan = a.data("plan.yaml")
    assert plan["calendar"]["hours_per_day"] == 7 and plan["project"]["currency"] == "GBP"
    assert check(a.folder) == []

    other = tmp_path / "Office move"
    a.call("plans", action="create", folder=str(other), name="Office move", start="2027-03-01")
    assert a.folder == other.resolve()


# ============================================================================ questions


def test_to268_the_figures_are_those_of_the_viewer(assistant: Assistant) -> None:
    """TO #268: dates, costs, loading, overloads and gaps equal the snapshot's."""

    def compare() -> None:
        snap = assistant.snapshot()
        plan = assistant.results()
        keys = ("start", "finish", "finish_complete", "effort_days", "cost", "cost_complete")
        assert {k: plan[k] for k in keys} == {k: snap["totals"][k] for k in keys}
        assert [(g["id"], g["missing"]) for g in plan["gaps"]] == [
            (g["item"], [m["label"] for m in g["missing"]]) for g in snap["gaps"]
        ]
        for item in ("G-WORKS", "T-REWIRE", "T-PAINT"):
            told, shown = assistant.results(item), row(snap, item)["results"]
            for k in ("start", "finish", "effort_days", "cost", "cost_complete"):
                assert told[k] == shown.get(k), (item, k)
        for p in snap["people"]:
            told = assistant.results(p["id"])["people"][0]
            shown = person_loading(snap, p["id"])
            assert told["peak"] == shown["peak_percent"], p["id"]
            assert told["overloaded"] is shown["overloaded"]
            assert told["tasks"] == shown["tasks"]
            assert len(told["overloads"]) == len(shown["overloads"])

    compare()
    assert assistant.results()["cost"] == "20280"  # as worked out by hand (the fixture's README)
    # The same with an overload and gaps: incomplete is said on both sides.
    assistant.change(
        "set_staffing",
        {"op": "set_assignment", "task": "T-REWIRE", "person": "P-BEN", "percent": 100,
         "origin": OWNER},
    )  # fmt: skip
    assert assistant.results("P-BEN")["people"][0]["overloaded"] is True
    assistant.change("set_sizing", {"op": "clear_sizing", "id": "T-PAINT"})
    plan = assistant.results()
    assert plan["complete"] is False and [g["id"] for g in plan["gaps"]] == ["T-PAINT"]
    compare()


def test_to269_the_driving_chain_is_the_one_worked_out_by_hand(assistant: Assistant) -> None:
    """TO #269: the chain with its links; only a task on it moves the end."""
    answer = assistant.call("explain_date")
    assert answer["date"] == "2027-05-05T16:00"
    chain = answer["chain"]
    assert [link["id"] for link in chain] == CHAIN
    assert chain[0]["starts_at"] == {"kind": "plan_start", "date": "2027-03-01T08:00"}
    links = [step["link"] for step in chain[:-1]]
    assert [(link["type"], link["lag"]) for link in links] == [("FS", None)] * (len(CHAIN) - 1)
    # A lag is told too: the inspection waits two days after the rewiring.
    waits = assistant.call("explain_date", id="T-INSPECT", which="start")["chain"]
    rewiring = next(step for step in waits if step["id"] == "T-REWIRE")
    assert (rewiring["link"]["type"], rewiring["link"]["lag"]) == ("FS", "2d")

    def lengthen(task: str, effort: str) -> str:
        assistant.change(
            "set_sizing", {"op": "set_sizing", "id": task, "effort": effort, "origin": OWNER}
        )
        return assistant.finish()

    assert lengthen("T-REWIRE", "14d") == "2027-05-07T16:00"
    assert lengthen("T-PLUMB", "7d") == "2027-05-07T16:00"


def test_to270_an_answer_reflects_the_change_made_just_before(assistant: Assistant) -> None:
    """TO #270: the question right after an edit in the viewer is answered with it."""
    assert assistant.finish() == "2027-05-05T16:00"
    fingerprint = assistant.item("T-PLASTER")["fingerprint"]
    saved = assistant.viewer_edit(
        op="set_sizing", id="T-PLASTER", duration="6d", fingerprint=fingerprint, origin=OWNER
    )
    assert saved.status_code == 200, saved.text
    finish = assistant.finish()
    assert finish == "2027-05-07T16:00" == build(assistant.folder)["totals"]["finish"]


def test_to271_incomplete_results_say_so_and_name_the_tasks(assistant: Assistant) -> None:
    """TO #271: an unsized task and one without people make the end and the cost incomplete."""
    assistant.change("set_sizing", {"op": "clear_sizing", "id": "T-PAINT"})
    assistant.change(
        "set_staffing", {"op": "remove_assignment", "task": "T-TILES", "person": "P-BEN"}
    )
    plan = assistant.results()
    assert plan["complete"] is plan["finish_complete"] is plan["cost_complete"] is False
    assert {m["id"]: m["missing"] for m in plan["missing"]} == {
        "T-PAINT": ["sizing"],
        "T-TILES": ["people"],
    }
    assert assistant.call("explain_date")["complete"] is False
    # Neither task is given a date or a cost.
    for task in ("T-PAINT", "T-TILES"):
        told = assistant.results(task)
        assert told["complete"] is False and told["finish"] is None and not told["cost"], told
