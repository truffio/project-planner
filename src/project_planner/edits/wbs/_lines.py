"""Line-level writing of WBS items (M03, #325): keys, provenance entries, list entries.

Everything here records edits in :class:`~project_planner.edits._text.LineEdits` addressed by
the original line numbers of one file, so that untouched lines stay byte for byte as they were.
An item written in block style changes key by key; an item written as one flow mapping
(``- {id: T-1, name: ..., effort: 5d}``) is written again on its line(s) with its other values
as written (:func:`~project_planner.edits._yaml.inline`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import yaml

from project_planner.edits._text import LineEdits, TextFile
from project_planner.edits._yaml import (
    Doc,
    block_value_lines,
    flow_mapping,
    inline,
    is_null,
    key_text,
    last_line,
    scalar,
)
from project_planner.edits.wbs._index import WBS_KEY_ORDER, Node, line_of


class CannotWrite(Exception):
    """The item is written in a form that cannot be changed line by line (``NOT_ALLOWED``)."""


@dataclass
class KeySpan:
    """The lines of one key of a block mapping: ``first`` (the key's line) to ``last``."""

    name: str
    key: yaml.ScalarNode
    value: yaml.Node
    first: int
    last: int
    column: int


def _trim(tf: TextFile, first: int, last: int, column: int) -> int:
    while last > first:
        line = tf.line(last)
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if stripped and not (stripped.startswith("#") and indent <= column):
            break
        last -= 1
    return last


def key_spans(tf: TextFile, node: yaml.MappingNode, last: int) -> list[KeySpan]:
    """The key spans of a block mapping whose lines end on ``last``, in written order."""
    items = node.value
    out: list[KeySpan] = []
    for i, (key, value) in enumerate(items):
        if not isinstance(key, yaml.ScalarNode):
            raise CannotWrite("a key that is not text")
        first = line_of(key)
        stop = line_of(items[i + 1][0]) if i + 1 < len(items) else last + 1
        column = int(key.start_mark.column)
        end = _trim(tf, first, stop - 1, column)
        one_piece = (isinstance(value, yaml.ScalarNode) and value.style not in ("|", ">")) or (
            isinstance(value, yaml.CollectionNode) and value.flow_style
        )
        if one_piece:
            end = max(end, last_line(value))
        out.append(KeySpan(str(key.value), key, value, first, min(end, stop - 1), column))
    return out


def rank(name: str) -> int:
    """Position of a key in the canonical order; other keys come after all of them."""
    return WBS_KEY_ORDER.index(name) if name in WBS_KEY_ORDER else len(WBS_KEY_ORDER)


def anchor_for(spans: list[KeySpan], name: str) -> KeySpan:
    """The key a new key ``name`` is written after: the last one written before it in the
    canonical order (``items`` aside, so a group's keys stay above its children)."""
    before = [s for s in spans if s.name != "items" and rank(s.name) < rank(name)]
    if before:
        return before[-1]
    others = [s for s in spans if s.name != "items"]
    return (others or spans)[0]


def tail_after(tf: TextFile, node: yaml.Node) -> str:
    """What follows ``node`` on its last line (a comment), or ``""``."""
    end = node.end_mark
    line = int(end.line) + 1
    if int(end.column) == 0 and int(end.line) > int(node.start_mark.line):
        return ""
    return tf.line(line)[int(end.column) :].rstrip()


# ----------------------------------------------------------------------------- one item


@dataclass
class ItemWrite:
    """The changes of one item's own keys, written by :meth:`apply`.

    Attributes:
        item: The item (WBS item or sprint series).
        keys: Key -> its new value: rendered lines for a block item (``key: value`` at the
            item's key column, from :meth:`text` or :meth:`raw`), or ``None`` to remove it.
        flow: Key -> the new value in flow style (``5d``, ``[T-1, T-2]``), for an item
            written as one flow mapping; ``None`` removes the key.
        provenance: Key -> the provenance entry's flow text, or ``None`` to remove it.
    """

    item: Node
    doc: Doc
    keys: dict[str, list[str] | None] = field(default_factory=dict)
    flow: dict[str, str | None] = field(default_factory=dict)
    provenance: dict[str, str | None] = field(default_factory=dict)

    @property
    def column(self) -> int:
        return self.item.key_column

    def text(self, key: str, value: str | None) -> None:
        """Set ``key`` to the text ``value`` (``None`` removes it)."""
        if value is None:
            self.keys[key] = None
            self.flow[key] = None
            return
        self.keys[key] = block_value_lines(key, value, self.column)
        self.flow[key] = scalar(value, flow=True)

    def raw(self, key: str, block: list[str] | None, flow: str | None) -> None:
        """Set ``key`` to already rendered values: ``block`` lines at the key column (without
        the indentation) for a block item, ``flow`` for a flow item."""
        if block is None or flow is None:
            self.keys[key] = None
            self.flow[key] = None
            return
        pad = " " * self.column
        self.keys[key] = [pad + line if line else line for line in block]
        self.flow[key] = flow

    def apply(self, edits: LineEdits) -> None:
        """Record the edits (raises :class:`CannotWrite` for a form it cannot change)."""
        if not (self.keys or self.flow or self.provenance):
            return
        if self.item.inline:
            raise CannotWrite("it is written inside a list on one line")
        if self.item.flow:
            self._apply_flow(edits)
        else:
            self._apply_block(edits)

    # ------------------------------------------------------------------ block style

    def _apply_block(self, edits: LineEdits) -> None:
        tf = self.doc.tf
        node = self.item.node
        spans = key_spans(tf, node, self.item.last)
        by_name = {s.name: s for s in spans}
        prov_span = by_name.get("provenance")
        prov_changes = dict(self.provenance)
        new_keys: list[tuple[str, list[str]]] = []
        for name, lines in self.keys.items():
            span = by_name.get(name)
            if span is None:
                if lines is not None:
                    new_keys.append((name, lines))
                continue
            prefix = tf.line(span.first)[: span.column]
            if prefix.strip():
                # the item's first key, on the line of its "-"
                if lines is None:
                    raise CannotWrite(f"its key {name} is on the line of its '-'")
                lines = [prefix + lines[0][span.column :], *lines[1:]]
            edits.replace(span.first, span.last, lines or [])
        if prov_changes:
            prov_lines = self._provenance_block(edits, prov_span)
            if prov_lines is not None:
                new_keys.append(("provenance", prov_lines))
        new_keys.sort(key=lambda kv: rank(kv[0]))
        for name, lines in new_keys:
            anchor = anchor_for(spans, name)
            edits.insert_after(anchor.last, lines)

    def _provenance_block(self, edits: LineEdits, span: KeySpan | None) -> list[str] | None:
        """Write the provenance changes; return the lines of a new ``provenance`` key."""
        tf = self.doc.tf
        changes = self.provenance
        pad = " " * self.column
        sub = self.column + 2
        if span is None or is_null(span.value):
            entries = [(k, v) for k, v in changes.items() if v is not None]
            if not entries:
                return None
            lines = [f"{pad}provenance:"] + [
                f"{' ' * sub}{key_text(k, False)}: {v}" for k, v in entries
            ]
            if span is not None:  # "provenance:" with nothing
                edits.replace(span.first, span.last, lines)
                return None
            return lines
        value = span.value
        if not isinstance(value, yaml.MappingNode):
            raise CannotWrite("its provenance is not a mapping")
        if value.flow_style:
            pairs: list[tuple[str, str]] = []
            done: set[str] = set()
            for k, v in value.value:
                name = str(k.value)
                if name in changes:
                    done.add(name)
                    if changes[name] is not None:
                        pairs.append((inline(self.doc, k), str(changes[name])))
                    continue
                pairs.append((inline(self.doc, k), inline(self.doc, v)))
            for name, text in changes.items():
                if name not in done and text is not None:
                    pairs.append((key_text(name, True), text))
            if not pairs:
                edits.delete(span.first, span.last)
                return None
            prefix = tf.line(span.first)[: span.column]
            tail = tail_after(tf, value)
            edits.replace(
                span.first, span.last, [f"{prefix}provenance: {flow_mapping(pairs)}{tail}"]
            )
            return None
        subs = key_spans(tf, value, span.last)
        names = {s.name for s in subs}
        kept = [s for s in subs if not (s.name in changes and changes[s.name] is None)]
        added = [k for k, v in changes.items() if v is not None and k not in names]
        if not kept and not added:
            edits.delete(span.first, span.last)
            return None
        column = subs[0].column if subs else sub
        for s in subs:
            if s.name not in changes:
                continue
            text = changes[s.name]
            if text is None:
                edits.delete(s.first, s.last)
            else:
                edits.replace(
                    s.first, s.last, [f"{' ' * s.column}{key_text(s.name, False)}: {text}"]
                )
        if added:
            last = subs[-1].last if subs else span.first
            edits.insert_after(
                last, [f"{' ' * column}{key_text(k, False)}: {changes[k]}" for k in added]
            )
        return None

    # ------------------------------------------------------------------ flow style

    def _apply_flow(self, edits: LineEdits) -> None:
        tf = self.doc.tf
        node = self.item.node
        pairs: list[tuple[str, str]] = []
        names: list[str] = []
        done: set[str] = set()
        prov_node: yaml.Node | None = None
        for k, v in node.value:
            name = str(k.value)
            if name == "provenance":
                prov_node = v
                continue
            if name in self.flow:
                done.add(name)
                if self.flow[name] is not None:
                    pairs.append((inline(self.doc, k), str(self.flow[name])))
                    names.append(name)
                continue
            pairs.append((inline(self.doc, k), inline(self.doc, v)))
            names.append(name)
        for name, text in self.flow.items():
            if name in done or text is None:
                continue
            at = len(names)
            for i, existing in enumerate(names):
                if existing != "items" and rank(existing) > rank(name):
                    at = i
                    break
            pairs.insert(at, (key_text(name, True), text))
            names.insert(at, name)
        prov: list[tuple[str, str]] = []
        done_prov: set[str] = set()
        if isinstance(prov_node, yaml.MappingNode):
            for k, v in prov_node.value:
                name = str(k.value)
                if name in self.provenance:
                    done_prov.add(name)
                    if self.provenance[name] is not None:
                        prov.append((inline(self.doc, k), str(self.provenance[name])))
                    continue
                prov.append((inline(self.doc, k), inline(self.doc, v)))
        elif prov_node is not None and not is_null(prov_node):
            raise CannotWrite("its provenance is not a mapping")
        for name, text in self.provenance.items():
            if name not in done_prov and text is not None:
                prov.append((key_text(name, True), text))
        if prov:
            pairs.append(("provenance", flow_mapping(prov)))
        first, last = self.item.first, self.item.last
        start = tf.line(first)[: int(node.start_mark.column)] if line_of(node) == first else None
        if start is None:
            raise CannotWrite("it is written over several lines")
        tail = tail_after(tf, node)
        edits.replace(first, last, [f"{start}{flow_mapping(pairs)}{tail}"])


# ----------------------------------------------------------------------------- moving lines


def reindent(lines: list[str], delta: int) -> list[str]:
    """Lines shifted by ``delta`` columns (empty lines stay empty)."""
    if delta == 0:
        return list(lines)
    out: list[str] = []
    for line in lines:
        if not line:
            out.append(line)
        elif delta > 0:
            out.append(" " * delta + line)
        else:
            spaces = len(line) - len(line.lstrip(" "))
            out.append(line[min(spaces, -delta) :])
    return out


def entry_lines(tf: TextFile, item: Node) -> list[str]:
    """An item's lines as a list entry with its ``-`` at column 0."""
    lines = [tf.line(n) for n in range(item.first, item.last + 1)]
    if item.dash is not None:
        return reindent(lines, -item.dash)
    return root_to_entry(lines, item)


_DOC_MARKS = ("---", "...")


def root_to_entry(lines: list[str], item: Node) -> list[str]:
    """The lines of a ``wbs/`` file (its item) as a list entry with its ``-`` at column 0.

    Document markers and directives are dropped, so are the blank lines around the content;
    comment lines above the first key stay above the ``-``.
    """
    body = [
        line
        for line in lines
        if not (line.rstrip() in _DOC_MARKS or line.startswith("%") or line.startswith("--- "))
    ]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    head: list[str] = []
    while body and body[0].lstrip().startswith("#"):
        head.append(body.pop(0).lstrip(" "))
    if not body:
        raise CannotWrite("its file holds nothing but comments")
    rest = reindent(body, 2)
    rest[0] = "- " + rest[0][2:]
    return head + rest


def entry_to_root(lines: list[str]) -> list[str]:
    """A list entry (``-`` at column 0) as the lines of a ``wbs/`` file."""
    first = lines[0]
    rest = first[1:]
    if not rest.strip():
        body = lines[1:]
        while body and not body[0].strip():
            body.pop(0)
        column = min(
            (
                len(b) - len(b.lstrip(" "))
                for b in body
                if b.strip() and not b.lstrip().startswith("#")
            ),
            default=2,
        )
        return reindent(body, -column)
    column = 1 + len(rest) - len(rest.lstrip(" "))
    return [first[column:], *reindent(lines[1:], -column)]


def flow_root_lines(doc: Doc, node: yaml.MappingNode) -> list[str]:
    """A flow mapping item written as the block lines of a ``wbs/`` file."""
    return [f"{inline(doc, k)}: {inline(doc, v)}" for k, v in node.value]
