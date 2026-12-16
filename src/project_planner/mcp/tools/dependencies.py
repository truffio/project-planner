"""``set_dependencies``: add, change and remove dependencies (M13).

The changes are the operations ``add_dependency``, ``set_dependency`` and
``remove_dependency`` with the same fields (``predecessor``, ``successor``, ``type``, ``lag``).
Loops, unknown items, groups and a dependency of an item on itself are refused by the edit
layer, naming the items.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["SET_DEPENDENCIES", "TOOLS"]


async def set_dependencies(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the dependency changes of one call as one batch."""
    return await run_change(access, arguments, SET_DEPENDENCIES, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

SET_DEPENDENCIES: Final[dict[str, Any]] = {
    "name": "set_dependencies",
    "title": "Set dependencies",
    "description": (
        "Adds, changes and removes dependencies between tasks, milestones and sprint series: "
        "successor depends on predecessor. type: FS (default; successor starts when predecessor "
        "finishes), SS (starts when it starts), FF (finishes when it finishes), SF (finishes "
        'when it starts). lag: working time with a unit, positive to wait ("2d"), negative to '
        'overlap ("-1d"); none by default. One dependency per pair: to change one, use '
        "set_dependency. Groups cannot be predecessors or successors; a dependency on an "
        "unknown item, on itself, or closing a loop is refused with the items named. All "
        "changes of one call are applied together, in order: either all are saved, or none. A "
        "refused call saves nothing and gives the index (from 0) of the refused change and the "
        "reason in plain words: tell the owner the reason, then fix or leave out that change "
        "and send the call again. Changes are saved at once and the owner sees them in the "
        "viewer; there is no undo. Name items by ID (from find or get_item). To use an item "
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
        "when the owner accepts proposals. Deleting or removing something others depend on is "
        "refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and "
        "nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, "
        'send the same call again with "confirmed": true on that change. Never set confirmed '
        "without asking the owner first in this conversation."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["changes"],
        "properties": {
            "changes": {
                "description": (
                    "The dependency changes to make, applied in order as one batch: all saved, "
                    "or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Makes successor depend on predecessor.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "predecessor", "successor", "origin"],
                            "properties": {
                                "op": {"const": "add_dependency"},
                                "predecessor": {
                                    "description": (
                                        "The task, milestone or sprint series that comes first."
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "successor": {
                                    "description": (
                                        "The task, milestone or sprint series that depends on it."
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "type": {
                                    "description": (
                                        "FS (default): successor starts when predecessor "
                                        "finishes; SS: starts when it starts; FF: finishes when "
                                        "it finishes; SF: finishes when it starts."
                                    ),
                                    "type": "string",
                                    "enum": ["FS", "SS", "FF", "SF"],
                                },
                                "lag": {
                                    "description": (
                                        "Working time with a unit, positive to wait, negative "
                                        'to overlap: "2d", "-1d", "4h".'
                                    ),
                                    "type": "string",
                                    "minLength": 1,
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
                                "Changes the type or lag of an existing dependency (lag null "
                                "removes it)."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "predecessor", "successor"],
                            "properties": {
                                "op": {"const": "set_dependency"},
                                "predecessor": {
                                    "description": "The predecessor.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "successor": {
                                    "description": "The successor.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "type": {
                                    "description": (
                                        "FS (default): successor starts when predecessor "
                                        "finishes; SS: starts when it starts; FF: finishes when "
                                        "it finishes; SF: finishes when it starts."
                                    ),
                                    "type": "string",
                                    "enum": ["FS", "SS", "FF", "SF"],
                                },
                                "lag": {
                                    "description": (
                                        "Working time with a unit, positive to wait, negative "
                                        'to overlap: "2d", "-1d", "4h".'
                                    ),
                                    "type": ["string", "null"],
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": "The successor's fingerprint (optional).",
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
                            "description": "Removes a dependency.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "predecessor", "successor"],
                            "properties": {
                                "op": {"const": "remove_dependency"},
                                "predecessor": {
                                    "description": "The predecessor.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "successor": {
                                    "description": "The successor.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": "The successor's fingerprint (optional).",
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
        "title": "Set dependencies",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(SET_DEPENDENCIES, set_dependencies),)
