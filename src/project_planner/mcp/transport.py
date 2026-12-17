"""The MCP endpoint of the planner service: Streamable HTTP at ``/mcp`` (D66; M02 spike).

:func:`create_mcp_endpoint` builds an :class:`McpEndpoint`: the MCP server (the official SDK's
low-level :class:`mcp.server.Server`), its Streamable HTTP session manager and the ASGI app to
route at ``/mcp`` inside the service's own Starlette app, on the service's event loop. The
service wires it in two places (M09)::

    endpoint = create_mcp_endpoint(lambda: current_snapshot_or_none(), token=token)
    routes.insert(0, endpoint.route())          # before the catch-all static Mount("/")

    @asynccontextmanager
    async def lifespan(app):
        async with endpoint.run():              # the SDK's task group, on this loop
            ...                                 # the existing lifespan body
            yield

and ``WriteGuard`` must let ``/mcp`` through (it answers 405 to every POST outside its own
paths); the endpoint does its own access check (below).

Choices settled by the spike (see ``contract/mcp-tools.md``, "Transport"):

* **Stateless, JSON answers** by default: every MCP request is one ``POST /mcp`` answered with
  ``application/json``; no ``Mcp-Session-Id``, no long-lived ``GET`` stream (``GET`` and
  ``DELETE`` answer 405). Nothing stays open, so a service restart is invisible to the bridge
  and shutdown never waits for a stream. Both protocol eras of SDK 2.3 work: the
  ``initialize`` handshake (2025-xx versions) and the per-request envelope (2026-07-28).
  ``stateless=False`` keeps the SDK's sessions (and its standalone ``GET`` stream) if a later
  tool needs server-to-client messages.
* **Access:** a request carrying an ``Origin`` header (a browser page) is refused with 403;
  with a ``token``, ``Authorization: Bearer <token>`` is required, else 403 (not 401, which
  would send MCP clients into an OAuth sign-in). The SDK's Host check (DNS rebinding) stays on
  for the loopback names.
* **Lifespan:** the session manager runs one task group for the endpoint's whole life;
  :meth:`McpEndpoint.run` must be entered in the app's lifespan, once (an endpoint cannot be
  restarted: build a new one with each app).

Only ``plan_overview`` is served here (from the snapshot the viewer shows); the other tools of
``contract/mcp-tools.json`` come with M13 and M14.
"""

from __future__ import annotations

import hmac
import json
import logging
from collections import Counter
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

import anyio
from mcp import types
from mcp.server import Server, ServerRequestContext
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .. import __version__

__all__ = [
    "MCP_PATH",
    "PLAN_OVERVIEW",
    "SERVER_INSTRUCTIONS",
    "SERVER_NAME",
    "McpEndpoint",
    "SnapshotSource",
    "create_mcp_endpoint",
    "plan_overview",
]

log = logging.getLogger(__name__)

#: Where the service routes the endpoint.
MCP_PATH = "/mcp"

#: The MCP server's name (``serverInfo.name``) and the instructions sent at initialisation;
#: equal to ``server`` in ``contract/mcp-tools.json`` (checked by the tests).
SERVER_NAME = "project-planner"
SERVER_INSTRUCTIONS = (
    "Project planner: the owner's project plan (WBS, sizes, dependencies, people, requirements, "
    "sprints, calendar, settings). Read it with plan_overview, find, get_item, get_register, "
    "results, explain_date and list_proposed; change it only with the change tools, never by "
    "editing the plan files. Rules for every change: "
    "(1) Say who each value comes from (origin): owner when the owner said it in this "
    "conversation; source when a document states it, with ref and quote; proposed when you "
    "worked it out, with your reasoning in note. "
    "(2) Never invent a value: if no one gave it and you have no sound basis to propose it, leave "
    "it out; the planner shows it as a gap, which is correct. "
    "(3) Nothing becomes confirmed unless the owner accepts it in this conversation; then use "
    "confirm_values for exactly the values they accepted. "
    "(4) Before deleting or removing something others depend on, the planner answers "
    "NEEDS_CONFIRMATION with what depends on it and saves nothing: tell the owner, ask, and "
    "repeat with confirmed: true only if they agree. "
    "(5) A refused change saves nothing: pass the reason on to the owner in plain words. "
    "(6) Changes take effect at once and the owner sees them in the viewer; there is no undo and "
    'no "what if": a change is reversed only by the opposite change.'
)

#: The ``plan_overview`` tool as ``tools/list`` gives it; equal to its catalogue entry.
PLAN_OVERVIEW: dict[str, Any] = {
    "name": "plan_overview",
    "title": "Plan overview",
    "description": (
        "Start here. Gives the plan open in the planner: its name, ID, folder and start; the "
        "calculated start and finish, and whether the finish is complete or still depends on "
        "missing values; the currency, cost report unit and calendar; counts of groups, tasks, "
        "milestones, people, requirements and assumptions; and the number of gaps (values still "
        "missing, such as tasks without a size), problems (entries the planner could not use) and "
        "values still proposed. Read-only. Use find and get_item for details and results for "
        "dates, costs and loading. If no plan is open, the answer says so: open or create one with "
        "plans, or in the viewer."
    ),
    "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    "annotations": {
        "title": "Plan overview",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

#: Returns the snapshot the viewer shows now (``PlanService.current.json()``), or ``None`` when
#: no project is open. Called in a worker thread: it may parse a large JSON body.
SnapshotSource = Callable[[], Mapping[str, Any] | None]

_LOOPBACK_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
_FIRST = 10  # gaps and problems listed by name in the overview


# ---------------------------------------------------------------------------------- the tool


def _setting(settings: Mapping[str, Any], key: str) -> Any:
    entry = settings.get(key)
    return entry.get("value") if isinstance(entry, Mapping) else None


def plan_overview(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """The ``plan_overview`` answer for ``snapshot`` (``None``: no plan open).

    Spike version: every figure is read from the snapshot as the viewer receives it. The
    ``proposed`` count reads the snapshot's ``proposed`` list (added by M08; 0 until then).
    """
    if snapshot is None:
        return {
            "ok": False,
            "refused": {
                "code": "NO_PROJECT",
                "reason": "No plan is open in the planner. Open or create one first "
                "(plans, or File › Open in the viewer).",
            },
        }
    meta = snapshot.get("meta") or {}
    project = snapshot.get("project") or {}
    settings = project.get("settings") or {}
    totals = snapshot.get("totals") or {}
    counts = totals.get("counts") or {}
    register_counts = (snapshot.get("register") or {}).get("counts") or {}
    kinds = Counter(row.get("kind") for row in snapshot.get("rows") or [])
    gaps = list(snapshot.get("gaps") or [])
    problems = list(snapshot.get("problems") or [])
    backlog = (snapshot.get("sprints") or {}).get("backlog") or []
    return {
        "ok": True,
        "project": {
            "id": project.get("id"),
            "name": project.get("name"),
            "folder": meta.get("folder"),
            "start": _setting(settings, "start"),
            "finish": totals.get("finish"),
            "finish_complete": totals.get("finish_complete"),
            "currency": _setting(settings, "currency"),
            "cost_report_unit": _setting(settings, "cost_report_unit"),
            "calendar": {
                key: _setting(settings, key)
                for key in (
                    "hours_per_day",
                    "working_weekdays",
                    "workday_start",
                    "working_days_per_year",
                    "holidays",
                    "exceptions",
                )
            },
        },
        "state": meta.get("state"),
        "counts": {
            "groups": kinds["group"],
            "tasks": counts.get("tasks", kinds["task"]),
            "milestones": counts.get("milestones", kinds["milestone"]),
            "people": len(snapshot.get("people") or []),
            "requirements": register_counts.get("requirements", 0),
            "assumptions": register_counts.get("assumptions", 0),
            "sprint_series": counts.get("sprint_series", kinds["sprint_series"]),
            "backlog_items": len(backlog),
        },
        "gaps": {
            "count": len(gaps),
            "first": [
                {"id": g.get("item"), "name": g.get("name"), "missing": g.get("missing")}
                for g in gaps[:_FIRST]
            ],
        },
        "problems": {
            "count": len(problems),
            "first": [
                {"item": p.get("item"), "message": p.get("message")} for p in problems[:_FIRST]
            ],
        },
        "proposed": len(snapshot.get("proposed") or []),
    }


def tool_result(answer: Mapping[str, Any]) -> types.CallToolResult:
    """A tool's answer as MCP sends it: the object as structured content and as one text block."""
    text = json.dumps(answer, ensure_ascii=False, separators=(",", ":"))
    return types.CallToolResult(
        content=[types.TextContent(text=text)],
        structured_content=dict(answer),
        is_error=answer.get("ok") is not True,
    )


def _tool(entry: Mapping[str, Any]) -> types.Tool:
    return types.Tool(
        name=entry["name"],
        title=entry.get("title"),
        description=entry["description"],
        input_schema=dict(entry["inputSchema"]),
        annotations=types.ToolAnnotations(
            title=entry["annotations"].get("title"),
            read_only_hint=entry["annotations"].get("readOnlyHint"),
            destructive_hint=entry["annotations"].get("destructiveHint"),
            idempotent_hint=entry["annotations"].get("idempotentHint"),
            open_world_hint=entry["annotations"].get("openWorldHint"),
        ),
    )


def build_server(snapshot_source: SnapshotSource) -> Server[Any]:
    """The MCP server with the spike's one tool, ``plan_overview``."""
    tools = [_tool(PLAN_OVERVIEW)]

    async def list_tools(
        ctx: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call_tool(
        ctx: ServerRequestContext[Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        if params.name != PLAN_OVERVIEW["name"]:
            return tool_result(
                {
                    "ok": False,
                    "refused": {
                        "code": "UNKNOWN_TOOL",
                        "reason": f"The planner has no tool {params.name!r}.",
                    },
                }
            )
        snapshot = await anyio.to_thread.run_sync(snapshot_source)
        return tool_result(plan_overview(snapshot))

    return Server(
        SERVER_NAME,
        version=__version__,
        title="Project planner",
        instructions=SERVER_INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


# ---------------------------------------------------------------------------------- transport


def _refuse(status: int, message: str, headers: Mapping[str, str] | None = None) -> Response:
    body = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": message}}
    return Response(
        json.dumps(body),
        status_code=status,
        media_type="application/json",
        headers={"Cache-Control": "no-store", **(headers or {})},
    )


def _header(scope: Scope, name: bytes) -> list[bytes]:
    return [value for key, value in scope.get("headers", []) if key == name]


class _Access:
    """ASGI wrapper of the SDK's app: no browser pages, the token, and POST only when stateless."""

    def __init__(self, app: ASGIApp, token: str | None, stateless: bool) -> None:
        self.app = app
        self.token = token
        self.stateless = stateless

    def _authorised(self, scope: Scope) -> bool:
        if self.token is None:
            return True
        values = _header(scope, b"authorization")
        if len(values) != 1:
            return False
        scheme, _, sent = values[0].decode("latin-1").partition(" ")
        if scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(sent.strip().encode("utf-8"), self.token.encode("utf-8"))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # pragma: no cover - a Route only passes http
            await self.app(scope, receive, send)
            return
        response: Response | None = None
        if _header(scope, b"origin"):
            response = _refuse(403, "The planner's MCP endpoint does not answer web pages.")
        elif not self._authorised(scope):
            response = _refuse(
                403,
                "This request does not carry the planner service's token. "
                "Connect through 'planner mcp', which reads it from .planner/service.json.",
            )
        elif self.stateless and scope["method"] != "POST":
            response = _refuse(405, "Send MCP messages with POST.", {"Allow": "POST"})
        if response is not None:
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class McpEndpoint:
    """The MCP server, its session manager and the ASGI app to route at ``/mcp``.

    Single use: :meth:`run` is entered once, in the lifespan of the app that routes
    :attr:`asgi`; requests before or after it fail (the SDK has no task group then).
    """

    def __init__(
        self,
        server: Server[Any],
        *,
        token: str | None,
        stateless: bool,
        json_response: bool,
        session_idle_timeout: float | None,
    ) -> None:
        self.server = server
        self.stateless = stateless
        self.session_manager = StreamableHTTPSessionManager(
            app=server,
            json_response=json_response,
            stateless=stateless,
            security_settings=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=list(_LOOPBACK_HOSTS),
                allowed_origins=[],  # any Origin is refused before the SDK sees it
            ),
            session_idle_timeout=session_idle_timeout,
        )
        self.asgi: ASGIApp = _Access(self.session_manager.handle_request, token, stateless)
        self.running = False

    def route(self, path: str = MCP_PATH) -> Route:
        """A route for :attr:`asgi` (a raw ASGI endpoint: every method reaches it).

        A ``Route``, not a ``Mount``: a mount at ``/mcp`` would redirect ``/mcp`` to ``/mcp/``.
        """
        return Route(path, endpoint=self.asgi)

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        """Run the SDK's session manager for the life of the app (enter it in the lifespan).

        On exit every MCP request still being served and every session is cancelled and
        awaited, so nothing of the endpoint outlives the app.
        """
        async with self.session_manager.run():
            self.running = True
            try:
                yield
            finally:
                self.running = False


def create_mcp_endpoint(
    snapshot_source: SnapshotSource,
    *,
    token: str | None = None,
    stateless: bool = True,
    json_response: bool = True,
    session_idle_timeout: float | None = 30 * 60,
) -> McpEndpoint:
    """The planner's MCP endpoint, reading the plan through ``snapshot_source``.

    ``token``: the service token clients must send as ``Authorization: Bearer <token>``
    (``None``: no token check; tests only). ``stateless`` and ``json_response``: see the module
    notes; ``session_idle_timeout`` applies to stateful sessions only.
    """
    return McpEndpoint(
        build_server(snapshot_source),
        token=token,
        stateless=stateless,
        json_response=json_response,
        session_idle_timeout=session_idle_timeout,
    )
