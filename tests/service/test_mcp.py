"""The service's ``/mcp`` endpoint (M09, #331): access, one lock, authors, service.json, idle stop.

A copy of the ``assistant`` fixture is served by the real app (real builder, watcher and
uvicorn on a free port). The MCP side is the SDK's own client; its server is a test server
registered through ``create_app(mcp_server=...)`` (the registration point M13 uses), with a
``write`` tool that sends any ``EditRequest`` through :meth:`PlanAccess.write` and an ``open``
tool for the project switch, beside the spike's ``plan_overview`` (default server).

Implementation tests of #331:

* Guard: missing token, wrong token, browser origin refused on /mcp.
* Concurrency: viewer and MCP writes to the same item -> one 409; to different items -> both
  kept.
* Events: author and items for viewer, MCP and hand edits.
* Idle stop and service.json lifecycle.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server
from mcp.shared._httpx_utils import create_mcp_http_client

from project_planner.mcp import transport
from project_planner.mcp.transport import tool_result
from project_planner.service import create_app
from project_planner.service.assistant import PlanAccess, default_mcp_server
from project_planner.service.core import Event, SyncSubscriber
from project_planner.service.guard import MCP_PATH
from project_planner.service.server import bind_socket, make_server, serve
from project_planner.service.servicefile import (
    ServiceAddress,
    ServiceFile,
    read_service_file,
    service_file_path,
)

from .conftest import SSEClient, drain

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "plans" / "assistant"
TOKEN = "mcp-test-token-0123456789"
SETTLE = 1.5  # seconds without events: the watcher has reported everything


# ============================================================================ the test server


def writing_server(access: PlanAccess) -> Server[Any]:
    """An MCP server with the spike's plan_overview and two test tools over PlanAccess."""
    tools = [
        types.Tool(
            name="plan_overview",
            description="overview",
            input_schema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="write",
            description="Send one EditRequest as author.",
            input_schema={
                "type": "object",
                "properties": {"request": {"type": "object"}, "author": {"type": "string"}},
                "required": ["request", "author"],
            },
        ),
        types.Tool(
            name="open",
            description="Open the plan in folder.",
            input_schema={
                "type": "object",
                "properties": {"folder": {"type": "string"}},
                "required": ["folder"],
            },
        ),
    ]

    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        args = params.arguments or {}
        if params.name == "write":
            try:
                outcome = await access.write(args["request"], author=args["author"])
            except ValueError as exc:
                return tool_result({"ok": False, "error": str(exc)})
            ok = outcome.status == 200
            return tool_result({"ok": ok, "status": outcome.status, "answer": outcome.answer})
        if params.name == "open":
            status, body = await access.open_project(args["folder"])
            return tool_result({"ok": status == 200, "status": status, "answer": body})
        return tool_result(transport.plan_overview(access.snapshot()))

    return Server("test", on_list_tools=list_tools, on_call_tool=call_tool)


# ============================================================================ a running service


class Live:
    """The real app on a copy of the fixture, run by uvicorn in a thread on a free port."""

    def __init__(self, folder: Path, **kwargs: Any) -> None:
        self.sock = bind_socket("127.0.0.1", 0)
        self.port: int = self.sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.url = f"{self.base}{MCP_PATH}"
        kwargs.setdefault("mcp_server", writing_server)
        self.app = create_app(
            folder,
            force_polling=True,
            mcp_token=TOKEN,
            address=ServiceAddress("127.0.0.1", self.port),
            **kwargs,
        )
        self.server = make_server(self.app, log_level="warning", graceful_timeout=3)
        self.thread = threading.Thread(
            target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True
        )

    @property
    def service(self) -> Any:
        return self.app.state.workspace.project.service

    @property
    def folder(self) -> Path:
        return Path(self.app.state.workspace.project.folder)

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
        time.sleep(0.3)  # let the watcher settle

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(20)
        self.sock.close()
        assert not self.thread.is_alive(), "uvicorn did not stop"

    def snapshot(self) -> dict[str, Any]:
        data: dict[str, Any] = self.service.current.json()
        return data

    def record(self, rid: str) -> dict[str, Any]:
        records = self.snapshot()["requirements"]["records"]
        return next(r for r in records if r["id"] == rid)

    def viewer_edit(self, body: dict[str, Any]) -> httpx.Response:
        full = {"token": self.app.state.edit_token, **body}
        with httpx.Client(timeout=30) as http:
            return http.post(self.base + "/api/edit", json=full, headers={"Origin": self.base})

    def wait_built(self) -> None:
        assert self.service.wait_built(30)


@contextmanager
def live(tmp_path: Path, **kwargs: Any) -> Iterator[Live]:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    service = Live(folder, **kwargs)
    try:
        service.start()
        yield service
    finally:
        if service.thread.is_alive():
            service.stop()
        service.sock.close()
    project = service.app.state.workspace.project
    assert project is None or not project.service.threads_alive


@asynccontextmanager
async def mcp_client(url: str, token: str | None = TOKEN) -> AsyncIterator[Client]:
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with (
        create_mcp_http_client(headers=headers) as http,
        Client(streamable_http_client(url, http_client=http), mode="legacy") as client,
    ):
        yield client


async def _call(url: str, name: str, args: dict[str, Any], token: str = TOKEN) -> dict[str, Any]:
    async with mcp_client(url, token) as client:
        result = await client.call_tool(name, args)
        answer: dict[str, Any] = result.structured_content
        return answer


def call(url: str, name: str, args: dict[str, Any], token: str = TOKEN) -> dict[str, Any]:
    return anyio.run(_call, url, name, args, token)


def mcp_write(url: str, request: dict[str, Any], author: str = "assistant") -> dict[str, Any]:
    return call(url, "write", {"request": request, "author": author})


def set_status(rid: str, fingerprint: str, value: str) -> dict[str, Any]:
    return {
        "op": "set_field",
        "id": rid,
        "fingerprint": fingerprint,
        "field": "status",
        "value": value,
    }


def changed_events(events: list[Event]) -> list[dict[str, Any]]:
    return [e.data for e in events if e.name == "changed"]


# ============================================================================ access


INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


def test_guard_refuses_missing_or_wrong_token_and_browser_origins(tmp_path: Path) -> None:
    with live(tmp_path) as svc, httpx.Client(timeout=10) as http:
        before = {p: p.read_bytes() for p in svc.folder.rglob("*.yaml")}
        good = {**ACCEPT, "Authorization": f"Bearer {TOKEN}"}
        assert http.post(svc.url, json=INITIALIZE, headers=good).status_code == 200
        refused = {
            "missing token": ACCEPT,
            "wrong token": {**ACCEPT, "Authorization": "Bearer not-the-token"},
            "the edit token": {**ACCEPT, "Authorization": f"Bearer {svc.app.state.edit_token}"},
            "token without Bearer": {**ACCEPT, "Authorization": TOKEN},
            "viewer's own origin": {**good, "Origin": svc.base},
            "another site": {**good, "Origin": "https://evil.example"},
            "null origin": {**good, "Origin": "null"},
        }
        for case, headers in refused.items():
            answer = http.post(svc.url, json=INITIALIZE, headers=headers)
            assert answer.status_code == 403, case
            assert "error" in answer.json(), case
        # DNS rebinding: a page of another name resolving to 127.0.0.1
        rebinding = http.post(svc.url, json=INITIALIZE, headers={**good, "Host": "evil.example"})
        assert rebinding.status_code == 421
        # A write through /mcp without the token is refused before any tool runs.
        call_tool = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "write", "arguments": {}},
        }
        assert http.post(svc.url, json=call_tool, headers=ACCEPT).status_code == 403
        # The write guard lets /mcp through: the endpoint's own 405, not the guard's.
        get = http.get(svc.url, headers=good)
        assert get.status_code == 405 and get.headers["allow"] == "POST"
        # ...and still guards the viewer's routes.
        assert http.put(svc.base + "/api/snapshot").status_code == 405
        assert {p: p.read_bytes() for p in svc.folder.rglob("*.yaml")} == before


def test_the_mcp_token_is_new_at_every_start_and_differs_from_the_edit_token(
    tmp_path: Path,
) -> None:
    a = create_app(tmp_path)
    b = create_app(tmp_path)
    assert a.state.mcp_token != b.state.mcp_token
    assert a.state.mcp_token != a.state.edit_token
    assert len(a.state.mcp_token) >= 40


def test_default_server_is_the_spike_until_m13_and_reads_the_kept_snapshot(
    tmp_path: Path,
) -> None:
    with live(tmp_path, mcp_server=default_mcp_server) as svc:

        async def scenario() -> tuple[list[str], dict[str, Any]]:
            async with mcp_client(svc.url) as client:
                listed = await client.list_tools()
                result = await client.call_tool("plan_overview", {})
                return [t.name for t in listed.tools], result.structured_content

        names, answer = anyio.run(scenario)
        assert "plan_overview" in names
        assert answer["ok"] is True
        assert answer["project"]["id"] == svc.snapshot()["project"]["id"]
        # The parsed snapshot is kept: the same object for every reader until the next build.
        access: PlanAccess = svc.app.state.access
        assert access.snapshot() is access.snapshot() is svc.service.current.data
        assert svc.app.state.mcp.server is not None


# ============================================================================ one lock


def test_viewer_and_mcp_writes_to_the_same_item_give_one_409(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        fp = svc.record("REQ-001")["fingerprint"]

        async def both() -> tuple[httpx.Response, dict[str, Any]]:
            viewer = asyncio.to_thread(svc.viewer_edit, set_status("REQ-001", fp, "Viewer"))
            assistant = _call(
                svc.url,
                "write",
                {"request": set_status("REQ-001", fp, "Assistant"), "author": "assistant"},
            )
            v, a = await asyncio.gather(viewer, assistant)
            return v, a

        viewer, assistant = anyio.run(both)
        statuses = sorted([viewer.status_code, assistant["status"]])
        assert statuses == [200, 409], (viewer.json(), assistant)
        text = (svc.folder / "requirements.yaml").read_text(encoding="utf-8")
        winner = "Viewer" if viewer.status_code == 200 else "Assistant"
        loser = "Assistant" if winner == "Viewer" else "Viewer"
        assert f"status: {winner}" in text and f"status: {loser}" not in text
        conflict = viewer.json() if viewer.status_code == 409 else assistant["answer"]
        assert conflict["conflict"]["item"]["id"] == "REQ-001"

        # The other order, one after the other: the second one's fingerprint is old.
        svc.wait_built()
        fp = svc.record("REQ-002")["fingerprint"]
        assert mcp_write(svc.url, set_status("REQ-002", fp, "Assistant"))["status"] == 200
        assert svc.viewer_edit(set_status("REQ-002", fp, "Viewer")).status_code == 409
        svc.wait_built()
        fp = svc.record("REQ-005")["fingerprint"]
        assert svc.viewer_edit(set_status("REQ-005", fp, "Viewer")).status_code == 200
        assert mcp_write(svc.url, set_status("REQ-005", fp, "Assistant"))["status"] == 409


def test_viewer_and_mcp_writes_to_different_items_are_both_kept(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        snap = svc.snapshot()
        calendar_fp = snap["project"]["calendar_fingerprint"]
        title = next(r for r in snap["register"]["rows"] if r["kind"] == "title")
        fps = {rid: svc.record(rid)["fingerprint"] for rid in ("REQ-001", "REQ-002", "REQ-005")}

        async def together() -> list[Any]:
            jobs = [
                asyncio.to_thread(
                    svc.viewer_edit,
                    {
                        "op": "set_calendar",
                        "key": "hours_per_day",
                        "value": "7.5",
                        "fingerprint": calendar_fp,
                    },
                ),
                asyncio.to_thread(
                    svc.viewer_edit,
                    {
                        "op": "set_row_text",
                        "row": {"index": title["index"], "fingerprint": title["fingerprint"]},
                        "text": "From the owner's brief",
                    },
                ),
            ]
            jobs += [
                _call(
                    svc.url,
                    "write",
                    {"request": set_status(rid, fp, f"Set by MCP {rid}"), "author": "assistant"},
                )
                for rid, fp in fps.items()
            ]
            return list(await asyncio.gather(*jobs))

        answers = anyio.run(together)
        assert [a.status_code for a in answers[:2]] == [200, 200], [a.json() for a in answers[:2]]
        assert [a["status"] for a in answers[2:]] == [200, 200, 200], answers[2:]
        assert "hours_per_day: 7.5" in (svc.folder / "plan.yaml").read_text(encoding="utf-8")
        register = (svc.folder / "register.yaml").read_text(encoding="utf-8")
        assert "From the owner's brief" in register
        requirements = (svc.folder / "requirements.yaml").read_text(encoding="utf-8")
        for rid in fps:
            assert f"status: Set by MCP {rid}" in requirements
        editor = svc.app.state.editor
        assert editor.max_concurrent == 1  # never two writes at once


def test_access_write_refuses_other_authors_and_strips_a_token(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        fp = svc.record("REQ-001")["fingerprint"]
        answer = mcp_write(svc.url, set_status("REQ-001", fp, "X"), author="owner-viewer")
        assert answer["ok"] is False and "owner-viewer" in answer["error"]  # the viewer's author
        sent = {**set_status("REQ-001", fp, "With a token"), "token": "anything"}
        assert mcp_write(svc.url, sent)["status"] == 200


def task_print(svc: Live, task: str) -> str:
    row = next(r for r in svc.snapshot()["rows"] if r["id"] == task)
    fp: str = row["fingerprint"]
    return fp


def test_batches_and_staffing_go_through_the_one_queue_with_every_plan_file(
    tmp_path: Path,
) -> None:
    with live(tmp_path) as svc:
        sub: SyncSubscriber = svc.service.subscribe()
        drain(sub, 0.3)
        # The assistant: a person and their assignment in one batch (M07 dispatcher, M04 op)
        batch = {
            "op": "batch",
            "ops": [
                {"op": "add_person", "name": "Zoe", "label": "zoe"},
                {
                    "op": "set_assignment",
                    "task": "T-WIFI",
                    "person": "@zoe",
                    "percent": "50",
                    "fingerprint": task_print(svc, "T-WIFI"),
                    "origin": {"kind": "proposed", "note": "half a day each day"},
                },
            ],
        }
        answer = mcp_write(svc.url, batch)
        assert answer["status"] == 200, answer
        assert answer["answer"]["created"] == [{"index": 0, "label": "zoe", "id": "P-ZOE"}]
        svc.wait_built()
        (event,) = changed_events(drain(sub, SETTLE))
        assert event["author"] == "assistant"
        assert event["files"] == ["plan.yaml", "wbs/40-it.yaml"]
        assert {(i["kind"], i["id"]) for i in event["items"]} >= {
            ("person", "P-ZOE"),
            ("task", "T-WIFI"),
        }
        it = (svc.folder / "wbs" / "40-it.yaml").read_text(encoding="utf-8")
        assert "P-ZOE" in it and "by: assistant" in it

        # The viewer: one staffing change through POST /api/edit
        body = {
            "op": "set_assignment",
            "task": "T-WIFI",
            "person": "P-ZOE",
            "percent": "25",
            "fingerprint": task_print(svc, "T-WIFI"),
        }
        response = svc.viewer_edit(body)
        assert response.status_code == 200, response.json()
        assert response.json()["items"][0]["id"] == "T-WIFI"
        svc.wait_built()
        (event,) = changed_events(drain(sub, SETTLE))
        assert event["author"] == "owner-viewer" and event["files"] == ["wbs/40-it.yaml"]
        it = (svc.folder / "wbs" / "40-it.yaml").read_text(encoding="utf-8")
        assert "percent: 25" in it and "percent: 50" not in it

        # Two-step deletion through the service: asked first, then done with confirmed
        person = next(p for p in svc.snapshot()["people"] if p["id"] == "P-ZOE")
        ask = {"op": "delete_person", "id": "P-ZOE", "fingerprint": person["fingerprint"]}
        response = svc.viewer_edit(ask)
        assert response.status_code == 400
        assert response.json()["problem"]["code"] == "NEEDS_CONFIRMATION"
        assert changed_events(drain(sub, SETTLE)) == []
        response = svc.viewer_edit({**ask, "confirmed": True})
        assert response.status_code == 200, response.json()
        assert "P-ZOE" not in (svc.folder / "wbs" / "40-it.yaml").read_text(encoding="utf-8")
        assert "P-ZOE" in (svc.folder / "plan.yaml").read_text(encoding="utf-8")  # retired
        assert svc.app.state.editor.max_concurrent == 1
        svc.service.unsubscribe(sub)


# ============================================================================ events


def test_events_carry_author_items_and_summary_for_viewer_mcp_and_hand_edits(
    tmp_path: Path,
) -> None:
    with live(tmp_path) as svc:
        sub: SyncSubscriber = svc.service.subscribe()
        drain(sub, 0.3)

        # The viewer
        fp = svc.record("REQ-001")["fingerprint"]
        assert svc.viewer_edit(set_status("REQ-001", fp, "Viewer")).status_code == 200
        svc.wait_built()
        events = drain(sub, SETTLE)
        assert changed_events(events) == [
            {
                "author": "owner-viewer",
                "items": [{"kind": "requirement", "id": "REQ-001", "change": "changed"}],
                "summary": "1 requirement changed",
                "files": ["requirements.yaml"],
            }
        ]
        names = [e.name for e in events]
        assert names[0] == "changed" and names.count("recalculating") == 1, names
        assert names.index("changed") < names.index("recalculating")
        last = svc.snapshot()["meta"]["last_change"]
        assert last["by"] == "owner-viewer" and last["summary"] == "1 requirement changed"

        # The assistant, a batch of two (one event), and an assumption
        fp1 = svc.record("REQ-002")["fingerprint"]
        fp2 = svc.record("ASM-001")["fingerprint"]
        batch = {
            "op": "batch",
            "ops": [set_status("REQ-002", fp1, "A"), set_status("ASM-001", fp2, "B")],
        }
        answer = mcp_write(svc.url, batch)
        if answer["status"] == 200:  # batch dispatch arrives with M07
            svc.wait_built()
            assert changed_events(drain(sub, SETTLE)) == [
                {
                    "author": "assistant",
                    "items": [
                        {"kind": "requirement", "id": "REQ-002", "change": "changed"},
                        {"kind": "assumption", "id": "ASM-001", "change": "changed"},
                    ],
                    "summary": "1 requirement changed · 1 assumption changed",
                    "files": ["requirements.yaml"],
                }
            ]
        else:
            assert changed_events(drain(sub, SETTLE)) == []  # refused: nothing announced
        fp2 = svc.record("ASM-001")["fingerprint"]
        # (a value of its own: after the batch, "B" again would change nothing and announce nothing)
        assert mcp_write(svc.url, set_status("ASM-001", fp2, "B2"))["status"] == 200
        svc.wait_built()
        events = drain(sub, SETTLE)
        assert changed_events(events) == [
            {
                "author": "assistant",
                "items": [{"kind": "assumption", "id": "ASM-001", "change": "changed"}],
                "summary": "1 assumption changed",
                "files": ["requirements.yaml"],
            }
        ]
        assert [e.name for e in events].count("recalculating") == 1  # not built twice

        # The owner, through the assistant
        fp = svc.record("REQ-005")["fingerprint"]
        assert mcp_write(svc.url, set_status("REQ-005", fp, "C"), "owner-chat")["status"] == 200
        svc.wait_built()
        (event,) = changed_events(drain(sub, SETTLE))
        assert event["author"] == "owner-chat"
        assert event["items"] == [{"kind": "requirement", "id": "REQ-005", "change": "changed"}]
        assert svc.snapshot()["meta"]["last_change"]["by"] == "owner-chat"

        # A refused write announces nothing
        assert mcp_write(svc.url, set_status("REQ-005", fp, "stale"))["status"] == 409
        assert changed_events(drain(sub, SETTLE)) == []

        # By hand: author file, no items, the file named
        path = svc.folder / "requirements.yaml"
        text = path.read_text(encoding="utf-8")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text.replace("status: C", "status: By hand", 1))
        deadline = time.monotonic() + 20
        seen: list[dict[str, Any]] = []
        while not seen:
            assert time.monotonic() < deadline, "no changed event for the hand edit"
            seen = changed_events(drain(sub, 0.5))
        assert seen[0] == {
            "author": "file",
            "items": [],
            "summary": "requirements.yaml changed",
            "files": ["requirements.yaml"],
        }
        svc.wait_built()
        assert svc.snapshot()["meta"]["last_change"]["by"] == "file"
        svc.service.unsubscribe(sub)


def test_changed_event_reaches_the_viewer_stream(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        sse = SSEClient(svc.base + "/api/events")
        try:
            sse.next("ready")
            fp = svc.record("REQ-001")["fingerprint"]
            assert mcp_write(svc.url, set_status("REQ-001", fp, "Live"))["status"] == 200
            changed = sse.next("changed")
            assert changed["data"]["author"] == "assistant"
            assert changed["data"]["items"] == [
                {"kind": "requirement", "id": "REQ-001", "change": "changed"}
            ]
            assert sse.next()["event"] == "recalculating"
            ready = sse.next("ready")
            with httpx.Client() as http:
                snap = http.get(svc.base + "/api/snapshot").json()
            assert snap["meta"]["snapshot_id"] == ready["data"]["snapshot_id"]
            record = next(r for r in snap["requirements"]["records"] if r["id"] == "REQ-001")
            assert record["fields"]["status"] == "Live"
        finally:
            svc.stop()
            sse.close()


# ============================================================================ service.json


def test_service_json_names_the_service_while_it_runs_and_follows_the_project(
    tmp_path: Path,
) -> None:
    other = tmp_path / "other"
    shutil.copytree(FIXTURE, other)
    with live(tmp_path) as svc:
        folder = svc.folder
        info = read_service_file(folder)
        assert info is not None
        assert info["port"] == svc.port and info["token"] == TOKEN
        assert info["mcp"] == svc.url and info["url"] == svc.base + "/"
        assert info["pid"] == os.getpid() and info["folder"] == str(folder)
        assert (folder / ".planner" / ".gitignore").read_text(encoding="utf-8") == "*\n"
        # The bridge's way in: the token from the file opens /mcp.
        assert call(info["mcp"], "plan_overview", {})["ok"] is True

        # Switching projects from /mcp moves the file; the old folder keeps none.
        answer = call(svc.url, "open", {"folder": str(other)})
        assert answer["status"] == 200, answer
        assert read_service_file(folder) is None
        moved = read_service_file(other)
        assert moved is not None and moved["folder"] == str(other.resolve())
        assert svc.app.state.access.folder == other.resolve()
        refused = call(svc.url, "open", {"folder": str(tmp_path / "missing")})
        assert refused["status"] == 400
        assert refused["answer"]["problem"]["code"] == "NOT_A_FOLDER"
        svc.stop()
        assert read_service_file(other) is None  # removed when the service stops
    assert not (folder / ".planner" / "service.json").exists()


def test_a_service_file_of_another_service_is_left_alone(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    folder.mkdir()
    mine = ServiceFile(ServiceAddress("127.0.0.1", 1), "mine")
    mine.publish(folder)
    theirs = ServiceFile(ServiceAddress("127.0.0.1", 2), "theirs")
    theirs.publish(folder)  # a second service on the same folder, started later
    mine.withdraw()
    info = read_service_file(folder)
    assert info is not None and info["token"] == "theirs"
    theirs.withdraw()
    assert read_service_file(folder) is None
    assert not service_file_path(folder).exists()
    assert [p.name for p in (folder / ".planner").iterdir()] == [".gitignore"]  # no temp left


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_service_file_is_readable_by_its_owner_only(tmp_path: Path) -> None:
    ServiceFile(ServiceAddress("127.0.0.1", 1), "t").publish(tmp_path)
    assert service_file_path(tmp_path).stat().st_mode & 0o077 == 0


def test_the_watcher_ignores_the_service_folder(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        sub = svc.service.subscribe()
        drain(sub, 0.3)
        (svc.folder / ".planner" / "note.json").write_text("{}", encoding="utf-8")
        assert drain(sub, SETTLE) == []


# ============================================================================ idle stop


def _wait_file(folder: Path, timeout: float = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while (info := read_service_file(folder)) is None:
        assert time.monotonic() < deadline, "no service.json"
        time.sleep(0.05)
    return info


def test_idle_stop_waits_for_viewers_and_assistant_then_leaves_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    before = {t.ident for t in threading.enumerate()}
    done = threading.Event()

    def run() -> None:
        try:
            serve(folder, port=0, open_browser=False, idle_stop=1.5)
        finally:
            done.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if True:
        info = _wait_file(folder)
        base = info["url"].rstrip("/")
        # A viewer page open (its event stream) keeps the service alive.
        sse = SSEClient(base + "/api/events")
        try:
            sse.next("ready", timeout=30)
            time.sleep(3.0)
            assert not done.is_set(), "stopped with a viewer open"
        finally:
            sse.close()
        # An assistant calling now and then keeps it alive too.
        for _ in range(3):
            assert call(info["mcp"], "plan_overview", {}, info["token"])["ok"] is True
            time.sleep(0.8)
            assert not done.is_set(), "stopped while the assistant was working"
        # Nobody: it stops by itself.
        assert done.wait(15), "the service did not stop when idle"
        thread.join(10)
        assert not thread.is_alive()
    assert read_service_file(folder) is None
    assert not service_file_path(folder).exists()
    with pytest.raises(OSError):  # nothing listens any more
        socket.create_connection(("127.0.0.1", info["port"]), timeout=3).close()
    time.sleep(0.3)
    leftover = [t for t in threading.enumerate() if t.ident not in before and t.is_alive()]
    assert leftover == [], leftover
    # No handle left on the folder (the watcher's included): it can be renamed.
    os.rename(folder, tmp_path / "renamed")


def test_a_service_started_without_idle_stop_keeps_running(tmp_path: Path) -> None:
    with live(tmp_path) as svc:
        time.sleep(1.0)
        assert svc.thread.is_alive() and not svc.app.state.idle_stopped.is_set()


def test_background_process_stops_by_itself_and_leaves_no_file(tmp_path: Path) -> None:
    """The process ``planner mcp`` would start: idle stop from the environment."""
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PLANNER_IDLE_STOP_S": "2"}
    code = (
        "import sys; from project_planner.service.server import serve; "
        "serve(sys.argv[1], port=0, open_browser=False)"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(folder)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        info = _wait_file(folder)
        assert info["idle_stop"] == 2.0  # (pid: the venv launcher's child on Windows)
        assert call(info["mcp"], "plan_overview", {}, info["token"])["ok"] is True
        returncode = proc.wait(30)
    finally:
        if proc.poll() is None:  # pragma: no cover
            proc.kill()
            proc.wait(10)
    stderr = proc.stderr.read() if proc.stderr else ""
    if proc.stderr:
        proc.stderr.close()
    assert returncode == 0, stderr
    assert "Traceback" not in stderr, stderr
    assert read_service_file(folder) is None
    os.rename(folder, tmp_path / "renamed")


def test_idle_clock_counts_requests_in_flight() -> None:
    from project_planner.service.idle import Activity

    now = [100.0]
    activity = Activity(clock=lambda: now[0])
    now[0] = 105.0
    assert activity.idle_for() == 5.0
    activity.in_flight = 1
    now[0] = 500.0
    assert activity.idle_for() == 0.0


def test_idle_stop_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from project_planner.service.idle import idle_stop_from_env

    for raw, expected in (("", None), ("0", None), ("-3", None), ("x", None), ("90", 90.0)):
        monkeypatch.setenv("PLANNER_IDLE_STOP_S", raw)
        assert idle_stop_from_env() == expected


def test_mcp_path_is_the_transports() -> None:
    assert MCP_PATH == transport.MCP_PATH
