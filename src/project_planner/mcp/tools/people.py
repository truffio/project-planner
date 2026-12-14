"""``change_people``: add, change and delete people and their rates (M14).

The changes are the operations ``add_person``, ``set_person`` and ``delete_person`` of
``contract/edit.schema.json`` with the same fields. The edit layer asks for the fingerprint of the
person's entry; the tool makes it optional by sending the one the snapshot shows (the person as
it is now). Deleting a person who is still on tasks or sprint tracks is answered
``needs_confirmation`` (the edit layer's two-step deletion, D65); with ``confirmed: true`` the
person is taken off those tasks and tracks too.

**Origins.** The catalogue gives ``add_person`` and ``set_person`` an ``origin`` (contract §5.6),
but the edit layer (M04) does not take one on the people operations yet: a rate typed by the owner
in the viewer is written with no provenance. Until it does, :func:`_without_origin` sends an
``owner`` origin as the viewer would (nothing is written for it) and refuses a ``source`` or
``proposed`` origin, since saving the value without saying where it came from would make a guess
look like the owner's word. When the edit layer takes ``origin`` it is passed on as it is.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Call, Refusal, Tool, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_PEOPLE", "TOOLS"]


def _edit_layer_takes_origin() -> bool:
    """Whether the edit layer accepts ``origin`` on ``add_person`` and ``set_person``."""
    try:
        from project_planner.edits import _validate

        operations = _validate._OPERATIONS
        return all("origin" in operations[op][1] for op in ("add_person", "set_person"))
    except (ImportError, AttributeError, KeyError, IndexError, TypeError):
        return False


def _without_origin(index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """The change as the edit layer takes it while it takes no origin on people."""
    out = dict(change)
    origin = out.pop("origin", None)
    kind = origin.get("kind") if isinstance(origin, Mapping) else None
    if kind in (None, "owner"):
        return out
    raise Refusal(
        "NOT_ALLOWED",
        f"Change {index}: the planner cannot yet record that a person's value comes from a "
        f"document or from your own proposal (origin {kind}), and saving it without saying so "
        "would make it look like the owner's word. Leave the value out, or ask the owner for it "
        "and send it with origin owner, or tell the owner to enter it in the viewer's Resources "
        "view. Nothing was saved.",
        index=index,
    )


def _translate(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """One change of ``change_people`` as its edit operation."""
    out = dict(change)
    if "origin" in out and not _edit_layer_takes_origin():
        out = _without_origin(index, change)
    person_id = change.get("id")
    if (
        change["op"] == "add_person"
        or "fingerprint" in change
        or not isinstance(person_id, str)
        or person_id.startswith("@")
    ):
        return out  # a person added in this call: the batch gives its current fingerprint
    person = call.view.person_by_id.get(person_id)
    if person is None:
        raise Refusal(
            "NOT_FOUND",
            f"Change {index}: there is no person {person_id} in the plan. Look up the ID with "
            "find (kind person). Nothing was saved.",
            index=index,
            items=[person_id],
        )
    out["fingerprint"] = person.get("fingerprint")
    return out


async def change_people(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the people changes of one call as one batch."""
    return await run_change(access, arguments, CHANGE_PEOPLE, _translate)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m6_catalogue.py compares tools/list with the JSON).

CHANGE_PEOPLE: Final[dict[str, Any]] = {
    "name": "change_people",
    "title": "Change people and rates",
    "description": (
        "Adds people, changes their name, role, rate and description, and"
        " removes them. hourly_rate is the cost per working hour in the plan's"
        ' currency, a number as text ("65"); 0 means free; null removes the'
        " rate, which makes costs incomplete (correct when the rate is"
        " unknown). The ID is made from the name (Marie gives P-MARIE)."
        " set_person changes one field; when it sets a value it takes an origin"
        " (a name or role the owner gives is owner). delete_person: a person"
        " still on tasks or sprint tracks is refused with NEEDS_CONFIRMATION"
        " naming them; once the owner agrees, the person is removed from those"
        " tasks and tracks too. All changes of one call are applied together,"
        " in order: either all are saved, or none. A refused call saves nothing"
        " and gives the index (from 0) of the refused change and the reason in"
        " plain words: tell the owner the reason, then fix or leave out that"
        " change and send the call again. Changes are saved at once and the"
        " owner sees them in the viewer; there is no undo. Name items by ID"
        " (from find or get_item). To use an item created earlier in the same"
        ' call, give its change a label and write "@label" in place of its ID;'
        " the answer lists the IDs created. IDs are made by the planner and are"
        " permanent: renaming or moving keeps them, and a deleted ID is never"
        " given again. fingerprint (optional) is the one get_item gave: if the"
        " item was changed since by someone else, nothing is saved and the"
        " answer says so; read it again and check with the owner before"
        " repeating. Every change that writes a value takes an origin saying"
        ' who it comes from: {"kind": "owner"} for what the owner told you in'
        ' this conversation ("design takes 5 days"); {"kind": "source", "ref":'
        ' "brief.md §4", "quote": "..."} for what a document states (ref: file'
        ' and section; quote the words when you can); {"kind": "proposed",'
        ' "note": "..."} for what you worked out yourself, with your reasoning.'
        " One origin per change: values with different origins go in separate"
        " changes. Never call a value source if the document does not state it,"
        " nor owner if the owner did not say it. Never invent a value: if no"
        " one gave it and you have no sound basis to propose it, leave it out;"
        " the plan then shows a gap, which is correct. Nothing you write is"
        " ever confirmed: only confirm_values does that, when the owner accepts"
        " proposals. Deleting or removing something others depend on is refused"
        " the first time with NEEDS_CONFIRMATION, the list of what depends on"
        " it, and nothing saved. Tell the owner what depends on it and ask."
        ' Only if the owner agrees, send the same call again with "confirmed":'
        " true on that change. Never set confirmed without asking the owner"
        " first in this conversation."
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
                    "The people changes to make, applied in order as one batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Adds a person.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "name",
                                "origin",
                            ],
                            "properties": {
                                "op": {
                                    "const": "add_person",
                                },
                                "name": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "role": {
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "hourly_rate": {
                                    "description": (
                                        "Cost per working hour in the plan's"
                                        " currency, a number >= 0 as text, e.g."
                                        ' "65".'
                                    ),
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
                            "description": "Sets or clears one field of a person.",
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
                                    "const": "set_person",
                                },
                                "id": {
                                    "description": "The person.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "field": {
                                    "type": "string",
                                    "enum": [
                                        "name",
                                        "role",
                                        "hourly_rate",
                                        "description",
                                    ],
                                },
                                "value": {
                                    "description": (
                                        "The new text (hourly_rate a number >="
                                        " 0); null removes it (not name)."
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
                                "Removes a person (and, once confirmed, their"
                                " places on tasks and tracks)."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "id",
                            ],
                            "properties": {
                                "op": {
                                    "const": "delete_person",
                                },
                                "id": {
                                    "description": "The person.",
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
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Change people and rates",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_PEOPLE, change_people),)
