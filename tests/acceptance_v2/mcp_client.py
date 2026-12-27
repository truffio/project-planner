"""The assistant of the acceptance suite: the MCP SDK's own client on a test service (M17, #339).

:class:`Assistant` serves a plan folder with the real app (builder, watcher, uvicorn on a free
port) and calls the planner's tools over Streamable HTTP, as an assistant connected with
``planner mcp`` does. It also sends the viewer's requests (``/api/edit`` with the page's token and
origin) and listens to ``/api/events``, so that a test can be the assistant and the owner at once.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import anyio
import httpx
import jsonschema
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from project_planner.mcp.server import build_server
from project_planner.service import create_app
from project_planner.service.guard import EDIT_PATH, MCP_PATH
from project_planner.service.server import bind_socket, make_server
from project_planner.service.servicefile import ServiceAddress

from .helpers import ROOT, find_item, read_yaml

TOKEN = "m17-test-token-0123456789abcdef"
CATALOGUE: dict[str, Any] = json.loads(
    (ROOT / "contract" / "mcp-tools.json").read_text(encoding="utf-8")
)
TOOLS: dict[str, dict[str, Any]] = {t["name"]: t for t in CATALOGUE["tools"]}
CHANGE_ANSWERS = ("Ok", "Refused", "NeedsConfirmation", "Conflict", "Busy", "NoProject")

OWNER = {"kind": "owner"}


def proposed(note: str) -> dict[str, str]:
    return {"kind": "proposed", "note": note}


def source(ref: str, quote: str) -> dict[str, str]:
    return {"kind": "source", "ref": ref, "quote": quote}


class Assistant:
    """A service on ``folder`` with an assistant (and, for some tests, a viewer) connected."""

    def __init__(self, folder: Path) -> None:
        self.first_folder = folder
        self._sock = bind_socket("127.0.0.1", 0)
        port = self._sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{port}"
        self.app: Any = create_app(
            folder,
            force_polling=True,
            mcp_token=TOKEN,
            address=ServiceAddress("127.0.0.1", port),
            mcp_server=build_server,
        )
        self._server = make_server(self.app, log_level="warning", graceful_timeout=3)
        self._thread = threading.Thread(
            target=self._server.run, kwargs={"sockets": [self._sock]}, daemon=True
        )

    # ------------------------------------------------------------------ the service

    @property
    def folder(self) -> Path:
        """The folder of the plan the service has open."""
        return Path(self.app.state.workspace.project.folder)

    @property
    def _service(self) -> Any:
        return self.app.state.workspace.project.service

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 30
        while not self._server.started:
            assert self._thread.is_alive() and time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.02)
        while self._service.current.build_number == 0:
            assert time.monotonic() < deadline, "the first build did not finish"
            time.sleep(0.05)
        assert self._service.wait_watching(10)

    def stop(self) -> None:
        if self._thread.is_alive():
            self._server.should_exit = True
            self._thread.join(20)
        self._sock.close()
        assert not self._thread.is_alive(), "uvicorn did not stop"

    # ------------------------------------------------------------------ the assistant

    def tool_names(self) -> set[str]:
        """The tools the server lists to a client that connects."""
        return {t.name for t in anyio.run(self._list_tools).tools}

    def call(self, tool: str, /, **args: Any) -> dict[str, Any]:
        """Call ``tool``; the answer, checked against the catalogue's schema."""
        result = anyio.run(self._call, tool, args)
        answer = result.structured_content
        assert isinstance(answer, dict)
        assert result.is_error is (answer["ok"] is not True)
        block = result.content[0]
        assert isinstance(block, types.TextContent) and json.loads(block.text) == answer
        if TOOLS[tool]["kind"] == "change":
            allowed = [{"$ref": f"#/answers/$defs/{name}"} for name in CHANGE_ANSWERS]
            jsonschema.validate(answer, {**CATALOGUE, "anyOf": allowed})
        elif answer["ok"]:
            jsonschema.validate(answer, TOOLS[tool]["answer"])
        else:
            jsonschema.validate(answer, {**CATALOGUE, "$ref": "#/answers/$defs/Refused"})
        return answer

    def send(self, tool: str, *changes: dict[str, Any], **args: Any) -> dict[str, Any]:
        """Send ``changes`` in one call, accepted or not; the answer."""
        return self.call(tool, changes=list(changes), **args)

    def change(self, tool: str, *changes: dict[str, Any], **args: Any) -> dict[str, Any]:
        """Send ``changes`` in one call, which must be saved; the answer."""
        answer = self.send(tool, *changes, **args)
        assert answer["ok"] is True, answer
        return answer

    def refusal(self, tool: str, *changes: dict[str, Any], **args: Any) -> dict[str, Any]:
        """Send ``changes``, which must be refused with nothing saved; ``{code, reason, index}``."""
        before = self.files()
        answer = self.send(tool, *changes, **args)
        assert answer["ok"] is False and "refused" in answer, answer
        assert self.files() == before, "a refused change wrote a file"
        refused: dict[str, Any] = answer["refused"]
        return refused

    def asks(self, tool: str, *changes: dict[str, Any]) -> dict[str, Any]:
        """Send ``changes``, which must need confirmation with nothing saved."""
        before = self.files()
        answer = self.send(tool, *changes)
        assert "needs_confirmation" in answer, answer
        assert self.files() == before, "an unconfirmed change wrote a file"
        asked: dict[str, Any] = answer["needs_confirmation"]
        return asked

    def item(self, item_id: str) -> dict[str, Any]:
        """The item as ``get_item`` tells it."""
        answer = self.call("get_item", id=item_id)
        assert answer["ok"] is True, answer
        item: dict[str, Any] = answer["item"]
        return item

    def results(self, of: str | None = None, **args: Any) -> dict[str, Any]:
        answer = self.call("results", **({"of": of} if of else {}), **args)
        assert answer["ok"] is True, answer
        return answer

    def finish(self) -> str:
        """The project's finish as ``results`` tells it."""
        return str(self.results()["finish"])

    async def _call(self, tool: str, args: dict[str, Any]) -> types.CallToolResult:
        async with self._client() as client:
            return await client.call_tool(tool, args)

    async def _list_tools(self) -> types.ListToolsResult:
        async with self._client() as client:
            return await client.list_tools()

    @contextlib.asynccontextmanager
    async def _client(self) -> Any:
        headers = {"Authorization": f"Bearer {TOKEN}"}
        async with (
            create_mcp_http_client(headers=headers) as http,
            Client(
                streamable_http_client(self.origin + MCP_PATH, http_client=http), mode="legacy"
            ) as client,
        ):
            yield client

    # ------------------------------------------------------------------ the viewer

    def snapshot(self) -> dict[str, Any]:
        """The snapshot the viewer receives, once the last write is built."""
        assert self._service.wait_built(30)
        response = httpx.get(f"{self.origin}/api/snapshot", timeout=30)
        assert response.status_code == 200
        data: dict[str, Any] = response.json()
        return data

    def viewer_edit(self, **request: Any) -> httpx.Response:
        """``POST /api/edit`` as the open viewer sends it."""
        return self.viewer_post(EDIT_PATH, **request)

    def viewer_post(self, path: str, **request: Any) -> httpx.Response:
        """A ``POST`` of the viewer's page, with its token and origin."""
        return httpx.post(
            self.origin + path,
            json={"token": self.app.state.edit_token, **request},
            headers={"Origin": self.origin},
            timeout=30,
        )

    @contextlib.contextmanager
    def events(self) -> Iterator[Callable[[Callable[[str, Any], bool]], Any]]:
        """Listen to ``/api/events`` as an open page; gives ``wait(predicate(name, data))``."""
        seen: list[tuple[str, Any]] = []
        news = threading.Condition()
        ready = threading.Event()

        def listen() -> None:
            name, data = "message", ""
            with (
                contextlib.suppress(httpx.HTTPError),
                httpx.stream("GET", f"{self.origin}/api/events", timeout=None) as stream,
            ):
                ready.set()
                for line in stream.iter_lines():
                    if line.startswith("event:"):
                        name = line[6:].strip()
                    elif line.startswith("data:"):
                        data += line[5:].strip()
                    elif not line and data:
                        with news:
                            seen.append((name, json.loads(data)))
                            news.notify_all()
                        name, data = "message", ""

        # Ends with the service: its shutdown closes the open event streams.
        threading.Thread(target=listen, daemon=True).start()
        assert ready.wait(10), "no event stream"

        def wait(predicate: Callable[[str, Any], bool], timeout: float = 20) -> Any:
            def found() -> list[Any]:
                return [data for name, data in seen if predicate(name, data)]

            with news:
                assert news.wait_for(lambda: bool(found()), timeout), f"not among {seen}"
                return found()[0]

        yield wait

    # ------------------------------------------------------------------ the files

    def files(self) -> dict[str, bytes]:
        """The plan files, byte for byte."""
        folder = self.folder
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*.yaml")}

    def data(self, name: str) -> Any:
        return read_yaml(self.folder / name)

    def entry(self, item_id: str) -> dict[str, Any]:
        """The WBS item as written in its ``wbs/`` file."""
        roots = [read_yaml(p) for p in sorted((self.folder / "wbs").glob("*.yaml"))]
        roots = [r for root in roots for r in (root if isinstance(root, list) else [root])]
        found: dict[str, Any] = find_item(roots, item_id)
        return found

    def record(self, record_id: str) -> dict[str, Any]:
        """The requirement or assumption as written in ``requirements.yaml``."""
        records = self.data("requirements.yaml")["requirements"]
        found: dict[str, Any] = next(r for r in records if r["id"] == record_id)
        return found

    def person(self, person_id: str) -> dict[str, Any]:
        found: dict[str, Any] = next(
            p for p in self.data("plan.yaml")["people"] if p["id"] == person_id
        )
        return found
