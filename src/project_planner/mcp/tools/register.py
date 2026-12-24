"""``arrange_register``: titles, notes, order, indents, tag columns and tags (M13).

Register rows are named as the catalogue says: ``{"id": "REQ-012"}`` for a requirement's row
(arranged or not), ``{"row": 7, "fingerprint": "..."}`` for a title or note, ``{"id": "@label"}``
for a row added earlier in the call. They become the edit layer's ``RowRef``
(:func:`edit_row`): ``{id}`` as it is (the edit layer finds a requirement's row whether it is
arranged or not, and turns a row label into the row), ``{row, fingerprint}`` into ``{index,
fingerprint}``. A ``{row}`` without fingerprint takes the one ``get_register`` shows; after a
change of the same call that adds, moves or deletes rows, the index may name another row, so
the fingerprint is then required.

Like the viewer, ``move_rows`` and ``indent_rows`` take the rows nested under each named row
along (:func:`with_nested`, the viewer's ``withNested``): the result is the viewer's. Nesting is
read from the register as the call found it.

``place_after`` left out of ``add_row`` (and ``add_requirement``) means the end: after the last
arranged row, or after the row the call added there last (:func:`end_of_register`).

``set_tag`` may name a column added earlier in the call as ``"@label"``; the edit layer
resolves it (``column`` is one of set_tag's ID fields).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import (
    OUTLINE_SECTIONS,
    Answer,
    Call,
    Refusal,
    Tool,
    outline_snapshot,
    run_change,
)

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["ARRANGE_REGISTER", "TOOLS", "edit_row", "end_of_register", "with_nested"]

_ROW_FORMS = (
    'a register row: {"id": "REQ-012"} for a requirement, {"id": "@label"} for a row added '
    'earlier in this call, or {"row": 7, "fingerprint": "..."} for a title or note (from '
    "get_register)"
)


def _bad_row(index: int, what: str) -> Refusal:
    return Refusal("INVALID_REQUEST", f"Change {index}: {what} must be {_ROW_FORMS}.", index=index)


def _snapshot_row(call: Call, index: int) -> Mapping[str, Any] | None:
    for row in call.view.register_rows:
        if row.get("index") == index:
            return row
    return None


def edit_row(call: Call, index: int, ref: Any, what: str) -> dict[str, Any]:
    """The edit layer's ``RowRef`` for the tool's row ``ref`` (``what`` names the field)."""
    if not isinstance(ref, Mapping) or not ref:
        raise _bad_row(index, what)
    if "id" in ref:
        if set(ref) != {"id"} or not isinstance(ref["id"], str) or not ref["id"]:
            raise _bad_row(index, what)
        named = ref["id"]
        if not named.startswith("@") and not any(
            r.get("kind") == "req" and r.get("id") == named for r in call.view.register_rows
        ):
            raise Refusal(
                "NOT_FOUND",
                f"Change {index}: {what} names {named}, which has no row in the register. "
                "Look up the requirement with find, or read the register with get_register. "
                "Nothing was saved.",
                index=index,
                items=[named],
            )
        return {"id": named}
    row = ref.get("row")
    if set(ref) - {"row", "fingerprint"} or isinstance(row, bool) or not isinstance(row, int):
        raise _bad_row(index, what)
    fingerprint = ref.get("fingerprint")
    if fingerprint is None:
        if call.rows_reordered():
            raise Refusal(
                "INVALID_REQUEST",
                f"Change {index}: {what} names row {row} without its fingerprint, after an "
                "earlier change of this call added, moved or deleted rows, so the index may now "
                "name another row. Give the fingerprint get_register showed for it, or name a "
                'requirement\'s row by {"id": ...}. Nothing was saved.',
                index=index,
            )
        shown = _snapshot_row(call, row)
        if shown is None:
            count = sum(1 for r in call.view.register_rows if r.get("index") is not None)
            raise Refusal(
                "NOT_FOUND",
                f"Change {index}: the register has no row {row} (its arranged rows are 0 to "
                f"{count - 1}). Read it again with get_register. Nothing was saved.",
                index=index,
            )
        fingerprint = shown.get("fingerprint")
    return {"index": row, "fingerprint": fingerprint}


def _ref_of(row: Mapping[str, Any]) -> dict[str, Any]:
    """How the tool names a row of the snapshot: a requirement by ID, others by index."""
    if row.get("kind") == "req":
        return {"id": row["id"]}
    return {"index": row["index"], "fingerprint": row.get("fingerprint")}


def _key(ref: Mapping[str, Any]) -> tuple[str, Any]:
    return ("id", ref["id"]) if "id" in ref else ("index", ref.get("index"))


def _position(call: Call, ref: Mapping[str, Any]) -> int | None:
    rows = call.view.register_rows
    if "id" in ref:
        for position, row in enumerate(rows):
            if row.get("kind") == "req" and row.get("id") == ref["id"]:
                return position
        return None
    fingerprint = ref.get("fingerprint")
    for position, row in enumerate(rows):
        if row.get("index") == ref.get("index") and row.get("fingerprint") == fingerprint:
            return position
    found = [p for p, row in enumerate(rows) if row.get("fingerprint") == fingerprint]
    return found[0] if len(found) == 1 else None


def with_nested(call: Call, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``refs`` and the rows nested under each (deeper rows directly below it), once each."""
    rows = call.view.register_rows
    out = list(refs)
    seen = {_key(r) for r in refs}
    for ref in refs:
        position = _position(call, ref)
        if position is None:
            continue
        indent = rows[position].get("indent", 0)
        below = position + 1
        while below < len(rows) and rows[below].get("indent", 0) > indent:
            nested = _ref_of(rows[below])
            if _key(nested) not in seen:
                seen.add(_key(nested))
                out.append(nested)
            below += 1
    return out


def end_of_register(call: Call) -> dict[str, Any] | None:
    """The row a row added "at the end" goes after (``None``: the register has no row)."""
    if call.end_label is not None:
        return {"id": "@" + call.end_label}
    arranged = [r for r in call.view.register_rows if r.get("index") is not None]
    if not arranged:
        return None
    return _ref_of(max(arranged, key=lambda r: int(r["index"])))


def placed(call: Call, index: int, change: Mapping[str, Any], op: dict[str, Any]) -> None:
    """Set ``after`` of an op that adds a row, from ``place_after`` (absent: the end)."""
    if "place_after" in change:
        after = change["place_after"]
        op["after"] = None if after is None else edit_row(call, index, after, "place_after")
        return
    op["after"] = end_of_register(call)
    label = change.get("label")
    if not isinstance(label, str):
        label = call.new_label(f"end{index}")
        op["label"] = label
    call.end_label = label


def _rows(call: Call, index: int, change: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = change["rows"]
    if not isinstance(rows, list) or not rows:
        raise Refusal(
            "INVALID_REQUEST", f"Change {index}: rows must be a list of rows.", index=index
        )
    return [edit_row(call, index, r, "each of rows") for r in rows]


def _title_or_note(call: Call, index: int, ref: Any, op: str) -> dict[str, Any]:
    out = edit_row(call, index, ref, "row")
    if "id" in out and not str(out["id"]).startswith("@"):
        what = {
            "set_row_text": "A requirement's statement is changed with change_requirements "
            "(set_field statement)",
            "delete_rows": "Requirements are deleted with change_requirements (delete_requirement)",
        }[op]
        raise Refusal(
            "NOT_ALLOWED",
            f"Change {index} ({op}) names the requirement {out['id']}: {op} is for titles and "
            f"notes only. {what}. Nothing was saved.",
            index=index,
            items=[str(out["id"])],
        )
    return out


_RECORD_KINDS = frozenset({"requirement", "assumption", "sow", "standard"})


def _origin_for_new_record(index: int, out: Mapping[str, Any]) -> None:
    """A title or note that becomes a record writes a value: it needs an origin (D59, #344)."""
    named = out["row"]
    is_title_or_note = "index" in named or str(named.get("id", "")).startswith("@")
    if is_title_or_note and out["kind"] in _RECORD_KINDS and "origin" not in out:
        raise Refusal(
            "INVALID_REQUEST",
            f"Change {index} (change_kind) turns a title or note into a record, which writes "
            'its statement: give the origin ({"kind": "owner"} when the owner asked for it). '
            "Nothing was saved.",
            index=index,
        )


def translate(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """One change of ``arrange_register`` as its edit operation."""
    op = str(change["op"])
    out: dict[str, Any] = {"op": op}
    if op == "add_row":
        out.update(kind=change["kind"], indent=change.get("indent", 0), text=change["text"])
        if "label" in change:
            out["label"] = change["label"]
        placed(call, index, change, out)
    elif op == "set_row_text":
        out.update(row=_title_or_note(call, index, change["row"], op), text=change["text"])
    elif op == "delete_rows":
        out["rows"] = [_title_or_note(call, index, r, op) for r in _rows(call, index, change)]
        if "confirmed" in change:
            out["confirmed"] = change["confirmed"]
    elif op == "move_rows":
        after = change["place_after"]
        out["rows"] = with_nested(call, _rows(call, index, change))
        out["after"] = None if after is None else edit_row(call, index, after, "place_after")
    elif op == "indent_rows":
        out.update(rows=with_nested(call, _rows(call, index, change)), delta=change["delta"])
    elif op == "set_tag":
        out.update(
            row=edit_row(call, index, change["row"], "row"),
            column=change["column"],
            value=change["value"],
        )
    elif op == "change_kind":
        out.update(row=edit_row(call, index, change["row"], "row"), kind=change["kind"])
        out.update({k: change[k] for k in ("fingerprint", "origin", "label") if k in change})
        _origin_for_new_record(index, out)
    else:  # the column operations take the tool's fields as they are
        out.update({k: v for k, v in change.items() if k != "op"})
    return out


def _in_outline(outline: str) -> Callable[[Call, int, Mapping[str, Any]], dict[str, Any]]:
    def of(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
        out = translate(call, index, change)
        out["register"] = outline
        return out

    return of


async def arrange_register(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the register changes of one call as one batch; ``register: "sow"`` arranges the
    statement-of-work outline instead (#359), ``register: "standards"`` the industry standards
    (#363)."""
    outline = arguments.get("register", "requirements")
    if outline not in OUTLINE_SECTIONS:
        return Refusal(
            "INVALID_REQUEST",
            "register is requirements (the default), sow or standards. Nothing was saved.",
        ).answer()
    if outline != "requirements":
        return await run_change(
            access,
            arguments,
            ARRANGE_REGISTER,
            _in_outline(str(outline)),
            options=("register",),
            snapshot_of=outline_snapshot(str(outline)),
        )
    return await run_change(access, arguments, ARRANGE_REGISTER, translate, options=("register",))


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m5_catalogue.py compares tools/list with the JSON).

# A register row and an origin, as the other changes of the catalogue write them.
ROW_SCHEMA: Final[dict[str, Any]] = {
    "description": (
        'A register row: {"id": "REQ-012"} for a '
        'requirement\'s row (arranged or not), {"id": '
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
    ],
}

ORIGIN_SCHEMA: Final[dict[str, Any]] = {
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
            "description": ('source: the document and section, e.g. "brief.md §4".'),
            "type": "string",
            "minLength": 1,
        },
        "quote": {
            "description": "source: the words of the document.",
            "type": "string",
        },
        "note": {
            "description": (
                "proposed: your reasoning (required). owner, source: an optional remark."
            ),
            "type": "string",
        },
    },
}

ARRANGE_REGISTER: Final[dict[str, Any]] = {
    "name": "arrange_register",
    "title": "Arrange the requirements register",
    "description": (
        "Arranges the requirements register as the viewer does: titles and notes, order, "
        'indents, tag columns and tags. With register "sow" it arranges the statement of work '
        '(the customer\'s items, kind sow), and with register "standards" the industry '
        "standards (kind standard), the same way, each with its own rows and columns. Rows are "
        'named {"id": "REQ-012"} for a requirement '
        '(arranged or not), {"row": 7, "fingerprint": "..."} for a title or note (index '
        "and fingerprint from get_register; the index is read after the earlier changes of the "
        'call, and the fingerprint finds a row that moved), or {"id": "@label"} for a row '
        "added earlier in the same call. Indent is layout only: it links nothing. add_row: a "
        "title or note after place_after, at an indent at most one deeper than the row above. "
        "set_row_text. delete_rows: titles and notes only (the rows under them move up a level; "
        "requirements are deleted with change_requirements). move_rows: to directly below "
        "place_after (null: the top). indent_rows: delta 1 or -1. A title moved or indented "
        "takes the rows nested under it along. set_tag: a free-text value in a column (null "
        "clears it); tag many rows in one call with one set_tag per row. add_column, "
        "rename_column, move_column, remove_column (also removes its tags on every row). "
        "change_kind: a row becomes another kind in place (title, note, requirement or "
        "assumption; sow in the statement of work, standard in the industry standards), keeping "
        "its place, indent and tags, with no confirmation: a title or note becoming a record "
        "gets a new ID and its text as the statement; a record becoming a "
        "title or note is deleted, its statement kept as the text and its ID retired; "
        "requirement <-> assumption keeps the ID, fields and origin. The register's layout "
        "carries no origin, but a title or note becoming a record needs one: "
        '{"kind": "owner"} when the owner asked for it in this conversation, {"kind": '
        '"source", "ref": "...", "quote": "..."} when a document states it, {"kind": '
        '"proposed", "note": "..."} when you decided it, with your reasoning. Never invent a '
        "value: what no one gave stays a gap. Nothing you write is confirmed: only "
        "confirm_values does that. All changes of one call are applied together, in "
        "order: either all are saved, or none. A refused call saves nothing and gives the index "
        "(from 0) of the refused change and the reason in plain words: tell the owner the "
        "reason, then fix or leave out that change and send the call again. Changes are saved "
        "at once and the owner sees them in the viewer; there is no undo. Name items by ID "
        "(from find or get_item). To use an item created earlier in the same call, give its "
        'change a label and write "@label" in place of its ID; the answer lists the IDs '
        "created. IDs are made by the planner and are permanent: renaming or moving keeps them, "
        "and a deleted ID is never given again. fingerprint (optional) is the one get_item "
        "gave: if the item was changed since by someone else, nothing is saved and the answer "
        "says so; read it again and check with the owner before repeating. Deleting or removing "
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
            "register": {
                "description": (
                    "requirements (default): the requirements register. sow: the statement of "
                    "work. standards: the industry standards. Every change of the call is in "
                    "that outline."
                ),
                "type": "string",
                "enum": ["requirements", "sow", "standards"],
            },
            "changes": {
                "description": (
                    "The register changes to make, applied in order as one batch: all saved, or "
                    "none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Adds a title or a note.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "kind", "text"],
                            "properties": {
                                "op": {"const": "add_row"},
                                "kind": {
                                    "type": "string",
                                    "enum": ["title", "note"],
                                },
                                "text": {"type": "string", "minLength": 1},
                                "place_after": {
                                    "description": (
                                        "The row it goes directly below; null: the top; absent: "
                                        'the end. A register row: {"id": "REQ-012"} for a '
                                        'requirement\'s row (arranged or not), {"id": '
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
                                        "Outline level (default 0); at most the indent of the "
                                        "row above plus one."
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
                            },
                        },
                        {
                            "description": "Changes the text of a title or note.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "row", "text"],
                            "properties": {
                                "op": {"const": "set_row_text"},
                                "row": {
                                    "description": (
                                        'A register row: {"id": "REQ-012"} for a '
                                        'requirement\'s row (arranged or not), {"id": '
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
                                    ],
                                },
                                "text": {"type": "string", "minLength": 1},
                            },
                        },
                        {
                            "description": (
                                "Deletes titles and notes; the rows under them move up one level."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "rows"],
                            "properties": {
                                "op": {"const": "delete_rows"},
                                "rows": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "description": (
                                            'A register row: {"id": "REQ-012"} for a '
                                            'requirement\'s row (arranged or not), {"id": '
                                            '"@label"} for a row added earlier in this call, '
                                            'or {"row": 7, "fingerprint": "..."} for a '
                                            "title or note (index and fingerprint from "
                                            "get_register)."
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
                                        ],
                                    },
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
                                "Moves rows, in the order given, to directly below place_after; "
                                "a title takes its nested rows along."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "rows", "place_after"],
                            "properties": {
                                "op": {"const": "move_rows"},
                                "rows": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "description": (
                                            'A register row: {"id": "REQ-012"} for a '
                                            'requirement\'s row (arranged or not), {"id": '
                                            '"@label"} for a row added earlier in this call, '
                                            'or {"row": 7, "fingerprint": "..."} for a '
                                            "title or note (index and fingerprint from "
                                            "get_register)."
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
                                        ],
                                    },
                                },
                                "place_after": {
                                    "description": (
                                        'null: the top. A register row: {"id": "REQ-012"} '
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
                            },
                        },
                        {
                            "description": (
                                "Indents (1) or outdents (-1) rows by one level; a title takes "
                                "its nested rows along."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "rows", "delta"],
                            "properties": {
                                "op": {"const": "indent_rows"},
                                "rows": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "description": (
                                            'A register row: {"id": "REQ-012"} for a '
                                            'requirement\'s row (arranged or not), {"id": '
                                            '"@label"} for a row added earlier in this call, '
                                            'or {"row": 7, "fingerprint": "..."} for a '
                                            "title or note (index and fingerprint from "
                                            "get_register)."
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
                                        ],
                                    },
                                },
                                "delta": {
                                    "type": "integer",
                                    "enum": [1, -1],
                                },
                            },
                        },
                        {
                            "description": "Sets or clears one tag of a row.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "row", "column", "value"],
                            "properties": {
                                "op": {"const": "set_tag"},
                                "row": {
                                    "description": (
                                        'A register row: {"id": "REQ-012"} for a '
                                        'requirement\'s row (arranged or not), {"id": '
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
                                    ],
                                },
                                "column": {
                                    "description": 'The column id (or "@label").',
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "value": {
                                    "description": "Free text; null clears it.",
                                    "type": ["string", "null"],
                                },
                            },
                        },
                        {
                            "description": (
                                "Changes the kind of a row in place: title, note, requirement or "
                                "assumption (sow in the statement of work, standard in the "
                                "industry standards)."
                            ),
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "row", "kind"],
                            "properties": {
                                "op": {"const": "change_kind"},
                                "row": ROW_SCHEMA,
                                "kind": {
                                    "type": "string",
                                    "enum": [
                                        "title",
                                        "note",
                                        "requirement",
                                        "assumption",
                                        "sow",
                                        "standard",
                                    ],
                                },
                                "fingerprint": {
                                    "description": (
                                        "When the row is a requirement: the fingerprint "
                                        "get_item gave (optional)."
                                    ),
                                    "type": "string",
                                    "pattern": "^[0-9a-f]{12}$",
                                },
                                "origin": ORIGIN_SCHEMA,
                                "label": {
                                    "description": (
                                        "A short name for the record this change creates, local "
                                        'to this call: a later change refers to it as "@label".'
                                    ),
                                    "type": "string",
                                    "pattern": "^[A-Za-z0-9_-]{1,40}$",
                                },
                            },
                        },
                        {
                            "description": "Adds a tag column.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "name"],
                            "properties": {
                                "op": {"const": "add_column"},
                                "name": {"type": "string", "minLength": 1},
                                "at": {
                                    "description": "Position from 0; absent: last.",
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
                            },
                        },
                        {
                            "description": "Renames a column; its id and tags stay.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "name"],
                            "properties": {
                                "op": {"const": "rename_column"},
                                "id": {
                                    "description": "The column id.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "name": {"type": "string", "minLength": 1},
                            },
                        },
                        {
                            "description": "Moves a column.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id", "to"],
                            "properties": {
                                "op": {"const": "move_column"},
                                "id": {
                                    "description": "The column id.",
                                    "type": "string",
                                    "minLength": 1,
                                },
                                "to": {
                                    "description": "Position from 0.",
                                    "type": "integer",
                                    "minimum": 0,
                                },
                            },
                        },
                        {
                            "description": "Removes a column and its tags on every row.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["op", "id"],
                            "properties": {
                                "op": {"const": "remove_column"},
                                "id": {
                                    "description": "The column id.",
                                    "type": "string",
                                    "minLength": 1,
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
        "title": "Arrange the requirements register",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(ARRANGE_REGISTER, arrange_register),)
