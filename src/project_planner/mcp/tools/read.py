"""The read tools: ``plan_overview``, ``find``, ``get_item``, ``get_register``, ``results``,
``explain_date`` and ``list_proposed`` (M13 over the read layer of M06).

Each answers from the snapshot the viewer shows, once every write made so far is built
(:meth:`PlanAccess.fresh_snapshot`), so an assistant reads its own changes; the answer is that
of :func:`project_planner.queries.answer`, computed in a worker thread.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any, Final

import anyio

from project_planner import queries
from project_planner.mcp.tools import Answer, Tool

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = [
    "EXPLAIN_DATE",
    "FIND",
    "GET_ITEM",
    "GET_REGISTER",
    "LIST_PROPOSED",
    "PLAN_OVERVIEW",
    "RESULTS",
    "TOOLS",
]


def _reader(name: str) -> Callable[[PlanAccess, Mapping[str, Any]], Awaitable[Answer]]:
    async def read(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
        snapshot = await access.fresh_snapshot()
        # No plan open: the read layer answers NO_PROJECT for a snapshot without a project.
        return await anyio.to_thread.run_sync(
            queries.answer, name, snapshot if snapshot is not None else {}, dict(arguments)
        )

    read.__name__ = name
    return read


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

PLAN_OVERVIEW: Final[dict[str, Any]] = {
    "name": "plan_overview",
    "title": "Plan overview",
    "description": (
        "Start here. Gives the plan open in the planner: its name, ID, folder and start; the "
        "calculated start and finish, and whether the finish is complete or still depends on "
        "missing values; the currency, cost report unit and calendar; counts of groups, tasks, "
        "milestones, people, requirements and assumptions; and the number of gaps (values still "
        "missing, such as tasks without a size), problems (entries the planner could not use) "
        "and values still proposed. Read-only. Use find and get_item for details and results "
        "for dates, costs and loading. If no plan is open, the answer says so: open or create "
        "one with plans, or in the viewer."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {},
    },
    "annotations": {
        "title": "Plan overview",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

FIND: Final[dict[str, Any]] = {
    "name": "find",
    "title": "Find items",
    "description": (
        "Finds items of the open plan by name or ID: WBS groups, tasks and milestones, people, "
        "requirements and assumptions, sprint series, tracks and backlog items. text matches "
        "part of the name, statement or ID, ignoring case; kind and within (a group ID: only "
        "items below it) narrow the search; with neither text nor kind it lists everything (up "
        "to limit). Gives for each match its ID, kind, name and parent, at most limit matches "
        "(default 50) and whether there are more. Read-only. Use the IDs it gives in every "
        "other tool: items are always named by ID, never by name."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "text": {"description": "Part of a name, statement or ID.", "type": "string"},
            "kind": {
                "description": "Only items of these kinds.",
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [
                        "group",
                        "task",
                        "milestone",
                        "person",
                        "requirement",
                        "assumption",
                        "sprint_series",
                        "track",
                        "backlog_item",
                    ],
                },
                "minItems": 1,
            },
            "within": {
                "description": "A group ID: only items below it.",
                "type": "string",
                "minLength": 1,
            },
            "limit": {
                "description": "At most this many matches (default 50).",
                "type": "integer",
                "minimum": 1,
                "maximum": 1000,
            },
        },
    },
    "annotations": {
        "title": "Find items",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

GET_ITEM: Final[dict[str, Any]] = {
    "name": "get_item",
    "title": "Get an item",
    "description": (
        "Gives one item of the open plan by ID, with everything the planner knows about it: its "
        "values (name, description, objective, size, rate, statement, fields...) each with its "
        "origin (owner, source with ref and quote, proposed with note, confirmed, or none), its "
        "dependencies both ways (type and lag), its people and staffing needs, its children, "
        "its calculated results (start, finish, effort, cost, loading, and what is missing when "
        "a result is incomplete) and its fingerprint. Works for groups, tasks, milestones, "
        "people, requirements, assumptions, sprint series, tracks and backlog items. Read-only. "
        "Pass the fingerprint back in a change of this item, so that a change made meanwhile by "
        "someone else is never overwritten."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["id"],
        "properties": {
            "id": {
                "description": "The item's ID, e.g. T-REWIRE, P-ANA, REQ-012.",
                "type": "string",
                "minLength": 1,
            },
        },
    },
    "annotations": {
        "title": "Get an item",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

GET_REGISTER: Final[dict[str, Any]] = {
    "name": "get_register",
    "title": "Get the requirements register",
    "description": (
        "Gives the requirements register as the owner arranged it: the tag columns (id and "
        "name), then the rows in display order, each with its index, kind (req, title or note), "
        "the requirement ID and statement or the text, indent, tags and fingerprint. "
        "Requirements not yet arranged come last, with no index. Read-only. Use it before "
        "arrange_register: rows are named by requirement ID, or by index and fingerprint for "
        'titles and notes. With register "sow" it gives the statement of work (the customer\'s '
        'items, kind sow), and with register "standards" the industry standards (kind '
        "standard), the same way."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "offset": {
                "description": "Skip this many rows (default 0).",
                "type": "integer",
                "minimum": 0,
            },
            "limit": {
                "description": "At most this many rows (default 500).",
                "type": "integer",
                "minimum": 1,
                "maximum": 5000,
            },
            "register": {
                "description": (
                    "requirements (default), sow: the statement of work, or standards: the "
                    "industry standards."
                ),
                "type": "string",
                "enum": ["requirements", "sow", "standards"],
            },
        },
    },
    "annotations": {
        "title": "Get the requirements register",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

RESULTS: Final[dict[str, Any]] = {
    "name": "results",
    "title": "Calculated results",
    "description": (
        "Gives what the planner calculates, as the viewer shows it: start and finish, effort "
        "and cost, and for people their loading and overloads, plus the gaps. of: a group, "
        "task, milestone or person ID; leave it out for the whole plan. from and to "
        '(YYYY-MM-DD) limit loading and overloads to a period ("who is overloaded in '
        'April?"). Every result says whether it is complete: when values are missing (a task '
        "without a size, an effort task without people, a person without a rate) it is marked "
        "incomplete and the answer names the items and what they lack. Never present an "
        "incomplete result as final and never fill the gap yourself: tell the owner what is "
        'missing. The planner cannot work out a change without making it: there is no "what '
        'if"; say so if the owner asks. Read-only.'
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "of": {
                "description": "A group, task, milestone or person ID; absent: the whole plan.",
                "type": "string",
                "minLength": 1,
            },
            "from": {
                "description": "First day of the period for loading and overloads.",
                "type": "string",
                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            },
            "to": {
                "description": "Last day of the period.",
                "type": "string",
                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
            },
        },
    },
    "annotations": {
        "title": "Calculated results",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

EXPLAIN_DATE: Final[dict[str, Any]] = {
    "name": "explain_date",
    "title": "Explain a date",
    "description": (
        "Explains why an item starts or finishes when it does: the chain of items that drives "
        "the date, from the plan start (or a fixed date) to the item, each link with its "
        "dependency type and lag and the dates it sets. id: a task, milestone, group or sprint "
        "series; leave it out for the plan's finish. which: start or finish (default finish). "
        'Use it to answer "why does it end on 14 March?" by naming the items of the chain; '
        "items not on the chain have slack and do not move the date. When the date is "
        "incomplete, the answer says what is missing. Read-only."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "id": {
                "description": (
                    "A task, milestone, group or sprint series; absent: the plan's finish."
                ),
                "type": "string",
                "minLength": 1,
            },
            "which": {
                "type": "string",
                "enum": ["start", "finish"],
                "description": "Default finish.",
            },
        },
    },
    "annotations": {
        "title": "Explain a date",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

LIST_PROPOSED: Final[dict[str, Any]] = {
    "name": "list_proposed",
    "title": "List proposed values",
    "description": (
        "Lists the values still proposed (worked out by an assistant and not yet accepted by "
        "the owner): for each, the item ID and name, the field, the value, who proposed it and "
        'the note with the reasoning; the same list as the viewer\'s "n proposed". within (a '
        "group ID) narrows it to the items below a group. Read-only. Show the owner what is "
        "proposed when they ask; if they accept some, use confirm_values for exactly those."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "within": {
                "description": "A group ID: only values of items below it.",
                "type": "string",
                "minLength": 1,
            },
        },
    },
    "annotations": {
        "title": "List proposed values",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (
    Tool(PLAN_OVERVIEW, _reader("plan_overview")),
    Tool(FIND, _reader("find")),
    Tool(GET_ITEM, _reader("get_item")),
    Tool(GET_REGISTER, _reader("get_register")),
    Tool(RESULTS, _reader("results")),
    Tool(EXPLAIN_DATE, _reader("explain_date")),
    Tool(LIST_PROPOSED, _reader("list_proposed")),
)
