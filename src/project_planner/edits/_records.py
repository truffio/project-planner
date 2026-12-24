"""Records of ``requirements.yaml``: finding them and writing their lines.

A record is found by ``id`` (the first record with that ID, as the loader keeps
it). A change to one key of a block-style record rewrites only that key's lines
(its key line and the lines of its value); a record written as one flow mapping
is rewritten whole in block style. New records are written in the canonical
block style of reference section 10.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass

import yaml

from project_planner.edits._text import LineEdits, TextFile
from project_planner.edits._yaml import (
    ID_PATTERN,
    Doc,
    Entry,
    ListPart,
    block_value_lines,
    get,
    inline,
    key_text,
    last_line,
    string_value,
    text_value,
)

REQUIREMENT = "requirement"
ASSUMPTION = "assumption"
SOW = "sow"
STANDARD = "standard"

KEY_ORDER = (
    "id",
    "kind",
    "level",
    "requirement_type",
    "statement",
    "rationale",
    "status",
    "provenance",
)
"""Canonical order of a record's keys (reference section 10); other keys follow."""


@dataclass(eq=False)
class Record:
    """A record the loader uses: the first record with a valid ID.

    Attributes:
        entry: Its list entry (lines and fingerprint).
        id: Its ID.
        kind: ``requirement``, ``assumption``, ``sow`` or ``standard`` (``requirement`` when
            ``kind`` is missing or not one of them, as the loader reads it).
    """

    entry: Entry
    id: str
    kind: str


@dataclass
class KeyRange:
    """The lines of one key of a block-style record.

    Attributes:
        name: The key.
        key: The key's node.
        value: The value's node.
        first: Line of the key.
        last: Last line of its value (trailing blank lines and comment lines
            indented no deeper than the key excluded).
        column: Column of the key.
    """

    name: str
    key: yaml.ScalarNode
    value: yaml.Node
    first: int
    last: int
    column: int


class Records:
    """The records of a parsed ``requirements.yaml``."""

    def __init__(self, doc: Doc) -> None:
        self.doc = doc
        self.part: ListPart = doc.list_part("requirements")
        self.records: list[Record] = []
        self.by_id: dict[str, Record] = {}
        self.written_ids: set[str] = set()
        for entry in self.part.entries:
            record_id = text_value(get(entry.node, "id"))
            if record_id is None:
                continue
            self.written_ids.add(record_id)
            if ID_PATTERN.fullmatch(record_id) is None or record_id in self.by_id:
                continue
            kind = string_value(get(entry.node, "kind"))
            known = kind if kind in (ASSUMPTION, SOW, STANDARD) else None
            record = Record(entry, record_id, known or REQUIREMENT)
            self.records.append(record)
            self.by_id[record_id] = record

    def key_ranges(self, record: Record) -> list[KeyRange] | None:
        """The key ranges of a block-style record, in written order; ``None`` for a flow record."""
        node = record.entry.node
        if not isinstance(node, yaml.MappingNode) or node.flow_style:
            return None
        tf = self.doc.tf
        items = node.value
        out: list[KeyRange] = []
        for i, (key, value) in enumerate(items):
            if not isinstance(key, yaml.ScalarNode):
                return None
            first = int(key.start_mark.line) + 1
            if i + 1 < len(items):
                stop = int(items[i + 1][0].start_mark.line) + 1
            else:
                stop = record.entry.last + 1
            column = int(key.start_mark.column)
            last = _trim(tf, first, stop - 1, column)
            one_piece = (isinstance(value, yaml.ScalarNode) and value.style not in ("|", ">")) or (
                isinstance(value, yaml.CollectionNode) and value.flow_style
            )
            if one_piece:
                last = max(last, last_line(value))
            out.append(KeyRange(str(key.value), key, value, first, min(last, stop - 1), column))
        return out

    def dash_column(self) -> int:
        """Column of the records' ``-`` (2 when there are none)."""
        return self.doc.dash_column(self.part, 2)


def _trim(tf: TextFile, first: int, last: int, column: int) -> int:
    while last > first:
        line = tf.line(last)
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if stripped and not (stripped.startswith("#") and indent <= column):
            break
        last -= 1
    return last


def key_rank(name: str) -> int:
    """Position of a key in :data:`KEY_ORDER`; other keys come after all of them."""
    return KEY_ORDER.index(name) if name in KEY_ORDER else len(KEY_ORDER)


def first_line_prefix(tf: TextFile, key_range: KeyRange) -> str:
    """What stands before the key on its line: spaces, or ``"  - "`` for the first key."""
    return tf.line(key_range.first)[: key_range.column]


def value_lines(prefix: str, key: str, text: str, column: int) -> list[str]:
    """``key: text`` lines at ``column``, the first line starting with ``prefix``."""
    lines = block_value_lines(key, text, column)
    return [prefix + lines[0][column:]] + lines[1:]


def new_record_lines(
    record_id: str,
    kind: str,
    statement: str,
    dash: int,
    *,
    level: str | None = None,
    requirement_type: str | None = None,
    fields: Sequence[tuple[str, str]] = (),
    provenance: str | None = None,
) -> list[str]:
    """A new record in canonical block style (``kind`` written for every kind but requirements).

    Keys in the order of ``contract/edit.schema.json`` ``AddRequirement``: id, kind, level,
    requirement_type, statement, the ``fields`` (key as written, value), then
    ``provenance`` (a flow mapping, one line).
    """
    column = dash + 2
    prefix = " " * dash + "- "
    pad = " " * column
    lines = value_lines(prefix, "id", record_id, column)
    if kind in (ASSUMPTION, SOW, STANDARD):
        lines.append(f"{pad}kind: {kind}")
    if level is not None:
        lines += value_lines(pad, "level", level, column)
    if requirement_type is not None:
        lines += value_lines(pad, "requirement_type", requirement_type, column)
    lines += value_lines(pad, "statement", statement, column)
    for key, value in fields:
        lines += value_lines(pad, key, value, column)
    if provenance is not None:
        lines.append(f"{pad}provenance: {provenance}")
    return lines


def record_block_lines(
    doc: Doc, node: yaml.Node, dash: int, changes: dict[str, list[str] | None]
) -> list[str]:
    """A record written anew in block style from its node, with some keys changed.

    ``changes`` maps a key to its new lines, indented for keys at column
    ``dash + 2`` (as :func:`value_lines` writes them), or ``None`` to drop it. Keys
    not in the record are added at the end in the order given. Unchanged values
    are written on one line with :func:`~project_planner.edits._yaml.inline`.
    """
    column = dash + 2
    pad = " " * column
    body: list[str] = []
    done: set[str] = set()
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            name = str(key.value) if isinstance(key, yaml.ScalarNode) else None
            if name is not None and name in changes:
                if name in done:
                    continue
                done.add(name)
                new = changes[name]
                if new is not None:
                    body += new
                continue
            body.append(f"{pad}{inline(doc, key)}: {inline(doc, value)}")
    for name, new in changes.items():
        if name not in done and new is not None:
            body += new
    if not body:
        return [" " * dash + "-"]
    return [" " * dash + "- " + body[0][column:]] + body[1:]


def insert_record(
    records: Records,
    edits: LineEdits,
    lines: list[str],
    above: Record | None,
    below: Record | None,
    top_anchor: Callable[[], int],
    tag: Hashable,
) -> None:
    """Insert a new record's ``lines``: after ``above``, else before ``below``, else at the end.

    The new record is separated from its neighbour by a blank line when the
    neighbour is (the local style of the file).
    """
    tf = records.doc.tf
    if above is not None:
        entry = above.entry
        follows_blank = tf.is_blank(entry.last + 1)
        is_last = entry.index == len(records.part.entries) - 1
        separate = follows_blank or (is_last and tf.is_blank(entry.first - 1))
        if separate:
            edits.insert_after(entry.last, [""])
        edits.insert_after(entry.last, lines, tag)
        return
    if below is not None:
        entry = below.entry
        edits.insert_after(entry.first - 1, lines, tag)
        if tf.is_blank(entry.first - 1):
            edits.insert_after(entry.first - 1, [""])
        return
    entries = records.part.entries
    if entries:
        entry = entries[-1]
        if tf.is_blank(entry.first - 1):
            edits.insert_after(entry.last, [""])
        edits.insert_after(entry.last, lines, tag)
        return
    edits.insert_after(top_anchor(), lines, tag)


def delete_record(records: Records, edits: LineEdits, record: Record) -> None:
    """Remove a record's lines, with the blank line that separated it from the one above."""
    tf = records.doc.tf
    entry = record.entry
    first = entry.first
    after_blank_or_end = tf.is_blank(entry.last + 1) or entry.last == len(tf.lines)
    if tf.is_blank(first - 1) and after_blank_or_end and first - 1 > records.part.key_line:
        first -= 1
    edits.delete(first, entry.last)


def key_src(name: str) -> str:
    """A record key as written in block style."""
    return key_text(name, flow=False)
