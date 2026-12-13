"""The assistant's side of the service: the ``/mcp`` endpoint and what its tools reach (M09).

The endpoint is the transport of M02 (:mod:`project_planner.mcp.transport`): the SDK's server
and session manager, stateless, JSON answers, routed at ``/mcp`` in the service's own app and
run in its lifespan (:class:`McpRoute`). It refuses any request with an ``Origin`` header and any
without ``Authorization: Bearer <token>``, the token of ``.planner/service.json``.

**Registering tools (M13, M14).** The MCP server is built by a factory
``build_server(access: PlanAccess) -> mcp.server.Server``:

* ``create_app(..., mcp_server=factory)`` takes one explicitly (tests);
* otherwise :func:`default_mcp_server` uses ``project_planner.mcp.server.build_server`` when
  that module exists (M13 creates it), else the spike server of M02 (``plan_overview`` only).

The factory is called once per run of the app (the endpoint is single use). Tools reach the plan
only through :class:`PlanAccess`: the snapshot shown (kept parsed, never parsed per call), the
one queue of writes shared with ``POST /api/edit``, and the project switch of the File menu.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
from mcp.server import Server
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from project_planner.mcp.transport import MCP_PATH, McpEndpoint
from project_planner.mcp.transport import build_server as spike_server

from .changes import MCP_AUTHORS
from .editing import EditOutcome
from .workspace import Project, Workspace

__all__ = [
    "M13_SERVER_MODULE",
    "McpRoute",
    "McpServerFactory",
    "PlanAccess",
    "ProjectAnswer",
    "default_mcp_server",
]

log = logging.getLogger(__name__)

#: The module whose ``build_server(access)`` builds the full MCP server (M13).
M13_SERVER_MODULE = "project_planner.mcp.server"

#: ``(status, body)`` of a project operation, as ``POST /api/project/*`` answers it.
ProjectAnswer = tuple[int, dict[str, Any]]


class PlanAccess:
    """What the ``/mcp`` tools may do with the service: read, write, switch projects.

    One per app; it always works on the project open *now* (the File menu or the ``plans`` tool
    may change it between two calls).
    """

    def __init__(
        self,
        workspace: Workspace,
        *,
        open_project: Callable[[str], Awaitable[ProjectAnswer]],
        new_project: Callable[[Mapping[str, Any]], Awaitable[ProjectAnswer]],
        recent: Callable[[], Awaitable[list[dict[str, str]]]],
    ) -> None:
        self.workspace = workspace
        self._open = open_project
        self._new = new_project
        self._recent = recent

    # ------------------------------------------------------------------ reading

    @property
    def project(self) -> Project | None:
        """The open project (``None``: the start screen, no plan open)."""
        return self.workspace.project

    @property
    def folder(self) -> Path | None:
        project = self.workspace.project
        return project.folder if project is not None else None

    def snapshot(self) -> Mapping[str, Any] | None:
        """The snapshot the viewer shows now, or ``None`` without a project.

        Shared and read-only (:attr:`~.core.ServedSnapshot.data`): never change it. It may be a
        build behind the last write; see :meth:`fresh_snapshot`.
        """
        project = self.workspace.project
        return project.service.current.data if project is not None else None

    async def fresh_snapshot(self, timeout: float = 30.0) -> Mapping[str, Any] | None:
        """The snapshot once every change written or seen so far is built (at most
        ``timeout`` seconds of waiting; then the latest one there is)."""
        project = self.workspace.project
        if project is None:
            return None
        await anyio.to_thread.run_sync(project.service.wait_built, timeout)
        return project.service.current.data

    # ------------------------------------------------------------------ writing

    async def write(self, request: Mapping[str, Any], *, author: str) -> EditOutcome:
        """Apply one ``EditRequest`` (an operation or a ``batch``) as ``author``.

        ``author`` is ``assistant`` or ``owner-chat`` (M13 tells them apart from the origins of
        the call). The request goes into the open project's one queue, after the viewer's
        edits sent before it; on success the ``changed`` event carries ``author``. The outcome
        is the ``POST /api/edit`` answer: 200 ``EditOk``, 400 problem, 409 conflict, 503 busy.
        """
        if author not in MCP_AUTHORS:
            raise ValueError(f"an /mcp write is by assistant or owner-chat, not {author!r}")
        project = self.workspace.project
        if project is None:
            problem = {"code": "NO_PROJECT", "message": "No plan is open in the planner."}
            return EditOutcome(400, {"problem": problem})
        body = {key: value for key, value in request.items() if key != "token"}
        return await project.queue.submit(body, author)

    # ------------------------------------------------------------------ projects

    async def recent_projects(self) -> list[dict[str, str]]:
        """The recent plans ``[{folder, name}]``, newest first (File menu)."""
        return await self._recent()

    async def open_project(self, folder: str) -> ProjectAnswer:
        """Show the plan in ``folder`` (a full path), as File › Open project does.

        ``(200, {ok, folder})``, or ``(400, {problem: {code, message}})`` with ``NOT_A_FOLDER``
        or ``NO_PLAN``. Every open page reloads on the new plan.
        """
        return await self._open(folder)

    async def new_project(self, fields: Mapping[str, Any]) -> ProjectAnswer:
        """Create a plan and show it, as File › New project does: ``fields`` are those of
        ``POST /api/project/new`` (``folder``, ``name``, ``start``, ``id``?, ``git``?)."""
        return await self._new(fields)


#: Builds the MCP server for the app's endpoint.
McpServerFactory = Callable[[PlanAccess], Server[Any]]


def default_mcp_server(access: PlanAccess) -> Server[Any]:
    """M13's server when ``project_planner.mcp.server`` exists, else M02's spike server."""
    if importlib.util.find_spec(M13_SERVER_MODULE) is not None:
        module = importlib.import_module(M13_SERVER_MODULE)
        server: Server[Any] = module.build_server(access)
        return server
    return spike_server(access.snapshot)


def _unavailable(message: str) -> Response:
    body = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": message}}
    return Response(
        json.dumps(body),
        status_code=503,
        media_type="application/json",
        headers={"Cache-Control": "no-store", "Retry-After": "1"},
    )


class McpRoute:
    """The ASGI app at ``/mcp``: the endpoint of the current run of the app.

    :meth:`run` (entered in the app's lifespan) builds a new :class:`McpEndpoint` from the
    factory and runs it; requests outside a run answer 503. The endpoint is stateless with JSON
    answers and checks the token and the origin itself (M02).
    """

    def __init__(self, factory: McpServerFactory, access: PlanAccess, token: str) -> None:
        self.factory = factory
        self.access = access
        self.token = token
        self.endpoint: McpEndpoint | None = None

    @property
    def server(self) -> Server[Any] | None:
        """The MCP server of the current run (``None`` outside one)."""
        return self.endpoint.server if self.endpoint is not None else None

    def route(self) -> Route:
        return Route(MCP_PATH, endpoint=self)

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        endpoint = McpEndpoint(
            self.factory(self.access),
            token=self.token,
            stateless=True,
            json_response=True,
            session_idle_timeout=None,
        )
        async with endpoint.run():
            self.endpoint = endpoint
            try:
                yield
            finally:
                self.endpoint = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        endpoint = self.endpoint
        if endpoint is None or not endpoint.running:
            await _unavailable("The planner service is starting or stopping; try again.")(
                scope, receive, send
            )
            return
        await endpoint.asgi(scope, receive, send)
