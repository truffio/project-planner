"""``change_sprints``: sprint series, tracks, the backlog and placements (M14).

The changes are the sprint operations of ``contract/edit.schema.json`` (M05) with the same
fields, so each change goes to the batch as written: ``add_series``, ``set_series``,
``remove_series``, ``add_track``, ``set_track``, ``remove_track``, ``add_backlog_item``,
``set_backlog_item``, ``move_backlog_item``, ``delete_backlog_item``, ``place_item`` and
``unplace_item``. Removing a series, a track or a backlog item that others depend on is answered
``needs_confirmation`` until the change carries ``confirmed: true``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_SPRINTS", "TOOLS"]


async def change_sprints(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the sprint and backlog changes of one call as one batch."""
    return await run_change(access, arguments, CHANGE_SPRINTS, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m6_catalogue.py compares tools/list with the JSON).

CHANGE_SPRINTS: Final[dict[str, Any]] = {
    "name": "change_sprints",
    "title": "Change sprints and the backlog",
    "description": (
        "Plans technical work in sprints: sprint series (fixed-length sprints,"
        ' sprint_length in whole weeks such as "2w", on parallel tracks),'
        " tracks (teams: members with a percent), the backlog (epics, features"
        ' and sub-features; estimates in person-days "16pd" or hours "84h", on'
        " the smallest items only) and explicit placements of backlog items in"
        " sprints. Sprint IDs are the track ID and the sprint number (A1,"
        " A2...). A series starts at start, or after its predecessors (add them"
        " with set_dependencies, successor the series ID), or at the plan"
        " start. Placed items stay where they are placed, even beyond a"
        " sprint's capacity (the sprint is then shown over capacity); the other"
        " estimated items are forecast in backlog order. Removing a series, a"
        " track or a backlog item that others depend on asks first. All changes"
        " of one call are applied together, in order: either all are saved, or"
        " none. A refused call saves nothing and gives the index (from 0) of"
        " the refused change and the reason in plain words: tell the owner the"
        " reason, then fix or leave out that change and send the call again."
        " Changes are saved at once and the owner sees them in the viewer;"
        " there is no undo. Name items by ID (from find or get_item). To use an"
        " item created earlier in the same call, give its change a label and"
        ' write "@label" in place of its ID; the answer lists the IDs created.'
        " IDs are made by the planner and are permanent: renaming or moving"
        " keeps them, and a deleted ID is never given again. fingerprint"
        " (optional) is the one get_item gave: if the item was changed since by"
        " someone else, nothing is saved and the answer says so; read it again"
        " and check with the owner before repeating. Every change that writes a"
        ' value takes an origin saying who it comes from: {"kind": "owner"} for'
        ' what the owner told you in this conversation ("design takes 5 days");'
        ' {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a'
        " document states (ref: file and section; quote the words when you"
        ' can); {"kind": "proposed", "note": "..."} for what you worked out'
        " yourself, with your reasoning. One origin per change: values with"
        " different origins go in separate changes. Never call a value source"
        " if the document does not state it, nor owner if the owner did not say"
        " it. Never invent a value: if no one gave it and you have no sound"
        " basis to propose it, leave it out; the plan then shows a gap, which"
        " is correct. Nothing you write is ever confirmed: only confirm_values"
        " does that, when the owner accepts proposals. Deleting or removing"
        " something others depend on is refused the first time with"
        " NEEDS_CONFIRMATION, the list of what depends on it, and nothing"
        " saved. Tell the owner what depends on it and ask. Only if the owner"
        ' agrees, send the same call again with "confirmed": true on that'
        " change. Never set confirmed without asking the owner first in this"
        " conversation."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "changes",
        ],
        "properties": {
            "changes": {
                "description": (
                    "The sprint and backlog changes to make, applied in order"
                    " as one batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": (
                                "Adds a sprint series (fixed-length sprints on"
                                " parallel tracks) to the WBS."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "name",
                                "sprint_length",
                                "origin",
                            ],
                            "properties": {
                                "op": {
                                    "const": "add_series",
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "sprint_length": {
                                    "description": 'Whole calendar weeks, e.g. "2w".',
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "parent": {
                                    "description": (
                                        "The group it sits in; null or absent: the top level."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "place_after": {
                                    "description": (
                                        "The sibling it goes directly after;"
                                        " null: first; absent: last."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "start": {
                                    "description": (
                                        "A fixed first day (YYYY-MM-DD);"
                                        " otherwise it starts after its"
                                        " predecessors (set_dependencies) or at"
                                        " the plan start."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
                                },
                                "focus_factor": {
                                    "description": (
                                        "Share of capacity usable for backlog"
                                        " work, more than 0, at most 1 (default"
                                        " 1)."
                                    ),
                                    "type": "number",
                                },
                                "description": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "label": {
                                    "description": (
                                        "A short name for the item this change"
                                        " creates, local to this call: a later"
                                        " change of the same call refers to it"
                                        ' as "@label". The answer gives the ID'
                                        " created."
                                    ),
                                    "type": "string",
                                    "pattern": "^[A-Za-z0-9_-]{1,40}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Sets or clears one field of a sprint series.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                                "field",
                                "value",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_series",
                                },
                                "id": {
                                    "description": "The series.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "field": {
                                    "type": "string",
                                    "enum": [
                                        "name",
                                        "description",
                                        "sprint_length",
                                        "start",
                                        "focus_factor",
                                    ],
                                },
                                "value": {
                                    "description": (
                                        "The new value as text; null removes it"
                                        " (not name or sprint_length)."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": (
                                "Removes a sprint series with its tracks and placements."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                            ],
                            "properties": {
                                "op": {
                                    "const": "remove_series",
                                },
                                "id": {
                                    "description": "The series.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "confirmed": {
                                    "description": (
                                        "true only after the owner agreed, in"
                                        " this conversation, to delete or"
                                        " remove it together with what depends"
                                        " on it (the planner listed it in a"
                                        " NEEDS_CONFIRMATION answer)."
                                    ),
                                    "type": "boolean",
                                },
                            },
                        },
                        {
                            "description": "Adds a track (a team) to a series.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "series",
                                "name",
                                "origin",
                            ],
                            "properties": {
                                "op": {
                                    "const": "add_track",
                                },
                                "series": {
                                    "description": 'The series (an ID or "@label").',
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "members": {
                                    "description": (
                                        "The team: people and the share of their time."
                                    ),
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": [
                                            "person",
                                        ],
                                        "properties": {
                                            "person": {
                                                "description": "The person.",
                                                "type": "string",
                                                "minLength": 1,
                                            },
                                            "percent": {
                                                "description": "Default 100.",
                                                "type": "number",
                                            },
                                        },
                                    },
                                },
                                "label": {
                                    "description": (
                                        "A short name for the item this change"
                                        " creates, local to this call: a later"
                                        " change of the same call refers to it"
                                        ' as "@label". The answer gives the ID'
                                        " created."
                                    ),
                                    "type": "string",
                                    "pattern": "^[A-Za-z0-9_-]{1,40}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Renames a track or replaces its members.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_track",
                                },
                                "id": {
                                    "description": "The track.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "members": {
                                    "description": (
                                        "The team: people and the share of their time."
                                    ),
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": [
                                            "person",
                                        ],
                                        "properties": {
                                            "person": {
                                                "description": "The person.",
                                                "type": "string",
                                                "minLength": 1,
                                            },
                                            "percent": {
                                                "description": "Default 100.",
                                                "type": "number",
                                            },
                                        },
                                    },
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Removes a track and its placements.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                            ],
                            "properties": {
                                "op": {
                                    "const": "remove_track",
                                },
                                "id": {
                                    "description": "The track.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "confirmed": {
                                    "description": (
                                        "true only after the owner agreed, in"
                                        " this conversation, to delete or"
                                        " remove it together with what depends"
                                        " on it (the planner listed it in a"
                                        " NEEDS_CONFIRMATION answer)."
                                    ),
                                    "type": "boolean",
                                },
                            },
                        },
                        {
                            "description": ("Adds an epic, feature or sub-feature to the backlog."),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "name",
                                "origin",
                            ],
                            "properties": {
                                "op": {
                                    "const": "add_backlog_item",
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "parent": {
                                    "description": (
                                        "The epic or feature it goes under;"
                                        " null or absent: a new epic."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "place_after": {
                                    "description": (
                                        "The sibling it goes directly after;"
                                        " null: first; absent: last."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "estimate": {
                                    "description": (
                                        "Person time on the smallest items"
                                        ' only: "16pd" (person-days) or "84h".'
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "track": {
                                    "description": ("Forecast it only into this track's sprints."),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "description": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "label": {
                                    "description": (
                                        "A short name for the item this change"
                                        " creates, local to this call: a later"
                                        " change of the same call refers to it"
                                        ' as "@label". The answer gives the ID'
                                        " created."
                                    ),
                                    "type": "string",
                                    "pattern": "^[A-Za-z0-9_-]{1,40}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Sets or clears one field of a backlog item.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                                "field",
                                "value",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_backlog_item",
                                },
                                "id": {
                                    "description": "The backlog item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "field": {
                                    "type": "string",
                                    "enum": [
                                        "name",
                                        "description",
                                        "estimate",
                                        "track",
                                    ],
                                },
                                "value": {
                                    "description": (
                                        "The new value as text; null removes it (not name)."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": {
                                    "description": (
                                        "Who the values of this change come"
                                        " from. owner: the owner said it in"
                                        " this conversation. source: a document"
                                        " states it (ref: file and section,"
                                        " required; quote: the words)."
                                        " proposed: you worked it out (note:"
                                        " your reasoning, required). The"
                                        " planner adds who wrote it and the"
                                        " date. confirmed is never accepted"
                                        " here: only confirm_values confirms."
                                    ),
                                    "type": "object",
                                    "additionalProperties": False,
                                    "required": [
                                        "kind",
                                    ],
                                    "properties": {
                                        "kind": {
                                            "type": "string",
                                            "enum": [
                                                "owner",
                                                "source",
                                                "proposed",
                                            ],
                                        },
                                        "ref": {
                                            "description": (
                                                "source: the document and"
                                                ' section, e.g. "brief.md §4".'
                                            ),
                                            "type": "string",
                                            "minLength": 1,
                                        },
                                        "quote": {
                                            "description": ("source: the words of the document."),
                                            "type": "string",
                                        },
                                        "note": {
                                            "description": (
                                                "proposed: your reasoning"
                                                " (required). owner, source: an"
                                                " optional remark."
                                            ),
                                            "type": "string",
                                        },
                                    },
                                },
                            },
                        },
                        {
                            "description": "Moves a backlog item, with its sub-items.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                                "parent",
                            ],
                            "properties": {
                                "op": {
                                    "const": "move_backlog_item",
                                },
                                "id": {
                                    "description": "The backlog item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "parent": {
                                    "description": "null: an epic.",
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "place_after": {
                                    "description": "null: first; absent: last.",
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                            },
                        },
                        {
                            "description": (
                                "Deletes a backlog item with its sub-items and placements."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                            ],
                            "properties": {
                                "op": {
                                    "const": "delete_backlog_item",
                                },
                                "id": {
                                    "description": "The backlog item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fingerprint": {
                                    "description": (
                                        "The item's fingerprint as get_item"
                                        " gave it (optional). If the item was"
                                        " changed since by someone else,"
                                        " nothing is saved and the answer is a"
                                        " conflict."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "confirmed": {
                                    "description": (
                                        "true only after the owner agreed, in"
                                        " this conversation, to delete or"
                                        " remove it together with what depends"
                                        " on it (the planner listed it in a"
                                        " NEEDS_CONFIRMATION answer)."
                                    ),
                                    "type": "boolean",
                                },
                            },
                        },
                        {
                            "description": (
                                "Places a backlog item (without sub-items) in a sprint explicitly."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "item",
                                "sprint",
                            ],
                            "properties": {
                                "op": {
                                    "const": "place_item",
                                },
                                "item": {
                                    "description": "The backlog item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "sprint": {
                                    "description": ("The sprint ID: track ID and number, e.g. A3."),
                                    "type": "string",
                                    "minLength": 1,
                                },
                            },
                        },
                        {
                            "description": (
                                "Removes an explicit placement: the item is forecast again."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "item",
                            ],
                            "properties": {
                                "op": {
                                    "const": "unplace_item",
                                },
                                "item": {
                                    "description": "The backlog item.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                            },
                        },
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Change sprints and the backlog",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_SPRINTS, change_sprints),)
