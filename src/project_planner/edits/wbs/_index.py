"""The plan files as the WBS operations read them (M03, #325).

:class:`Index` parses every plan file it is given and locates, as the loader reads
them, the WBS items (groups, tasks, milestones), the sprint series and their tracks,
the deliverables and the backlog items: each is a :class:`Node` with its file, its
lines and its fingerprint. It also holds the dependencies (``after`` entries), the
registry of IDs (the first item that claims an ID in reading order, as the loader
keeps it), every ID written anywhere (for new IDs) and ``retired_ids`` of
``plan.yaml``.

Lines and fingerprints (``docs/format/reference.md``, Fingerprints): an item's lines
are its list entry (the ``-`` line to its last line of content,
:func:`project_planner.planfiles.fingerprint.entry_span`), or for the item of a
``wbs/`` file the whole file; its **own lines** leave out its children's block: from
the first child's first line to the last child's last line (entries of ``items``; for
a series of ``tracks``), blank and comment lines between them included. Fingerprints
are those of the snapshot (:mod:`project_planner.snapshot._fingerprints`, M08), which
this module reuses so that an edit accepts exactly what the snapshot sent. Entries of
a list written in flow style (``items: [{...}]``) share lines with their parent and
have no fingerprint.

Pure functions only: no file access.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from project_planner.edits._text import TextFile
from project_planner.edits._yaml import ID_PATTERN, Doc, NotReadable, get, is_null, last_line
from project_planner.planfiles.fingerprint import entry_spans, entry_start, fingerprint
from project_planner.planfiles.model import (
    BACKLOG_FILE,
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_FILE,
    SPRINTS_FILE,
    WBS_DIR,
)
from project_planner.planfiles.values import weeks_of
from project_planner.planfiles.yamlsource import YScalar
from project_planner.snapshot._fingerprints import file_prints as _shared_prints

_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_ID_WRITTEN = re.compile(
    r"""(?:^|[\s{,])id:[ \t]*["']?([A-Za-z0-9][A-Za-z0-9_.-]*)""", re.MULTILINE
)

GROUP = "group"
TASK = "task"
MILESTONE = "milestone"
WBS_KINDS = (GROUP, TASK, MILESTONE)
SERIES = "sprint_series"
TRACK = "track"
BACKLOG = "backlog_item"
DELIVERABLE = "deliverable"
PERSON = "person"
STRUCTURE = "structure"
RECORD = "requirement"

MAX_DEPTH = 100
"""As the loader: WBS items nested deeper are left out."""

PLAN_SECTIONS = ("people", "structures", "deliverables", "wbs", "backlog", "sprint_series")
"""Lists of ``plan.yaml`` that hold items with an ID, read in the order they are written."""

WBS_KEY_ORDER = (
    "id",
    "name",
    "type",
    "items",
    "objective",
    "description",
    "duration",
    "effort",
    "people",
    "needs",
    "after",
    "requirements",
    "structure",
    "provenance",
)
"""Canonical order of a WBS item's keys (reference section 5); other keys follow."""

YAML_FILES = (PLAN_FILE, BACKLOG_FILE, SPRINTS_FILE, REQUIREMENTS_FILE, REGISTER_FILE)


def is_wbs_file(path: str) -> bool:
    """True for ``wbs/<name>.yaml`` (the loader reads no sub-folder and no ``.yml``)."""
    prefix = WBS_DIR + "/"
    return path.startswith(prefix) and path.endswith(".yaml") and "/" not in path[len(prefix) :]


def plan_paths(paths: Iterator[str] | list[str] | Mapping[str, Any]) -> list[str]:
    """The plan files among ``paths``, in the loader's reading order."""
    names = set(paths)
    out = [PLAN_FILE] if PLAN_FILE in names else []
    out += sorted(p for p in names if is_wbs_file(p))
    out += [p for p in (BACKLOG_FILE, SPRINTS_FILE, REQUIREMENTS_FILE, REGISTER_FILE) if p in names]
    return out


# ----------------------------------------------------------------------------- parsing


@lru_cache(maxsize=1024)
def parse(path: str, text: str, default_newline: str = "\n") -> Doc:
    """One file's text as a :class:`~project_planner.edits._yaml.Doc`.

    Cached by path and text (a read-back after an edit parses the changed files only); the
    documents are only read. Unlike :func:`project_planner.edits._yaml.parse_doc`, a root
    written as a flow mapping is accepted (the loader reads ``{id: X, name: Y}`` as the item
    of a ``wbs/`` file); a root that is not a mapping gives a document without root (the
    loader leaves such a file out).

    Raises:
        NotReadable: for text that is not YAML.
    """
    tf = TextFile.parse(text, default_newline)
    try:
        root = yaml.compose(tf.body, Loader=_LOADER)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        where = f" (line {int(mark.line) + 1})" if mark is not None else ""
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        raise NotReadable(f"{path} is not readable YAML{where}: {problem}") from exc
    except (RecursionError, MemoryError) as exc:
        raise NotReadable(f"{path} is nested too deeply to read") from exc
    if not isinstance(root, yaml.MappingNode):
        return Doc(path, tf, None, [])
    keys: list[tuple[str, yaml.ScalarNode, yaml.Node]] = []
    seen: set[str] = set()
    for key_node, value in root.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value not in seen:
            seen.add(key_node.value)
            keys.append((key_node.value, key_node, value))
    return Doc(path, tf, root, keys)


def line_of(node: yaml.Node) -> int:
    """1-based line where ``node`` starts."""
    return int(node.start_mark.line) + 1


def yscalar(node: yaml.Node) -> YScalar | None:
    """A composed scalar as the loader's :class:`YScalar` (``None`` for a collection)."""
    if not isinstance(node, yaml.ScalarNode):
        return None
    return YScalar(
        line=line_of(node), tag=str(node.tag), text=str(node.value), plain=node.style in (None, "")
    )


def scalar_text(node: yaml.Node | None) -> str | None:
    """A non-null scalar's text as written, else ``None`` (the loader's ``_present`` + text)."""
    if isinstance(node, yaml.ScalarNode) and not is_null(node):
        return str(node.value)
    return None


def present(mapping: yaml.Node, key: str) -> yaml.Node | None:
    """The value of ``key`` unless absent or null (the loader's ``_present``)."""
    if not isinstance(mapping, yaml.MappingNode):
        return None
    node = get(mapping, key)
    if node is None or is_null(node):
        return None
    return node


def id_name(node: yaml.Node) -> tuple[str, str] | None:
    """``(id, name)`` of an item the loader uses, else ``None`` (left out by the loader)."""
    if not isinstance(node, yaml.MappingNode):
        return None
    item_id = scalar_text(present(node, "id"))
    name = scalar_text(present(node, "name"))
    if item_id is None or ID_PATTERN.fullmatch(item_id) is None or name is None:
        return None
    return item_id, name


# ----------------------------------------------------------------------------- lists


@dataclass(eq=False)
class ListAt:
    """A list under a key of a mapping (``items``, ``wbs``, ``after``...), located.

    Attributes:
        file: The file.
        key: The key's node, or ``None`` when the mapping does not have the key.
        value: The value's node (a sequence, a null, or anything else written there).
        entries: ``(node, first, last)`` of each entry of a block list; empty for a
            flow list, a null or a missing key.
        stop: The line where the list's region ends (the next key of the mapping, or
            the line after the mapping's last line).
    """

    file: str
    key: yaml.ScalarNode | None
    value: yaml.Node | None
    entries: list[tuple[yaml.Node, int, int]] = field(default_factory=list)
    stop: int = 0

    @property
    def present(self) -> bool:
        return self.key is not None

    @property
    def is_block(self) -> bool:
        return isinstance(self.value, yaml.SequenceNode) and not self.value.flow_style

    @property
    def is_flow(self) -> bool:
        return isinstance(self.value, yaml.SequenceNode) and bool(self.value.flow_style)

    @property
    def is_null(self) -> bool:
        return self.value is None or is_null(self.value)

    @property
    def items(self) -> list[yaml.Node]:
        """The entries' nodes, block or flow."""
        if isinstance(self.value, yaml.SequenceNode):
            return list(self.value.value)
        return []

    @property
    def key_line(self) -> int:
        assert self.key is not None
        return line_of(self.key)

    def entry_of(self, node: yaml.Node) -> tuple[int, int] | None:
        for entry_node, first, last in self.entries:
            if entry_node is node:
                return first, last
        return None


def block_entries(lines: list[str], seq: yaml.Node | None, stop: int) -> list[tuple[Any, int, int]]:
    """``(node, first, last)`` of the entries of a block sequence that ends before ``stop``."""
    if not isinstance(seq, yaml.SequenceNode) or seq.flow_style or not seq.value:
        return []
    starts = [entry_start(lines, line_of(node)) for node in seq.value]
    spans = entry_spans(lines, starts, stop)
    return [(node, first, last) for node, (first, last) in zip(seq.value, spans, strict=True)]


def next_key_line(mapping: yaml.MappingNode, key: str, default: int) -> int:
    """Line of the key written after ``key`` in a block mapping, else ``default``."""
    after = False
    for key_node, _ in mapping.value:
        if after:
            return line_of(key_node)
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == key:
            after = True
    return default


def list_at(
    file: str, lines: list[str], mapping: yaml.Node, key: str, last: int, nested: bool = True
) -> ListAt:
    """The list under ``key`` of ``mapping`` (whose lines end on ``last``).

    The entries' spans are cut as the snapshot cuts them: a top-level list
    (``nested=False``) ends before the next top-level key, a nested one after its own
    last line, so a comment after an item's last child stays with the item.
    """
    if not isinstance(mapping, yaml.MappingNode):
        return ListAt(file, None, None, [], last + 1)
    for key_node, value in mapping.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == key:
            if mapping.flow_style:
                return ListAt(file, key_node, value, [], last + 1)
            stop = next_key_line(mapping, key, last + 1)
            end = stop
            if nested and isinstance(value, yaml.SequenceNode) and not value.flow_style:
                end = min(last_line(value) + 1, len(lines) + 1, stop)
            return ListAt(file, key_node, value, block_entries(lines, value, end), stop)
    return ListAt(file, None, None, [], last + 1)


# ----------------------------------------------------------------------------- nodes


@dataclass(eq=False)
class Node:
    """A located item: WBS item, sprint series, track, deliverable or backlog item.

    Attributes:
        id: Its ID.
        name: Its name as written.
        kind: ``group``, ``task``, ``milestone``, ``sprint_series``, ``track``,
            ``deliverable`` or ``backlog_item``.
        file: The file it is written in.
        node: Its mapping node.
        first: Its first line (the ``-`` line; 1 for the item of a ``wbs/`` file).
        last: Its last line of content (the file's last line for a ``wbs/`` file).
        dash: Column of its ``-``; ``None`` for the item of a ``wbs/`` file.
        inline: True when it is an entry of a list written in flow style: it shares
            its lines with its parent and cannot be changed line by line.
        container: The list it is an entry of (``None`` for the item of a file).
        parent: The WBS group it is in (for WBS items), the series of a track, the
            backlog item above a backlog item.
        children: The WBS items in its ``items`` (groups), its tracks (series).
        sub: The list of its children (``items``/``tracks``), located.
        depth: 0 for a top-level item.
    """

    id: str
    name: str
    kind: str
    file: str
    node: yaml.MappingNode
    first: int
    last: int
    dash: int | None
    inline: bool = False
    container: ListAt | None = None
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)
    sub: ListAt | None = None
    depth: int = 0
    parent_text: str | None = None  # a series' parent as written
    usable: bool = True

    @property
    def flow(self) -> bool:
        """True when the item is written as one flow mapping (``{id: ..., name: ...}``)."""
        return bool(self.node.flow_style)

    @property
    def is_root(self) -> bool:
        return self.dash is None

    @property
    def key_column(self) -> int:
        """Column of its keys (of the ``{`` for a flow mapping)."""
        if self.node.value and not self.node.flow_style:
            return int(self.node.value[0][0].start_mark.column)
        return int(self.node.start_mark.column)

    def block(self) -> tuple[int, int] | None:
        """Its children's block: first child's first line to last child's last line."""
        if self.sub is None or not self.sub.entries:
            return None
        first = max(self.sub.entries[0][1], self.first)
        last = min(self.sub.entries[-1][2], self.last)
        return (first, last) if first <= last else None

    def own_lines(self) -> list[int]:
        """Its own lines: its lines without its children's block (as the snapshot)."""
        block = self.block()
        lines = range(self.first, self.last + 1)
        if block is None:
            return list(lines)
        return [n for n in lines if not block[0] <= n <= block[1]]

    def walk(self) -> Iterator[Node]:
        """It and every WBS item under it, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()


def own_fingerprint(lines: list[str], node: Node) -> str:
    """The fingerprint of an item's own lines (reference, Fingerprints)."""
    return fingerprint("".join(f"{lines[n - 1]}\n" for n in node.own_lines()))


def file_prints(path: str, text: str | None) -> Mapping[str, str]:
    """Item ID -> fingerprint of the plan items written in one file, as the snapshot sends them."""
    if text is None:
        return {}
    return _shared_prints(path, text)


@dataclass(eq=False)
class Dep:
    """An entry of an ``after`` list.

    Attributes:
        owner: The item whose list it is (the successor).
        pred: The predecessor's ID as written, or ``None`` when the entry names none.
        node: The entry's node (a scalar, or a mapping with ``item``).
        type: ``FS``, ``SS``, ``FF`` or ``SF`` (``FS`` when absent or unknown).
        lag: The lag as written, or ``None``.
        used: True when the loader keeps it (a valid predecessor, not the owner itself,
            not a second entry for the same predecessor, on a task, milestone or series).
    """

    owner: Node
    pred: str | None
    node: yaml.Node
    type: str = "FS"
    lag: str | None = None
    used: bool = False


# ----------------------------------------------------------------------------- the index


class Index:
    """Every plan file of a folder, parsed, with its items located.

    Args:
        texts: Relative path -> text (``None`` for a file that does not exist) of
            ``plan.yaml``, every ``wbs/*.yaml``, ``sprints.yaml``, ``backlog.yaml``,
            ``requirements.yaml`` and ``register.yaml``. Other paths are ignored.
        used_ids: More IDs that a new item must never take (optional).
    """

    def __init__(self, texts: Mapping[str, str | None], used_ids: frozenset[str] = frozenset()):
        self.texts: dict[str, str | None] = dict(texts)
        self.docs: dict[str, Doc] = {}
        self.unreadable: dict[str, str] = {}
        self.registry: dict[str, tuple[str, str]] = {}  # id -> (kind, file)
        self.usable: dict[str, bool] = {}
        self.items: dict[str, Node] = {}
        self.order: list[Node] = []
        self.top: list[Node] = []
        self.series: dict[str, Node] = {}
        self.series_order: list[Node] = []
        self.tracks: dict[str, Node] = {}
        self.deliverables: list[Node] = []
        self.backlog: list[Node] = []
        self.deps: list[Dep] = []
        self.used: set[str] = set(used_ids)
        self.retired: list[str] = []
        self.wbs_list: ListAt | None = None
        self.newline = "\n"
        paths = plan_paths([p for p, t in texts.items() if t is not None])
        first_ending = None
        for path in paths:
            text = self.texts[path]
            assert text is not None
            try:
                doc = parse(path, text)
            except NotReadable as exc:
                self.unreadable[path] = str(exc)
                continue
            self.docs[path] = doc
            if first_ending is None and doc.tf.lines and doc.tf.endings[0]:
                first_ending = doc.tf.newline
        plan = self.docs.get(PLAN_FILE)
        if plan is not None and plan.tf.lines:
            self.newline = plan.tf.newline
        elif first_ending is not None:
            self.newline = first_ending
        for doc in self.docs.values():
            self._collect_ids(doc.root)
        for text in self.texts.values():  # unreadable files too: a generous reading
            if text is not None:
                self.used.update(_ID_WRITTEN.findall(text))
        self._read()
        self._resolve()

    # ------------------------------------------------------------------ reading

    def _collect_ids(self, node: yaml.Node | None) -> None:
        """Every ID written anywhere: values of ``id``, ``req`` and ``retired_ids`` entries."""
        stack = [node]
        while stack:
            current = stack.pop()
            if isinstance(current, yaml.MappingNode):
                for key, value in current.value:
                    name = key.value if isinstance(key, yaml.ScalarNode) else None
                    if name in ("id", "req") and isinstance(value, yaml.ScalarNode):
                        if not is_null(value):
                            self.used.add(str(value.value))
                    elif name == "retired_ids" and isinstance(value, yaml.SequenceNode):
                        for entry in value.value:
                            if isinstance(entry, yaml.ScalarNode) and not is_null(entry):
                                self.used.add(str(entry.value))
                    else:
                        stack.append(value)
            elif isinstance(current, yaml.SequenceNode):
                stack.extend(current.value)

    def claim(self, item_id: str, kind: str, file: str) -> bool:
        if item_id in self.registry:
            return False
        self.registry[item_id] = (kind, file)
        self.usable[item_id] = True
        return True

    def _read(self) -> None:
        plan = self.docs.get(PLAN_FILE)
        if plan is not None and plan.root is not None:
            for name, _, value in plan.keys:
                if name == "retired_ids" and isinstance(value, yaml.SequenceNode):
                    for entry in value.value:
                        text = scalar_text(entry)
                        valid = text is not None and ID_PATTERN.fullmatch(text) is not None
                        if valid and text not in self.retired:
                            self.retired.append(str(text))
                if name not in PLAN_SECTIONS:
                    continue
                lines = plan.tf.lines
                part = list_at(PLAN_FILE, lines, plan.root, name, len(lines), nested=False)
                if name == "wbs":
                    self.wbs_list = part
                self._section(plan, name, part)
            if self.wbs_list is None:
                self.wbs_list = ListAt(PLAN_FILE, None, None, [], len(plan.tf.lines) + 1)
        for path, doc in self.docs.items():
            if path == PLAN_FILE:
                continue
            if is_wbs_file(path):
                root = doc.root
                if isinstance(root, yaml.MappingNode):
                    n = len(doc.tf.lines)
                    item = self._wbs_item(doc, root, 1, n, None, None, None, 0, False)
                    if item is not None:
                        self.top.append(item)
            elif path in (BACKLOG_FILE, SPRINTS_FILE):
                key = "backlog" if path == BACKLOG_FILE else "sprint_series"
                if doc.root is not None:
                    lines = doc.tf.lines
                    part = list_at(path, lines, doc.root, key, len(lines), nested=False)
                    self._section(doc, key, part)
            elif path == REQUIREMENTS_FILE and doc.root is not None:
                lines = doc.tf.lines
                for node in list_at(path, lines, doc.root, "requirements", len(lines), False).items:
                    record_id = (
                        scalar_text(get(node, "id")) if isinstance(node, yaml.MappingNode) else None
                    )
                    if record_id is not None and ID_PATTERN.fullmatch(record_id):
                        self.claim(record_id, RECORD, path)
        for item in self.top:
            self.order.extend(item.walk())

    def _located(self, part: ListAt, node: yaml.Node) -> tuple[int, int, int | None, bool]:
        span = part.entry_of(node)
        if span is not None:
            first, last = span
            line = self.docs[part.file].tf.line(first)
            return first, last, len(line) - len(line.lstrip(" ")), False
        return line_of(node), last_line(node), None, True

    def _section(self, doc: Doc, key: str, part: ListAt) -> None:
        for node in part.items:
            if not isinstance(node, yaml.MappingNode):
                continue
            first, last, dash, inline = self._located(part, node)
            if key == "wbs":
                item = self._wbs_item(doc, node, first, last, dash, part, None, 0, inline)
                if item is not None:
                    self.top.append(item)
            elif key == "sprint_series":
                self._series(doc, node, first, last, dash, part, inline)
            elif key == "backlog":
                self._backlog(doc, node, first, last, dash, part, None, 0, inline)
            elif key == "deliverables":
                ids = id_name(node)
                if ids is not None and self.claim(ids[0], DELIVERABLE, doc.name):
                    self.deliverables.append(
                        Node(
                            ids[0],
                            ids[1],
                            DELIVERABLE,
                            doc.name,
                            node,
                            first,
                            last,
                            dash,
                            inline,
                            part,
                        )
                    )
            else:
                ids = id_name(node)
                if ids is not None:
                    self.claim(ids[0], PERSON if key == "people" else STRUCTURE, doc.name)

    def _wbs_item(
        self,
        doc: Doc,
        node: yaml.MappingNode,
        first: int,
        last: int,
        dash: int | None,
        part: ListAt | None,
        parent: Node | None,
        depth: int,
        inline: bool,
    ) -> Node | None:
        ids = id_name(node)
        if ids is None or depth >= MAX_DEPTH:
            return None
        item_id, name = ids
        has_items = get(node, "items") is not None
        type_text = scalar_text(present(node, "type"))
        kind = GROUP if has_items else (type_text if type_text in WBS_KINDS else TASK)
        if not self.claim(item_id, kind, doc.name):
            return None
        item = Node(item_id, name, kind, doc.name, node, first, last, dash, inline, part, parent)
        item.depth = depth
        self.items[item_id] = item
        if kind == GROUP:
            lines = doc.tf.lines
            sub = list_at(doc.name, lines, node, "items", last)
            if inline or node.flow_style:
                sub.entries = []
            item.sub = sub
            for child in sub.items:
                if not isinstance(child, yaml.MappingNode):
                    continue
                c_first, c_last, c_dash, c_inline = self._located(sub, child)
                kid = self._wbs_item(
                    doc, child, c_first, c_last, c_dash, sub, item, depth + 1, c_inline or inline
                )
                if kid is not None:
                    item.children.append(kid)
        return item

    def _series(
        self,
        doc: Doc,
        node: yaml.MappingNode,
        first: int,
        last: int,
        dash: int | None,
        part: ListAt,
        inline: bool,
    ) -> None:
        ids = id_name(node)
        if ids is None or not self.claim(ids[0], SERIES, doc.name):
            return
        series = Node(ids[0], ids[1], SERIES, doc.name, node, first, last, dash, inline, part)
        series.parent_text = scalar_text(present(node, "parent"))
        self.series[series.id] = series
        self.series_order.append(series)
        length = present(node, "sprint_length")
        scalar = yscalar(length) if length is not None else None
        if scalar is None or not isinstance(weeks_of(scalar), tuple):
            self.usable[series.id] = False
            series.usable = False
            return
        lines = doc.tf.lines
        sub = list_at(doc.name, lines, node, "tracks", last)
        if inline or node.flow_style:
            sub.entries = []
        series.sub = sub
        for track_node in sub.items:
            t_ids = id_name(track_node)
            if t_ids is None or not self.claim(t_ids[0], TRACK, doc.name):
                continue
            assert isinstance(track_node, yaml.MappingNode)  # id_name checked it
            t_first, t_last, t_dash, t_inline = self._located(sub, track_node)
            track = Node(
                t_ids[0],
                t_ids[1],
                TRACK,
                doc.name,
                track_node,
                t_first,
                t_last,
                t_dash,
                t_inline or inline,
                sub,
                series,
            )
            series.children.append(track)
            self.tracks[track.id] = track

    def _backlog(
        self,
        doc: Doc,
        node: yaml.MappingNode,
        first: int,
        last: int,
        dash: int | None,
        part: ListAt,
        parent: Node | None,
        depth: int,
        inline: bool,
    ) -> None:
        ids = id_name(node)
        if ids is None or not self.claim(ids[0], BACKLOG, doc.name):
            return
        item = Node(
            ids[0], ids[1], BACKLOG, doc.name, node, first, last, dash, inline, part, parent
        )
        item.depth = depth
        self.backlog.append(item)
        if get(node, "items") is None or depth >= 2:
            return
        lines = doc.tf.lines
        sub = list_at(doc.name, lines, node, "items", last)
        if inline or node.flow_style:
            sub.entries = []
        item.sub = sub
        for child in sub.items:
            if not isinstance(child, yaml.MappingNode):
                continue
            c_first, c_last, c_dash, c_inline = self._located(sub, child)
            self._backlog(
                doc, child, c_first, c_last, c_dash, sub, item, depth + 1, c_inline or inline
            )

    # ------------------------------------------------------------------ references

    def _resolve(self) -> None:
        for item in self.order:
            if item.kind in (TASK, MILESTONE):
                self._deps_of(item)
        for series in self.series_order:
            parent = series.parent_text
            if parent is not None and self.kind(parent) == GROUP:
                series.parent = self.items[parent]
            self._deps_of(series)

    def _deps_of(self, owner: Node) -> None:
        seen: set[str] = set()
        for entry in self.after_nodes(owner):
            pred_node: yaml.Node | None = entry
            dep_type, lag = "FS", None
            if isinstance(entry, yaml.MappingNode):
                pred_node = present(entry, "item")
                type_text = scalar_text(present(entry, "type"))
                if type_text in ("FS", "SS", "FF", "SF"):
                    dep_type = type_text
                lag = scalar_text(present(entry, "lag"))
            pred = scalar_text(pred_node) if pred_node is not None else None
            if pred is not None and ID_PATTERN.fullmatch(pred) is None:
                pred = None
            dep = Dep(owner, pred, entry, dep_type, lag)
            if (
                pred is not None
                and owner.usable
                and pred != owner.id
                and self.kind(pred) in (TASK, MILESTONE, SERIES)
                and pred not in seen
            ):
                dep.used = True
                seen.add(pred)
            self.deps.append(dep)

    def after_nodes(self, owner: Node) -> list[yaml.Node]:
        node = get(owner.node, "after")
        if isinstance(node, yaml.SequenceNode):
            return list(node.value)
        return []

    # ------------------------------------------------------------------ queries

    def kind(self, item_id: str) -> str | None:
        """The kind of the item the loader keeps for this ID, or ``None`` (unknown or unusable)."""
        found = self.registry.get(item_id)
        if found is None or not self.usable.get(item_id, True):
            return None
        return found[0]

    def doc(self, path: str) -> Doc:
        return self.docs[path]

    def lines(self, path: str) -> list[str]:
        return self.docs[path].tf.lines

    def fingerprint(self, node: Node) -> str:
        """The item's fingerprint as the snapshot sends it (``rows[].fingerprint``); for an
        item the snapshot gives none (written inside a flow list, a flow-mapping file), the
        fingerprint of its own lines, as ``edits.confirm`` computes it."""
        shared = file_prints(node.file, self.texts.get(node.file)).get(node.id)
        if shared is not None and not node.inline:
            return shared
        return own_fingerprint(self.lines(node.file), node)

    def dependency_nodes(self) -> list[Node]:
        """Items that may hold ``after``: tasks, milestones and usable series."""
        return [i for i in self.order if i.kind in (TASK, MILESTONE)] + [
            s for s in self.series_order if s.usable
        ]

    def node_of(self, item_id: str) -> Node | None:
        """The located item (WBS item or series) the loader keeps for this ID."""
        return self.items.get(item_id) or self.series.get(item_id)

    def all_nodes(self) -> Iterator[Node]:
        """Every located item: WBS items, series, tracks, deliverables, backlog items."""
        yield from self.order
        for series in self.series_order:
            yield series
            yield from series.children
        yield from self.deliverables
        yield from self.backlog

    def fingerprints(self) -> dict[tuple[str, str], str]:
        """``(kind, id)`` -> fingerprint of every located item."""
        out: dict[tuple[str, str], str] = {}
        for node in self.all_nodes():
            out[(node.kind, node.id)] = self.fingerprint(node)
        return out

    def own_texts(self) -> dict[tuple[str, str], tuple[str, str]]:
        """``(kind, id)`` -> ``(file, own lines joined)`` of every located item."""
        out: dict[tuple[str, str], tuple[str, str]] = {}
        for node in self.all_nodes():
            lines = self.lines(node.file)
            out[(node.kind, node.id)] = (
                node.file,
                "\n".join(lines[n - 1] for n in node.own_lines()),
            )
        return out

    def successors(self) -> dict[str, list[str]]:
        """Predecessor ID -> the IDs that wait for it (dependencies the loader keeps)."""
        out: dict[str, list[str]] = {}
        for dep in self.deps:
            if dep.used and dep.pred is not None:
                out.setdefault(dep.pred, []).append(dep.owner.id)
        return out

    def wbs_files(self) -> list[str]:
        """Every ``wbs/*.yaml`` file given (readable or not), by name."""
        return sorted(p for p, t in self.texts.items() if t is not None and is_wbs_file(p))
