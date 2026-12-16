"""``change_wbs``: add, rename, describe, move and delete WBS items (M13).

The tool's changes are the operations ``add_item``, ``set_item``, ``move_item`` and
``delete_item`` of ``contract/edit.schema.json`` with the same fields (``place_after`` is the
position in the outline, ``parent`` the group), so each change goes to the batch as written.
Deleting a group takes everything below it and the dependencies on the deleted items; without
``confirmed: true`` a deletion others depend on is answered ``needs_confirmation``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_WBS", "TOOLS"]


async def change_wbs(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the WBS changes of one call as one batch."""
    return await run_change(access, arguments, CHANGE_WBS, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

CHANGE_WBS: Final[dict[str, Any]] = {
    "name": "change_wbs",
    "title": "Change the WBS",
    "description": (
        "Builds and changes the WBS of the open plan: adds groups, tasks and milestones, "
        "renames them or changes their description and objective, moves them (with everything "
        "below them) and deletes them. A first WBS from a brief is one call with all its items, "
        "using labels for groups created in the same call. add_item: kind group, task or "
        "milestone, under parent (a group, or null for the top level), placed after the sibling "
        "place_after (null: first; absent: last); place_after is the position in the outline, "
        "not a dependency. set_item: name, description, objective (null removes a description "
        "or objective). move_item: to another parent or position. delete_item: a group goes "
        "with everything below it, and dependencies on deleted items are removed. Sizes, "
        "dependencies and people are set with set_sizing, set_dependencies and set_staffing. "
        "The origin of add_item is the origin of the item itself (source when the brief names "
        "it, proposed when you suggest it). All changes of one call are applied together, in "
        "order: either all are saved, or none. A refused call saves nothing and gives the index "
        "(from 0) of the refused change and the reason in plain words: tell the owner the "
        "reason, then fix or leave out that change and send the call again. Changes are saved "
        "at once and the owner sees them in the viewer; there is no undo. Name items by ID "
        "(from find or get_item). To use an item created earlier in the same call, give its "
        'change a label and write "@label" in place of its ID; the answer lists the IDs '
        "created. IDs are made by the planner and are permanent: renaming or moving keeps them, "
        "and a deleted ID is never given again. fingerprint (optional) is the one get_item "
        "gave: if the item was changed since by someone else, nothing is saved and the answer "
        "says so; read it again and check with the owner before repeating. Every change that "
        'writes a value takes an origin saying who it comes from: {"kind": "owner"} for '
        'what the owner told you in this conversation ("design takes 5 days"); {"kind": '
        '"source", "ref": "brief.md §4", "quote": "..."} for what a document states '
        '(ref: file and section; quote the words when you can); {"kind": "proposed", '
        '"note": "..."} for what you worked out yourself, with your reasoning. One origin '
        "per change: values with different origins go in separate changes. Never call a value "
        "source if the document does not state it, nor owner if the owner did not say it. Never "
        "invent a value: if no one gave it and you have no sound basis to propose it, leave it "
        "out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: "
        "only confirm_values does that, when the owner accepts proposals. Deleting or removing "
        "something others depend on is refused the first time with NEEDS_CONFIRMATION, the list "
        "of what depends on it, and nothing saved. Tell the owner what depends on it and ask. "
        'Only if the owner agrees, send the same call again with "confirmed": true on that '
        "change. Never set confirmed without asking the owner first in this conversation."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["changes"],
        "properties": {
            "changes": {
                "description": (
                    "The WBS changes to make, applied in order as one batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Adds a group, task or milestone.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "kind", "name", "parent", "origin"],
                            "properties": {
                                "op": {"const": "add_item"},
                                "kind": {
                                    "type": "string",
                                    "enum": ["group", "task", "milestone"],
                                },
                                "name": {"type": "string", "minLength": 1},
                                "parent": {
                                    "description": (
                                        'The group it goes in (an ID or "@label"); null for '
                                        "the top level."
                                    ),
                                    "type": ["string", "null"],
                                    "minLength": 1,
                                },
                                "place_after": {
                                    "description": (
                                        "The sibling it goes directly after in the outline; "
                                        "null: first; absent: last. A position, not a "
                                        "dependency."
                                    ),
                                    "type": ["string", "null"],
                                    "minLength": 1,
                                },
                                "description": {"type": "string", "minLength": 1},
                                "objective": {"type": "string", "minLength": 1},
                                "label": {
                                    "description": (
                                        "A short name for the item this change creates, local "
                                        "to this call: a later change of the same call refers "
                                        'to it as "@label". The answer gives the ID created.'
                                    ),
                                    "type": "string",
                                    "pattern": "^[A-Za-z0-9_-]{1,40}$",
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
                                "Renames an item or changes its description or objective (null "
                                "removes them)."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id"],
                            "properties": {
                                "op": {"const": "set_item"},
                                "id": {
                                    "description": "The item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "name": {"type": "string", "minLength": 1},
                                "description": {
                                    "type": ["string", "null"],
                                },
                                "objective": {
                                    "type": ["string", "null"],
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
                                "Moves an item, with everything below it, to another place in "
                                "the outline."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "parent"],
                            "properties": {
                                "op": {"const": "move_item"},
                                "id": {
                                    "description": "The item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "parent": {
                                    "description": (
                                        "The group it goes in; null for the top level."
                                    ),
                                    "type": ["string", "null"],
                                    "minLength": 1,
                                },
                                "place_after": {
                                    "description": (
                                        "The sibling it goes directly after; null: first; "
                                        "absent: last."
                                    ),
                                    "type": ["string", "null"],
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
                        {
                            "description": (
                                "Deletes an item; a group with everything below it. "
                                "Dependencies on deleted items go too."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id"],
                            "properties": {
                                "op": {"const": "delete_item"},
                                "id": {
                                    "description": "The item.",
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
        "title": "Change the WBS",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_WBS, change_wbs),)
