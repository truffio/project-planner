"""The planner's MCP server with the tools of the catalogue, M5 and M6 sets (M13, #335; M14, #336).

:func:`build_server` is the factory the service uses for its ``/mcp`` endpoint
(:func:`project_planner.service.assistant.default_mcp_server`): the SDK's low-level
:class:`mcp.server.Server` with the name and instructions of ``contract/mcp-tools.json``
(``serverInfo.name`` "project-planner", as the M02 spike), listing the tools from their
catalogue entries word for word (:mod:`project_planner.mcp.tools`), and answering each call
through :class:`~project_planner.service.assistant.PlanAccess` only: reads from the snapshot the
viewer shows, writes as one batch in the service's queue.

Answers are sent as :func:`project_planner.mcp.transport.tool_result` sends them: the answer
object as structured content and as one compact JSON text block, ``isError`` exactly when
``ok`` is false. ``tools/list`` declares no ``outputSchema``. A tool that fails on a bug
answers ``INTERNAL_ERROR`` with the error in plain words (#345), never a bare exception.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from mcp import types
from mcp.server import Server, ServerRequestContext

from .. import __version__
from .tools import (
    Tool,
    calendar,
    confirm,
    dependencies,
    people,
    plans,
    read,
    refused,
    register,
    requirements,
    settings,
    sizing,
    sprints,
    staffing,
    wbs,
)
from .transport import SERVER_INSTRUCTIONS, SERVER_NAME, tool_result

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

log = logging.getLogger(__name__)

__all__ = ["ALL_TOOLS", "M5_TOOLS", "M6_TOOLS", "build_server", "listed_tool"]

#: The M5 tools in catalogue order.
M5_TOOLS: Final[tuple[Tool, ...]] = (
    *read.TOOLS,
    *wbs.TOOLS,
    *sizing.TOOLS,
    *dependencies.TOOLS,
    *staffing.TOOLS,
    *requirements.TOOLS,
    *register.TOOLS,
    *confirm.TOOLS,
)

#: The M6 tools in catalogue order (M14).
M6_TOOLS: Final[tuple[Tool, ...]] = (
    *people.TOOLS,
    *sprints.TOOLS,
    *calendar.TOOLS,
    *settings.TOOLS,
    *plans.TOOLS,
)

#: The full catalogue, served by default.
ALL_TOOLS: Final[tuple[Tool, ...]] = (*M5_TOOLS, *M6_TOOLS)


def internal_error(tool: str, exc: BaseException) -> dict[str, Any]:
    """The refusal of a tool that failed on a bug (nothing was saved: an edit that raises writes
    nothing, and the service puts back a write it could not finish)."""
    detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    return refused(
        "INTERNAL_ERROR",
        f"{tool} failed on an error in the planner ({detail}). Nothing was saved. This is a bug "
        "in the planner, not in your request; tell the owner.",
    )


def listed_tool(definition: Mapping[str, Any]) -> types.Tool:
    """A catalogue entry as ``tools/list`` gives it."""
    hints = definition["annotations"]
    return types.Tool(
        name=definition["name"],
        title=definition.get("title"),
        description=definition["description"],
        input_schema=dict(definition["inputSchema"]),
        annotations=types.ToolAnnotations(
            title=hints.get("title"),
            read_only_hint=hints.get("readOnlyHint"),
            destructive_hint=hints.get("destructiveHint"),
            idempotent_hint=hints.get("idempotentHint"),
            open_world_hint=hints.get("openWorldHint"),
        ),
    )


def build_server(access: PlanAccess, tools: tuple[Tool, ...] = ALL_TOOLS) -> Server[Any]:
    """The MCP server whose tools read and change the plan through ``access``."""
    by_name = {tool.name: tool for tool in tools}
    listed = [listed_tool(tool.definition) for tool in tools]

    async def list_tools(
        ctx: ServerRequestContext[Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=listed)

    async def call_tool(
        ctx: ServerRequestContext[Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        tool = by_name.get(params.name)
        if tool is None:
            names = ", ".join(by_name)
            return tool_result(
                refused(
                    "UNKNOWN_TOOL",
                    f"The planner has no tool {params.name!r}. Its tools are {names}.",
                )
            )
        arguments = params.arguments or {}
        if not isinstance(arguments, Mapping):
            return tool_result(
                refused("INVALID_REQUEST", f"The arguments of {tool.name} must be an object.")
            )
        try:
            answer = await tool.call(access, arguments)
        except Exception as exc:  # noqa: BLE001 - a bug in a tool still gets a refusal
            log.exception("tool %s failed", tool.name)
            answer = internal_error(tool.name, exc)
        return tool_result(answer)

    def input_schema(name: str) -> Mapping[str, Any] | None:
        tool = by_name.get(name)
        return tool.definition["inputSchema"] if tool is not None else None

    return Server(
        SERVER_NAME,
        version=__version__,
        title="Project planner",
        instructions=SERVER_INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        get_tool_input_schema=input_schema,
    )
