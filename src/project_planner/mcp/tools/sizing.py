"""``set_sizing``: set or clear the size of tasks (M13).

The changes are the operations ``set_sizing`` (``effort`` or ``duration``, with a unit) and
``clear_sizing`` with the same fields. A number without a unit, a week, a size on a group or a
milestone are refused by the edit layer with the reason in plain words.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["SET_SIZING", "TOOLS"]


async def set_sizing(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the sizing changes of one call as one batch."""
    return await run_change(access, arguments, SET_SIZING, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

SET_SIZING: Final[dict[str, Any]] = {
    "name": "set_sizing",
    "title": "Set task sizes",
    "description": (
        "Sets or clears the size of tasks: a duration (the working time the task takes whoever "
        "works on it: waiting times, drying, fixed-length work) or an effort (person time; the "
        "length then follows from the people on the task). A task has one or the other: setting "
        "effort on a task with a duration replaces it, and the reverse. Always give a number "
        'with a unit, h or d (working days of the plan\'s hours per day): "5d", "40h", '
        '"2.5d"; the value is kept as written. A number without a unit, or another unit, is '
        "refused. Milestones and groups have no size. clear_sizing removes the size: the task "
        "becomes a gap (shown as missing; results incomplete). To correct a proposed size with "
        "the owner's figure, set it with origin owner: the proposal and its note are replaced. "
        "All changes of one call are applied together, in order: either all are saved, or none. "
        "A refused call saves nothing and gives the index (from 0) of the refused change and "
        "the reason in plain words: tell the owner the reason, then fix or leave out that "
        "change and send the call again. Changes are saved at once and the owner sees them in "
        "the viewer; there is no undo. Name items by ID (from find or get_item). To use an item "
        'created earlier in the same call, give its change a label and write "@label" in '
        "place of its ID; the answer lists the IDs created. IDs are made by the planner and are "
        "permanent: renaming or moving keeps them, and a deleted ID is never given again. "
        "fingerprint (optional) is the one get_item gave: if the item was changed since by "
        "someone else, nothing is saved and the answer says so; read it again and check with "
        "the owner before repeating. Every change that writes a value takes an origin saying "
        'who it comes from: {"kind": "owner"} for what the owner told you in this '
        'conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md '
        '§4", "quote": "..."} for what a document states (ref: file and section; quote the '
        'words when you can); {"kind": "proposed", "note": "..."} for what you worked '
        "out yourself, with your reasoning. One origin per change: values with different "
        "origins go in separate changes. Never call a value source if the document does not "
        "state it, nor owner if the owner did not say it. Never invent a value: if no one gave "
        "it and you have no sound basis to propose it, leave it out; the plan then shows a gap, "
        "which is correct. Nothing you write is ever confirmed: only confirm_values does that, "
        "when the owner accepts proposals."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["changes"],
        "properties": {
            "changes": {
                "description": (
                    "The size changes to make, applied in order as one batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": (
                                "Gives a task an effort (person time); replaces a duration."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "effort", "origin"],
                            "properties": {
                                "op": {"const": "set_sizing"},
                                "id": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "effort": {
                                    "description": (
                                        "A number and a unit: h (hours) or d (working days), "
                                        'e.g. "5d", "40h", "2.5d". Kept as written.'
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item gave it (optional). "
                                        "If the item was changed since by someone else, nothing "
                                        "is saved and the answer is a conflict."
                                    ),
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
                            "description": (
                                "Gives a task a duration (working time); replaces an effort."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "duration", "origin"],
                            "properties": {
                                "op": {"const": "set_sizing"},
                                "id": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "duration": {
                                    "description": (
                                        "A number and a unit: h (hours) or d (working days), "
                                        'e.g. "5d", "40h", "2.5d". Kept as written.'
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item gave it (optional). "
                                        "If the item was changed since by someone else, nothing "
                                        "is saved and the answer is a conflict."
                                    ),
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
                            "description": "Removes a task's size: it becomes a gap.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id"],
                            "properties": {
                                "op": {"const": "clear_sizing"},
                                "id": {
                                    "description": "The task.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item gave it (optional). "
                                        "If the item was changed since by someone else, nothing "
                                        "is saved and the answer is a conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                            },
                        },
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Set task sizes",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(SET_SIZING, set_sizing),)
