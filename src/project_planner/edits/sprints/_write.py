"""Writing the sprint and backlog entries: rendering values and rewriting only the lines concerned.

Everything here is a pure function of the parsed file and the change asked for. Changes are
recorded in a :class:`Session` (one :class:`~project_planner.edits._text.LineEdits` per file)
and applied once at the end, so an operation that touches several files writes all or none.

Styles
------
* A **block** entry (one key per line) is changed key by key: a key's lines are replaced,
  inserted in the order of the format reference, or deleted; every other line stays.
* A **flow** entry (``- {id: SF-A01, name: ..., estimate: 6pd}``) is one line: it is written
  again as one flow line with the changed keys and the other values as they were written.
* A new entry takes the style of its neighbours (flow if they are flow, else block).
* Text is plain where it reads back as the same text, else double-quoted on one line; text
  with line breaks is a literal block in block style (``edits._yaml``).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._provenance import flow_text
from project_planner.edits._text import LineEdits
from project_planner.edits._yaml import (
    Doc,
    block_value_lines,
    flow_mapping,
    get,
    inline,
    is_null,
    key_text,
    pairs,
    quoted,
    scalar,
    text_value,
)
from project_planner.edits.sprints._lines import (
    content_end,
    indent_of,
    key_column,
    key_spans,
    line_of,
    value_end,
)
from project_planner.edits.sprints._model import Item, ListRef, Model
from project_planner.planfiles.fingerprint import entry_spans, entry_start
from project_planner.planfiles.model import PLAN_FILE

__all__ = [
    "BACKLOG_ORDER",
    "SERIES_ORDER",
    "TRACK_ORDER",
    "Lines",
    "Members",
    "Raw",
    "Ref",
    "Session",
    "Target",
    "Txt",
    "Unwritable",
    "add_entry",
    "delete_entry",
    "retire_ids",
]

SERIES_ORDER = (
    "id",
    "name",
    "description",
    "parent",
    "sprint_length",
    "start",
    "after",
    "focus_factor",
    "tracks",
    "placements",
    "provenance",
)
TRACK_ORDER = ("id", "name", "description", "members", "provenance")
BACKLOG_ORDER = ("id", "name", "description", "estimate", "track", "items", "provenance")
WBS_ORDER = (
    "id",
    "name",
    "type",
    "description",
    "objective",
    "duration",
    "effort",
    "after",
    "people",
    "needs",
    "structure",
    "items",
    "provenance",
)


class Unwritable(Exception):
    """The entry is written in a form this layer does not change (``NOT_ALLOWED``)."""


# ----------------------------------------------------------------------------- values


@dataclass(frozen=True)
class Txt:
    """Free text (a name or description)."""

    text: str


@dataclass(frozen=True)
class Raw:
    """An already valid plain YAML token (a number, a date, ``[]``)."""

    text: str


@dataclass(frozen=True)
class Ref:
    """A short text that must read back as text (an ID, ``2w``, ``16pd``)."""

    text: str


@dataclass(frozen=True)
class Members:
    """A track's team: ``(person, percent as written or None)``."""

    people: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True)
class Lines:
    """A whole key already written as block lines (key line included, at column 0)."""

    lines: tuple[str, ...]


Value = Txt | Raw | Ref | Members | Lines


def _member_text(person: str, percent: str | None) -> str:
    items = [("person", scalar(person, flow=True))]
    if percent is not None:
        items.append(("percent", percent))
    return flow_mapping(items)


def flow_value(value: Value) -> str:
    """``value`` as a value inside a flow mapping."""
    if isinstance(value, Txt):
        return scalar(value.text, flow=True)
    if isinstance(value, Raw):
        return value.text
    if isinstance(value, Ref):
        return scalar(value.text, flow=True)
    if isinstance(value, Members):
        return "[" + ", ".join(_member_text(p, pc) for p, pc in value.people) + "]"
    raise TypeError("a block-only value cannot be written in a flow mapping")  # pragma: no cover


def block_lines(key: str, value: Value, column: int) -> list[str]:
    """``key: value`` as lines of a block mapping whose keys are at ``column``."""
    pad = " " * column
    if isinstance(value, Txt):
        return block_value_lines(key, value.text, column)
    if isinstance(value, Raw):
        return [f"{pad}{key}: {value.text}"]
    if isinstance(value, Ref):
        return [f"{pad}{key}: {scalar(value.text, flow=False)}"]
    if isinstance(value, Members):
        if not value.people:
            return [f"{pad}{key}: []"]
        return [f"{pad}{key}:"] + [f"{pad}  - {_member_text(p, pc)}" for p, pc in value.people]
    if isinstance(value, Lines):
        return [pad + line for line in value.lines]
    raise TypeError(type(value).__name__)  # pragma: no cover


def provenance_lines(entries: Mapping[str, Mapping[str, Any]], column: int) -> list[str]:
    """A ``provenance`` key at ``column``, one entry per line."""
    pad = " " * column
    return [f"{pad}provenance:"] + [
        f"{pad}  {key_text(k, flow=False)}: {flow_text(e)}" for k, e in entries.items()
    ]


def flow_provenance(entries: Mapping[str, Mapping[str, Any]]) -> str:
    """``{key: {kind: ..., ...}}`` on one line."""
    return flow_mapping([(key_text(k, flow=True), flow_text(e)) for k, e in entries.items()])


def render_entry(
    fields: Sequence[tuple[str, Value]],
    prov: Mapping[str, Mapping[str, Any]],
    dash: int,
    *,
    flow: bool,
) -> list[str]:
    """A new list entry: ``- id: X`` and a key per line, or ``- {id: X, ...}`` on one line."""
    pad = " " * dash
    if flow:
        parts = [(k, flow_value(v)) for k, v in fields]
        if prov:
            parts.append(("provenance", flow_provenance(prov)))
        return [pad + "- " + flow_mapping(parts)]
    column = dash + 2
    lines: list[str] = []
    for key, value in fields:
        lines += block_lines(key, value, column)
    if prov:
        lines += provenance_lines(prov, column)
    lines[0] = pad + "- " + lines[0].lstrip(" ")
    return lines


# ----------------------------------------------------------------------------- targets


@dataclass(eq=False)
class Target:
    """A mapping entry of a list, to change: a located item or any other entry (a WBS item)."""

    doc: Doc
    node: yaml.MappingNode
    first: int
    last: int
    order: tuple[str, ...]
    file: str = ""


def target_of(item: Item) -> Target:
    """The entry of a located series, track or backlog item."""
    order = {"series": SERIES_ORDER, "track": TRACK_ORDER}.get(item.kind, BACKLOG_ORDER)
    return Target(item.doc, item.node, item.first, item.last, order, item.file)


@dataclass
class _Change:
    target: Target
    keys: dict[str, Value | None] = field(default_factory=dict)
    prov: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    drop_after: frozenset[str] = frozenset()


class Session:
    """The edits of one operation: one :class:`LineEdits` per file, and what is pending."""

    def __init__(self, model: Model, *, by: str, today: dt.date) -> None:
        self.model = model
        self.by = by
        self.today = today
        self._edits: dict[str, LineEdits] = {}
        self._changes: dict[int, _Change] = {}
        self._deferred: list[Callable[[], None]] = []

    def edits(self, file: str) -> LineEdits:
        """The line edits of ``file``."""
        edits = self._edits.get(file)
        if edits is None:
            edits = self._edits[file] = LineEdits(self.model.doc(file).tf)
        return edits

    # ------------------------------------------------------------- item changes

    def change(self, target: Target | Item) -> _Change:
        """The pending change of one entry (created on first use)."""
        if isinstance(target, Item):
            target = target_of(target)
        key = id(target.node)
        pending = self._changes.get(key)
        if pending is None:
            pending = self._changes[key] = _Change(target)
        return pending

    def set_key(self, target: Target | Item, key: str, value: Value | None) -> None:
        """Set a key of an entry (``None`` removes it)."""
        self.change(target).keys[key] = value

    def set_prov(self, target: Target | Item, key: str, entry: dict[str, Any] | None) -> None:
        """Set (or, with ``None``, remove) the provenance entry of ``key``."""
        self.change(target).prov[key] = entry

    def drop_dependencies(self, target: Target, ids: frozenset[str]) -> None:
        """Remove the entries of the ``after`` list of ``target`` that name one of ``ids``."""
        pending = self.change(target)
        pending.drop_after = pending.drop_after | ids

    def defer(self, action: Callable[[], None]) -> None:
        """Run ``action`` when the pending changes are applied (after the keys)."""
        self._deferred.append(action)

    def flush(self) -> dict[str, str]:
        """Apply every pending change; the new text of each file that changed."""
        for pending in list(self._changes.values()):
            _apply_change(self, pending)
        self._changes = {}
        for action in self._deferred:
            action()
        self._deferred = []
        out: dict[str, str] = {}
        for file, edits in self._edits.items():
            if edits.empty:
                continue
            new, _ = edits.apply()
            old = self.model.doc(file).tf
            if new.text != old.text:
                out[file] = new.text
        return out


# ----------------------------------------------------------------------------- applying a change


def _rank(order: tuple[str, ...], key: str) -> int:
    return order.index(key) if key in order else len(order)


def _dash_prefix(text: str) -> str:
    """The part of the line before the entry's first key (``  - `` or the indent)."""
    stripped = text.lstrip(" ")
    if stripped.startswith("- "):
        return text[: len(text) - len(stripped)] + "- "
    return text[: len(text) - len(stripped)]


def _apply_change(session: Session, pending: _Change) -> None:
    target = pending.target
    if target.node.flow_style:
        _apply_flow(session, pending)
    else:
        _apply_block(session, pending)


def _apply_flow(session: Session, pending: _Change) -> None:
    target = pending.target
    doc = target.doc
    items: list[tuple[str, str]] = []
    seen: set[str] = set()
    prov_done = False
    if pending.drop_after:
        after = get(target.node, "after")
        if after is not None and not _kept_dependencies(doc, after, pending.drop_after):
            pending.prov.setdefault("after", None)
    for name, knode, value in pairs(target.node):
        seen.add(name)
        if name == "provenance":
            merged = _merged_provenance(doc, value, pending.prov)
            prov_done = True
            if merged:
                items.append((inline(doc, knode), merged))
            continue
        if name == "after" and pending.drop_after:
            kept = _kept_dependencies(doc, value, pending.drop_after)
            if kept:
                items.append((inline(doc, knode), "[" + ", ".join(kept) + "]"))
            continue
        if name in pending.keys:
            new = pending.keys[name]
            if new is not None:
                items.append((inline(doc, knode), flow_value(new)))
            continue
        items.append((inline(doc, knode), inline(doc, value)))
    # new keys, in the order of the format
    for key in sorted(
        (k for k in pending.keys if k not in seen), key=lambda k: _rank(pending.target.order, k)
    ):
        value = pending.keys[key]
        if value is None:
            continue
        position = _flow_position(items, pending.target.order, key)
        items.insert(position, (key, flow_value(value)))
    if not prov_done:
        merged = _merged_provenance(doc, None, pending.prov)
        if merged:
            items.append(("provenance", merged))
    prefix = _dash_prefix(doc.tf.line(target.first))
    session.edits(target.file).replace(target.first, target.last, [prefix + flow_mapping(items)])


def _flow_position(items: list[tuple[str, str]], order: tuple[str, ...], key: str) -> int:
    rank = _rank(order, key)
    position = 0
    for i, (name, _) in enumerate(items):
        if _rank(order, name) < rank:
            position = i + 1
    return position


def _kept_dependencies(doc: Doc, value: yaml.Node, drop: frozenset[str]) -> list[str]:
    kept: list[str] = []
    if isinstance(value, yaml.SequenceNode):
        for entry in value.value:
            pred = (
                text_value(get(entry, "item"))
                if isinstance(entry, yaml.MappingNode)
                else text_value(entry)
            )
            if pred not in drop:
                kept.append(inline(doc, entry))
    return kept


def _merged_provenance(
    doc: Doc, existing: yaml.Node | None, ops: Mapping[str, dict[str, Any] | None]
) -> str | None:
    """The ``provenance`` value as a flow mapping after ``ops``, or ``None`` when empty."""
    items: list[tuple[str, str]] = []
    done: set[str] = set()
    if isinstance(existing, yaml.MappingNode):
        for name, knode, value in pairs(existing):
            if name in ops:
                done.add(name)
                entry = ops[name]
                if entry is not None:
                    items.append((inline(doc, knode), flow_text(entry)))
                continue
            items.append((inline(doc, knode), inline(doc, value)))
    for name, entry in ops.items():
        if name not in done and entry is not None:
            items.append((key_text(name, flow=True), flow_text(entry)))
    return flow_mapping(items) if items else None


def _apply_block(session: Session, pending: _Change) -> None:
    target = pending.target
    doc = target.doc
    tf = doc.tf
    edits = session.edits(target.file)
    spans = key_spans(tf, target.node, target.last + 1)
    column = key_column(target.node, indent_of(tf.line(target.first)) + 2)
    new_keys = sorted(
        (k for k, v in pending.keys.items() if k not in spans and v is not None),
        key=lambda k: _rank(target.order, k),
    )
    for key, value in pending.keys.items():
        if key not in spans:
            continue
        first, last, _, _ = spans[key]
        if value is None:
            if tf.line(first).lstrip(" ").startswith("- "):
                raise Unwritable(
                    f"{key} is the first key of the entry; write the id first to change it here"
                )
            edits.delete(first, last)
            continue
        new = block_lines(key, value, column)
        prefix = _dash_prefix(tf.line(first))
        if prefix.endswith("- "):
            new[0] = prefix + new[0].lstrip(" ")
        edits.replace(first, last, new)
    for key in new_keys:
        value = pending.keys[key]
        assert value is not None
        anchor = _anchor_line(target, spans, key)
        edits.insert_after(anchor, block_lines(key, value, column))
    if pending.drop_after and "after" in spans:
        _drop_after_block(session, pending, spans["after"])
    if pending.prov:
        _apply_provenance_block(session, pending, spans, column)


def _anchor_line(target: Target, spans: Mapping[str, tuple[int, int, Any, Any]], key: str) -> int:
    rank = _rank(target.order, key)
    best: tuple[int, int] | None = None
    for name, (_, last, _, _) in spans.items():
        if _rank(target.order, name) < rank and (best is None or last >= best[1]):
            best = (_rank(target.order, name), last)
    if best is not None:
        return best[1]
    first_key = next(iter(spans.values()))
    return first_key[1]


def _drop_after_block(
    session: Session, pending: _Change, span: tuple[int, int, yaml.ScalarNode, yaml.Node]
) -> None:
    target = pending.target
    doc = target.doc
    tf = doc.tf
    edits = session.edits(target.file)
    first, last, _, value = span
    if not isinstance(value, yaml.SequenceNode):
        return
    drop = pending.drop_after
    flags = []
    for entry in value.value:
        pred = (
            text_value(get(entry, "item"))
            if isinstance(entry, yaml.MappingNode)
            else text_value(entry)
        )
        flags.append(pred in drop)
    if not any(flags):
        return
    if all(flags):
        edits.delete(first, last)
        pending.prov.setdefault("after", None)
        return
    if value.flow_style:
        kept = [inline(doc, e) for e, gone in zip(value.value, flags, strict=True) if not gone]
        line = tf.line(first)
        head = line[: line.index(":", int(span[2].end_mark.column)) + 1]
        edits.replace(first, last, [f"{head} [{', '.join(kept)}]"])
        return
    starts = [entry_start(tf.lines, line_of(e)) for e in value.value]
    spans = entry_spans(tf.lines, starts, last + 1)
    for (a, b), gone in zip(spans, flags, strict=True):
        if gone:
            edits.delete(a, b)


def _apply_provenance_block(
    session: Session,
    pending: _Change,
    spans: Mapping[str, tuple[int, int, yaml.ScalarNode, yaml.Node]],
    column: int,
) -> None:
    target = pending.target
    doc = target.doc
    tf = doc.tf
    edits = session.edits(target.file)
    ops = pending.prov
    if "provenance" not in spans:
        entries = {k: e for k, e in ops.items() if e is not None}
        if entries:
            anchor = _anchor_line(target, spans, "provenance")
            edits.insert_after(anchor, provenance_lines(entries, column))
        return
    first, last, _, value = spans["provenance"]
    if not isinstance(value, yaml.MappingNode) or value.flow_style:
        merged = _merged_provenance(doc, value, ops)
        if merged is None:
            edits.delete(first, last)
        else:
            line = tf.line(first)
            edits.replace(first, last, [f"{' ' * indent_of(line)}provenance: {merged}"])
        return
    inner = key_spans(tf, value, last + 1)
    inner_column = key_column(value, column + 2)
    remaining = [n for n in inner if not (n in ops and ops[n] is None)]
    adding = [k for k, e in ops.items() if e is not None and k not in inner]
    if not remaining and not adding:
        edits.delete(first, last)
        return
    for name, entry in ops.items():
        if name in inner:
            a, b, _, _ = inner[name]
            if entry is None:
                edits.delete(a, b)
            else:
                edits.replace(
                    a, b, [f"{' ' * inner_column}{key_text(name, flow=False)}: {flow_text(entry)}"]
                )
    if adding:
        end = max(b for _, b, _, _ in inner.values())
        edits.insert_after(
            end,
            [
                f"{' ' * inner_column}{key_text(k, flow=False)}: {flow_text(ops[k])}"  # type: ignore[arg-type]
                for k in adding
            ],
        )


# ----------------------------------------------------------------------------- lists


def _empty_key_line(doc: Doc, ref: ListRef) -> str:
    """The key line of a list with its value replaced by ``[]`` (a comment is kept)."""
    assert ref.key_node is not None
    text = doc.tf.line(ref.key_first)
    colon = text.index(":", int(ref.key_node.end_mark.column))
    rest = text[colon + 1 :]
    comment = "  " + rest.strip() if rest.strip().startswith("#") else ""
    return text[: colon + 1] + " []" + comment


def _bare_key_line(doc: Doc, ref: ListRef) -> str:
    """The key line of a list with nothing after the colon (a comment is kept)."""
    assert ref.key_node is not None
    text = doc.tf.line(ref.key_first)
    colon = text.index(":", int(ref.key_node.end_mark.column))
    rest = text[colon + 1 :]
    comment = "  " + rest.strip() if rest.strip().startswith("#") else ""
    return text[: colon + 1] + comment


def entries_flow(ref: ListRef) -> bool:
    """True when the entries of ``ref`` are written as one-line flow mappings."""
    items = [i for i in ref.items if not i.frozen]
    return bool(items) and all(i.node.flow_style for i in items)


def add_entry(
    session: Session,
    ref: ListRef,
    fields: Sequence[tuple[str, Value]],
    prov: Mapping[str, Mapping[str, Any]],
    *,
    after: Item | None | str = "last",
    flow: bool | None = None,
) -> int:
    """Write a new entry into the list ``ref``; returns the line it goes after.

    Args:
        after: A sibling of ``ref`` to go after, ``None`` for first, ``"last"`` for last.
        flow: Write the entry as one flow line; by default as its neighbours are.
    """
    doc = ref.doc
    if ref.is_flow and ref.has_entries:
        raise Unwritable(
            f"the {ref.key} list is written on one line ([...]); write one entry per line "
            "to change it here"
        )
    if flow is None:
        flow = entries_flow(ref)
    edits = session.edits(ref.file)
    if ref.key_node is None:
        raise AssertionError("the list must exist; use ensure_list")  # pragma: no cover
    if not ref.has_entries:
        dash = ref.column + 2
        lines = render_entry(fields, prov, dash, flow=flow)
        edits.replace(ref.key_first, ref.key_last, [_bare_key_line(doc, ref), *lines])
        return ref.key_first
    dash = ref.dash
    lines = render_entry(fields, prov, dash, flow=flow)
    if after is None:
        anchor = ref.key_first
    elif isinstance(after, Item):
        anchor = after.last
    else:
        anchor = ref.spans[-1][1]
    edits.insert_after(anchor, lines)
    return anchor


def delete_entry(session: Session, item: Item) -> None:
    """Remove the lines of an entry (children included); an emptied list becomes ``key: []``."""
    ref = item.container
    doc = ref.doc
    if item.frozen:
        raise Unwritable(
            f"{item.id} is in a list written on one line ([...]); write one entry per line "
            "to change it here"
        )
    edits = session.edits(ref.file)
    first, last = item.first, item.last
    entries = list(zip(ref.raw, ref.spans, strict=True))
    position = next(i for i, (n, _) in enumerate(entries) if n is item.node)
    tf = doc.tf
    if len(entries) == 1:
        edits.replace(ref.key_first, ref.key_first, [_empty_key_line(doc, ref)])
        edits.delete(first, last)
        return
    if position > 0:
        while first - 1 > entries[position - 1][1][1] and tf.is_blank(first - 1):
            first -= 1
    else:
        nxt = entries[1][1][0]
        while last + 1 < nxt and tf.is_blank(last + 1):
            last += 1
    edits.delete(first, last)


def retire_ids(session: Session, ids: Sequence[str]) -> None:
    """Add IDs to ``retired_ids`` of ``plan.yaml`` (once each), written on one line."""
    model = session.model
    new = [i for i in dict.fromkeys(ids) if i not in model.retired_plan]
    if not new:
        return
    doc = model.doc(PLAN_FILE)
    edits = session.edits(PLAN_FILE)
    found = doc.key("retired_ids")
    if found is None:
        count = len(doc.tf.lines)
        end = content_end(doc.tf, 1, count) if count else 0
        text = f"retired_ids: [{', '.join(scalar(i, flow=True) for i in new)}]"
        edits.insert_after(end, ["", text] if count else [text])
        return
    key_node, value = found
    first = line_of(key_node)
    if isinstance(value, yaml.SequenceNode) and value.flow_style:
        existing = [inline(doc, n) for n in value.value]
        last = value_end(doc.tf, first, value, doc.next_key_line("retired_ids"))
        line = doc.tf.line(first)
        comment = ""
        if first == last:
            colon = line.index(":", int(key_node.end_mark.column))
            close = line.rfind("]")
            tail = line[close + 1 :] if close > colon else ""
            comment = tail
        head = " " * indent_of(line) + "retired_ids"
        body = ", ".join([*existing, *(scalar(i, flow=True) for i in new)])
        edits.replace(first, last, [f"{head}: [{body}]{comment}"])
        return
    if isinstance(value, yaml.SequenceNode):
        last = value_end(doc.tf, first, value, doc.next_key_line("retired_ids"))
        column = indent_of(doc.tf.line(line_of(value.value[0]))) if value.value else 2
        lines = [" " * column + "- " + scalar(i, flow=False) for i in new]
        edits.insert_after(last, lines)
        return
    last = (
        value_end(doc.tf, first, value, doc.next_key_line("retired_ids"))
        if not is_null(value)
        else first
    )
    text = f"retired_ids: [{', '.join(scalar(i, flow=True) for i in new)}]"
    edits.replace(first, last, [text])


__all__ += ["flow_provenance", "provenance_lines", "quoted", "render_entry", "target_of"]
