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

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
import yaml
from test_tools_m5 import CATALOGUE, FIXTURE, TODAY, TOOLS, Live, _call, ok, refused, schema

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
    if _edit_layer_takes_origin():  # the provenance of the value, as sent
        assert marie["provenance"]["hourly_rate"] == {"kind": "owner", "by": "owner", "date": TODAY}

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
