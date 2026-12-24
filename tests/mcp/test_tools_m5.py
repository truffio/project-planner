"""The M5 tools through the SDK's client against a test service (M13, #335).

Each test serves a copy of the ``assistant`` fixture with the real app (builder, watcher,
uvicorn on a free port) and the M13 server (:func:`project_planner.mcp.server.build_server`),
and calls the tools over Streamable HTTP with the SDK's own client, as an assistant does.

Implementation tests of #335:

* Each tool: a valid call, a refusal with its reason (nothing saved), and NEEDS_CONFIRMATION
  where a deletion has dependents.
* Origins: owner, source and proposed are written as sent; change tools never write
  ``confirmed`` (only ``confirm_values``, as the owner).
* Every answer matches the answer schemas of ``contract/mcp-tools.json``; the author of each
  write is ``assistant`` or ``owner-chat`` from the origins of the call.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
import yaml
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from project_planner.edits import PlanFiles, apply_change, decode, encode
from project_planner.mcp.server import build_server
from project_planner.planfiles.loader import plan_file_paths
from project_planner.service import create_app
from project_planner.service.guard import MCP_PATH
from project_planner.service.server import bind_socket, make_server
from project_planner.service.servicefile import ServiceAddress

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "plans" / "assistant"
TOKEN = "m13-test-token-0123456789abcdef"
CATALOGUE: dict[str, Any] = json.loads(
    (ROOT / "contract" / "mcp-tools.json").read_text(encoding="utf-8")
)
TOOLS = {t["name"]: t for t in CATALOGUE["tools"]}
CHANGE_ANSWERS = ["Ok", "Refused", "NeedsConfirmation", "Conflict", "Busy", "NoProject"]
TODAY = dt.date.today()


# ============================================================================ the service


class Live:
    """The real app with the M13 server on a copy of the fixture, run by uvicorn in a thread."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.sock = bind_socket("127.0.0.1", 0)
        port = self.sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}{MCP_PATH}"
        self.app = create_app(
            folder,
            force_polling=True,
            mcp_token=TOKEN,
            address=ServiceAddress("127.0.0.1", port),
            mcp_server=build_server,
        )
        self.server = make_server(self.app, log_level="warning", graceful_timeout=3)
        self.thread = threading.Thread(
            target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True
        )

    @property
    def service(self) -> Any:
        return self.app.state.workspace.project.service

    def start(self) -> None:
        self.thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            assert self.thread.is_alive() and time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.02)
        while self.service.current.build_number == 0:
            assert time.monotonic() < deadline, "no snapshot"
            time.sleep(0.05)
        assert self.service.wait_watching(10)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(20)
        self.sock.close()
        assert not self.thread.is_alive(), "uvicorn did not stop"

    # ------------------------------------------------------------------ calling the tools

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a tool with the SDK's client; check the answer's form and schema."""
        result = anyio.run(_call, self.url, name, args or {})
        answer = result.structured_content
        assert isinstance(answer, dict)
        assert result.is_error is (answer["ok"] is not True)
        block = result.content[0]
        assert isinstance(block, types.TextContent) and json.loads(block.text) == answer
        if TOOLS[name]["kind"] == "read" and answer["ok"]:
            jsonschema.validate(answer, TOOLS[name]["answer"])
        elif TOOLS[name]["kind"] == "read":
            jsonschema.validate(answer, schema("Refused"))
        else:
            jsonschema.validate(answer, {**CATALOGUE, "anyOf": [_ref(n) for n in CHANGE_ANSWERS]})
        return answer

    # ------------------------------------------------------------------ the plan

    def files(self) -> dict[str, bytes]:
        return {
            str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob("*.yaml")
        }

    def text(self, name: str) -> str:
        return (self.folder / name).read_text(encoding="utf-8")

    def item(self, item_id: str) -> dict[str, Any]:
        """The item's entry as written in its wbs/ file."""
        for path in sorted((self.folder / "wbs").glob("*.yaml")):
            found = _find(yaml.safe_load(path.read_text(encoding="utf-8")), item_id)
            if found is not None:
                return found
        raise KeyError(item_id)

    def record(self, record_id: str) -> dict[str, Any]:
        data = yaml.safe_load(self.text("requirements.yaml"))
        return next(r for r in data["requirements"] if r["id"] == record_id)

    def last_change(self) -> dict[str, Any]:
        """``meta.last_change`` once the last write is built."""
        assert self.service.wait_built(30)
        change: dict[str, Any] = self.service.current.data["meta"]["last_change"]
        return change


async def _call(url: str, name: str, args: dict[str, Any]) -> types.CallToolResult:
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with (
        create_mcp_http_client(headers=headers) as http,
        Client(streamable_http_client(url, http_client=http), mode="legacy") as client,
    ):
        return await client.call_tool(name, args)


def _ref(name: str) -> dict[str, Any]:
    return {"$ref": f"#/answers/$defs/{name}"}


def schema(name: str) -> dict[str, Any]:
    return {**CATALOGUE, **_ref(name)}


def _find(node: Any, item_id: str) -> dict[str, Any] | None:
    if isinstance(node, dict):
        if node.get("id") == item_id:
            return node
        node = node.get("items") or []
    if isinstance(node, list):
        for child in node:
            found = _find(child, item_id)
            if found is not None:
                return found
    return None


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


def refused(answer: dict[str, Any], code: str, index: int | None = None) -> str:
    """The reason of a refusal with ``code`` (and ``index``)."""
    assert answer["ok"] is False and "refused" in answer, answer
    assert answer["refused"]["code"] == code, answer
    if index is not None:
        assert answer["refused"]["index"] == index, answer
    reason: str = answer["refused"]["reason"]
    return reason


def ok(answer: dict[str, Any]) -> dict[str, Any]:
    assert answer["ok"] is True, answer
    assert answer["summary"]
    return answer


# ============================================================================ read tools


def test_read_tools_answer_from_the_snapshot_and_refuse_with_reasons(svc: Live) -> None:
    overview = svc.call("plan_overview")
    assert overview["project"]["id"] == "RENO" and overview["proposed"] == 7
    found = svc.call("find", {"text": "plaster"})
    assert [i["id"] for i in found["items"]] == ["T-PLASTER"]
    item = svc.call("get_item", {"id": "T-REWIRE"})["item"]
    assert item["id"] == "T-REWIRE" and item["fingerprint"]
    register = svc.call("get_register", {"limit": 2})
    assert [r["kind"] for r in register["rows"]] == ["title", "req"] and register["more"] is True
    assert svc.call("results", {})["complete"] is True
    assert svc.call("explain_date", {})["chain"]
    proposed = svc.call("list_proposed", {"within": "G-WORKS"})["proposed"]
    assert {p["item"] for p in proposed} >= {"T-DEMO", "T-REWIRE", "T-PLASTER"}

    assert "T-NOPE" in refused(svc.call("get_item", {"id": "T-NOPE"}), "NOT_FOUND")
    assert "colour" in refused(svc.call("find", {"colour": "red"}), "INVALID_REQUEST")

    # A read after a write sees the write (the snapshot once it is built).
    ok(
        svc.call(
            "change_wbs",
            {
                "changes": [
                    {
                        "op": "add_item",
                        "kind": "task",
                        "name": "Skip hire",
                        "parent": "G-WORKS",
                        "origin": {"kind": "owner"},
                    }
                ]
            },
        )
    )
    assert [i["name"] for i in svc.call("find", {"text": "skip hire"})["items"]] == ["Skip hire"]


# ============================================================================ change_wbs


def test_change_wbs_builds_a_first_wbs_in_one_call_with_labels(svc: Live) -> None:
    example = TOOLS["change_wbs"]["examples"][0]
    answer = ok(svc.call("change_wbs", example))
    created = answer["created"]
    assert [c["index"] for c in created] == [0, 1, 2]
    assert created[0]["label"] == "prep" and "label" not in created[1]
    group, task, milestone = (c["id"] for c in created)
    assert svc.item(task)["name"] == "Site survey"
    assert {c["id"] for c in answer["changed"]} >= {group, task, milestone}
    assert "added" in answer["summary"]
    # Origins as sent: source with ref and quote, proposed with its note; by the assistant.
    assert svc.item(group)["provenance"]["item"] == {
        "kind": "source",
        "ref": "brief.md §2",
        "quote": "first prepare the site",
        "by": "assistant",
        "date": TODAY,
    }
    assert svc.item(milestone)["provenance"]["item"]["kind"] == "proposed"
    assert svc.item(milestone)["provenance"]["item"]["note"] == (
        "a milestone marks the end of preparation"
    )
    assert svc.last_change()["by"] == "assistant"

    # A refused change saves nothing, names the change and gives the reason.
    before = svc.files()
    bad = {
        "changes": [
            {"op": "add_item", "kind": "task", "name": "A", "parent": "G-WORKS",
             "origin": {"kind": "owner"}},
            {"op": "add_item", "kind": "task", "name": "B", "parent": "G-NOPE",
             "origin": {"kind": "owner"}},
        ]
    }  # fmt: skip
    assert "G-NOPE" in refused(svc.call("change_wbs", bad), "NOT_FOUND", index=1)
    reason = refused(
        svc.call("change_wbs", {"changes": [{"op": "add_item", "kind": "task", "name": "C",
                                            "parent": "G-WORKS", "after": "T-DEMO",
                                            "origin": {"kind": "owner"}}]}),
        "INVALID_REQUEST",
        index=0,
    )  # fmt: skip
    assert "after" in reason and "place_after" in reason
    assert svc.files() == before


def test_change_wbs_asks_before_deleting_what_others_depend_on(svc: Live) -> None:
    before = svc.files()
    delete = {"changes": [{"op": "delete_item", "id": "G-IT"}]}
    answer = svc.call("change_wbs", delete)
    asked = answer["needs_confirmation"]
    assert asked["index"] == 0 and asked["item"] == {"id": "G-IT", "name": "IT and home network"}
    assert {d["id"] for d in asked["dependents"]} == {"T-CABLING", "T-WIFI"}
    assert "confirmed: true" in asked["reason"] and "Nothing was saved" in asked["reason"]
    assert svc.files() == before

    # In a call of several changes, the reason names the change to confirm.
    two = {
        "changes": [{"op": "set_item", "id": "T-DEMO", "name": "Strip-out"}, delete["changes"][0]]
    }
    asked = svc.call("change_wbs", two)["needs_confirmation"]
    assert asked["index"] == 1 and "change 1 of this call" in asked["reason"]
    assert svc.files() == before

    # The owner agreed: the same call with confirmed: true deletes the group and its tasks.
    answer = ok(svc.call("change_wbs", {"changes": [{**delete["changes"][0], "confirmed": True}]}))
    assert {(c["id"], c["change"]) for c in answer["changed"]} >= {("G-IT", "deleted")}
    assert svc.call("find", {"text": "T-CABLING"})["items"] == []
    assert "G-IT" in yaml.safe_load(svc.text("plan.yaml"))["retired_ids"]


def test_change_wbs_answers_a_conflict_when_the_item_changed_meanwhile(svc: Live) -> None:
    fingerprint = svc.call("get_item", {"id": "T-DEMO"})["item"]["fingerprint"]
    ok(
        svc.call(
            "change_wbs", {"changes": [{"op": "set_item", "id": "T-DEMO", "name": "Strip-out"}]}
        )
    )
    before = svc.files()
    stale = {"op": "set_item", "id": "T-DEMO", "name": "Demolition", "fingerprint": fingerprint}
    conflict = svc.call("change_wbs", {"changes": [stale]})["conflict"]
    assert conflict["item"] == {"id": "T-DEMO", "kind": "task"}
    assert conflict["yours"] == "Demolition" and conflict["theirs"] == "Strip-out"
    assert "get_item" in conflict["reason"] and "nothing was saved" in conflict["reason"]
    assert svc.files() == before


# ============================================================================ set_sizing


def test_set_sizing_writes_the_owners_size_and_refuses_a_size_without_unit(svc: Live) -> None:
    answer = ok(
        svc.call(
            "set_sizing",
            {
                "changes": [
                    {
                        "op": "set_sizing",
                        "id": "T-PAINT",
                        "effort": "4d",
                        "origin": {"kind": "owner"},
                    },
                    {"op": "clear_sizing", "id": "T-TILES"},
                ]
            },
        )
    )
    assert answer["summary"] == "1 sizing changed · 1 sizing cleared"
    assert set(answer["fingerprints"]) == {"T-PAINT", "T-TILES"}
    paint = svc.item("T-PAINT")
    assert paint["effort"] == "4d"
    assert paint["provenance"]["effort"] == {"kind": "owner", "by": "owner", "date": TODAY}
    assert "effort" not in svc.item("T-TILES")
    # Every origin of the call is the owner's: the assistant did what the owner said.
    assert svc.last_change()["by"] == "owner-chat"

    before = svc.files()
    bad = {
        "changes": [
            {"op": "set_sizing", "id": "T-CLEAN", "duration": "2d", "origin": {"kind": "owner"}},
            {"op": "set_sizing", "id": "T-INSTALL", "duration": "5", "origin": {"kind": "owner"}},
        ]
    }
    reason = refused(svc.call("set_sizing", bad), "INVALID_VALUE", index=1)
    assert "unit" in reason and "T-INSTALL" in reason and "Nothing was saved" in reason
    missing = {"changes": [{"op": "set_sizing", "id": "T-CLEAN", "duration": "2d"}]}
    assert "origin" in refused(svc.call("set_sizing", missing), "INVALID_REQUEST", index=0)
    assert svc.files() == before


# ============================================================================ set_dependencies


def test_set_dependencies_adds_changes_removes_and_refuses_a_loop(svc: Live) -> None:
    added = {
        "changes": [
            {"op": "add_dependency", "predecessor": "T-SURVEY", "successor": "T-CABLING",
             "origin": {"kind": "source", "ref": "brief.md §2"}},
            {"op": "add_dependency", "predecessor": "T-DESIGN", "successor": "T-WIFI",
             "type": "SS", "lag": "2d", "origin": {"kind": "owner"}},
        ]
    }  # fmt: skip
    assert ok(svc.call("set_dependencies", added))["summary"] == "2 dependencies added"
    assert {
        "item": "T-SURVEY",
        "provenance": {"kind": "source", "ref": "brief.md §2", "by": "assistant", "date": TODAY},
    } in svc.item("T-CABLING")["after"]
    owner = {"kind": "owner", "by": "owner", "date": TODAY}
    wifi = {"item": "T-DESIGN", "type": "SS", "lag": "2d", "provenance": owner}
    assert wifi in svc.item("T-WIFI")["after"]
    changed = {
        "changes": [
            {"op": "set_dependency", "predecessor": "T-DESIGN", "successor": "T-WIFI",
             "type": "FS", "lag": None},
            {"op": "remove_dependency", "predecessor": "T-PLUMB", "successor": "T-PLASTER"},
        ]
    }  # fmt: skip
    answer = ok(svc.call("set_dependencies", changed))
    assert answer["summary"] == "1 dependency changed · 1 dependency removed"
    assert "T-DESIGN" in svc.item("T-WIFI")["after"]  # FS without lag: the short form
    assert svc.item("T-PLASTER")["after"] == ["T-REWIRE"]

    before = svc.files()
    loop = {"op": "add_dependency", "predecessor": "T-CLEAN", "successor": "T-DEMO",
            "origin": {"kind": "proposed", "note": "cleaning first"}}  # fmt: skip
    reason = refused(svc.call("set_dependencies", {"changes": [loop]}), "DEPENDENCY_LOOP", 0)
    assert "T-CLEAN" in reason and "T-DEMO" in reason
    assert svc.files() == before


# ============================================================================ set_staffing


def test_set_staffing_puts_people_on_tasks_records_needs_and_refuses_bad_percents(
    svc: Live,
) -> None:
    proposal = {"kind": "proposed", "note": "Ana does the electrics"}
    changes = [
        {"op": "set_assignment", "task": "T-INSTALL", "person": "P-EVA", "percent": 50,
         "origin": proposal},
        {"op": "set_need", "task": "T-TILES", "role": "Tiler", "count": 1,
         "origin": {"kind": "source", "ref": "brief.md §7", "quote": "a tiler"}},
        {"op": "remove_assignment", "task": "T-PLUMB", "person": "P-BEN"},
    ]  # fmt: skip
    answer = ok(svc.call("set_staffing", {"changes": changes}))
    assert "assignment" in answer["summary"] and "staffing need" in answer["summary"]
    people = svc.item("T-INSTALL")["people"]
    eva = next(p for p in people if isinstance(p, dict) and p["person"] == "P-EVA")
    assert eva["percent"] == 50
    assert eva["provenance"] == {**proposal, "by": "assistant", "date": TODAY}
    need = svc.item("T-TILES")["needs"][0]
    assert need["role"] == "Tiler" and need["provenance"]["kind"] == "source"
    assert "people" not in svc.item("T-PLUMB")
    assert svc.last_change()["by"] == "assistant"

    before = svc.files()
    bad = {"op": "set_assignment", "task": "T-TILES", "person": "P-ANA", "percent": 150,
           "origin": {"kind": "owner"}}  # fmt: skip
    assert "150" in refused(svc.call("set_staffing", {"changes": [bad]}), "INVALID_VALUE", 0)
    nobody = {**bad, "person": "P-NOPE", "percent": 50}
    assert "P-NOPE" in refused(svc.call("set_staffing", {"changes": [nobody]}), "NOT_FOUND", 0)
    assert svc.files() == before


# ============================================================================ change_requirements


def test_change_requirements_changes_and_deletes_records(svc: Live) -> None:
    answer = ok(
        svc.call(
            "change_requirements",
            {
                "changes": [
                    {"op": "set_field", "id": "REQ-005", "field": "status", "value": "Approved"}
                ]
            },
        )
    )
    assert answer["summary"] == "1 requirement changed" and "REQ-005" in answer["fingerprints"]
    assert svc.record("REQ-005")["status"] == "Approved"

    before = svc.files()
    unknown = {"op": "set_field", "id": "REQ-999", "field": "status", "value": "Draft"}
    assert "REQ-999" in refused(
        svc.call("change_requirements", {"changes": [unknown]}), "NOT_FOUND", 0
    )
    locked = {"op": "set_field", "id": "REQ-005", "field": "id", "value": "REQ-006"}
    refused(svc.call("change_requirements", {"changes": [locked]}), "FIELD_LOCKED", 0)
    stale = {"op": "set_field", "id": "REQ-001", "field": "status", "value": "Draft",
             "fingerprint": "000000000000"}  # fmt: skip
    conflict = svc.call("change_requirements", {"changes": [stale]})["conflict"]
    assert conflict["item"]["id"] == "REQ-001" and conflict["yours"] == "Draft"
    assert svc.files() == before

    deleted = ok(
        svc.call(
            "change_requirements", {"changes": [{"op": "delete_requirement", "id": "REQ-008"}]}
        )
    )
    assert deleted["changed"][0] == {"id": "REQ-008", "kind": "requirement", "change": "deleted"}
    assert "REQ-008" in yaml.safe_load(svc.text("register.yaml"))["retired_ids"]


def test_change_requirements_adds_a_requirement_with_its_origin(svc: Live) -> None:
    example = copy.deepcopy(TOOLS["change_requirements"]["examples"][0])
    # the catalogue's REQ-011 is not in this fixture: place it under REQ-012
    example["changes"][0]["place_after"] = {"id": "REQ-012"}
    answer = ok(svc.call("change_requirements", example))
    first, second = (c["id"] for c in answer["created"])
    record = svc.record(first)
    assert record["level"] == "L1" and record["requirement_type"] == "Functional"
    assert record["provenance"] == {
        "kind": "source",
        "ref": "rfp.md §3.2",
        "quote": "at least four double sockets in every room",
        "by": "assistant",
        "date": TODAY,
    }
    assumption = svc.record(second)
    assert assumption["kind"] == "assumption" and assumption["status"] == "Open"
    assert assumption["provenance"]["kind"] == "proposed"
    # The second has no place_after: it goes at the end, after the first.
    rows = yaml.safe_load(svc.text("register.yaml"))["rows"]
    assert rows[-1].get("req") == second


# ============================================================================ arrange_register


def _rows(svc: Live) -> list[tuple[str, int]]:
    """Register rows as (requirement ID or text, indent)."""
    out = []
    for row in yaml.safe_load(svc.text("register.yaml"))["rows"]:
        name = row.get("req") or row.get("title") or row.get("note")
        out.append((str(name), int(row.get("indent", 0))))
    return out


def test_arrange_register_titles_moves_indents_and_tags(svc: Live) -> None:
    changes = [
        {"op": "add_row", "kind": "title", "text": "Safety", "place_after": None,
         "label": "safety"},
        {"op": "move_rows", "rows": [{"id": "REQ-005"}, {"id": "REQ-020"}],
         "place_after": {"id": "@safety"}},
        {"op": "add_row", "kind": "note", "text": "Check with the inspector.", "indent": 1},
        {"op": "add_column", "name": "Owner", "label": "who"},
        {"op": "set_tag", "row": {"id": "REQ-005"}, "column": "@who", "value": "Ana"},
    ]  # fmt: skip
    answer = ok(svc.call("arrange_register", {"changes": changes}))
    assert [c.get("label") for c in answer["created"]] == ["safety", None, "who"]
    rows = _rows(svc)
    assert rows[:3] == [("Safety", 0), ("REQ-005", 1), ("REQ-020", 1)]
    assert rows[-1] == ("Check with the inspector.", 1)  # absent place_after: the end
    register = yaml.safe_load(svc.text("register.yaml"))
    assert register["columns"] == [{"id": "owner", "name": "Owner"}]
    assert register["rows"][1] == {"req": "REQ-005", "indent": 1, "tags": {"owner": "Ana"}}
    assert svc.last_change()["by"] == "assistant"

    # Titles and notes by index: the fingerprint is optional when no earlier change moved rows.
    title = svc.call("get_register", {"limit": 1})["rows"][0]
    ok(svc.call("arrange_register", {"changes": [{"op": "set_row_text", "row": {"row": 0},
                                                   "text": "Safety first"}]}))  # fmt: skip
    assert _rows(svc)[0] == ("Safety first", 0)

    before = svc.files()
    reason = refused(
        svc.call(
            "arrange_register", {"changes": [{"op": "delete_rows", "rows": [{"id": "REQ-001"}]}]}
        ),
        "NOT_ALLOWED",
        0,
    )
    assert "change_requirements" in reason
    stale_title = {"row": 0, "fingerprint": title["fingerprint"]}
    conflict = svc.call(
        "arrange_register", {"changes": [{"op": "set_row_text", "row": stale_title, "text": "X"}]}
    )["conflict"]
    assert conflict["item"]["kind"] == "register_row" and "get_register" in conflict["reason"]
    after_move = [
        {"op": "move_rows", "rows": [{"id": "REQ-001"}], "place_after": None},
        {"op": "set_row_text", "row": {"row": 3}, "text": "Y"},
    ]
    reason = refused(svc.call("arrange_register", {"changes": after_move}), "INVALID_REQUEST", 1)
    assert "fingerprint" in reason
    assert "row 99" in refused(
        svc.call(
            "arrange_register",
            {"changes": [{"op": "set_row_text", "row": {"row": 99}, "text": "Z"}]},
        ),
        "NOT_FOUND",
        0,
    )
    assert svc.files() == before


def test_a_moved_or_indented_title_takes_its_rows_along_as_in_the_viewer(svc: Live) -> None:
    """TO #287: the result is byte-identical to the viewer's request (title + nested rows)."""
    texts = {n: decode((FIXTURE / n).read_bytes()) for n in plan_file_paths(FIXTURE)}
    shown = svc.call("get_register")["rows"]
    brief = [r for r in shown if r["index"] is not None][:8]  # the title and its 7 nested rows
    assert brief[0]["text"] == "From the brief" and all(r["indent"] > 0 for r in brief[1:])
    tender = next(r for r in shown if r["id"] == "REQ-020")
    viewer = apply_change(
        PlanFiles(texts),
        {
            "op": "move_rows",
            "rows": [{"index": r["index"], "fingerprint": r["fingerprint"]} for r in brief],
            "after": {"index": tender["index"], "fingerprint": tender["fingerprint"]},
        },
        author="owner-viewer",
    )
    assert viewer.ok
    title = {"row": 0, "fingerprint": brief[0]["fingerprint"]}
    move = {"op": "move_rows", "rows": [title], "place_after": {"id": "REQ-020"}}
    ok(svc.call("arrange_register", {"changes": [move]}))
    assert (svc.folder / "register.yaml").read_bytes() == encode(viewer.writes[0][1] or "")
    assert [name for name, _ in viewer.writes] == ["register.yaml"]

    # Outdenting a requirement takes the rows nested under it along too.
    indent = {"op": "indent_rows", "rows": [{"id": "REQ-002"}], "delta": -1}
    ok(svc.call("arrange_register", {"changes": [indent]}))
    rows = dict(_rows(svc))
    assert rows["REQ-002"] == 0 and rows["REQ-031"] == 1  # REQ-031 was nested under REQ-002


def test_arrange_register_changes_kinds_in_place(svc: Live) -> None:
    """#344: a title becomes a requirement (with an origin), a requirement a note."""
    shown = svc.call("get_register")["rows"]
    title = next(r for r in shown if r["kind"] == "title")
    row = {"row": title["index"], "fingerprint": title["fingerprint"]}
    before = svc.files()
    # a title or note becoming a record writes a value: the origin is required
    reason = refused(
        svc.call("arrange_register", {"changes": [{"op": "change_kind", "row": row,
                                                    "kind": "requirement"}]}),
        "INVALID_REQUEST",
        0,
    )  # fmt: skip
    assert "origin" in reason
    assert svc.files() == before
    changes = [
        {"op": "change_kind", "row": row, "kind": "requirement", "origin": {"kind": "owner"},
         "label": "made"},
        {"op": "change_kind", "row": {"id": "REQ-001"}, "kind": "note"},
    ]  # fmt: skip
    answer = ok(svc.call("arrange_register", {"changes": changes}))
    made = answer["created"][0]["id"]
    assert answer["created"][0]["label"] == "made"
    record = svc.record(made)
    assert record["statement"] == title["text"]
    rows = yaml.safe_load(svc.text("register.yaml"))
    assert {"req": made} == {k: v for k, v in rows["rows"][title["index"]].items() if k == "req"}
    assert "REQ-001" in rows["retired_ids"]
    assert any(r.get("note") for r in rows["rows"])
    assert svc.last_change()["by"] == "owner-chat"  # the origin of the call


# ============================================================================ confirm_values


def test_confirm_values_confirms_exactly_the_values_named_as_the_owner(svc: Live) -> None:
    before = svc.files()
    mixed = {
        "changes": [{"item": "T-DEMO", "field": "duration"}, {"item": "T-PAINT", "field": "effort"}]
    }
    reason = refused(svc.call("confirm_values", mixed), "NOT_PROPOSED", index=1)
    assert "T-PAINT" in reason and "not proposed" in reason
    assert svc.files() == before

    answer = ok(svc.call("confirm_values", {"changes": mixed["changes"][:1]}))
    assert answer["summary"] == "1 value confirmed"
    demo = svc.item("T-DEMO")["provenance"]["duration"]
    assert demo["kind"] == "confirmed" and demo["by"] == "owner"
    assert demo["note"] == "one day per floor and one for the bathroom"
    assert svc.item("T-REWIRE")["provenance"]["effort"]["kind"] == "proposed"  # not named
    assert svc.last_change()["by"] == "owner-chat"


# ============================================================================ origins


def test_change_tools_never_write_confirmed(svc: Live) -> None:
    before = svc.files()
    confirmed = {"kind": "confirmed"}
    attempts = {
        "change_wbs": {"op": "add_item", "kind": "task", "name": "X", "parent": "G-WORKS",
                       "origin": confirmed},
        "set_sizing": {"op": "set_sizing", "id": "T-INSTALL", "duration": "2d",
                       "origin": confirmed},
        "set_dependencies": {"op": "add_dependency", "predecessor": "T-SURVEY",
                             "successor": "T-WIFI", "origin": confirmed},
        "set_staffing": {"op": "set_assignment", "task": "T-WIFI", "person": "P-DAN",
                         "percent": 100, "origin": confirmed},
    }  # fmt: skip
    for tool, change in attempts.items():
        reason = refused(svc.call(tool, {"changes": [change]}), "INVALID_REQUEST", 0)
        assert "confirm_values" in reason, tool
    assert svc.files() == before

    # Values written by the change tools keep the origin sent; none is ever confirmed.
    count = sum(text.count(b"kind: confirmed") for text in before.values())
    for tool, change in attempts.items():
        sent = {**change, "origin": {"kind": "proposed", "note": f"from {tool}"}}
        ok(svc.call(tool, {"changes": [sent]}))
    after = svc.files()
    assert sum(text.count(b"kind: confirmed") for text in after.values()) == count
    assert svc.item("T-INSTALL")["provenance"]["duration"] == {
        "kind": "proposed",
        "by": "assistant",
        "date": TODAY,
        "note": "from set_sizing",
    }


# ==================================================================== statement of work (#359)


def test_the_statement_of_work_through_the_tools(svc: Live) -> None:
    owner = {"kind": "owner"}
    answer = ok(
        svc.call(
            "change_requirements",
            {"changes": [{"op": "add_requirement", "kind": "sow", "origin": owner,
                          "statement": "The staff plan the season.", "label": "s1"}]},
        )
    )  # fmt: skip
    sow_id = answer["created"][0]["id"]
    assert sow_id == "SOW-001" and svc.record(sow_id)["kind"] == "sow"
    register = yaml.safe_load(svc.text("register.yaml"))
    assert register["sow_rows"] == [{"req": "SOW-001"}]
    assert all(r.get("req") != "SOW-001" for r in register["rows"])

    changes = [
        {"op": "add_row", "kind": "title", "text": "Customer", "place_after": None},
        {"op": "add_column", "name": "Clause", "label": "clause"},
        {"op": "set_tag", "row": {"id": "SOW-001"}, "column": "@clause", "value": "4.2"},
        {"op": "indent_rows", "rows": [{"id": "SOW-001"}], "delta": 1},
    ]
    ok(svc.call("arrange_register", {"register": "sow", "changes": changes}))
    register = yaml.safe_load(svc.text("register.yaml"))
    assert register["sow_columns"] == [{"id": "clause", "name": "Clause"}]
    assert register["sow_rows"] == [
        {"title": "Customer"},
        {"req": "SOW-001", "indent": 1, "tags": {"clause": "4.2"}},
    ]
    assert "clause" not in [c["id"] for c in register.get("columns", [])]

    sow = svc.call("get_register", {"register": "sow"})
    assert [r["id"] or r["text"] for r in sow["rows"]] == ["Customer", "SOW-001"]
    assert sow["rows"][1]["statement"] == "The staff plan the season."
    assert all(r["id"] != "SOW-001" for r in svc.call("get_register")["rows"])

    # A SOW item is not a row of the requirements register, and one call does not mix outlines.
    before = svc.files()
    tag = {"op": "set_tag", "row": {"id": "REQ-005"}, "column": "clause", "value": "x"}
    assert svc.call("arrange_register", {"register": "sow", "changes": [tag]})["ok"] is False
    mixed = [
        {"op": "add_requirement", "kind": "sow", "origin": owner, "statement": "A."},
        {"op": "add_requirement", "origin": owner, "statement": "B."},
    ]
    reason = refused(svc.call("change_requirements", {"changes": mixed}), "INVALID_REQUEST")
    assert "one outline only" in reason
    assert svc.files() == before


# ==================================================================== industry standards (#363)


def test_the_industry_standards_through_the_tools(svc: Live) -> None:
    owner = {"kind": "owner"}
    answer = ok(
        svc.call(
            "change_requirements",
            {"changes": [{"op": "add_requirement", "kind": "standard", "origin": owner,
                          "statement": "Every coach holds a first-aid certificate."}]},
        )
    )  # fmt: skip
    std_id = answer["created"][0]["id"]
    assert std_id == "STD-001" and svc.record(std_id)["kind"] == "standard"
    register = yaml.safe_load(svc.text("register.yaml"))
    assert register["std_rows"] == [{"req": "STD-001"}]

    changes = [
        {"op": "add_row", "kind": "title", "text": "Provincial regulation", "place_after": None},
        {"op": "add_column", "name": "Standard", "label": "std"},
        {"op": "set_tag", "row": {"id": "STD-001"}, "column": "@std", "value": "Provincial"},
        {"op": "indent_rows", "rows": [{"id": "STD-001"}], "delta": 1},
    ]
    ok(svc.call("arrange_register", {"register": "standards", "changes": changes}))
    register = yaml.safe_load(svc.text("register.yaml"))
    assert register["std_columns"] == [{"id": "standard", "name": "Standard"}]
    assert register["std_rows"][1] == {
        "req": "STD-001",
        "indent": 1,
        "tags": {"standard": "Provincial"},
    }

    shown = svc.call("get_register", {"register": "standards"})
    assert [r["id"] or r["text"] for r in shown["rows"]] == ["Provincial regulation", "STD-001"]
    assert all(r["id"] != "STD-001" for r in svc.call("get_register")["rows"])
    assert all(r["id"] != "STD-001" for r in svc.call("get_register", {"register": "sow"})["rows"])

    mixed = [
        {"op": "add_requirement", "kind": "standard", "origin": owner, "statement": "A."},
        {"op": "add_requirement", "kind": "sow", "origin": owner, "statement": "B."},
    ]
    reason = refused(svc.call("change_requirements", {"changes": mixed}), "INVALID_REQUEST")
    assert "one outline only" in reason
