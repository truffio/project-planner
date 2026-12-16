"""The M6 tools through the SDK's client against a test service (M14, #336).

Same set-up as ``test_tools_m5.py`` (a copy of the ``assistant`` fixture served by the real app
and uvicorn, the tools called over Streamable HTTP with the SDK's own client); its ``Live``
helper is used as it is.

Implementation tests of #336:

* Each tool: a valid call, a refusal with the reason of the viewer (the edit layer's message,
  nothing saved), and NEEDS_CONFIRMATION where a person on tasks or tracks is deleted.
* ``plans``: ``create`` writes ``plan.yaml`` and ``AGENTS.md`` and opens the plan; ``open``
  switches the service's plan; ``list`` gives the recent plans.
"""

from __future__ import annotations

import datetime as dt
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
import yaml
from test_tools_m5 import FIXTURE, TODAY, TOOLS, Live, _call, ok, refused, schema

from project_planner.edits import PlanFiles, apply_change, decode
from project_planner.mcp.tools.people import _edit_layer_takes_origin
from project_planner.planfiles.loader import plan_file_paths

OWNER = {"kind": "owner"}


@pytest.fixture
def svc(tmp_path: Path) -> Iterator[Live]:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    live = Live(folder)
    try:
        live.start()
        yield live
    finally:
        if live.thread.is_alive():
            live.stop()
        live.sock.close()
    project = live.app.state.workspace.project
    assert project is None or not project.service.threads_alive


def viewer_reason(request: dict[str, Any]) -> str:
    """The message the viewer gets for the same operation (``/api/edit``'s edit layer)."""
    texts = {n: decode((FIXTURE / n).read_bytes()) for n in plan_file_paths(FIXTURE)}
    result = apply_change(PlanFiles(texts), request, author="owner-viewer")
    assert not result.ok, result.answer
    return str(result.answer["problem"]["message"])


def person(svc: Live, person_id: str) -> dict[str, Any]:
    data = yaml.safe_load(svc.text("plan.yaml"))
    return next(p for p in data["people"] if p["id"] == person_id)


def fingerprint(svc: Live, item_id: str) -> str:
    return str(svc.call("get_item", {"id": item_id})["item"]["fingerprint"])


# ============================================================================ change_people


def test_change_people_adds_changes_and_removes_with_origins_and_labels(svc: Live) -> None:
    answer = ok(
        svc.call(
            "change_people",
            {
                "changes": [
                    {"op": "add_person", "name": "Marie", "role": "Tiler", "hourly_rate": "65",
                     "label": "m", "origin": OWNER},
                    {"op": "set_person", "id": "@m", "field": "description",
                     "value": "Does the bathroom", "origin": OWNER},
                    {"op": "set_person", "id": "P-EVA", "field": "hourly_rate", "value": "42",
                     "origin": OWNER},
                    {"op": "set_person", "id": "P-EVA", "field": "role", "value": "Decorator",
                     "origin": OWNER},
                ]
            },
        )
    )  # fmt: skip
    assert answer["created"] == [{"index": 0, "label": "m", "id": "P-MARIE"}]
    assert "person" in answer["summary"]
    marie = person(svc, "P-MARIE")
    assert marie["name"] == "Marie" and marie["hourly_rate"] == 65
    assert marie["description"] == "Does the bathroom"
    eva = person(svc, "P-EVA")
    assert eva["hourly_rate"] == 42 and eva["role"] == "Decorator"
    # Every origin of the call is the owner's: the assistant did what the owner said.
    assert svc.last_change()["by"] == "owner-chat"
    if _edit_layer_takes_origin():  # an add writes its origin as the person's entry item
        assert marie["provenance"]["item"] == {"kind": "owner", "by": "owner", "date": TODAY}
        assert marie["provenance"]["description"] == {"kind": "owner", "by": "owner", "date": TODAY}

    # A rate from a document or a proposal: written with its origin once the edit layer takes
    # one on people; until then refused, so that a guess never looks like the owner's word.
    proposal = {"kind": "proposed", "note": "typical local rate"}
    propose = {"op": "set_person", "id": "P-EVA", "field": "hourly_rate", "value": "38",
               "origin": proposal}  # fmt: skip
    answer = svc.call("change_people", {"changes": [propose]})
    if _edit_layer_takes_origin():
        ok(answer)
        assert person(svc, "P-EVA")["provenance"]["hourly_rate"]["kind"] == "proposed"
    else:
        assert "proposal" in refused(answer, "NOT_ALLOWED", 0)
        assert person(svc, "P-EVA")["hourly_rate"] == 42

    # null removes the rate (correct when it is unknown): a gap, not a guess.
    ok(
        svc.call(
            "change_people",
            {"changes": [{"op": "set_person", "id": "P-MARIE", "field": "hourly_rate",
                          "value": None}]},
        )
    )  # fmt: skip
    assert "hourly_rate" not in person(svc, "P-MARIE")
    assert svc.last_change()["by"] == "assistant"

    # A person nobody depends on is deleted at once, without confirmation.
    deleted = ok(svc.call("change_people", {"changes": [{"op": "delete_person", "id": "P-MARIE"}]}))
    assert {(c["id"], c["change"]) for c in deleted["changed"]} == {("P-MARIE", "deleted")}
    assert "P-MARIE" in yaml.safe_load(svc.text("plan.yaml"))["retired_ids"]
    assert svc.call("find", {"text": "Marie"})["items"] == []


def test_change_people_refuses_with_the_viewers_reason_and_saves_nothing(svc: Live) -> None:
    before = svc.files()
    bad_rate = {"op": "set_person", "id": "P-EVA", "field": "hourly_rate", "value": "lots",
                "origin": OWNER}  # fmt: skip
    reason = refused(svc.call("change_people", {"changes": [bad_rate]}), "INVALID_VALUE", 0)
    viewer = viewer_reason(
        {"op": "set_person", "id": "P-EVA", "fingerprint": fingerprint(svc, "P-EVA"),
         "field": "hourly_rate", "value": "lots"}
    )  # fmt: skip
    assert viewer in reason and "Nothing was saved" in reason

    nobody = {"op": "set_person", "id": "P-NOPE", "field": "name", "value": "X", "origin": OWNER}
    answer = svc.call("change_people", {"changes": [bad_rate | {"value": "50"}, nobody]})
    assert "P-NOPE" in refused(answer, "NOT_FOUND", 1)
    unnamed = {"op": "add_person", "name": " ", "origin": OWNER}
    refused(svc.call("change_people", {"changes": [unnamed]}), "INVALID_VALUE", 0)
    missing = {"op": "add_person", "role": "Tiler", "origin": OWNER}
    assert "name" in refused(svc.call("change_people", {"changes": [missing]}), "INVALID_REQUEST")
    assert svc.files() == before


def test_deleting_a_person_on_tasks_and_tracks_asks_first(svc: Live) -> None:
    before = svc.files()
    delete = {"op": "delete_person", "id": "P-CARA"}  # a member of the track C
    asked = svc.call("change_people", {"changes": [delete]})["needs_confirmation"]
    assert asked["index"] == 0 and asked["item"] == {"id": "P-CARA", "name": "Cara"}
    assert {"C", "T-DEMO"} <= {d["id"] for d in asked["dependents"]}  # the track and tasks
    assert "confirmed: true" in asked["reason"] and "Nothing was saved" in asked["reason"]
    assert svc.files() == before

    eva = svc.call("change_people", {"changes": [{"op": "delete_person", "id": "P-EVA"}]})
    dependents = eva["needs_confirmation"]["dependents"]
    assert dependents and all(d["how"] for d in dependents)
    on_tasks = {d["id"] for d in dependents}
    assert on_tasks and svc.files() == before
    assert any("P-EVA" in str(svc.item(t)["people"]) for t in on_tasks)

    # The owner agreed: the person goes, and is taken off the tasks and tracks too.
    ok(svc.call("change_people", {"changes": [{**delete, "confirmed": True}]}))
    ok(svc.call("change_people", {"changes": [{"op": "delete_person", "id": "P-EVA",
                                               "confirmed": True}]}))  # fmt: skip
    plan = yaml.safe_load(svc.text("plan.yaml"))
    assert {p["id"] for p in plan["people"]} == {"P-ANA", "P-BEN", "P-DAN"}
    assert {"P-CARA", "P-EVA"} <= set(plan["retired_ids"])
    assert "P-EVA" not in svc.text("wbs/30-finishing.yaml")
    assert "P-CARA" not in svc.text("sprints.yaml")


def test_change_people_answers_a_conflict_when_the_person_changed_meanwhile(svc: Live) -> None:
    stale = fingerprint(svc, "P-EVA")
    ok(svc.call("change_people", {"changes": [{"op": "set_person", "id": "P-EVA",
                                               "field": "role", "value": "Decorator",
                                               "origin": OWNER}]}))  # fmt: skip
    before = svc.files()
    change = {"op": "set_person", "id": "P-EVA", "field": "role", "value": "Plasterer",
              "fingerprint": stale, "origin": OWNER}  # fmt: skip
    conflict = svc.call("change_people", {"changes": [change]})["conflict"]
    assert conflict["item"]["id"] == "P-EVA" and "get_item" in conflict["reason"]
    assert svc.files() == before


# ============================================================================ change_sprints


def sprints_data(svc: Live) -> dict[str, Any]:
    return yaml.safe_load(svc.text("sprints.yaml"))  # type: ignore[no-any-return]


def test_change_sprints_sets_up_series_tracks_backlog_and_placements(svc: Live) -> None:
    changes = [
        {"op": "add_series", "name": "Development sprints", "sprint_length": "2w",
         "parent": "G-IT", "start": "2027-06-07", "label": "dev", "origin": OWNER},
        {"op": "add_track", "series": "@dev", "name": "Network team", "label": "net",
         "members": [{"person": "P-ANA"}, {"person": "P-BEN", "percent": 50}], "origin": OWNER},
        {"op": "add_backlog_item", "name": "Network plan", "label": "plan", "origin": OWNER},
        {"op": "add_backlog_item", "name": "Pull the cables", "parent": "@plan",
         "estimate": "6pd", "track": "@net", "label": "pull",
         "origin": {"kind": "proposed", "note": "two people for a day or so"}},
        {"op": "place_item", "item": "@pull", "sprint": "A2"},
    ]  # fmt: skip
    answer = ok(svc.call("change_sprints", {"changes": changes}))
    created = {c["label"]: c["id"] for c in answer["created"] if "label" in c}
    assert set(created) == {"dev", "net", "plan", "pull"}
    series = next(s for s in sprints_data(svc)["sprint_series"] if s["id"] == created["dev"])
    assert series["sprint_length"] == "2w" and series["parent"] == "G-IT"
    assert series["provenance"]["item"] == {"kind": "owner", "by": "owner", "date": TODAY}
    assert [m["person"] for m in series["tracks"][0]["members"]] == ["P-ANA", "P-BEN"]
    assert list(series["placements"].values()) == [[created["pull"]]]
    # The snapshot has the series with its sprints; the backlog item is placed.
    found = svc.call("find", {"kind": ["sprint_series", "track", "backlog_item"]})["items"]
    assert {created["dev"], created["net"], created["pull"]} <= {i["id"] for i in found}
    assert svc.last_change()["by"] == "assistant"  # one origin is proposed

    more = [
        {"op": "set_backlog_item", "id": "F-SHELVES", "field": "estimate", "value": "3pd",
         "origin": OWNER},
        {"op": "move_backlog_item", "id": "F-SKIRTING", "parent": "E-JOBS",
         "place_after": "F-DOORS"},
        {"op": "unplace_item", "item": "F-DOORS"},
        {"op": "place_item", "item": "F-SHELVES", "sprint": "C2"},
        {"op": "set_series", "id": "S-JOBS", "field": "focus_factor", "value": "0.7",
         "origin": OWNER},
        {"op": "set_track", "id": "C", "name": "Carpenters", "origin": OWNER},
    ]  # fmt: skip
    ok(svc.call("change_sprints", {"changes": more}))
    data = sprints_data(svc)
    jobs = next(s for s in data["sprint_series"] if s["id"] == "S-JOBS")
    assert jobs["tracks"][0]["name"] == "Carpenters" and jobs["focus_factor"] == 0.7
    assert jobs["placements"] == {"C2": ["F-SHELVES"]}
    items = yaml.safe_load(svc.text("backlog.yaml"))["backlog"][0]["items"]
    assert [i["id"] for i in items] == ["F-DOORS", "F-SKIRTING", "F-SHELVES"]
    assert items[2]["estimate"] == "3pd"


def test_change_sprints_refuses_with_a_reason_and_saves_nothing(svc: Live) -> None:
    before = svc.files()
    no_unit = {"op": "add_backlog_item", "name": "Paint the fence", "estimate": "4",
               "origin": OWNER}  # fmt: skip
    reason = refused(svc.call("change_sprints", {"changes": [no_unit]}), "INVALID_VALUE", 0)
    assert "unit" in reason or "pd" in reason
    weeks = {"op": "add_series", "name": "Odd", "sprint_length": "2d", "origin": OWNER}
    refused(
        svc.call("change_sprints", {"changes": [no_unit | {"estimate": "4pd"}, weeks]}),
        "INVALID_VALUE",
        1,
    )
    nobody = {"op": "add_track", "series": "S-JOBS", "name": "Ghosts",
              "members": [{"person": "P-NOPE"}], "origin": OWNER}  # fmt: skip
    assert "P-NOPE" in refused(svc.call("change_sprints", {"changes": [nobody]}), "NOT_FOUND", 0)
    place = {"op": "place_item", "item": "F-DOORS", "sprint": "Z9"}
    refused(svc.call("change_sprints", {"changes": [place]}), "NOT_FOUND", 0)
    wrong_shape = {"op": "place_item", "item": "F-DOORS"}
    assert "sprint" in refused(
        svc.call("change_sprints", {"changes": [wrong_shape]}), "INVALID_REQUEST", 0
    )
    assert svc.files() == before


def test_removing_a_series_or_backlog_item_others_depend_on_asks_first(svc: Live) -> None:
    before = svc.files()
    remove = {"op": "remove_series", "id": "S-JOBS"}
    asked = svc.call("change_sprints", {"changes": [remove]})["needs_confirmation"]
    assert asked["item"]["id"] == "S-JOBS" and asked["dependents"]
    assert "confirmed: true" in asked["reason"] and svc.files() == before
    epic = svc.call("change_sprints", {"changes": [{"op": "delete_backlog_item", "id": "E-JOBS"}]})
    assert {"F-DOORS"} <= {d["id"] for d in epic["needs_confirmation"]["dependents"]}
    assert svc.files() == before

    answer = ok(svc.call("change_sprints", {"changes": [{**remove, "confirmed": True}]}))
    assert ("S-JOBS", "deleted") in {(c["id"], c["change"]) for c in answer["changed"]}
    assert "sprint_series" not in sprints_data(svc) or not sprints_data(svc)["sprint_series"]


# ============================================================================ change_calendar


def plan_yaml(svc: Live) -> dict[str, Any]:
    return yaml.safe_load(svc.text("plan.yaml"))  # type: ignore[no-any-return]


def calendar_print(svc: Live) -> str:
    return str(svc.service.current.data["project"]["calendar_fingerprint"])


def test_change_calendar_sets_the_week_adds_holidays_and_resets_a_key(svc: Live) -> None:
    holidays = [
        {"date": "2027-04-05", "name": "Easter Monday"},
        {"date": "2027-12-24", "name": "Christmas Eve"},
        {"date": "2027-12-25", "name": "Christmas Day"},
        {"date": "2027-12-26", "name": "Boxing Day"},
    ]
    answer = ok(
        svc.call(
            "change_calendar",
            {
                "changes": [
                    {"op": "set_calendar", "key": "working_weekdays", "value": "Sun-Thu"},
                    {"op": "set_calendar_days", "key": "holidays", "days": holidays},
                    {"op": "set_calendar", "key": "hours_per_day", "value": None},
                ]
            },
        )
    )
    assert "calendar" in answer["summary"]
    calendar = plan_yaml(svc)["calendar"]
    assert calendar["working_weekdays"] == ["Mon", "Tue", "Wed", "Thu", "Sun"]
    assert [h["name"] for h in calendar["holidays"]][1:] == [
        "Christmas Eve",
        "Christmas Day",
        "Boxing Day",
    ]
    assert "hours_per_day" not in calendar  # the reset key is removed
    assert calendar["exceptions"] == [
        {"date": dt.date(2027, 4, 10), "kind": "working", "name": "Saturday shift"}
    ]
    assert svc.last_change()["by"] == "assistant"  # no origin: the calendar carries none
    # The schedule is recomputed on the new calendar (the snapshot's settings).
    assert svc.service.wait_built(30)
    settings = svc.service.current.data["project"]["settings"]
    assert settings["working_weekdays"]["value"] == ["Mon", "Tue", "Wed", "Thu", "Sun"]
    assert settings["hours_per_day"]["default"] is True
    assert settings["holidays"]["value"][-1]["name"] == "Boxing Day"

    # An empty list removes all the exceptions.
    ok(svc.call("change_calendar", {"changes": [
        {"op": "set_calendar_days", "key": "exceptions", "days": []}]}))  # fmt: skip
    assert "exceptions" not in plan_yaml(svc)["calendar"]


def test_change_calendar_refuses_with_the_reason_of_the_working_calendar_view(svc: Live) -> None:
    before = svc.files()
    cases = [
        ({"op": "set_calendar", "key": "hours_per_day", "value": "7.33"}, "INVALID_VALUE"),
        ({"op": "set_calendar", "key": "workday_start", "value": "18:00"}, "INVALID_VALUE"),
        (
            {"op": "set_calendar_days", "key": "exceptions", "days": [
                {"date": "2027-04-05", "kind": "working", "name": "Easter shift"}]},
            "INVALID_VALUE",
        ),
        ({"op": "set_calendar", "key": "working_weekdays", "value": "Funday"}, "INVALID_VALUE"),
    ]  # fmt: skip
    for change, code in cases:
        reason = refused(svc.call("change_calendar", {"changes": [change]}), code, 0)
        viewer = viewer_reason({**change, "fingerprint": calendar_print(svc)})
        assert viewer in reason and "Nothing was saved" in reason, (reason, viewer)
    # In a call of several changes, the refused one is named by its index and none is saved.
    good = {"op": "set_calendar", "key": "working_weekdays", "value": "Sun-Thu"}
    answer = svc.call("change_calendar", {"changes": [good, cases[0][0]]})
    refused(answer, "INVALID_VALUE", 1)
    assert "key" in refused(
        svc.call("change_calendar", {"changes": [{"op": "set_calendar", "value": "8"}]}),
        "INVALID_REQUEST",
        0,
    )
    assert svc.files() == before


# ============================================================================ change_settings


def test_change_settings_changes_each_setting_and_resets_to_defaults(svc: Live) -> None:
    answer = ok(
        svc.call(
            "change_settings",
            {
                "changes": [
                    {"op": "set_setting", "key": "name", "value": "Villa renovation"},
                    {"op": "set_setting", "key": "start", "value": "2027-04-05"},
                    {"op": "set_setting", "key": "currency", "value": "GBP"},
                    {"op": "set_setting", "key": "cost_report_unit", "value": "person_hours"},
                ]
            },
        )
    )
    assert "setting" in answer["summary"]
    project = plan_yaml(svc)["project"]
    assert project["name"] == "Villa renovation" and project["currency"] == "GBP"
    assert str(project["start"]) == "2027-04-05" and project["cost_report_unit"] == "person_hours"
    overview = svc.call("plan_overview")["project"]
    assert overview["name"] == "Villa renovation" and overview["currency"] == "GBP"

    ok(
        svc.call(
            "change_settings",
            {"changes": [{"op": "set_setting", "key": "currency", "value": None}]},
        )
    )
    assert "currency" not in plan_yaml(svc)["project"]  # back to the default (USD)
    assert svc.call("plan_overview")["project"]["currency"] == "USD"


def test_change_settings_refuses_with_the_reason_of_the_viewer(svc: Live) -> None:
    before = svc.files()
    cases = [
        {"op": "set_setting", "key": "start", "value": "2027-02-30"},
        {"op": "set_setting", "key": "cost_report_unit", "value": "furlongs"},
        {"op": "set_setting", "key": "currency", "value": "euro"},
        {"op": "set_setting", "key": "name", "value": None},
    ]
    for change in cases:
        reason = refused(svc.call("change_settings", {"changes": [change]}), "INVALID_VALUE", 0)
        assert viewer_reason(change) in reason and "Nothing was saved" in reason
    assert svc.files() == before


# ============================================================================ plans


@pytest.fixture
def plans_svc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Live]:
    """The service on a copy of the fixture, with its own settings folder (recent projects)."""
    monkeypatch.setenv("PLANNER_CONFIG_DIR", str(tmp_path / "config"))
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    live = Live(folder)
    try:
        live.start()
        yield live
    finally:
        if live.thread.is_alive():
            live.stop()
        live.sock.close()
    project = live.app.state.workspace.project
    assert project is None or not project.service.threads_alive


def call_plans(live: Live, args: dict[str, Any]) -> dict[str, Any]:
    """Call ``plans`` with the SDK's client; check the answer's form and schema."""
    result = anyio.run(_call, live.url, "plans", args)
    answer = result.structured_content
    assert isinstance(answer, dict)
    assert result.is_error is (answer["ok"] is not True)
    jsonschema.validate(answer, TOOLS["plans"]["answer"] if answer["ok"] else schema("Refused"))
    return answer


def open_folder(live: Live) -> Path:
    project = live.app.state.workspace.project
    assert project is not None
    return Path(project.folder).resolve()


def test_plans_create_writes_the_plan_files_and_opens_it(plans_svc: Live, tmp_path: Path) -> None:
    svc = plans_svc
    folder = tmp_path / "Office move"
    created = call_plans(
        svc,
        {"action": "create", "folder": str(folder), "name": "Office move", "start": "2027-03-01"},
    )
    assert created == {"ok": True, "folder": str(folder.resolve()), "name": "Office move"}
    # As File > New project: plan.yaml and AGENTS.md (and CLAUDE.md), and it is the open plan.
    plan = yaml.safe_load((folder / "plan.yaml").read_text(encoding="utf-8"))
    assert (
        plan["project"]["name"] == "Office move" and str(plan["project"]["start"]) == "2027-03-01"
    )
    assert (folder / "AGENTS.md").read_text(encoding="utf-8").startswith("# ")
    assert (folder / "CLAUDE.md").is_file()
    assert open_folder(svc) == folder.resolve()
    assert svc.service.wait_built(30)
    assert svc.call("plan_overview")["project"]["name"] == "Office move"

    # list: the recent plans, newest first.
    listed = call_plans(svc, {"action": "list"})
    assert listed["plans"][0] == {"name": "Office move", "folder": str(folder.resolve())}

    # open: the service's plan is the one opened; the tools now work on it.
    opened = call_plans(svc, {"action": "open", "folder": str(tmp_path / "plan")})
    assert opened == {
        "ok": True,
        "folder": str((tmp_path / "plan").resolve()),
        "name": "House renovation",
    }
    assert open_folder(svc) == (tmp_path / "plan").resolve()
    assert svc.service.wait_built(30)
    assert svc.call("plan_overview")["project"]["id"] == "RENO"
    listed = call_plans(svc, {"action": "list"})
    assert [p["name"] for p in listed["plans"]] == ["House renovation", "Office move"]


def test_plans_refuse_with_the_reason_of_the_file_menu(plans_svc: Live, tmp_path: Path) -> None:
    svc = plans_svc
    here = open_folder(svc)
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "notes.txt").write_text("x", encoding="utf-8")
    new = {"action": "create", "name": "X", "start": "2027-03-01"}
    cases = [
        ({"action": "open", "folder": str(tmp_path / "nowhere")}, "NOT_A_FOLDER", "no folder"),
        ({"action": "open", "folder": str(tmp_path / "taken")}, "NO_PLAN", "no plan.yaml"),
        ({"action": "open", "folder": "relative/path"}, "NOT_A_FOLDER", "full path"),
        ({**new, "folder": str(tmp_path / "taken")}, "CANNOT_CREATE", "not empty"),
        ({**new, "folder": str(tmp_path / "a" / "b")}, "CANNOT_CREATE", "does not exist"),
    ]
    for args, code, words in cases:
        answer = call_plans(svc, args)
        assert answer["refused"]["code"] == code and words in answer["refused"]["reason"], answer
    # Malformed calls are refused by the tool, before the service is asked.
    for args, words in [
        ({"action": "open"}, "folder"),
        ({"action": "create", "folder": str(tmp_path / "n"), "name": "X"}, "start"),
        (
            {"action": "create", "folder": str(tmp_path / "n"), "name": "X", "start": "March"},
            "start",
        ),
        ({"action": "list", "folder": "C:\\Plans"}, "folder"),
        ({"action": "delete"}, "list, open or create"),
    ]:
        answer = call_plans(svc, args)
        assert answer["refused"]["code"] == "INVALID_REQUEST", answer
        assert words in answer["refused"]["reason"]
    assert not (tmp_path / "n").exists() and not (tmp_path / "a").exists()
    assert open_folder(svc) == here  # nothing changed
