"""The register (``register.yaml``) as the edit layer sees it.

Rows are read with the loader's rules (reference section 10): a row is usable when
it has exactly one of ``req``, ``title``, ``note`` with text, and a ``req`` names an
existing record not shown by an earlier row; the first usable row has indent 0 and
each next one at most one more than the row before it (deeper indents are
clamped). The display order is the usable rows, then the records no row names
("unarranged", unindented, in file order).

An operation changes a :class:`Register` in memory (rows deleted, moved, added,
marked to be rewritten, given a target indent); :meth:`Register.write` then fits
the new order to the indent rule, rewrites every row whose indent changes and
turns everything into line edits. Lines of rows that do not change, and every
comment and blank line, stay as they were; a row that only moves keeps its line.

Fitting the indents: each row keeps its target indent (its indent as shown before
the edit, or the one the operation gives it) unless that is too deep; then it goes
one level below the nearest row above it whose target is smaller (0 when there is
none). On an outline that already follows the rule nothing changes; where rows
above were moved, added, outdented or deleted, each row keeps its relation to the
rows above it, so a block moved to a shallower place keeps its shape (a title
moved to the top keeps its rows one level below it) instead of turning into a
staircase. No row is ever made deeper.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import yaml

from project_planner.edits._records import Record, Records
from project_planner.edits._text import LineEdits
from project_planner.edits._yaml import (
    ID_PATTERN,
    Doc,
    Entry,
    ListPart,
    flow_mapping,
    get,
    inline,
    int_value,
    is_null,
    key_text,
    pairs,
    scalar,
    string_value,
    text_value,
)
from project_planner.planfiles.model import OUTLINES, REQUIREMENTS_OUTLINE, outline_named

ROW_KINDS = ("req", "title", "note")

REGISTER_KEYS = tuple(k for o in OUTLINES for k in (o.columns_key, o.rows_key)) + ("retired_ids",)
"""Top-level keys of ``register.yaml``, in the order new keys are written."""
SOW = "sow"
STANDARD = "standard"
"""The kind of the records of the industry-standards outline (#363)."""
STANDARDS = "standards"
"""The industry-standards outline (#363)."""
"""The statement-of-work outline (#359) and the kind of its records."""
"""Canonical order of the top-level keys of ``register.yaml``."""


@dataclass(eq=False)
class Row:
    """A row of ``register.yaml``, or an unarranged record (``virtual``).

    Attributes:
        entry: The row's entry in the file; ``None`` for a row this edit creates
            and for an unarranged record.
        kind: ``req``, ``title`` or ``note``; ``None`` when the entry does not have
            exactly one of them with text (the loader leaves it out).
        value: The record ID or the text.
        written: Indent as written (0 when absent or not a whole number >= 0).
        value_src: The value as it will be written.
        tags: ``[column id, key as written, value as written]`` in written order.
        extras: Other keys of the row, kept as written: ``(key, value)``.
        virtual: True for an unarranged record (no row in the file).
        usable: Shown in the register before the edit.
        shown: Indent shown before the edit (usable rows only).
        limit: Deepest indent allowed there before the edit (usable rows only).
    """

    entry: Entry | None
    kind: str | None
    value: str | None
    written: int = 0
    value_src: str = ""
    tags: list[list[str]] = field(default_factory=list)
    extras: list[tuple[str, str]] = field(default_factory=list)
    virtual: bool = False
    usable: bool = False
    shown: int | None = None
    limit: int | None = None
    # what the edit does to it
    target: int | None = None
    dirty: bool = False
    moved: bool = False
    deleted: bool = False
    indent_out: int = 0

    @property
    def is_new(self) -> bool:
        """True for a row this edit writes for the first time."""
        return self.entry is None

    def tag_value(self, column: str) -> str | None:
        """The text of this row's tag for ``column`` as written (unquoted), or ``None``."""
        for column_id, _, value_src in self.tags:
            if column_id == column:
                try:
                    value = yaml.safe_load(f"k: {value_src}")["k"]
                except Exception:  # noqa: BLE001
                    return value_src
                return None if value is None else str(value)
        return None


@dataclass(eq=False)
class Column:
    """A column entry of ``register.yaml``.

    Attributes:
        entry: Its list entry.
        id: Its ``id`` text, or ``None``.
        name: Its ``name`` text, or ``None``.
        usable: Kept by the loader (has an ID and a name, and the first with that ID).
    """

    entry: Entry
    id: str | None
    name: str | None
    usable: bool = False


def _row_from_entry(doc: Doc, entry: Entry) -> Row:
    node = entry.node
    if not isinstance(node, yaml.MappingNode):
        return Row(entry, None, None)
    present = [name for name, _, _ in pairs(node) if name in ROW_KINDS]
    kind: str | None = None
    value: str | None = None
    value_src = ""
    if len(present) == 1:
        value_node = get(node, present[0])
        text = string_value(value_node)
        if text:
            kind, value = present[0], text
            assert value_node is not None
            value_src = inline(doc, value_node)
    indent_node = get(node, "indent")
    written = int_value(indent_node) if indent_node is not None else 0
    tags: list[list[str]] = []
    extras: list[tuple[str, str]] = []
    for name, key_node, value_node in pairs(node):
        if name in ROW_KINDS and kind == name:
            continue
        if name == "indent" and kind is not None:
            continue
        if name == "tags" and isinstance(value_node, yaml.MappingNode):
            for tag_name, tag_key, tag_value in pairs(value_node):
                tags.append([tag_name, inline(doc, tag_key), inline(doc, tag_value)])
            continue
        if name == "tags" and is_null(value_node):
            continue
        extras.append((inline(doc, key_node), inline(doc, value_node)))
    return Row(entry, kind, value, written or 0, value_src, tags, extras)


def _column_from_entry(entry: Entry) -> Column:
    node = entry.node
    column_id = text_value(get(node, "id"))
    name = text_value(get(node, "name"))
    return Column(entry, column_id, name)


class Register:
    """A parsed ``register.yaml`` with the display order of the register.

    Args:
        doc: The parsed file.
        records: The records of ``requirements.yaml``.
        outline: ``"requirements"`` (``columns``, ``rows``: requirements and assumptions),
            ``"sow"`` (``sow_columns``, ``sow_rows``: the statement-of-work items, #359) or
            ``"standards"`` (``std_columns``, ``std_rows``: requirements of standards, #363).
    """

    def __init__(self, doc: Doc, records: Records, outline: str = "requirements") -> None:
        self.doc = doc
        self.records = records
        self.outline = outline
        table = outline_named(outline) or REQUIREMENTS_OUTLINE
        self.rows_key = table.rows_key
        self.columns_key = table.columns_key
        mine = [r for r in records.records if r.kind in table.kinds]
        self.rows_part: ListPart = doc.list_part(self.rows_key)
        self.columns_part: ListPart = doc.list_part(self.columns_key)
        self.retired_part: ListPart = doc.list_part("retired_ids")
        self.rows: list[Row] = [_row_from_entry(doc, e) for e in self.rows_part.entries]
        self.original: list[Row] = list(self.rows)
        self.all_columns = [_column_from_entry(e) for e in self.columns_part.entries]
        seen: set[str] = set()
        self.columns: list[Column] = []
        for column in self.all_columns:
            if (
                column.id is not None
                and ID_PATTERN.fullmatch(column.id)
                and column.name
                and column.id not in seen
            ):
                seen.add(column.id)
                column.usable = True
                self.columns.append(column)
        self.retired: list[str] = [
            text for e in self.retired_part.entries if (text := text_value(e.node)) is not None
        ]
        known = {r.id for r in mine}
        arranged: set[str] = set()
        previous = -1
        for row in self.rows:
            if row.kind is None:
                continue
            if row.kind == "req":
                if row.value not in known or row.value in arranged:
                    continue
                arranged.add(row.value or "")
            row.usable = True
            row.limit = previous + 1
            row.shown = min(row.written, row.limit)
            previous = row.shown
        self.virtual: list[Row] = [
            Row(None, "req", r.id, virtual=True, usable=True, shown=0)
            for r in mine
            if r.id not in arranged
        ]

    # ------------------------------------------------------------------ reading

    def display(self) -> list[Row]:
        """The rows as shown: usable rows in file order, then unarranged records."""
        return [r for r in self.rows if r.usable and not r.deleted] + self.virtual

    def column(self, column_id: str) -> Column | None:
        """The usable column with this ID."""
        for column in self.columns:
            if column.id == column_id:
                return column
        return None

    def row_for(self, record_id: str) -> Row | None:
        """The shown row of a record (arranged or not), or ``None``."""
        for row in self.display():
            if row.kind == "req" and row.value == record_id:
                return row
        return None

    def at(self, index: int, fingerprint: str) -> Row | None:
        """The row at ``index`` if its fingerprint matches, else the one row with it."""
        if 0 <= index < len(self.original):
            row = self.original[index]
            assert row.entry is not None
            if row.entry.fingerprint == fingerprint:
                return row
        found = [
            r for r in self.original if r.entry is not None and r.entry.fingerprint == fingerprint
        ]
        return found[0] if len(found) == 1 else None

    def materialize(self, row: Row) -> None:
        """Write unarranged records into ``rows``, from the first down to ``row``."""
        if not row.virtual:
            return
        while self.virtual:
            first = self.virtual.pop(0)
            first.virtual = False
            first.value_src = scalar(first.value or "", flow=True)
            first.target = 0
            first.dirty = True
            self.rows.append(first)
            if first is row:
                return
        raise AssertionError("row is not an unarranged record")  # pragma: no cover

    # ------------------------------------------------------------------ changing

    def set_tag(self, row: Row, column_id: str, value: str | None) -> None:
        """Set (or with ``None`` clear) one tag of ``row``; the row is rewritten."""
        row.extras = [(k, v) for k, v in row.extras if k != "tags"]
        for i, (tag_id, _, _) in enumerate(row.tags):
            if tag_id == column_id:
                if value is None:
                    del row.tags[i]
                else:
                    row.tags[i][2] = scalar(value, flow=True)
                row.dirty = True
                return
        if value is None:
            return  # nothing to clear
        row.dirty = True
        order = {c.id: i for i, c in enumerate(self.columns)}
        rank = order.get(column_id, len(order))
        new = [column_id, key_text(column_id, flow=True), scalar(value, flow=True)]
        for i, (tag_id, _, _) in enumerate(row.tags):
            if order.get(tag_id, len(order)) > rank:
                row.tags.insert(i, new)
                return
        row.tags.append(new)

    def nested_shift(self, deleted: Iterable[Row]) -> None:
        """Rows nested under ``deleted`` move up one level per deleted row above them.

        Call it before marking the rows deleted: it walks the outline as shown.
        """
        gone = {id(r) for r in deleted}
        stack: list[Row] = []
        for row in self.rows:
            if not row.usable or row.shown is None:
                continue
            while stack and (stack[-1].shown or 0) >= row.shown:
                stack.pop()
            if id(row) not in gone:
                shift = sum(1 for above in stack if id(above) in gone)
                if shift:
                    row.target = max(0, row.shown - shift)
            stack.append(row)

    # ------------------------------------------------------------------ writing

    def render_row(self, row: Row, indent: int) -> str:
        """The row as one flow mapping on one line (canonical key order)."""
        items: list[tuple[str, str]] = [(row.kind or "", row.value_src)]
        if indent:
            items.append(("indent", str(indent)))
        if row.tags:
            items.append(("tags", flow_mapping([(k, v) for _, k, v in row.tags])))
        items += row.extras
        dash = self.doc.dash_column(self.rows_part, 2)
        return " " * dash + "- " + flow_mapping(items)

    def write(
        self,
        edits: LineEdits,
        known_ids: set[str],
        top_anchor: Callable[[ListPart], int],
        empty_list: Callable[[ListPart], None],
    ) -> list[Row]:
        """Apply the indent rule to the new order and record the line edits.

        Args:
            edits: Line edits of ``register.yaml``.
            known_ids: The record IDs after the edit.
            top_anchor: Gives the line after which rows go at the top of the list
                (creating the ``rows`` key if needed).
            empty_list: Called when no row is left, to write ``rows: []``.

        Returns:
            The rows whose line is written or created, in their new order.
        """
        arranged: set[str] = set()
        previous = -1
        parents: list[tuple[int, int]] = []  # (target, shown) of the rows a row can nest under
        for row in self.rows:
            if row.deleted or row.kind is None:
                continue
            if row.kind == "req":
                if row.value not in known_ids or row.value in arranged:
                    if row.dirty:
                        row.indent_out = row.written
                    continue
                arranged.add(row.value or "")
            if row.target is not None:
                target = row.target
            elif row.shown is not None:
                target = row.shown
            else:
                target = row.written
            # A row nests under the nearest row above it with a smaller target: one level
            # below that row as it is shown now (0 without one). On a valid outline this is
            # the target itself; where rows above were moved, added, outdented or deleted,
            # it keeps each row's relation to the rows above (a moved block keeps its shape).
            while parents and parents[-1][0] >= target:
                parents.pop()
            limit = previous + 1
            shown = min(target, parents[-1][1] + 1 if parents else 0)
            parents.append((target, shown))
            previous = shown
            # The loader shows min(written, limit) and reports a written indent deeper than
            # the limit. Rewrite the row when it would show otherwise, or when the edit makes
            # its written indent too deep (a row already too deep where nothing changed
            # around it is left alone).
            too_deep = row.written > limit and (row.moved or row.limit != limit)
            if row.is_new or row.dirty or min(row.written, limit) != shown or too_deep:
                row.dirty = True
                row.indent_out = shown

        written: list[Row] = []
        for row in self.original:
            assert row.entry is not None
            if row.deleted or row.moved:
                edits.delete(row.entry.first, row.entry.last)
            elif row.dirty and row.kind is not None:
                edits.replace(
                    row.entry.first,
                    row.entry.last,
                    [self.render_row(row, row.indent_out)],
                    tag=("row", id(row)),
                )
        anchor: Row | None = None
        pending: list[Row] = []

        def flush() -> None:
            if not pending:
                return
            if anchor is None:
                line = top_anchor(self.rows_part)
            else:
                assert anchor.entry is not None
                line = anchor.entry.last
            for row in pending:
                if row.dirty and row.kind is not None:
                    edits.insert_after(
                        line, [self.render_row(row, row.indent_out)], tag=("row", id(row))
                    )
                else:
                    assert row.entry is not None
                    first, last = row.entry.first, row.entry.last
                    edits.insert_after(line, self.doc.tf.lines[first - 1 : last])
            pending.clear()

        for row in self.rows:
            if row.deleted:
                continue
            if row.entry is not None and not row.moved:
                flush()
                anchor = row
            else:
                pending.append(row)
        flush()
        if not any(not r.deleted for r in self.rows) and self.rows_part.is_block:
            empty_list(self.rows_part)
        for row in self.rows:
            if not row.deleted and row.dirty and row.kind is not None:
                written.append(row)
        return written


def records_above(display: list[Row], position: int, records: Records) -> list[tuple[str, str]]:
    """``(id, kind)`` of the records shown at or above ``position`` (``-1``: none)."""
    out: list[tuple[str, str]] = []
    for row in display[: position + 1]:
        if row.kind == "req" and row.value in records.by_id:
            out.append((row.value, records.by_id[row.value].kind))
    return out


def nearest_records(
    display: list[Row], position: int, records: Records
) -> tuple[Record | None, Record | None]:
    """The record shown nearest above ``position`` (inclusive) and the nearest below it."""
    above: Record | None = None
    below: Record | None = None
    for row in reversed(display[: position + 1]):
        if row.kind == "req" and row.value in records.by_id:
            above = records.by_id[row.value]
            break
    for row in display[position + 1 :]:
        if row.kind == "req" and row.value in records.by_id:
            below = records.by_id[row.value]
            break
    return above, below
