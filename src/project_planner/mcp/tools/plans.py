"""``plans``: list, open and create plans (M14, the one session tool).

The three actions are the File menu's, through
:class:`~project_planner.service.assistant.PlanAccess` (the service's own functions, so a plan is
opened and created exactly as the viewer does it and every open page follows):

* ``list``: the recent plans ``[{name, folder}]``, newest first (``GET /api/workspace``).
* ``open``: the plan in ``folder`` becomes the open plan (``POST /api/project/open``).
* ``create``: a new plan in ``folder`` with ``name`` and ``start`` (``POST /api/project/new``):
  ``plan.yaml``, ``AGENTS.md`` and ``CLAUDE.md``, and a Git repository when Git is installed (the
  File › New project dialog's default), and it is opened.

A refusal of the service (``NOT_A_FOLDER``, ``NO_PLAN``, ``CANNOT_CREATE``) is passed on with its
message and nothing changes. ``list`` works with no plan open.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import anyio

from project_planner.mcp.tools import Answer, Tool, refused
from project_planner.service.projects import describe, git_available

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["PLANS", "TOOLS"]

_FIELDS = {
    "list": frozenset({"action"}),
    "open": frozenset({"action", "folder"}),
    "create": frozenset({"action", "folder", "name", "start"}),
}
_NEEDED = {"list": (), "open": ("folder",), "create": ("folder", "name", "start")}
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _invalid(reason: str) -> Answer:
    return refused("INVALID_REQUEST", f"{reason} Nothing was changed.")


def _checked(arguments: Mapping[str, Any]) -> tuple[str, Answer | None]:
    """The action, or the refusal of a malformed call."""
    action = arguments.get("action")
    if action not in _FIELDS:
        return "", _invalid("plans takes the action list, open or create.")
    unknown = sorted(k for k in arguments if k not in _FIELDS[str(action)])
    if unknown:
        fields = ", ".join(sorted(_FIELDS[str(action)] - {"action"})) or "no other field"
        return "", _invalid(
            f"The action {action} does not take {', '.join(unknown)}; it takes {fields}."
        )
    missing = [k for k in _NEEDED[str(action)] if k not in arguments]
    if missing:
        return "", _invalid(f"The action {action} needs {', '.join(missing)}.")
    for key in ("folder", "name"):
        if key in arguments and (not isinstance(arguments[key], str) or not arguments[key].strip()):
            return "", _invalid(f"{key} must be a non-empty text.")
    start = arguments.get("start")
    if start is not None and (not isinstance(start, str) or not _DATE.fullmatch(start)):
        return "", _invalid("start must be a date written YYYY-MM-DD.")
    return str(action), None


def _problem(body: Mapping[str, Any]) -> Answer:
    problem = body.get("problem") or {}
    message = str(problem.get("message") or "The planner could not do that.")
    return refused(str(problem.get("code") or "INVALID_REQUEST"), message)


async def plans(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """List, open or create plans, as the File menu does."""
    action, problem = _checked(arguments)
    if problem is not None:
        return problem
    if action == "list":
        recent = await access.recent_projects()
        return {
            "ok": True,
            "plans": [{"name": str(p["name"]), "folder": str(p["folder"])} for p in recent],
        }
    if action == "open":
        status, body = await access.open_project(str(arguments["folder"]))
    else:
        fields = {
            "folder": arguments["folder"],
            "name": arguments["name"],
            "start": arguments["start"],
            "git": git_available(),
        }
        status, body = await access.new_project(fields)
    if status != 200:
        return _problem(body)
    folder = str(body["folder"])
    info = await anyio.to_thread.run_sync(describe, Path(folder))
    return {"ok": True, "folder": folder, "name": str(info["name"])}


# ============================================================================ catalogue entries
# The tool's entry in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m6_catalogue.py compares tools/list with the JSON).

PLANS: Final[dict[str, Any]] = {
    "name": "plans",
    "title": "List, open and create plans",
    "description": (
        "Lists, opens and creates plans. list: the recent plans with their"
        " names and folders. open: makes the plan in folder (a full path) the"
        " open plan; the viewer follows. create: makes a new plan in folder (a"
        " full path to a new or empty folder) with name and start (YYYY-MM-DD),"
        " as the viewer's File › New project does, and opens it. Every other"
        " tool works on the open plan: tell the owner which plan you are"
        " working on when you switch."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "action",
        ],
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "list",
                    "open",
                    "create",
                ],
            },
            "folder": {
                "description": "open, create: the plan's folder, a full path.",
                "type": "string",
                "minLength": 1,
            },
            "name": {
                "description": "create: the project's name.",
                "type": "string",
                "minLength": 1,
            },
            "start": {
                "description": "create: the start date.",
                "type": "string",
                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            },
        },
    },
    "annotations": {
        "title": "List, open and create plans",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(PLANS, plans),)
