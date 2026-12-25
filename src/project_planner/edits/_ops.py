"""The thirteen operations of ``contract/edit.schema.json`` on an edit session.

A :class:`Session` holds both files parsed (``requirements.yaml`` and
``register.yaml``), the register's display order and one set of line edits per
file. Each operation reads the request (already checked against the schema by
:mod:`project_planner.edits._validate`), locates the items it names, refuses
(:class:`Refused`, 400) or reports a conflict (:class:`Conflict`, 409), and
otherwise records its changes; :meth:`Session.finish` writes the texts and the
answer with the new fingerprints.
"""

from __future__ import annotations

import datetime as _dt
import re
import textwrap
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._records import (
    ASSUMPTION,
    KEY_ORDER,
    REQUIREMENT,
    KeyRange,
    Record,
    Records,
    delete_record,
    first_line_prefix,
    insert_record,
    key_rank,
    key_src,
    new_record_lines,
    record_block_lines,
    value_lines,
)
from project_planner.edits._register import (
    REGISTER_KEYS,
    SOW,
    STANDARD,
    Register,
    Row,
    nearest_records,
    records_above,
)
from project_planner.edits._text import LineEdits, first_line_ending
from project_planner.edits._yaml import (
    Doc,
    ListPart,
    NotReadable,
    flow_mapping,
    get,
    inline,
    int_value,
    is_null,
    key_text,
    last_line,
    pairs,
    parse_doc,
    scalar,
    string_value,
    text_value,
)
from project_planner.planfiles.ids import new_record_id
from project_planner.planfiles.model import (
    REGISTER_FILE,
    REQUIREMENTS_FILE,
    REQUIREMENTS_OUTLINE,
    outline_named,
)
from project_planner.planfiles.yamlsource import fold, folded_block, folded_layout

PROVENANCE_KEYS = ("kind", "ref", "quote", "by", "date", "note")
"""Keys of a provenance record (reference section 6), in canonical order."""

# M04: owner, a value the owner stated (D67), written {kind: owner, by: owner, date}.
PROVENANCE_KINDS = ("source", "proposed", "confirmed", "owner")

SOURCE_KEYS = ("ref", "quote")
"""Provenance keys that create ``{kind: source, ...}`` on a record without provenance."""

LOCKED_FIELDS = ("id",)
OLD_FIELDS = ("type", "parents", "Parent(s)")
NOT_EMPTY_FIELDS = ("level", "requirement_type", "status")


class Refused(Exception):
    """The edit is refused (400); nothing is written."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Conflict(Exception):
    """The item was changed or removed by someone else (409); nothing is written."""

    def __init__(self, item: dict[str, Any], yours: str | None, theirs: str | None) -> None:
        super().__init__(f"conflict on {item}")
        self.item = item
        self.yours = yours
        self.theirs = theirs


@dataclass
class Outcome:
    """What :meth:`Session.finish` produces."""

    requirements: str | None
    register: str | None
    answer: dict[str, Any]
    writes: tuple[tuple[str, str], ...]


@dataclass
class Session:
    """Both files of one edit, parsed, with their pending line edits."""

    requirements_text: str | None
    register_text: str | None
    other_ids: frozenset[str] = frozenset()
    outline: str = "requirements"
    """The outline the row and column operations change: ``requirements``, ``sow`` (#359) or
    ``standards`` (#363)."""
    req: Doc = field(init=False)
    reg: Doc = field(init=False)
    records: Records = field(init=False)
    register: Register = field(init=False)
    req_edits: LineEdits = field(init=False)
    reg_edits: LineEdits = field(init=False)
    created_id: str | None = None
    provenance: str | None = None
    """The provenance record an ``origin`` gives, as one flow mapping (set by ``apply``)."""
    written_records: list[str] = field(default_factory=list)
    known_ids: set[str] = field(init=False)
    register_first: bool = False
    rewrote_rows: bool = False
    rewrote_records: bool = False
    _tops: dict[tuple[str, str], int] = field(default_factory=dict)
    _checks: list[Callable[[Doc, Doc], None]] = field(default_factory=list)

    def __post_init__(self) -> None:
        default = (
            first_line_ending(self.requirements_text or "")
            or first_line_ending(self.register_text or "")
            or "\n"
        )
        self.req = parse_doc(REQUIREMENTS_FILE, self.requirements_text or "", default)
        self.reg = parse_doc(REGISTER_FILE, self.register_text or "", default)
        self.records = Records(self.req)
        self.register = Register(self.reg, self.records, self.outline)
        self.req_edits = LineEdits(self.req.tf)
        self.reg_edits = LineEdits(self.reg.tf)
        self.known_ids = set(self.records.by_id)

    # ------------------------------------------------------------- locating

    def row_at(
        self,
        ref: Mapping[str, Any],
        yours: str | None = None,
        theirs: Callable[[Row], str | None] | None = None,
    ) -> Row:
        """The row a ``RowAt`` names, or a :class:`Conflict`."""
        row = self.register.at(int(ref["index"]), str(ref["fingerprint"]))
        if row is None or not row.usable:
            now = None
            if theirs is not None and 0 <= ref["index"] < len(self.register.original):
                current = self.register.original[ref["index"]]
                if current.usable:
                    now = theirs(current)
            raise Conflict({"kind": "row", "index": int(ref["index"])}, yours, now)
        return row

    def row_ref(
        self,
        ref: Mapping[str, Any],
        yours: str | None = None,
        theirs: Callable[[Row], str | None] | None = None,
    ) -> Row:
        """The row a ``RowRef`` names (an unarranged record gives its virtual row)."""
        if "id" in ref:
            record_id = str(ref["id"])
            row = self.register.row_for(record_id)
            if row is None:
                raise Conflict({"kind": "row", "id": record_id}, yours, None)
            return row
        return self.row_at(ref, yours, theirs)

    def materialize(self, rows: list[Row]) -> None:
        """Write the unarranged records into ``rows`` down to the last of ``rows``."""
        for row in sorted(
            (r for r in rows if r.virtual), key=lambda r: self.register.virtual.index(r)
        ):
            self.register.materialize(row)

    def after(
        self, ref: Mapping[str, Any] | None, yours: str | None
    ) -> tuple[Row | None, int, int]:
        """``after`` of an add: ``(row or None, its display position, deepest indent allowed)``."""
        if ref is None:
            return None, -1, 0
        row = self.row_ref(ref, yours)
        self.materialize([row])
        position = self.register.display().index(row)
        return row, position, (row.shown or 0) + 1

    def record(self, record_id: str) -> Record | None:
        """The record with this ID, or ``None``."""
        return self.records.by_id.get(record_id)

    # ------------------------------------------------------------- top-level keys

    def top_anchor(self, doc: Doc, edits: LineEdits, part: ListPart, order: tuple[str, ...]) -> int:
        """The line after which entries go at the top of ``part`` (written if missing)."""
        memo = (doc.name, part.key)
        if memo in self._tops:
            return self._tops[memo]
        if part.present:
            value = part.value
            if value is not None and (part.is_flow or (is_null(value) and value.value)):
                anchor = self._set_key_value(doc, edits, part, "")
            else:
                anchor = part.key_line
        else:
            anchor = self._create_key(doc, edits, part.key, order, f"{part.key}:")
        self._tops[memo] = anchor
        return anchor

    def _create_key(
        self, doc: Doc, edits: LineEdits, name: str, order: tuple[str, ...], line: str
    ) -> int:
        tf = doc.tf
        later = [k for k in order[order.index(name) + 1 :] if doc.key(k) is not None]
        if later:
            found = doc.key(later[0])
            assert found is not None
            key_line = int(found[0].start_mark.line) + 1
            start = key_line
            while start > 1 and tf.is_comment(start - 1):
                start -= 1
            if start == 1:
                start = key_line
            anchor = start - 1
            edits.insert_after(anchor, [line])
            edits.insert_after(anchor, [""], late=True)
            return anchor
        anchor = len(tf.lines)
        lead = [] if anchor == 0 or tf.is_blank(anchor) or tf.is_comment(anchor) else [""]
        edits.insert_after(anchor, lead + [line])
        return anchor

    def _set_key_value(self, doc: Doc, edits: LineEdits, part: ListPart, value_src: str) -> int:
        """Rewrite ``key: <value>`` on one line, keeping a trailing comment.

        Returns the last line of the key.
        """
        assert part.key_node is not None
        tf = doc.tf
        first = part.key_line
        text = tf.line(first)
        colon = text.index(":", int(part.key_node.end_mark.column))
        prefix = text[: colon + 1]
        value = part.value
        last = first
        rest = text[colon + 1 :]
        if value is not None and not (is_null(value) and not value.value) and not part.is_block:
            last = max(first, last_line(value))
            end_line = tf.line(last)
            column = int(value.end_mark.column) if int(value.end_mark.line) + 1 == last else 0
            rest = end_line[column:]
        comment = rest if rest.strip().startswith("#") else ""
        line = prefix + (f" {value_src}" if value_src else "")
        if comment:
            line += comment if comment[:1].isspace() else f"  {comment}"
        edits.replace(first, last, [line])
        return last

    def empty_list(self, doc: Doc, edits: LineEdits, part: ListPart) -> None:
        """A block list lost its last entry: write ``key: []``."""
        assert part.key_node is not None
        tf = doc.tf
        first = part.key_line
        text = tf.line(first)
        colon = text.index(":", int(part.key_node.end_mark.column))
        rest = text[colon + 1 :]
        comment = rest if rest.strip().startswith("#") else ""
        edits.replace(first, first, [text[: colon + 1] + " []" + comment])

    def retire(self, record_id: str) -> None:
        """Add ``record_id`` to ``retired_ids`` (once)."""
        if record_id in self.register.retired:
            return
        part = self.register.retired_part
        doc, edits = self.reg, self.reg_edits
        if not part.present:
            self._create_key(
                doc,
                edits,
                "retired_ids",
                REGISTER_KEYS,
                f"retired_ids: [{scalar(record_id, True)}]",
            )
        elif part.is_block:
            dash = doc.dash_column(part)
            edits.insert_after(
                part.entries[-1].last, [" " * dash + "- " + scalar(record_id, flow=False)]
            )
        else:
            items = [inline(doc, e.node) for e in part.entries] + [scalar(record_id, flow=True)]
            self._set_key_value(doc, edits, part, "[" + ", ".join(items) + "]")
        self.register.retired.append(record_id)

    # ------------------------------------------------------------- finishing

    def check(self, fn: Callable[[Doc, Doc], None]) -> None:
        """Run ``fn(new requirements doc, new register doc)`` on the result (a self-check)."""
        self._checks.append(fn)

    def finish(self, extra: dict[str, Any] | None = None) -> Outcome:
        """Write the register rows, apply the line edits and build the 200 answer."""
        reg = self.register
        written_rows = reg.write(
            self.reg_edits,
            self.known_ids,
            lambda part: self.top_anchor(self.reg, self.reg_edits, part, REGISTER_KEYS),
            lambda part: self.empty_list(self.reg, self.reg_edits, part),
        )
        new_req_tf, _ = self.req_edits.apply()
        new_reg_tf, reg_where = self.reg_edits.apply()
        req_text = self._new_text(self.requirements_text, self.req_edits, new_req_tf.text)
        reg_text = self._new_text(self.register_text, self.reg_edits, new_reg_tf.text)
        try:
            new_req = parse_doc(REQUIREMENTS_FILE, req_text or "")
            new_reg = parse_doc(REGISTER_FILE, reg_text or "")
        except NotReadable as exc:  # pragma: no cover - a bug of the edit layer
            raise RuntimeError(f"the edit would write a file that cannot be read: {exc}") from exc
        answer: dict[str, Any] = {"ok": True}
        if self.created_id is not None:
            answer["created_id"] = self.created_id
        rows_key = reg.rows_key
        rows_out = self._rows_written(new_reg, written_rows, reg_where, rows_key)
        if self.rewrote_rows:  # every row was written one per line: all have new fingerprints
            rows_out = self._all_rows(new_reg, rows_key)
        if rows_out:
            answer["rows"] = rows_out
        new_records = Records(new_req)
        reqs_out = []
        written_ids = list(self.written_records)
        if self.rewrote_records:
            written_ids = [r.id for r in new_records.records]
        for record_id in dict.fromkeys(written_ids):
            record = new_records.by_id.get(record_id)
            if record is None:  # pragma: no cover - a bug of the edit layer
                raise RuntimeError(f"record {record_id} is not in the written file")
            reqs_out.append({"id": record_id, "fingerprint": record.entry.fingerprint})
        if reqs_out:
            answer["requirements"] = reqs_out
        if extra:
            answer.update(extra)
        for fn in self._checks:
            fn(new_req, new_reg)
        writes: list[tuple[str, str]] = []
        if req_text is not None and req_text != self.requirements_text:
            writes.append((REQUIREMENTS_FILE, req_text))
        if reg_text is not None and reg_text != self.register_text:
            writes.append((REGISTER_FILE, reg_text))
        if self.register_first:
            writes.reverse()
        return Outcome(req_text, reg_text, answer, tuple(writes))

    @staticmethod
    def _new_text(old: str | None, edits: LineEdits, new: str) -> str | None:
        if old is None and edits.empty:
            return None
        return new

    @staticmethod
    def _all_rows(new_reg: Doc, rows_key: str = "rows") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for entry in new_reg.list_part(rows_key).entries:
            item: dict[str, Any] = {"index": entry.index, "fingerprint": entry.fingerprint}
            record_id = string_value(get(entry.node, "req"))
            if record_id is not None:
                item["id"] = record_id
            out.append(item)
        return out

    def _rows_written(
        self, new_reg: Doc, rows: list[Row], where: dict[Any, int], rows_key: str = "rows"
    ) -> list[dict[str, Any]]:
        entries = {e.first: e for e in new_reg.list_part(rows_key).entries}
        out: list[dict[str, Any]] = []
        for row in rows:
            line = where.get(("row", id(row)))
            entry = entries.get(line) if line is not None else None
            if entry is None:  # pragma: no cover - a bug of the edit layer
                raise RuntimeError("a written row is not in the new register.yaml")
            node = entry.node
            kind_text = string_value(get(node, row.kind or ""))
            indent_node = get(node, "indent")
            indent = 0 if indent_node is None else int_value(indent_node)
            if kind_text != row.value or indent != row.indent_out:  # pragma: no cover
                raise RuntimeError(f"row written as {entry.node!r} does not read back")
            item: dict[str, Any] = {"index": entry.index, "fingerprint": entry.fingerprint}
            if row.kind == "req" and row.value is not None:
                item["id"] = row.value
            out.append(item)
        out.sort(key=lambda item: item["index"])
        return out


# =============================================================================
# Operations
# =============================================================================


def _text_of(row: Row) -> str | None:
    return row.value if row.kind in ("title", "note") else None


def _not_blank(text: str, what: str) -> None:
    if not text.strip():
        raise Refused("INVALID_VALUE", f"{what} cannot be empty.")


def add_row(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """A title or a note below ``after``."""
    text = str(req["text"])
    after, _, deepest = s.after(req["after"], text)
    if req["indent"] > deepest:
        raise Refused("INDENT_NOT_ALLOWED", _indent_message(req["indent"], deepest))
    _not_blank(text, f"A {req['kind']}")
    row = Row(None, str(req["kind"]), text, value_src=scalar(text, flow=True), dirty=True)
    row.target = int(req["indent"])
    _insert_rows(s.register, after, [row])
    return {}


def _indent_message(indent: int, deepest: int) -> str:
    return (
        f"Indent {indent} is not allowed here: a row can be at most one level deeper than "
        f"the row above it (at most {deepest})."
    )


def _insert_rows(register: Register, after: Row | None, rows: list[Row]) -> None:
    position = 0 if after is None else register.rows.index(after) + 1
    register.rows[position:position] = rows


def set_row_text(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """The text of a title or a note."""
    text = str(req["text"])
    row = s.row_at(req["row"], text, _text_of)
    if row.kind not in ("title", "note"):
        raise Refused(
            "NOT_ALLOWED", "This row is a requirement: change its statement in its fields."
        )
    _not_blank(text, f"A {row.kind}")
    row.value = text
    row.value_src = scalar(text, flow=True)
    row.dirty = True
    return {}


def delete_rows(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """Titles and notes; their nested rows move up one level."""
    rows = _unique([s.row_at(ref) for ref in req["rows"]])
    if any(row.kind not in ("title", "note") for row in rows):
        raise Refused(
            "NOT_ALLOWED",
            "Only titles and notes are deleted this way; delete a requirement on its own.",
        )
    s.register.nested_shift(rows)
    for row in rows:
        row.deleted = True
    return {}


def _unique(rows: list[Row]) -> list[Row]:
    seen: set[int] = set()
    out = []
    for row in rows:
        if id(row) not in seen:
            seen.add(id(row))
            out.append(row)
    return out


def move_rows(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """Rows, in the order shown, to directly below ``after``."""
    rows = _unique([s.row_ref(ref) for ref in req["rows"]])
    after = None if req["after"] is None else s.row_ref(req["after"])
    s.materialize(rows + ([after] if after is not None else []))
    if after is not None and any(after is row for row in rows):
        raise Refused("NOT_ALLOWED", "Rows cannot be moved below one of themselves.")
    register = s.register
    order = {id(r): i for i, r in enumerate(register.rows)}
    moving = sorted(rows, key=lambda r: order[id(r)])
    for row in moving:
        row.target = row.shown
        if row.entry is not None:
            row.moved = True
    register.rows = [r for r in register.rows if id(r) not in {id(m) for m in moving}]
    _insert_rows(register, after, moving)
    return {}


def indent_rows(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """Rows one level in (+1) or out (-1), together."""
    rows = _unique([s.row_ref(ref) for ref in req["rows"]])
    s.materialize(rows)
    delta = int(req["delta"])
    named = {id(r) for r in rows}
    previous = -1
    for row in s.register.display():
        shown = row.shown or 0
        indent = shown + delta if id(row) in named else shown
        if indent < 0:
            raise Refused("INDENT_NOT_ALLOWED", "A row cannot go further left than the margin.")
        if indent > previous + 1:
            raise Refused(
                "INDENT_NOT_ALLOWED",
                "A row can be at most one level deeper than the row above it.",
            )
        previous = indent
    for row in rows:
        row.target = (row.shown or 0) + delta
        row.dirty = True
    return {}


def add_requirement(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """A new requirement or assumption: its record and its row."""
    statement = str(req["statement"])
    kind = str(req["kind"])
    after, position, deepest = s.after(req["after"], statement)
    if req["indent"] > deepest:
        raise Refused("INDENT_NOT_ALLOWED", _indent_message(req["indent"], deepest))
    _not_blank(statement, "A statement")
    register, records = s.register, s.records
    display = register.display()
    used = set(records.written_ids) | set(register.retired) | set(s.other_ids)
    for entry in register.rows_part.entries:
        named = text_value(get(entry.node, "req"))
        if named is not None:
            used.add(named)
    record_id = new_record_id(kind, records_above(display, position, records), used)
    above, below = nearest_records(display, position, records)
    fields = _new_fields(req.get("fields") or {})
    level, requirement_type = req.get("level"), req.get("requirement_type")
    for name, text in (("A level", level), ("A requirement type", requirement_type)):
        if text is not None:
            _not_blank(str(text), name)
    lines = new_record_lines(
        record_id,
        kind,
        statement,
        records.dash_column(),
        level=None if level is None else str(level),
        requirement_type=None if requirement_type is None else str(requirement_type),
        fields=fields,
        provenance=s.provenance,
    )
    insert_record(
        records,
        s.req_edits,
        lines,
        above,
        below,
        lambda: s.top_anchor(s.req, s.req_edits, records.part, ("requirements",)),
        ("record", record_id),
    )
    row = Row(None, "req", record_id, value_src=scalar(record_id, flow=True), dirty=True)
    row.target = int(req["indent"])
    _insert_rows(register, after, [row])
    s.known_ids.add(record_id)
    s.created_id = record_id
    s.written_records.append(record_id)
    return {}


_NOT_FIELDS = frozenset({"id", "kind", "level", "requirement_type", "statement", "provenance"})


def _new_fields(fields: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The ``fields`` of ``add_requirement`` as (key as written, value), checked."""
    out: list[tuple[str, str]] = []
    for name, value in fields.items():
        name = str(name)
        if name in _NOT_FIELDS or name in OLD_FIELDS:
            raise Refused(
                "INVALID_REQUEST",
                f"{name!r} is not one of the fields: give id, kind, level, requirement_type, "
                "statement and the origin in their own keys (type and links are not keys of "
                "a record).",
            )
        if not name.strip() or any(b in name for b in ("\r", "\n")):
            raise Refused("INVALID_VALUE", "A field name is one line of text.")
        _not_blank(str(value), f"The field {name}")
        out.append((key_src(name), str(value)))
    return out


def delete_requirement(s: Session, req: Mapping[str, Any]) -> dict[str, Any] | None:
    """A record, its row (nested rows move up one level), and its ID retired."""
    record_id = str(req["id"])
    record = s.record(record_id)
    if record is None:
        return None  # already gone
    if record.entry.fingerprint != req["fingerprint"]:
        raise Conflict({"kind": "requirement", "id": record_id}, None, None)
    delete_record(s.records, s.req_edits, record)
    if len(s.records.part.entries) == 1 and s.records.part.is_block:
        s.empty_list(s.req, s.req_edits, s.records.part)
    register = s.register
    rows = [r for r in register.rows if r.kind == "req" and r.value == record_id]
    shown = [r for r in rows if r.usable]
    register.nested_shift(shown)
    for row in rows:
        row.deleted = True
    register.virtual = [r for r in register.virtual if r.value != record_id]
    s.retire(record_id)
    s.known_ids.discard(record_id)
    s.register_first = True
    return {}


def set_tag(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """One tag of a row of any kind."""
    column_id = str(req["column"])
    value = req["value"]
    row = s.row_ref(req["row"], value, lambda r: r.tag_value(column_id))
    if s.register.column(column_id) is None:
        raise Conflict({"kind": "column", "id": column_id}, value, None)
    s.materialize([row])
    s.register.set_tag(row, column_id, value)
    return {}


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def column_id_for(name: str, taken: set[str]) -> str:
    """A column ID from its name: a lower-case ASCII slug with ``_``, made unique."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_") or "column"
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}_{number}", number + 1
    return candidate


def _column_line(s: Session, items: list[tuple[str, str]]) -> str:
    dash = s.reg.dash_column(s.register.columns_part, 2)
    return " " * dash + "- " + flow_mapping(items)


def add_column(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """A tag column; its ID is formed from the name."""
    name = str(req["name"])
    _not_blank(name, "A column name")
    register = s.register
    if any(_name_key(c.name or "") == _name_key(name) for c in register.columns):
        raise Refused("COLUMN_NAME_TAKEN", f"Another column is already named {name!r}.")
    taken = {c.id for c in register.all_columns if c.id is not None}
    for row in register.rows:
        taken.update(tag[0] for tag in row.tags)
    column_id = column_id_for(name, taken)
    line = _column_line(s, [("id", scalar(column_id, True)), ("name", scalar(name, True))])
    columns = register.columns
    at = req.get("at")
    part = register.columns_part
    if at is None or at >= len(columns):
        anchor = (
            part.entries[-1].last
            if part.entries
            else s.top_anchor(s.reg, s.reg_edits, part, REGISTER_KEYS)
        )
    elif at == 0:
        anchor = s.top_anchor(s.reg, s.reg_edits, part, REGISTER_KEYS)
    else:
        anchor = columns[at - 1].entry.last
    s.reg_edits.insert_after(anchor, [line])
    s.created_id = column_id
    return {}


def rename_column(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """A column's name; its ID and the tags stay."""
    column_id, name = str(req["id"]), str(req["name"])
    column = s.register.column(column_id)
    if column is None:
        raise Conflict({"kind": "column", "id": column_id}, name, None)
    _not_blank(name, "A column name")
    if any(
        c is not column and _name_key(c.name or "") == _name_key(name) for c in s.register.columns
    ):
        raise Refused("COLUMN_NAME_TAKEN", f"Another column is already named {name!r}.")
    node = column.entry.node
    items: list[tuple[str, str]] = []
    for key, key_node, value in pairs(node):
        if key == "name":
            items.append((inline(s.reg, key_node), scalar(name, True)))
        else:
            items.append((inline(s.reg, key_node), inline(s.reg, value)))
    s.reg_edits.replace(column.entry.first, column.entry.last, [_column_line(s, items)])
    return {}


def move_column(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """A column to a new position."""
    column_id = str(req["id"])
    column = s.register.column(column_id)
    if column is None:
        raise Conflict({"kind": "column", "id": column_id}, None, None)
    columns = s.register.columns
    current = columns.index(column)
    to = min(int(req["to"]), len(columns) - 1)
    if to == current:
        return {}
    others = [c for c in columns if c is not column]
    if to == 0:
        anchor = s.top_anchor(s.reg, s.reg_edits, s.register.columns_part, REGISTER_KEYS)
    else:
        anchor = others[to - 1].entry.last
    entry = column.entry
    s.reg_edits.delete(entry.first, entry.last)
    s.reg_edits.insert_after(anchor, s.reg.tf.lines[entry.first - 1 : entry.last])
    return {}


def remove_column(s: Session, req: Mapping[str, Any]) -> dict[str, Any] | None:
    """A column and its tag on every row."""
    column_id = str(req["id"])
    register = s.register
    if register.column(column_id) is None:
        return None  # already gone
    gone = [c for c in register.all_columns if c.id == column_id]
    for column in gone:
        s.reg_edits.delete(column.entry.first, column.entry.last)
    if len(gone) == len(register.all_columns) and register.columns_part.is_block:
        s.empty_list(s.reg, s.reg_edits, register.columns_part)
    for row in register.rows:
        if row.kind is not None and any(tag[0] == column_id for tag in row.tags):
            register.set_tag(row, column_id, None)
    return {}


# ----------------------------------------------------------------- set_field


def check_field(field_name: str, value: str | None) -> tuple[str, str | None]:
    """Refuse a field or value no record can take; returns ``(key, provenance key or None)``."""
    if any(b in field_name for b in ("\r", "\n")):
        raise Refused("INVALID_VALUE", "A field name is one line of text.")
    if field_name in LOCKED_FIELDS:
        raise Refused("FIELD_LOCKED", "A requirement's ID cannot be changed.")
    if field_name in OLD_FIELDS:
        raise Refused(
            "INVALID_VALUE",
            f"'{field_name}' is not a field of a record: use requirement_type for the type; "
            "records hold no links.",
        )
    if field_name.startswith("provenance."):
        sub = field_name[len("provenance.") :]
        sub = "date" if sub == "on" else sub
        if sub not in PROVENANCE_KEYS:
            raise Refused(
                "INVALID_VALUE",
                f"A provenance record has the keys {', '.join(PROVENANCE_KEYS)}; not {sub!r}.",
            )
        if sub == "kind" and value not in PROVENANCE_KINDS:
            raise Refused(
                "INVALID_VALUE", "The provenance kind is owner, source, proposed or confirmed."
            )
        if sub == "date" and value is not None:
            try:
                _dt.date.fromisoformat(value)
                ok = re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is not None
            except ValueError:
                ok = False
            if not ok:
                raise Refused("INVALID_VALUE", "A provenance date is written YYYY-MM-DD.")
        if sub in ("ref", "by") and value is not None and not value.strip():
            raise Refused("INVALID_VALUE", f"The provenance {sub} cannot be empty.")
        return "provenance", sub
    if field_name == "statement":
        if value is None or not value.strip():
            raise Refused("INVALID_VALUE", "A requirement needs a statement.")
    elif field_name == "kind":
        if value not in (REQUIREMENT, ASSUMPTION):
            raise Refused(
                "INVALID_VALUE",
                "The kind is requirement or assumption (a statement-of-work item or a "
                "requirement of a standard is added as one and stays one).",
            )
    elif field_name in NOT_EMPTY_FIELDS:
        if value is not None and not value.strip():
            raise Refused(
                "INVALID_VALUE", f"{field_name} cannot be empty; remove it instead (null)."
            )
    elif field_name == "provenance" and value is not None:
        raise Refused(
            "INVALID_VALUE",
            "Provenance is a record: set its keys (provenance.kind, provenance.ref...) "
            "or remove it (null).",
        )
    return field_name, None


def current_field(doc: Doc, record: Record, key: str, sub: str | None) -> str | None:
    """The current value of a field as text (for a conflict's ``theirs``)."""
    node = get(record.entry.node, key)
    if sub is not None:
        node = get(node, sub) if isinstance(node, yaml.MappingNode) else None
    if node is None or is_null(node):
        return None
    if isinstance(node, yaml.ScalarNode):
        return str(node.value)
    return inline(doc, node)


def set_field(s: Session, req: Mapping[str, Any]) -> dict[str, Any]:
    """One field of a record; only that record's lines change."""
    record_id = str(req["id"])
    value = req["value"]
    key, sub = check_field(str(req["field"]), value)
    record = s.record(record_id)
    if record is None:
        raise Conflict({"kind": "requirement", "id": record_id}, value, None)
    if record.entry.fingerprint != req["fingerprint"]:
        theirs = current_field(s.req, record, key, sub)
        raise Conflict({"kind": "requirement", "id": record_id}, value, theirs)
    if key == "kind" and record.kind in (SOW, STANDARD):
        what = "a statement-of-work item" if record.kind == SOW else "a requirement of a standard"
        raise Refused(
            "INVALID_VALUE",
            f"{record_id} is {what}; its kind cannot be changed (add a requirement in the "
            "register instead).",
        )
    doc = s.req
    render: Callable[[int], list[str] | None]
    expected = value
    if sub is not None:
        flow = _provenance_value(doc, record, sub, value)
        if flow is _UNCHANGED:
            s.written_records.append(record_id)
            return {}
        render = _line_renderer(key_src("provenance"), flow)
    elif value is None:
        render = _line_renderer(key_src(key), None)
    else:
        text, name = value, key_src(key)
        kept = _folded_text(doc, record, key, text)
        if kept is not None:
            layout, expected = kept

            def render(column: int) -> list[str] | None:
                pad = " " * column
                body = [pad + line if line else "" for line in folded_block(layout)]
                return [f"{pad}{name}: >-", *body]

        else:

            def render(column: int) -> list[str] | None:
                return value_lines(" " * column, name, text, column)

    _write_key(s, record, key, render)
    s.written_records.append(record_id)
    s.check(_field_check(record_id, key, sub, expected))
    return {}


def set_provenance(s: Session, record_id: str) -> dict[str, Any] | None:
    """The record's provenance record becomes ``s.provenance`` (``set_field`` with an
    origin, applied after the field on the texts it left)."""
    record = s.record(record_id)
    if record is None or s.provenance is None:
        return None
    _write_key(s, record, "provenance", _line_renderer(key_src("provenance"), s.provenance))
    s.written_records.append(record_id)
    return {}


def _write_key(
    s: Session, record: Record, key: str, render: Callable[[int], list[str] | None]
) -> None:
    """Write (or remove, when ``render`` gives ``None``) one key of a record in place."""
    doc, edits = s.req, s.req_edits
    ranges = s.records.key_ranges(record)
    if ranges is None:
        _rewrite_whole(s, record, key, render)
    else:
        existing = next((r for r in ranges if r.name == key), None)
        if existing is not None:
            new_lines = render(existing.column)
            if new_lines is not None:
                prefix = first_line_prefix(doc.tf, existing)
                edits.replace(
                    existing.first,
                    existing.last,
                    [prefix + new_lines[0][existing.column :]] + new_lines[1:],
                )
            elif existing.first == record.entry.first:
                _rewrite_whole(s, record, key, render)
            else:
                edits.delete(existing.first, existing.last)
        else:
            new_lines = render(ranges[0].column)
            if new_lines is not None:
                edits.insert_after(_insert_anchor(ranges, key).last, new_lines)


#: A folded text is never wrapped narrower than this, however short its lines were.
_MIN_WRAP = 60


def _folded_text(doc: Doc, record: Record, key: str, text: str) -> tuple[str, str] | None:
    """``(lines, value they read as)`` to keep a value folded, ``None`` to write it as usual.

    A value written as a folded block (``>``, ``>-``) stays folded when the new text
    has line breaks: each line of the text is a line of the block (feature #230). When the
    block had several lines and the new text comes as one longer than they were (an
    assistant reads the value as one line), it is wrapped to their width (D54, #383).
    """
    node = get(record.entry.node, key)
    if not isinstance(node, yaml.ScalarNode) or node.style != ">":
        return None
    if "\n" in text:
        value = fold(text)
        return None if value is None else (text, value)
    written = folded_layout(doc.tf.lines, node)
    if written is None:
        return None
    width = max(_MIN_WRAP, *(len(line) for line in written.split("\n")))
    lines = textwrap.wrap(text, width, break_long_words=False, break_on_hyphens=False)
    layout = "\n".join(lines)
    # Wrapping must not change the text (it would, at a double space).
    return (layout, text) if len(lines) > 1 and fold(layout) == text else None


def _line_renderer(name: str, flow: str | None) -> Callable[[int], list[str] | None]:
    def render(column: int) -> list[str] | None:
        return None if flow is None else [f"{' ' * column}{name}: {flow}"]

    return render


def _insert_anchor(ranges: list[KeyRange], key: str) -> KeyRange:
    """The key a new key goes after: the last key before it in canonical order."""
    rank = key_rank(key)
    if rank >= len(KEY_ORDER):
        return ranges[-1]
    before = [r for r in ranges if key_rank(r.name) < rank]
    if not before:
        return ranges[0]
    return max(before, key=lambda r: (key_rank(r.name), r.first))


class _Unchanged:
    pass


_UNCHANGED: Any = _Unchanged()


def _provenance_value(doc: Doc, record: Record, sub: str, value: str | None) -> Any:
    """The new ``provenance`` flow mapping, ``None`` to remove it, or ``_UNCHANGED``."""
    node = get(record.entry.node, "provenance")
    items: list[tuple[str, str, str]] = []
    if isinstance(node, yaml.MappingNode):
        items = [(n, inline(doc, k), inline(doc, v)) for n, k, v in pairs(node)]
    names = [n for n, _, _ in items]
    if value is None:
        if sub not in names:
            return _UNCHANGED
        items = [item for item in items if item[0] != sub]
        if sub == "ref" and all(n == "kind" for n, _, _ in items):
            return None  # the source was all it said: the provenance record goes
        return flow_mapping([(k, v) for _, k, v in items]) if items else None
    if not items:
        if sub not in SOURCE_KEYS:
            raise Refused(
                "INVALID_VALUE",
                "This record has no provenance yet: give its source first (provenance.ref).",
            )
        # The owner typing a source document gives a source reference (never 'confirmed').
        items = [("kind", "kind", "source")]
    rendered = scalar(value, flow=True)
    if sub in names:
        items = [(n, k, rendered if n == sub else v) for n, k, v in items]
    else:
        rank = PROVENANCE_KEYS.index(sub)
        position = len(items)
        for i, (n, _, _) in enumerate(items):
            if n in PROVENANCE_KEYS and PROVENANCE_KEYS.index(n) > rank:
                position = i
                break
        items.insert(position, (sub, key_text(sub, flow=True), rendered))
    return flow_mapping([(k, v) for _, k, v in items])


def _rewrite_whole(
    s: Session, record: Record, key: str, render: Callable[[int], list[str] | None]
) -> None:
    """Rewrite a record whole in block style (a flow record, or its first key removed)."""
    first_line = s.req.tf.line(record.entry.first)
    dash = len(first_line) - len(first_line.lstrip(" "))
    lines = record_block_lines(s.req, record.entry.node, dash, {key: render(dash + 2)})
    s.req_edits.replace(record.entry.first, record.entry.last, lines)


def _field_check(
    record_id: str, key: str, sub: str | None, value: str | None
) -> Callable[[Doc, Doc], None]:
    def check(new_req: Doc, new_reg: Doc) -> None:
        del new_reg
        record = Records(new_req).by_id.get(record_id)
        assert record is not None
        node = get(record.entry.node, key)
        if sub is not None:
            node = get(node, sub) if isinstance(node, yaml.MappingNode) else None
        got = None if node is None else string_value(node)
        if value is not None and got != value:  # pragma: no cover - a bug of the edit layer
            raise RuntimeError(f"{record_id}.{key} would be written as {got!r}, not {value!r}")
        if value is None and node is not None:  # pragma: no cover
            raise RuntimeError(f"{record_id}.{key} would still be written")

    return check


# ------------------------------------------------------------- change_kind (#344)

_ROW_TEXT_KINDS = ("title", "note")
_KIND_NAMES = {
    "title": "a title",
    "note": "a note",
    REQUIREMENT: "a requirement",
    ASSUMPTION: "an assumption",
    SOW: "a statement-of-work item",
    STANDARD: "a requirement of a standard",
}


def change_kind(s: Session, req: Mapping[str, Any]) -> dict[str, Any] | None:
    """A row becomes another kind in place: its position, indent and tags stay (#344).

    Title <-> note changes the row only. A title or note becoming a record writes a new record
    (new-ID rule) with the row's text as its statement; a record becoming a title or note is
    deleted (its ID retired) and its statement becomes the row's text. Requirement <->
    assumption changes the record's kind only (ID, fields and provenance stay).
    """
    kind = str(req["kind"])
    outline = outline_named(s.outline) or REQUIREMENTS_OUTLINE
    record_kinds = (REQUIREMENT, ASSUMPTION, SOW, STANDARD)
    allowed = (*_ROW_TEXT_KINDS, *(k for k in record_kinds if k in outline.kinds))
    if kind not in allowed:
        names = ", ".join(_KIND_NAMES[k] for k in allowed[:-1]) + f" or {_KIND_NAMES[allowed[-1]]}"
        raise Refused(
            "INVALID_VALUE",
            f"A row of {outline.title} can be {names}; not {_KIND_NAMES.get(kind, kind)}.",
        )
    row = s.row_ref(req["row"], kind)
    record: Record | None = None
    if row.kind == "req":
        record = s.record(str(row.value))
        if record is None:  # pragma: no cover - row_ref only gives rows of existing records
            raise Conflict({"kind": "row", "id": str(row.value)}, kind, None)
        given = req.get("fingerprint")
        if given is not None and record.entry.fingerprint != given:
            raise Conflict({"kind": "requirement", "id": record.id}, kind, record.kind)
        current = record.kind
    else:
        current = str(row.kind)
    if kind == current:
        return None  # already that kind: nothing to write
    if record is None and kind in _ROW_TEXT_KINDS:
        row.kind = kind
        row.dirty = True
        return {}
    if record is None:
        return _row_to_record(s, row, kind)
    if kind in _ROW_TEXT_KINDS:
        return _record_to_row(s, row, record, kind)
    # requirement <-> assumption: only the record's kind key (a requirement writes none)
    flow = None if kind == REQUIREMENT else kind
    _write_key(s, record, "kind", _line_renderer(key_src("kind"), flow))
    s.written_records.append(record.id)
    s.check(_field_check(record.id, "kind", None, flow))
    return {}


def _row_to_record(s: Session, row: Row, kind: str) -> dict[str, Any]:
    """A title or note becomes a record of ``kind`` with its text as the statement."""
    statement = str(row.value)
    register, records = s.register, s.records
    display = register.display()
    position = display.index(row)
    used = set(records.written_ids) | set(register.retired) | set(s.other_ids)
    for entry in register.rows_part.entries:
        named = text_value(get(entry.node, "req"))
        if named is not None:
            used.add(named)
    record_id = new_record_id(kind, records_above(display, position, records), used)
    above, below = nearest_records(display, position, records)
    lines = new_record_lines(
        record_id, kind, statement, records.dash_column(), provenance=s.provenance
    )
    insert_record(
        records,
        s.req_edits,
        lines,
        above,
        below,
        lambda: s.top_anchor(s.req, s.req_edits, records.part, ("requirements",)),
        ("record", record_id),
    )
    row.kind = "req"
    row.value = record_id
    row.value_src = scalar(record_id, flow=True)
    row.dirty = True
    s.known_ids.add(record_id)
    s.created_id = record_id
    s.written_records.append(record_id)
    return {}


def _record_to_row(s: Session, row: Row, record: Record, kind: str) -> dict[str, Any]:
    """A record becomes a title or note: deleted, its ID retired, its statement the row's text."""
    text = string_value(get(record.entry.node, "statement")) or record.id
    s.materialize([row])
    delete_record(s.records, s.req_edits, record)
    if len(s.records.part.entries) == 1 and s.records.part.is_block:
        s.empty_list(s.req, s.req_edits, s.records.part)
    register = s.register
    for other in register.rows:
        if other is not row and other.kind == "req" and other.value == record.id:
            other.deleted = True  # rows the loader leaves out (the record shown twice)
    row.kind = kind
    row.value = text
    row.value_src = scalar(text, flow=True)
    row.dirty = True
    s.retire(record.id)
    s.known_ids.discard(record.id)
    s.register_first = True
    return {}


OPERATIONS: dict[str, Callable[[Session, Mapping[str, Any]], dict[str, Any] | None]] = {
    "add_row": add_row,
    "set_row_text": set_row_text,
    "delete_rows": delete_rows,
    "move_rows": move_rows,
    "indent_rows": indent_rows,
    "add_requirement": add_requirement,
    "set_field": set_field,
    "delete_requirement": delete_requirement,
    "change_kind": change_kind,
    "set_tag": set_tag,
    "add_column": add_column,
    "rename_column": rename_column,
    "move_column": move_column,
    "remove_column": remove_column,
}
"""Every operation of ``contract/edit.schema.json``. ``None`` means already done (no write)."""

LISTS_WRITTEN: dict[str, tuple[str, ...]] = {
    "add_row": ("rows",),
    "set_row_text": ("rows",),
    "delete_rows": ("rows",),
    "move_rows": ("rows",),
    "indent_rows": ("rows",),
    "set_tag": ("rows",),
    "add_requirement": ("requirements", "rows"),
    "set_field": ("requirements",),
    "delete_requirement": ("requirements", "rows"),
    "change_kind": ("requirements", "rows"),
    "add_column": ("columns",),
    "rename_column": ("columns",),
    "move_column": ("columns",),
    "remove_column": ("columns", "rows"),
}
"""The lists an operation may write.

A non-empty flow list among them is first written in block style.
"""
