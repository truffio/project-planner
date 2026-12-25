"""``change_requirements``: add, change and delete requirements and assumptions (M13).

* ``add_requirement`` becomes the edit operation of the same name: ``kind`` (default
  requirement), ``after`` from ``place_after`` (a register row as in ``arrange_register``;
  absent: the end of the register), ``indent`` (default 0), the statement, and ``level``,
  ``requirement_type``, ``fields``, ``origin`` and ``label`` as given.
* ``set_field`` and ``delete_requirement`` take the record's fingerprint, which the tool makes
  optional: without one, the fingerprint the snapshot shows is sent (the record as it is now).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Call, Refusal, Tool, outline_snapshot, run_change
from project_planner.mcp.tools.register import placed
from project_planner.planfiles.model import outline_of_kind

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_REQUIREMENTS", "TOOLS"]

_PASSED_ON = ("level", "requirement_type", "fields", "origin", "label")


def _with_fingerprint(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(change)
    record_id = change.get("id")
    if "fingerprint" in change or not isinstance(record_id, str) or record_id.startswith("@"):
        return out  # a record added in this call: the batch gives its current fingerprint
    record = call.view.record_by_id.get(record_id)
    if record is None:
        raise Refusal(
            "NOT_FOUND",
            f"Change {index}: there is no requirement or assumption {record_id} in the plan. "
            "Look up its ID with find (kind requirement or assumption). Nothing was saved.",
            index=index,
            items=[record_id],
        )
    out["fingerprint"] = record.get("fingerprint")
    return out


def translate(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """One change of ``change_requirements`` as its edit operation."""
    op = str(change["op"])
    if op != "add_requirement":
        return _with_fingerprint(call, index, change)
    out: dict[str, Any] = {
        "op": op,
        "kind": change.get("kind", "requirement"),
        "indent": change.get("indent", 0),
        "statement": change["statement"],
    }
    out.update({key: change[key] for key in _PASSED_ON if key in change})
    placed(call, index, change, out)
    return out


async def change_requirements(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the requirement changes of one call as one batch.

    Statement-of-work items (kind ``sow``, #359) and requirements of industry standards (kind
    ``standard``, #363) are placed in their own outline: their ``place_after`` names a row of it
    (``get_register`` with ``register: "sow"`` or ``"standards"``). A call adds records of one
    outline only.
    """
    changes = arguments.get("changes")
    adds = [
        c.get("kind", "requirement")
        for c in (changes if isinstance(changes, list) else [])
        if isinstance(c, Mapping) and c.get("op") == "add_requirement"
    ]
    outlines = {outline_of_kind(str(kind)).name for kind in adds}
    if len(outlines) > 1:
        return Refusal(
            "INVALID_REQUEST",
            "A call adds records of one outline only: statement-of-work items (kind sow), "
            "requirements of standards (kind standard), or requirements and assumptions. They go "
            "in different outlines. Send them in separate calls. Nothing was saved.",
        ).answer()
    if outlines and outlines != {"requirements"}:
        return await run_change(
            access,
            arguments,
            CHANGE_REQUIREMENTS,
            translate,
            snapshot_of=outline_snapshot(outlines.pop()),
        )
    return await run_change(access, arguments, CHANGE_REQUIREMENTS, translate)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

CHANGE_REQUIREMENTS: Final[dict[str, Any]] = {
    "name": "change_requirements",
    "title": "Change requirements and assumptions",
    "description": (
        "Writes, changes and deletes requirements and assumptions, the records of the "
        "requirements register, the items of the customer's statement of work (kind sow) and "
        "the requirements of industry standards (kind standard). "
        "add_requirement: kind requirement (default), assumption, sow or standard, the "
        "statement (several lines are kept as lines), optional level (e.g. L1), "
        "requirement_type and other fields (status, rationale...), and where its row goes in "
        "the register (place_after a row, at indent; default: the end). The ID is made by the "
        "planner from the record above (REQ-012 gives REQ-013). A sow item gets a SOW- ID (a "
        "standard record an STD- ID, in the industry standards the same way) and "
        "its row goes in the statement of work: its place_after names a row of that outline "
        '(get_register with register "sow"); a call adds either sow items or requirements and '
        "assumptions, not both. set_field changes one field "
        "(statement, level, requirement_type, kind, status, rationale or any other; null "
        "removes it; the ID cannot change; kind only between requirement and assumption: a "
        "record cannot move to another register, so to put a requirement in the statement of "
        "work add a sow item with its statement and, if the owner agrees, delete the "
        "requirement). delete_requirement deletes the record and its row; "
        "its ID is never given again. Requirements are not linked to tasks or to each other. "
        "From a document: each requirement the document states is origin source with ref and "
        "quote; one you formulate yourself, or an assumption you make, is proposed with your "
        "reasoning. The origin covers the whole record; set_field with an origin replaces it, "
        "without one keeps it. All changes of one call are applied together, in order: either "
        "all are saved, or none. A refused call saves nothing and gives the index (from 0) of "
        "the refused change and the reason in plain words: tell the owner the reason, then fix "
        "or leave out that change and send the call again. Changes are saved at once and the "
        "owner sees them in the viewer; there is no undo. Name items by ID (from find or "
        "get_item). To use an item created earlier in the same call, give its change a label "
        'and write "@label" in place of its ID; the answer lists the IDs created. IDs are '
        "made by the planner and are permanent: renaming or moving keeps them, and a deleted ID "
        "is never given again. fingerprint (optional) is the one get_item gave: if the item was "
        "changed since by someone else, nothing is saved and the answer says so; read it again "
        "and check with the owner before repeating. Every change that writes a value takes an "
        'origin saying who it comes from: {"kind": "owner"} for what the owner told you in '
        'this conversation ("design takes 5 days"); {"kind": "source", "ref": '
        '"brief.md §4", "quote": "..."} for what a document states (ref: file and '
        'section; quote the words when you can); {"kind": "proposed", "note": "..."} '
        "for what you worked out yourself, with your reasoning. One origin per change: values "
        "with different origins go in separate changes. Never call a value source if the "
        "document does not state it, nor owner if the owner did not say it. Never invent a "
        "value: if no one gave it and you have no sound basis to propose it, leave it out; the "
        "plan then shows a gap, which is correct. Nothing you write is ever confirmed: only "
        "confirm_values does that, when the owner accepts proposals. Deleting or removing "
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
                    "The requirement changes to make, applied in order as one batch: all saved, "
                    "or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": (
                                "Writes a new requirement or assumption and its row in the "
                                "register."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "statement", "origin"],
                            "properties": {
                                "op": {"const": "add_requirement"},
                                "kind": {
                                    "description": "Default requirement.",
                                    "type": "string",
                                    "enum": ["requirement", "assumption", "sow", "standard"],
                                },
                                "statement": {
                                    "description": "The text; several lines are kept as lines.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "level": {
                                    "description": "E.g. L0, L1.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "requirement_type": {
                                    "description": "E.g. Functional.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "fields": {
                                    "description": (
                                        'Other fields as written, e.g. {"status": "Draft", '
                                        '"rationale": "..."}.'
                                    ),
                                    "type": "object",
                                    "additionalProperties": {"type": "string"},
                                },
                                "place_after": {
                                    "description": (
                                        "The row its row goes directly below; null: the top; "
                                        'absent: the end. A register row: {"id": "REQ-012"} '
                                        'for a requirement\'s row (arranged or not), {"id": '
                                        '"@label"} for a row added earlier in this call, or '
                                        '{"row": 7, "fingerprint": "..."} for a title or '
                                        "note (index and fingerprint from get_register)."
                                    ),
                                    "anyOf": [
                                        {
                                            "type": "object",
                                            "additionalProperties": False,
                                            "required": ["id"],
                                            "properties": {
                                                "id": {"type": "string", "minLength": 1},
                                            },
                                        },
                                        {
                                            "type": "object",
                                            "additionalProperties": False,
                                            "required": ["row"],
                                            "properties": {
                                                "row": {"type": "integer", "minimum": 0},
                                                "fingerprint": {
                                                    "type": "string",
                                                    "pattern": "^[0-9a-f]{12}$",
                                                },
                                            },
                                        },
                                        {"type": "null"},
                                    ],
                                },
                                "indent": {
                                    "description": (
                                        "Outline level of its row (default 0); at most the "
                                        "indent of the row above plus one."
                                    ),
                                    "type": "integer",
                                    "minimum": 0,
                                },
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
                                "Changes one field of a requirement or assumption; null removes it."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "field", "value"],
                            "properties": {
                                "op": {"const": "set_field"},
                                "id": {
                                    "description": "The requirement or assumption.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "field": {
                                    "description": (
                                        "statement, level, requirement_type, kind, status, "
                                        "rationale or any other key; id cannot change."
                                    ),
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "value": {
                                    "description": (
                                        "The new text; null removes the field (not statement or "
                                        "kind)."
                                    ),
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
                                        "Optional: replaces the record's origin (e.g. owner "
                                        "when the owner rewords a proposed statement); absent: "
                                        "the origin stays. Who the values of this change come "
                                        "from. owner: the owner said it in this conversation. "
                                        "source: a document states it (ref: file and section, "
                                        "required; quote: the words). proposed: you worked it "
                                        "out (note: your reasoning, required). The planner adds "
                                        "who wrote it and the date. confirmed is never accepted "
                                        "here: only confirm_values confirms."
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
                                "Deletes a requirement or assumption and its row; its ID is "
                                "never given again."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id"],
                            "properties": {
                                "op": {"const": "delete_requirement"},
                                "id": {
                                    "description": "The requirement or assumption.",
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
        "title": "Change requirements and assumptions",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_REQUIREMENTS, change_requirements),)
