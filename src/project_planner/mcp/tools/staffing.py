"""``set_staffing``: people on tasks and staffing needs (M13).

The changes are the operations ``set_assignment``, ``remove_assignment``, ``set_need`` and
``remove_need`` with the same fields. Percents out of range and unknown people or tasks are
refused by the edit layer with the reason in plain words.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["SET_STAFFING", "TOOLS"]


async def set_staffing(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the staffing changes of one call as one batch."""
    return await run_change(access, arguments, SET_STAFFING, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

SET_STAFFING: Final[dict[str, Any]] = {
    "name": "set_staffing",
    "title": "Set people and staffing needs on tasks",
    "description": (
        "Puts named people on tasks and records staffing needs. set_assignment puts a person "
        "(by ID; a new person is added first with change_people or in the viewer) on a task at "
        "percent of their time (more than 0, at most 100 unless the plan allows more), or "
        "changes the percent if they are already on it; remove_assignment takes them off. "
        "set_need records that a task needs count people of a role not yet named (e.g. 2 "
        "Electricians), or changes it; remove_need removes it. A need is not a person: it never "
        "counts in anyone's loading and gives no capacity, so an effort task with only needs "
        "stays unscheduled (a gap). Put people on tasks only when the owner or a document says "
        "so; when you suggest who should do a task, use origin proposed. All changes of one "
        "call are applied together, in order: either all are saved, or none. A refused call "
        "saves nothing and gives the index (from 0) of the refused change and the reason in "
        "plain words: tell the owner the reason, then fix or leave out that change and send the "
        "call again. Changes are saved at once and the owner sees them in the viewer; there is "
        "no undo. Name items by ID (from find or get_item). To use an item created earlier in "
        'the same call, give its change a label and write "@label" in place of its ID; the '
        "answer lists the IDs created. IDs are made by the planner and are permanent: renaming "
        "or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is "
        "the one get_item gave: if the item was changed since by someone else, nothing is saved "
        "and the answer says so; read it again and check with the owner before repeating. Every "
        'change that writes a value takes an origin saying who it comes from: {"kind": '
        '"owner"} for what the owner told you in this conversation ("design takes 5 days"); '
        '{"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a '
        'document states (ref: file and section; quote the words when you can); {"kind": '
        '"proposed", "note": "..."} for what you worked out yourself, with your '
        "reasoning. One origin per change: values with different origins go in separate "
        "changes. Never call a value source if the document does not state it, nor owner if the "
        "owner did not say it. Never invent a value: if no one gave it and you have no sound "
        "basis to propose it, leave it out; the plan then shows a gap, which is correct. "
        "Nothing you write is ever confirmed: only confirm_values does that, when the owner "
        "accepts proposals. Deleting or removing something others depend on is refused the "
        "first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. "
        "Tell the owner what depends on it and ask. Only if the owner agrees, send the same "
        'call again with "confirmed": true on that change. Never set confirmed without asking '
        "the owner first in this conversation."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["changes"],
        "properties": {
            "changes": {
                "description": (
                    "The staffing changes to make, applied in order as one batch: all saved, or "
                    "none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": (
                                "Puts a person on a task at a percent of their time, or changes "
                                "the percent."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "task", "person", "percent", "origin"],
                            "properties": {
                                "op": {"const": "set_assignment"},
                                "task": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "person": {
                                    "description": "The person (P-...).",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "percent": {
                                    "description": (
                                        "Share of the person's time: more than 0, at most 100 "
                                        "(unless the plan allows more)."
                                    ),
                                    "type": "number",
                                },
                                "fingerprint": {
                                    "description": "The task's fingerprint (optional).",
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come from. owner: the "
                                        "owner said it in this conversation. source: a document "
                                        "states it (ref: file and section, required; quote: the "
                                        "words). proposed: you worked it out (note: your "
                                        "reasoning, required). The planner adds who wrote it "
                                        "and the date. confirmed is never accepted here: only "
                                        "confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": ["kind"],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": ["owner", "source", "proposed"],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and section, e.g. "
                                                '"brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": "source: the words of the document.",
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning (required). owner, "
                                                "source: an optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Takes a person off a task.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "task", "person"],
                            "properties": {
                                "op": {"const": "remove_assignment"},
                                "task": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "person": {
                                    "description": "The person.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": "The task's fingerprint (optional).",
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "confirmed": {
                                    "description": (
                                        "true only after the owner agreed, in this "
                                        "conversation, to delete or remove it together with "
                                        "what depends on it (the planner listed it in a "
                                        "NEEDS_CONFIRMATION answer)."
                                    ),
                                    "type": "boolean",
                                },
                            },
                        },
                        {
                            "description": (
                                "Records that a task needs people of a role not yet named, or "
                                "changes the need."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "task", "role", "origin"],
                            "properties": {
                                "op": {"const": "set_need"},
                                "task": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "role": {
                                    "description": "E.g. Electrician.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "count": {
                                    "description": "How many people (default 1).",
                                    "type": "integer",
                                    "minimum": 1,
                                },
                                "percent": {
                                    "description": "Share of each one's time (default 100).",
                                    "type": "number",
                                },
                                "fingerprint": {
                                    "description": "The task's fingerprint (optional).",
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come from. owner: the "
                                        "owner said it in this conversation. source: a document "
                                        "states it (ref: file and section, required; quote: the "
                                        "words). proposed: you worked it out (note: your "
                                        "reasoning, required). The planner adds who wrote it "
                                        "and the date. confirmed is never accepted here: only "
                                        "confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": ["kind"],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": ["owner", "source", "proposed"],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and section, e.g. "
                                                '"brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": "source: the words of the document.",
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning (required). owner, "
                                                "source: an optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Removes a staffing need.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "task", "role"],
                            "properties": {
                                "op": {"const": "remove_need"},
                                "task": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "role": {"type": "string", "minLength": 1},
                                "fingerprint": {
                                    "description": "The task's fingerprint (optional).",
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "confirmed": {
                                    "description": (
                                        "true only after the owner agreed, in this "
                                        "conversation, to delete or remove it together with "
                                        "what depends on it (the planner listed it in a "
                                        "NEEDS_CONFIRMATION answer)."
                                    ),
                                    "type": "boolean",
                                },
                            },
                        },
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Set people and staffing needs on tasks",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(SET_STAFFING, set_staffing),)
