"""M02: the MCP tool catalogue (``contract/mcp-tools.json``) and the transport spike.

Catalogue: every tool's input schema is valid, self-contained JSON Schema; names are unique;
every change tool takes a list of changes; the examples are valid; the descriptions carry the
rules; the Markdown has the same texts.

Transport: the endpoint is routed at ``/mcp`` in a Starlette app that also serves the real
viewer app (its service, watcher and snapshot of a copy of the renovation fixture), run by the
service's own uvicorn server on one event loop. The SDK's client lists the tools and calls
``plan_overview`` over HTTP (both protocol eras, stateless and stateful) and through a stdio
relay; the access checks hold; and when the server stops, no task of the loop is left and the
relay process has ended by itself.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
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
from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters, types
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.shared.tool_name_validation import validate_tool_name
from referencing import Registry, Resource
from starlette.applications import Starlette
from starlette.routing import Mount

from project_planner.mcp.transport import (
    PLAN_OVERVIEW,
    SERVER_INSTRUCTIONS,
    SERVER_NAME,
    McpEndpoint,
    create_mcp_endpoint,
    plan_overview,
)
from project_planner.service.app import create_app
from project_planner.service.server import bind_socket, make_server

REPO = Path(__file__).resolve().parents[2]
CATALOGUE_PATH = REPO / "contract" / "mcp-tools.json"
CATALOGUE_MD = REPO / "contract" / "mcp-tools.md"
FIXTURE = REPO / "tests" / "fixtures" / "plans" / "renovation"
RELAY = Path(__file__).resolve().parent / "stdio_relay.py"
SPIKE_SERVER = Path(__file__).resolve().parent / "spike_server.py"
TOKEN = "test-token-0123456789"

CATALOGUE: dict[str, Any] = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
TOOLS: list[dict[str, Any]] = CATALOGUE["tools"]
BY_NAME = {tool["name"]: tool for tool in TOOLS}
CHANGE_TOOLS = [tool for tool in TOOLS if tool["kind"] == "change"]

#: Plan §3.3, plus get_register (register rows are addressed by position: M02 adds a read tool).
PLAN_TOOLS = {
    "M5": [
        "plan_overview",
        "find",
        "get_item",
        "get_register",
        "results",
        "explain_date",
        "list_proposed",
        "change_wbs",
        "set_sizing",
        "set_dependencies",
        "set_staffing",
        "change_requirements",
        "arrange_register",
        "confirm_values",
    ],
    "M6": ["change_people", "change_sprints", "change_calendar", "change_settings", "plans"],
}


# ============================================================================ the catalogue


def _walk(node: Any) -> Iterator[Any]:
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _change_variants(tool: dict[str, Any]) -> list[dict[str, Any]]:
    variants: list[dict[str, Any]] = tool["inputSchema"]["properties"]["changes"]["items"]["anyOf"]
    return variants


def test_catalogue_names_are_unique_valid_and_as_planned() -> None:
    names = [tool["name"] for tool in TOOLS]
    assert len(names) == len(set(names))
    for name in names:
        assert validate_tool_name(name).is_valid, name
        assert re.fullmatch(r"[a-z][a-z_]*", name), name
    assert {
        m: [t["name"] for t in TOOLS if t["milestone"] == m] for m in ("M5", "M6")
    } == PLAN_TOOLS
    assert {tool["kind"] for tool in TOOLS} == {"read", "change", "session"}


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t["name"])
def test_every_input_schema_is_valid_self_contained_json_schema(tool: dict[str, Any]) -> None:
    schema = tool["inputSchema"]
    Draft202012Validator.check_schema(schema)
    assert schema["type"] == "object"  # MCP: the root is an object
    assert schema.get("additionalProperties") is False
    assert not any(isinstance(n, dict) and ("$ref" in n or "$defs" in n) for n in _walk(schema))
    # What tools/list sends: the SDK's Tool model accepts the entry as it is.
    types.Tool(name=tool["name"], description=tool["description"], input_schema=schema)


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t["name"])
def test_examples_are_valid_arguments(tool: dict[str, Any]) -> None:
    validator = Draft202012Validator(tool["inputSchema"])
    assert tool["examples"]
    for example in tool["examples"]:
        errors = [e.message for e in validator.iter_errors(example)]
        assert not errors, (example, errors)


@pytest.mark.parametrize("tool", CHANGE_TOOLS, ids=lambda t: t["name"])
def test_every_change_tool_takes_a_list_of_changes(tool: dict[str, Any]) -> None:
    schema = tool["inputSchema"]
    assert schema["required"] == ["changes"]
    assert list(schema["properties"]) == ["changes"]
    changes = schema["properties"]["changes"]
    assert changes["type"] == "array"
    assert changes["minItems"] == 1
    validator = Draft202012Validator(schema)
    assert not validator.is_valid({"changes": []})
    assert not validator.is_valid({})
    for variant in _change_variants(tool):
        assert variant["type"] == "object" and variant["additionalProperties"] is False


def _ops(tool: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for variant in _change_variants(tool):
        name = variant["properties"].get("op", {}).get("const")
        if name is not None:
            out.setdefault(name, []).append(variant)
    return out


def test_change_ops_have_an_op_and_map_to_the_edit_operations() -> None:
    for tool in CHANGE_TOOLS:
        ops = _ops(tool)
        if tool["name"] == "confirm_values":
            assert not ops  # each change is {item, field}
            continue
        assert ops, tool["name"]
        for variant in _change_variants(tool):
            assert variant["required"][0] == "op"
        assert set(ops) == set(tool["operations"]), tool["name"]


def test_value_changes_require_an_origin_and_removals_accept_confirmed() -> None:
    no_origin = {"change_calendar", "change_settings", "arrange_register", "confirm_values"}
    for tool in CHANGE_TOOLS:
        for name, variants in _ops(tool).items():
            for variant in variants:
                props, required = variant["properties"], variant["required"]
                if name.startswith(("delete_", "remove_")):
                    assert props.get("confirmed", {}).get("type") == "boolean", name
                    assert "origin" not in props, name
                if name.startswith("add_") and tool["name"] not in no_origin:
                    assert "origin" in required, name
                if name in {"set_sizing", "set_assignment", "set_need"}:
                    assert "origin" in required, name
                if "origin" in props:
                    origin = props["origin"]
                    assert origin["properties"]["kind"]["enum"] == ["owner", "source", "proposed"]
                if tool["name"] in no_origin:
                    assert "origin" not in props, name
    for tool in TOOLS:  # nothing but confirm_values can write confirmed
        for node in _walk(tool["inputSchema"]):
            if isinstance(node, dict) and "enum" in node:
                assert "confirmed" not in node["enum"], tool["name"]


def test_descriptions_carry_the_rules() -> None:
    for tool in TOOLS:
        text = tool["description"]
        assert 200 <= len(text) <= 4000, tool["name"]
        if tool["kind"] == "read":
            assert "Read-only." in text, tool["name"]
    for tool in CHANGE_TOOLS:
        text = tool["description"]
        assert "or none" in text and "index" in text, tool["name"]  # one batch, refusal index
        props = {k for v in _change_variants(tool) for k in v["properties"]}
        if "origin" in props:
            for phrase in ('"owner"', '"source"', '"proposed"', "Never invent a value", "gap"):
                assert phrase in text, (tool["name"], phrase)
            assert "only confirm_values" in text, tool["name"]
        if "confirmed" in props:
            for phrase in ("NEEDS_CONFIRMATION", '"confirmed": true', "ask"):
                assert phrase in text, (tool["name"], phrase)
    confirm = BY_NAME["confirm_values"]["description"]
    assert "only when the owner has said in this conversation" in confirm
    assert "never more" in confirm
    assert "no undo" in CATALOGUE["server"]["instructions"]


def _answer_validator(ref: str) -> Draft202012Validator:
    resource = Resource.from_contents(
        {"$schema": "https://json-schema.org/draft/2020-12/schema", "answers": CATALOGUE["answers"]}
    )
    registry = Registry().with_resource("urn:mcp-tools", resource)
    return Draft202012Validator({"$ref": f"urn:mcp-tools#{ref}"}, registry=registry)


def test_answer_schemas_are_valid_and_the_examples_fit() -> None:
    answers = CATALOGUE["answers"]
    for schema in [*answers["$defs"].values(), answers["change"]]:
        Draft202012Validator.check_schema(schema)
    change = _answer_validator("/answers/change")
    no_project = _answer_validator("/answers/$defs/NoProject")
    for example in answers["examples"]:
        assert change.is_valid(example) or no_project.is_valid(example), example
    kinds = {next(k for k in ex if k != "ok") for ex in answers["examples"]}
    assert kinds >= {"summary", "refused", "needs_confirmation", "conflict", "busy"}
    for tool in TOOLS:
        if tool["answer"] == "change":
            continue
        Draft202012Validator.check_schema(tool["answer"])


def test_markdown_has_every_tool_with_the_same_description() -> None:
    text = CATALOGUE_MD.read_text(encoding="utf-8")
    for tool in TOOLS:
        assert f"### `{tool['name']}`" in text, tool["name"]
        assert tool["description"] in text, tool["name"]
    assert CATALOGUE["server"]["instructions"] in text


def test_the_served_tool_and_instructions_equal_the_catalogue() -> None:
    entry = BY_NAME["plan_overview"]
    assert {k: entry[k] for k in PLAN_OVERVIEW} == PLAN_OVERVIEW
    assert CATALOGUE["server"]["instructions"] == SERVER_INSTRUCTIONS
    assert CATALOGUE["server"]["name"] == SERVER_NAME


def test_plan_overview_without_a_plan_is_refused_in_plain_words() -> None:
    answer = plan_overview(None)
    assert _answer_validator("/answers/$defs/NoProject").is_valid(answer)
    assert "No plan is open" in answer["refused"]["reason"]


# ============================================================================ a running service


class Served:
    """The service's app with the MCP endpoint routed at /mcp, run by uvicorn in a thread."""

    def __init__(self, folder: Path, *, stateless: bool, token: str | None = TOKEN) -> None:
        viewer = create_app(folder, force_polling=True)
        self.workspace = viewer.state.workspace

        def snapshot() -> dict[str, Any] | None:
            project = self.workspace.project
            return project.service.current.json() if project is not None else None

        self.endpoint: McpEndpoint = create_mcp_endpoint(snapshot, token=token, stateless=stateless)
        endpoint = self.endpoint

        @asynccontextmanager
        async def lifespan(app: Starlette) -> AsyncIterator[None]:
            async with viewer.router.lifespan_context(viewer), endpoint.run():
                yield

        # What M09 does inside create_app: the route before the catch-all, the run in the
        # lifespan. Here the viewer app (with its WriteGuard) is mounted below it unchanged.
        self.app = Starlette(routes=[endpoint.route(), Mount("/", app=viewer)], lifespan=lifespan)
        self.app.state.workspace = self.workspace  # PlannerServer closes its streams
        self.sock = bind_socket("127.0.0.1", 0)
        self.port: int = self.sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.server = make_server(self.app, log_level="warning", graceful_timeout=3)
        self.leftover: list[str] | None = None
        self.stopped_in: float | None = None
        self.thread = threading.Thread(target=self._run, name="test-mcp-uvicorn", daemon=True)

    def _run(self) -> None:
        async def main() -> None:
            await self.server.serve(sockets=[self.sock])
            current = asyncio.current_task()
            self.leftover = [repr(t) for t in asyncio.all_tasks() if t is not current]

        asyncio.run(main())

    def start(self) -> None:
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert self.thread.is_alive() and time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.02)
        project = self.workspace.project
        assert project is not None
        while project.service.current.build_number == 0:  # wait for the first real snapshot
            assert time.monotonic() < deadline, "no snapshot"
            time.sleep(0.05)

    def stop(self, timeout: float = 20.0) -> None:
        began = time.monotonic()
        self.server.should_exit = True
        self.thread.join(timeout)
        self.stopped_in = time.monotonic() - began
        self.sock.close()
        assert not self.thread.is_alive(), "uvicorn did not stop"

    def assert_nothing_left(self) -> None:
        leftover = self.leftover
        if leftover and not self.endpoint.stateless:
            # sse_starlette (the SDK's SSE responses) starts one detached watcher task per
            # thread; it ends when it sees uvicorn's should_exit through the SIGTERM handler,
            # which uvicorn installs only in the main thread (as in ``planner view``), not in
            # this test thread. Stateless JSON mode sends no SSE, so it never starts.
            leftover = [
                t for t in leftover if "sse_starlette" not in t or "_shutdown_watcher" not in t
            ]
        assert leftover == [], leftover
        assert not self.endpoint.running
        project = self.workspace.project
        assert project is None or not project.service.threads_alive
        with pytest.raises(OSError):  # nothing listens on the port any more
            socket.create_connection(("127.0.0.1", self.port), timeout=5).close()


@contextmanager
def served(tmp_path: Path, *, stateless: bool = True) -> Iterator[Served]:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    live = Served(folder, stateless=stateless)
    try:
        live.start()
        yield live
    finally:
        if live.thread.is_alive():
            live.stop()
        live.sock.close()
    live.assert_nothing_left()


@asynccontextmanager
async def http_client(url: str, mode: str, token: str | None = TOKEN) -> AsyncIterator[Client]:
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with (
        create_mcp_http_client(headers=headers) as http,
        Client(streamable_http_client(url, http_client=http), mode=mode) as client,
    ):
        yield client


async def _list_and_overview(client: Client) -> tuple[list[types.Tool], types.CallToolResult]:
    listed = await client.list_tools()
    result = await client.call_tool("plan_overview", {})
    return listed.tools, result


def _check_round_trip(tools: list[types.Tool], result: Any) -> None:
    assert [tool.name for tool in tools] == ["plan_overview"]
    tool = tools[0]
    assert tool.description == PLAN_OVERVIEW["description"]
    assert tool.input_schema == PLAN_OVERVIEW["inputSchema"]
    assert tool.annotations is not None and tool.annotations.read_only_hint is True
    assert result.is_error is False
    answer = result.structured_content
    assert json.loads(result.content[0].text) == answer
    # Figures of the renovation fixture, from the snapshot the viewer shows.
    assert answer["ok"] is True
    assert answer["project"]["id"] == "RENO"
    assert answer["project"]["name"] == "House renovation"
    assert answer["project"]["start"] == "2027-03-01"
    assert answer["project"]["finish"] == "2027-04-28T16:00"
    assert answer["project"]["currency"] == "USD"
    assert answer["state"] == "ready"
    assert answer["counts"]["tasks"] == 10 and answer["counts"]["milestones"] == 2
    assert answer["counts"]["requirements"] == 8 and answer["counts"]["assumptions"] == 1
    assert answer["gaps"]["count"] == 0
    schema = BY_NAME["plan_overview"]["answer"]
    assert Draft202012Validator(schema).is_valid(answer)


# ============================================================================ transport tests


@pytest.mark.parametrize("stateless", [True, False], ids=["stateless", "stateful"])
@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_sdk_client_over_http_lists_tools_and_calls_plan_overview(
    tmp_path: Path, mode: str, stateless: bool
) -> None:
    """``legacy``: the initialize handshake (what today's assistants send); ``auto``: the SDK's
    default, the 2026-07-28 per-request envelope after a server/discover probe."""

    async def scenario(url: str) -> tuple[Any, ...]:
        async with http_client(url, mode) as client:
            tools, result = await _list_and_overview(client)
            info = client.server_info
            return tools, result, client.instructions, info.name if info else None

    with served(tmp_path, stateless=stateless) as live:
        tools, result, instructions, name = anyio.run(scenario, live.url)
        _check_round_trip(tools, result)
        assert instructions == SERVER_INSTRUCTIONS
        assert name == SERVER_NAME


def test_answers_follow_the_plan_files(tmp_path: Path) -> None:
    """plan_overview reads the service's current snapshot: a change in the files shows."""
    with served(tmp_path) as live:
        plan = Path(live.workspace.project.folder) / "plan.yaml"  # type: ignore[union-attr]
        text = plan.read_text(encoding="utf-8")
        assert "name: House renovation" in text
        with open(plan, "w", encoding="utf-8", newline="") as fh:
            fh.write(text.replace("name: House renovation", "name: Flat renovation", 1))

        async def name_now() -> str:
            async with http_client(live.url, "legacy") as client:
                result = await client.call_tool("plan_overview", {})
                return str(result.structured_content["project"]["name"])

        deadline = time.monotonic() + 20
        while (name := anyio.run(name_now)) != "Flat renovation":
            assert time.monotonic() < deadline, name
            time.sleep(0.2)


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_stdio_relay_round_trip(tmp_path: Path, mode: str) -> None:
    """An assistant that speaks only stdio reaches the HTTP endpoint through a relay process,
    which exits by itself when the assistant closes its stdin."""
    exit_file = tmp_path / "relay-exited"

    async def scenario(url: str) -> tuple[list[types.Tool], types.CallToolResult]:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(RELAY), url, TOKEN],
            env={**os.environ, "RELAY_EXIT_FILE": str(exit_file)},
        )
        async with Client(params, mode=mode) as client:
            return await _list_and_overview(client)

    with served(tmp_path) as live:
        tools, result = anyio.run(scenario, live.url)
        _check_round_trip(tools, result)
        deadline = time.monotonic() + 10
        while not exit_file.exists():  # written by the relay on a clean exit
            assert time.monotonic() < deadline, "the relay did not exit by itself"
            time.sleep(0.05)


def test_access_is_refused_without_the_token_or_from_a_web_page(tmp_path: Path) -> None:
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    accept = {"Accept": "application/json, text/event-stream"}
    good = {**accept, "Authorization": f"Bearer {TOKEN}"}
    with served(tmp_path) as live, httpx.Client(timeout=10) as http:
        assert http.post(live.url, json=initialize, headers=good).status_code == 200
        for headers in (
            accept,
            {**accept, "Authorization": "Bearer wrong"},
            {**accept, "Authorization": TOKEN},
            {**good, "Origin": f"http://127.0.0.1:{live.port}"},
            {**good, "Origin": "https://example.com"},
        ):
            answer = http.post(live.url, json=initialize, headers=headers)
            assert answer.status_code == 403, headers
            assert "error" in answer.json()
        assert (
            http.post(
                live.url, json=initialize, headers={**good, "Host": "evil.example:80"}
            ).status_code
            == 421
        )
        get = http.get(live.url, headers=good)
        assert get.status_code == 405 and get.headers["allow"] == "POST"
        assert http.delete(live.url, headers=good).status_code == 405
        # The viewer is served beside it as before.
        assert http.get(live.url.removesuffix("/mcp") + "/api/snapshot").status_code == 200


def _stop_process(proc: subprocess.Popen[str], timeout: float = 15.0) -> int | None:
    """Ask a spike server to stop as Ctrl+C would (Ctrl+Break on Windows); kill it if it hangs."""
    if proc.poll() is None:
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined,unused-ignore]
        else:
            proc.send_signal(signal.SIGINT)
        try:
            return proc.wait(timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout)
            return None
    return proc.returncode


def test_claude_code_setup_end_to_end(tmp_path: Path) -> None:
    """What the coordinator's hands-on check does, with the SDK client in Claude Code's place:
    the spike server runs as its own process (uvicorn in its main thread, as ``planner view``),
    the client starts the stdio relay as its MCP server, lists the tools, calls plan_overview,
    closes; the relay exits by itself and the server stops cleanly on Ctrl+Break / Ctrl+C."""
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    env = {**os.environ, "PYTHONPATH": str(REPO / "src"), "PYTHONUNBUFFERED": "1"}
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0  # type: ignore[attr-defined,unused-ignore]
    proc = subprocess.Popen(
        [sys.executable, str(SPIKE_SERVER), str(folder), "--token", TOKEN],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        creationflags=flags,
    )
    try:
        lines: list[str] = []
        reader = threading.Thread(target=lambda: lines.append(proc.stdout.readline()), daemon=True)  # type: ignore[union-attr]
        reader.start()
        reader.join(30)
        assert lines and lines[0].startswith("MCP "), (lines, proc.poll())
        _, url, token = lines[0].split()
        assert token == TOKEN
        exit_file = tmp_path / "relay-exited"

        async def scenario() -> tuple[list[types.Tool], types.CallToolResult]:
            params = StdioServerParameters(
                command=sys.executable,
                args=[str(RELAY), url, token],
                env={**os.environ, "RELAY_EXIT_FILE": str(exit_file)},
            )
            async with Client(params, mode="legacy") as client:
                tools, result = await _list_and_overview(client)
            return tools, result

        deadline = time.monotonic() + 30
        while True:  # the first snapshot may still be building
            tools, result = anyio.run(scenario)
            if result.structured_content.get("state") != "recalculating":
                break
            assert time.monotonic() < deadline, "no snapshot"
            time.sleep(0.2)
        _check_round_trip(tools, result)
        assert exit_file.exists()
    finally:
        code = _stop_process(proc)
        stderr = proc.stderr.read() if proc.stderr else ""  # type: ignore[union-attr]
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
    assert code is not None, "the spike server had to be killed"
    assert "Traceback" not in stderr, stderr


@pytest.mark.parametrize("stateless", [True, False], ids=["stateless", "stateful"])
def test_shutdown_with_a_client_connected_leaves_no_task(tmp_path: Path, stateless: bool) -> None:
    """The server stops while an MCP client is still connected (stateful: with its GET stream
    open). uvicorn's graceful shutdown, then the lifespan exit of the endpoint, end every task:
    ``served`` checks that none is left on the loop and that the service's threads ended."""

    with served(tmp_path, stateless=stateless) as live:

        async def scenario() -> None:
            try:
                async with http_client(live.url, "legacy") as client:
                    result = await client.call_tool("plan_overview", {})
                    assert result.is_error is False
                    await anyio.to_thread.run_sync(live.stop)
            except Exception:  # the client may report, as it closes, that the server is gone
                pass

        anyio.run(scenario)
        assert live.stopped_in is not None
        if stateless:
            assert live.stopped_in < 2.5, live.stopped_in  # nothing open: no graceful wait
        else:
            assert live.stopped_in < 10, live.stopped_in  # waits for the GET stream, then cancels
