"""The sprint series, tracks and backlog items of a set of plan texts, located by line.

:class:`Model` parses the plan files it is given (``plan.yaml``, ``sprints.yaml``,
``backlog.yaml``, ``wbs/*.yaml``, and the others only for their IDs) and finds every
sprint series, track and backlog item with the lines it occupies, so that an edit can
rewrite exactly those lines. Nothing here writes.

Fingerprints
------------
The fingerprint of a series, track or backlog item is that of its list entry **without**
the lines of its children (a series' ``tracks``, a backlog item's ``items``), so a change to a
child does not change its parent's fingerprint (``docs/format/reference.md`` section 10,
Fingerprints). The value is taken from the snapshot's own module,
``project_planner.snapshot._fingerprints``, so the one the snapshot sends is the one the
operations accept, whatever that module's exact rule for the children's block.
:func:`fingerprints` gives them for a set of texts.

Layouts the edit layer changes
------------------------------
Lists written one entry per line (block style), each entry a block or a flow mapping, and
empty lists (``[]``, a bare key). A *non-empty* list written in flow style
(``tracks: [{...}, {...}]``) shares its lines between its entries, so its entries cannot be
changed one at a time: their :attr:`Item.frozen` is true and the operations refuse them
(``NOT_ALLOWED``, with the way to write them).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

import yaml

from project_planner.edits._text import first_line_ending
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    get,
    is_null,
    last_line,
    pairs,
    parse_doc,
    text_value,
)
from project_planner.edits.sprints._lines import content_end, key_spans, line_of
from project_planner.planfiles.fingerprint import (
    entry_spans,
    entry_start,
    fingerprint,
    span_text,
)
from project_planner.planfiles.model import BACKLOG_FILE, PLAN_FILE, SPRINTS_FILE
from project_planner.snapshot._fingerprints import _file_prints

__all__ = [
    "DependencyEntry",
    "Item",
    "ListRef",
    "Model",
    "WbsItem",
    "fingerprints",
]

SERIES = "series"
TRACK = "track"
BACKLOG = "backlog"

WBS_DIR = "wbs"
SERIES_FILES = (PLAN_FILE, SPRINTS_FILE)
BACKLOG_FILES = (PLAN_FILE, BACKLOG_FILE)
MAX_BACKLOG_DEPTH = 3
"""Epic, feature, sub-feature."""


@dataclass(eq=False)
class ListRef:
    """A list of entries under a key: ``sprint_series``, ``backlog``, ``tracks`` or ``items``.

    Attributes:
        file: File name.
        doc: The parsed file.
        key: The key's name.
        owner: The item whose key it is (``None`` for a top-level list).
        key_node: The key's node, ``None`` when the key is not written.
        value: The key's value node (a sequence, or a null scalar), ``None`` when absent.
        key_first: Line of the key (``0`` when absent).
        key_last: Last line of content of the key's value.
        column: Column of the key (where it is, or where it would go).
        items: The located entries (mappings with an ID), in written order.
        raw: Every node of the YAML list, in written order.
        spans: ``(first, last)`` lines of every node of the list (block lists only).
    """

    file: str
    doc: Doc
    key: str
    owner: Item | None
    key_node: yaml.ScalarNode | None
    value: yaml.Node | None
    key_first: int
    key_last: int
    column: int
    items: list[Item] = field(default_factory=list)
    raw: list[yaml.Node] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)

    @property
    def present(self) -> bool:
        """True when the key is written."""
        return self.key_node is not None

    @property
    def is_flow(self) -> bool:
        """True for a list written ``[...]``, empty or not."""
        return isinstance(self.value, yaml.SequenceNode) and bool(self.value.flow_style)

    @property
    def is_block(self) -> bool:
        """True for a list written one entry per line."""
        return isinstance(self.value, yaml.SequenceNode) and not self.value.flow_style

    @property
    def has_entries(self) -> bool:
        """True when the list holds at least one entry."""
        return bool(self.raw)

    @property
    def dash(self) -> int:
        """Column of the ``-`` of the entries (where a new one would go)."""
        if self.spans:
            line = self.doc.tf.line(self.spans[0][0])
            return len(line) - len(line.lstrip(" "))
        return self.column + 2


@dataclass(eq=False)
class Item:
    """A sprint series, a track or a backlog item and the lines of its entry.

    Attributes:
        kind: ``series``, ``track`` or ``backlog``.
        id: The ID as written.
        file: File name.
        doc: The parsed file.
        node: The item's mapping.
        first: First line of the entry (the line of its ``-``).
        last: Last line of the entry, its children included.
        container: The list it is an entry of.
        level: Backlog depth (0 epic, 1 feature, 2 sub-feature); 0 for the others.
        children: Its child lists by key (``tracks`` of a series, ``items`` of a backlog item).
        frozen: True when it is an entry of a non-empty flow-style list.
    """

    kind: str
    id: str
    file: str
    doc: Doc
    node: yaml.MappingNode
    first: int
    last: int
    container: ListRef
    level: int = 0
    children: dict[str, ListRef] = field(default_factory=dict)
    frozen: bool = False

    @property
    def name(self) -> str | None:
        """The item's name as written."""
        return text_value(get(self.node, "name"))

    @property
    def parent(self) -> Item | None:
        """The item this one hangs under (a track's series, a sub-item's item)."""
        return self.container.owner

    @property
    def subitems(self) -> list[Item]:
        """The children, in written order."""
        out: list[Item] = []
        for ref in self.children.values():
            out.extend(ref.items)
        return out

    def descendants(self) -> Iterator[Item]:
        """Every item below this one, depth first."""
        for child in self.subitems:
            yield child
            yield from child.descendants()

    @property
    def own_spans(self) -> list[tuple[int, int]]:
        """The lines of the entry without its children's block.

        The block runs from the first child's first line to the last child's last line, the
        blank and comment lines between children included (the rule of the snapshot,
        ``snapshot/_fingerprints.py``); the key line (``items:``) and the keys after stay.
        """
        children = [
            item for ref in self.children.values() if ref.is_block for item in ref.items
        ]
        if not children:
            return [(self.first, self.last)]
        block_first = max(min(c.first for c in children), self.first)
        block_last = min(max(c.last for c in children), self.last)
        spans = []
        if block_first > self.first:
            spans.append((self.first, block_first - 1))
        if block_last < self.last:
            spans.append((block_last + 1, self.last))
        return spans

    @property
    def fingerprint(self) -> str:
        """The fingerprint the snapshot sends for this item (``snapshot/_fingerprints.py``)."""
        found = _file_prints(self.file, self.doc.tf.text).get(self.id)
        if found is not None:
            return found
        lines = self.doc.tf.lines  # not located by the snapshot (a flow-style list)
        return fingerprint("".join(span_text(lines, s) for s in self.own_spans))

    @property
    def text(self) -> str:
        """The entry's own lines, as shown in a conflict (``theirs``)."""
        lines = self.doc.tf.lines
        return "\n".join(line for first, last in self.own_spans for line in lines[first - 1 : last])

    def value(self, key: str) -> str | None:
        """The text of a scalar key, or ``None``."""
        return text_value(get(self.node, key))

    @property
    def level_name(self) -> str:
        """``epic``, ``feature`` or ``sub-feature`` for a backlog item."""
        return ("epic", "feature", "sub-feature")[min(self.level, 2)]


@dataclass(frozen=True)
class WbsItem:
    """A WBS item: what the sprint operations need to know of it."""

    id: str
    name: str | None
    kind: str
    file: str


@dataclass(frozen=True)
class DependencyEntry:
    """An entry of an ``after`` list: who waits for whom."""

    succ: str
    succ_name: str | None
    succ_kind: str
    pred: str
    type: str
    file: str


class Model:
    """The sprint series, tracks and backlog items of a set of plan texts."""

    def __init__(self, texts: Mapping[str, str | None], default_newline: str = "\n") -> None:
        self.texts = dict(texts)
        self.docs: dict[str, Doc] = {}
        self.unreadable: dict[str, str] = {}
        newline = default_newline
        plan_text = self.texts.get(PLAN_FILE)
        if plan_text:
            newline = first_line_ending(plan_text) or newline
        self.newline = newline
        for name, text in self.texts.items():
            if text is None or not name.endswith((".yaml", ".yml")):
                continue
            try:
                self.docs[name] = parse_doc(name, text, newline)
            except NotReadable as exc:
                self.unreadable[name] = str(exc)
        self.series_lists: list[ListRef] = []
        self.backlog_lists: list[ListRef] = []
        self.series: list[Item] = []
        self.tracks: list[Item] = []
        self.backlog: list[Item] = []
        self.by_id: dict[str, Item] = {}
        self.wbs: dict[str, WbsItem] = {}
        self.people: dict[str, str | None] = {}
        self.retired: set[str] = set()
        self.retired_plan: set[str] = set()
        self.all_ids: set[str] = set()
        self._broken: dict[str, str] = {}
        for name in self._ordered(SERIES_FILES):
            self._read_series_list(name)
        for name in self._ordered(BACKLOG_FILES):
            self._read_backlog_list(name)
        self._read_wbs()
        self._read_ids()

    # ----------------------------------------------------------------------- files

    def _ordered(self, names: tuple[str, ...]) -> list[str]:
        return [n for n in names if n in self.docs]

    def require_readable(self, *names: str) -> None:
        """Raise :class:`NotReadable` when one of ``names`` is a file that cannot be parsed."""
        for name in names:
            if name in self.unreadable:
                raise NotReadable(self.unreadable[name])
            if name in self._broken:
                raise NotReadable(self._broken[name])

    def doc(self, name: str) -> Doc:
        """The parsed file ``name``; an empty one for a file that does not exist yet."""
        doc = self.docs.get(name)
        if doc is None:
            doc = self.docs[name] = parse_doc(name, self.texts.get(name) or "", self.newline)
        return doc

    # ----------------------------------------------------------------------- series

    def _top_list(self, name: str, key: str) -> ListRef | None:
        doc = self.docs[name]
        try:
            part = doc.list_part(key)
        except NotReadable as exc:
            self._broken[name] = str(exc)
            return None
        if not part.present:
            return None
        found = doc.key(key)
        assert found is not None
        key_node, value = found
        first = part.key_line
        last = first
        if part.value is not None and not is_null(part.value):
            end = doc.next_key_line(key) - 1
            last = content_end(doc.tf, first, max(first, end))
        ref = ListRef(
            name,
            doc,
            key,
            None,
            key_node,
            value,
            first,
            last,
            int(key_node.start_mark.column),
        )
        ref.raw = [e.node for e in part.entries]
        ref.spans = [(e.first, e.last) for e in part.entries]
        return ref

    def _read_series_list(self, name: str) -> None:
        ref = self._top_list(name, "sprint_series")
        if ref is None:
            return
        self.series_lists.append(ref)
        for node, span in zip(ref.raw, ref.spans, strict=True):
            item = self._make(SERIES, ref, node, span, 0)
            if item is not None:
                self.series.append(item)
                self._read_children(item, "tracks", TRACK)

    def _read_backlog_list(self, name: str) -> None:
        ref = self._top_list(name, "backlog")
        if ref is None:
            return
        self.backlog_lists.append(ref)
        for node, span in zip(ref.raw, ref.spans, strict=True):
            item = self._make(BACKLOG, ref, node, span, 0)
            if item is not None:
                self._read_backlog_children(item)

    def _read_backlog_children(self, item: Item) -> None:
        self.backlog.append(item)
        if item.level >= MAX_BACKLOG_DEPTH - 1:
            return
        self._read_children(item, "items", BACKLOG)

    def _make(
        self, kind: str, ref: ListRef, node: yaml.Node, span: tuple[int, int], level: int
    ) -> Item | None:
        if not isinstance(node, yaml.MappingNode):
            return None
        item_id = text_value(get(node, "id"))
        if not item_id:
            return None
        item = Item(
            kind,
            item_id,
            ref.file,
            ref.doc,
            node,
            span[0],
            span[1],
            ref,
            level,
            frozen=ref.is_flow and ref.has_entries,
        )
        ref.items.append(item)
        if item_id not in self.by_id:
            self.by_id[item_id] = item
        if kind == TRACK:
            self.tracks.append(item)
        return item

    def _read_children(self, parent: Item, key: str, kind: str) -> None:
        ref = self._nested_list(parent, key)
        parent.children[key] = ref
        for node, span in zip(ref.raw, ref.spans, strict=True):
            level = parent.level + 1 if kind == BACKLOG else 0
            child = self._make(kind, ref, node, span, level)
            if child is not None and kind == BACKLOG:
                self._read_backlog_children(child)

    def _nested_list(self, parent: Item, key: str) -> ListRef:
        doc = parent.doc
        node = parent.node
        column = int(node.value[0][0].start_mark.column) if node.value else 0
        if node.flow_style:
            return ListRef(parent.file, doc, key, parent, None, None, 0, 0, column + 2)
        entries = list(pairs(node))
        for i, (name, key_node, value) in enumerate(entries):
            if name != key:
                continue
            first = line_of(key_node)
            stop = line_of(entries[i + 1][1]) if i + 1 < len(entries) else parent.last + 1
            last = first
            if not is_null(value):
                end = min(last_line(value), stop - 1)
                last = content_end(doc.tf, first, max(first, end))
            ref = ListRef(
                parent.file, doc, key, parent, key_node, value, first, last,
                int(key_node.start_mark.column),
            )  # fmt: skip
            if isinstance(value, yaml.SequenceNode):
                ref.raw = list(value.value)
                if not value.flow_style:
                    lines = doc.tf.lines
                    starts = [entry_start(lines, line_of(n)) for n in value.value]
                    ref.spans = entry_spans(lines, starts, stop)
                else:
                    ref.spans = [(first, last)] * len(value.value)
            return ref
        return ListRef(parent.file, doc, key, parent, None, None, 0, 0, column)

    # ----------------------------------------------------------------------- the rest

    def _read_wbs(self) -> None:
        for name, doc in self.docs.items():
            if name == PLAN_FILE:
                found = doc.key("wbs")
                if found is not None and isinstance(found[1], yaml.SequenceNode):
                    for node in found[1].value:
                        self._wbs_item(node, name)
                found = doc.key("people")
                if found is not None and isinstance(found[1], yaml.SequenceNode):
                    for node in found[1].value:
                        self._person(node)
            elif name.startswith(WBS_DIR + "/") and doc.root is not None:
                self._wbs_item(doc.root, name)
            elif doc.root is not None:
                found = doc.key("people")
                if found is not None and isinstance(found[1], yaml.SequenceNode):
                    for node in found[1].value:
                        self._person(node)

    def _person(self, node: yaml.Node) -> None:
        if isinstance(node, yaml.MappingNode):
            pid = text_value(get(node, "id"))
            if pid and pid not in self.people:
                self.people[pid] = text_value(get(node, "name"))

    def _wbs_item(self, node: yaml.Node, file: str) -> None:
        if not isinstance(node, yaml.MappingNode):
            return
        item_id = text_value(get(node, "id"))
        items = get(node, "items")
        kind = text_value(get(node, "type"))
        if items is not None and not is_null(items):
            kind = "group"
        elif kind not in ("group", "task", "milestone"):
            kind = "task"
        if item_id and item_id not in self.wbs:
            self.wbs[item_id] = WbsItem(item_id, text_value(get(node, "name")), kind, file)
        if isinstance(items, yaml.SequenceNode):
            for child in items.value:
                self._wbs_item(child, file)

    def _read_ids(self) -> None:
        for name, doc in self.docs.items():
            if doc.root is None:
                continue
            self._collect_ids(doc.root)
            if name in (PLAN_FILE, "register.yaml"):
                retired = doc.key("retired_ids")
                if retired is not None and isinstance(retired[1], yaml.SequenceNode):
                    for node in retired[1].value:
                        text = text_value(node)
                        if text:
                            self.retired.add(text)
                            if name == PLAN_FILE:
                                self.retired_plan.add(text)
        self.all_ids |= self.retired

    def _collect_ids(self, node: yaml.Node) -> None:
        if isinstance(node, yaml.MappingNode):
            for key_node, value in node.value:
                if isinstance(key_node, yaml.ScalarNode) and key_node.value == "id":
                    text = text_value(value)
                    if text:
                        self.all_ids.add(text)
                self._collect_ids(value)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                self._collect_ids(child)

    # ----------------------------------------------------------------------- lookups

    def find(self, kind: str, item_id: str) -> Item | None:
        """The first item of ``kind`` with this ID."""
        item = self.by_id.get(item_id)
        return item if item is not None and item.kind == kind else None

    def series_of(self, track: Item) -> Item:
        """The series a track belongs to."""
        owner = track.parent
        assert owner is not None
        return owner

    def sprint_owner(self, sprint: str) -> tuple[Item, int] | None:
        """The track and sprint number a sprint ID names (track ID, then a number from 1)."""
        best: tuple[Item, int] | None = None
        for track in self.tracks:
            rest = sprint[len(track.id) :] if sprint.startswith(track.id) else ""
            valid = rest.isdigit() and rest == str(int(rest)) and int(rest) >= 1
            # prefer the longest track ID (A1 and A: "A12" is sprint 2 of track A1)
            if valid and (best is None or len(track.id) > len(best[0].id)):
                best = (track, int(rest))
        return best

    def placements(self, series: Item) -> dict[str, list[str]]:
        """Sprint ID -> the item IDs placed in it, as written in ``series``."""
        out: dict[str, list[str]] = {}
        node = get(series.node, "placements")
        if isinstance(node, yaml.MappingNode):
            for sprint, _, value in pairs(node):
                if isinstance(value, yaml.SequenceNode):
                    out[sprint] = [t for t in (text_value(v) for v in value.value) if t]
        return out

    def dependencies(self) -> list[DependencyEntry]:
        """Every entry of every ``after`` list of the plan (WBS items and sprint series)."""
        out: list[DependencyEntry] = []
        for name, doc in self.docs.items():
            if doc.root is not None:
                self._deps(doc.root, name, out)
        return out

    def _deps(self, node: yaml.Node, file: str, out: list[DependencyEntry]) -> None:
        if isinstance(node, yaml.MappingNode):
            after = get(node, "after")
            succ = text_value(get(node, "id"))
            if succ and isinstance(after, yaml.SequenceNode):
                kind = (
                    "sprint_series"
                    if succ in self.by_id and self.by_id[succ].kind == SERIES
                    else self.wbs[succ].kind
                    if succ in self.wbs
                    else "task"
                )
                for entry in after.value:
                    pred = (
                        text_value(get(entry, "item"))
                        if isinstance(entry, yaml.MappingNode)
                        else text_value(entry)
                    )
                    dep_type = (
                        (text_value(get(entry, "type")) or "FS")
                        if isinstance(entry, yaml.MappingNode)
                        else "FS"
                    )
                    if pred:
                        out.append(
                            DependencyEntry(
                                succ, text_value(get(node, "name")), kind, pred, dep_type, file
                            )
                        )
            for _, value in node.value:
                self._deps(value, file, out)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                self._deps(child, file, out)


def fingerprints(texts: Mapping[str, str | None]) -> dict[str, str]:
    """Item ID -> fingerprint of every sprint series, track and backlog item of the texts.

    The fingerprint is that of the entry's lines without the lines of its children's
    entries. The first item with an ID counts. Items in a non-empty flow-style list share
    their lines and are left out. A file that cannot be read gives no fingerprints.
    """
    model = Model(texts)
    out: dict[str, str] = {}
    for item_id, item in model.by_id.items():
        if not item.frozen:
            out[item_id] = item.fingerprint
    return out


def key_layout(item: Item) -> dict[str, tuple[int, int, yaml.ScalarNode, yaml.Node]]:
    """Lines of each key of a block-style item (see :func:`key_spans`)."""
    return key_spans(item.doc.tf, item.node, item.last + 1)
