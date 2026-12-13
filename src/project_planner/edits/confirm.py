"""``confirm_values``: proposed values become confirmed, on the owner's word (D65-D67).

:func:`apply_confirm_values` takes the texts of the plan files and one ``confirm_values``
request of ``contract/edit.schema.json`` and returns the answer and the files to write, as
:func:`project_planner.edits.plan_settings.apply_plan_edit` does. It reads and writes nothing.

Rules
-----
* **Exactly the values named.** Each value is ``{item, field}`` as the snapshot's ``proposed``
  list gives it: ``item`` is the ID of a WBS item, sprint series, track, backlog item, person,
  deliverable, or requirement/assumption record; ``field`` is a key of the item's
  ``provenance`` map (``effort``, ``hourly_rate``, ``item``...), or ``<list>:<entry>`` for the
  own record of one list entry (``people:<person>``, ``needs:<role>``, ``after:<predecessor>``,
  ``members:<person>``); a record's field is ``item`` (its one ``provenance`` record).
* **Only that entry changes.** A ``proposed`` entry becomes ``{kind: confirmed, ref?, quote?,
  by: owner, date: <today>, note?}`` (:func:`project_planner.edits._provenance.confirmed_entry`;
  ``ref``, ``quote`` and ``note`` keep the text and quoting they were written with). The value
  itself, the other entries, and every other byte of every file stay as they were. An entry
  written over several lines (block style) is written on one line.
* **Already confirmed** answers 200 and is left as it is. A value whose entry is ``owner``,
  ``source``, another kind, or absent is ``400 NOT_PROPOSED`` (with the value's ``index``): the
  owner's own value is never turned into a confirmation. Nothing is written unless every value
  can be confirmed.
* ``by`` is always ``owner``: whoever sends the request, the owner is the one who confirms
  (the ``/mcp`` tool may only send it on the owner's word; contract ``ConfirmValues``).
* **Fingerprints** (optional, per value): those of reference.md "Fingerprints" (an item's entry
  without the entries of its ``items`` or ``tracks``; a ``wbs/`` file's item: the whole file).
  A different one is ``409`` and nothing is written; an unknown ID is ``400 NOT_FOUND``
  (``409`` when a fingerprint was given: someone deleted the item).

The module also holds the locator of plan items (:class:`PlanFiles`, :class:`PlanItem`) used by
:mod:`project_planner.edits.staffing`.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._provenance import OWNER, PROVENANCE_KEYS, confirmed_entry
from project_planner.edits._text import LineEdits
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    flow_mapping,
    get,
    inline,
    is_null,
    key_text,
    last_line,
    pairs,
    parse_doc,
    text_value,
)
from project_planner.edits.plan_settings import PlanEditResult
from project_planner.planfiles.fingerprint import entry_spans, entry_start, fingerprint
from project_planner.planfiles.model import (
    BACKLOG_FILE,
    PLAN_FILE,
    REQUIREMENTS_FILE,
    SPRINTS_FILE,
    WBS_DIR,
)

__all__ = [
    "CONFIRM_OPERATIONS",
    "CONFIRM_OPS",
    "PlanFiles",
    "PlanItem",
    "apply_confirm_values",
    "item_fingerprints",
]

CONFIRM_OPS = frozenset({"confirm_values"})
"""The operation of this module (``ChangeOp`` in ``contract/edit.schema.json``)."""

WBS_KINDS = ("group", "task", "milestone")
_SNAPSHOT_KINDS = (*WBS_KINDS, "sprint_series", "track", "backlog_item")
"""Kinds whose fingerprint the snapshot computes (``Row.fingerprint``, ``BacklogItem``)."""
LIST_FIELDS = ("after", "people", "needs", "members")
"""Lists whose entries carry their own provenance record (``<list>:<entry>``)."""

_BREAK = re.compile("\r\n|[\r\n\x85  ]")


class Refused(Exception):
    """400: the change is refused; nothing is written."""

    def __init__(
        self, code: str, message: str, *, items: list[str] | None = None, index: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.items = items
        self.index = index

    def answer(self) -> dict[str, Any]:
        problem: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.index is not None:
            problem["index"] = self.index
        if self.items:
            problem["items"] = self.items
        return {"problem": problem}


class Conflict(Exception):
    """409: the item was changed or deleted by someone else; nothing is written."""

    def __init__(self, kind: str, item_id: str, yours: str | None, theirs: str | None) -> None:
        super().__init__(f"{kind} {item_id}")
        self.body: dict[str, Any] = {
            "item": {"kind": kind, "id": item_id},
            "yours": yours,
            "theirs": theirs,
        }


# ----------------------------------------------------------------------------- locating


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


@dataclass
class PlanItem:
    """One item of the plan with an ID, located in its file.

    Attributes:
        id: Its ID.
        kind: ``group``, ``task``, ``milestone``, ``sprint_series``, ``track``,
            ``backlog_item``, ``person``, ``deliverable``, ``requirement`` or ``assumption``
            (``WrittenItemKind`` of the contract).
        file: The file it is written in (``plan.yaml``, ``wbs/20-works.yaml``...).
        doc: That file, parsed.
        node: Its mapping node.
        first: Its first line (the line of its ``-``; 1 for the item of a ``wbs/`` file).
        last: Its last line of content.
        children: Line spans of the entries of its ``items`` (``tracks`` for a series), left
            out of its fingerprint.
    """

    id: str
    kind: str
    file: str
    doc: Doc
    node: yaml.MappingNode
    first: int
    last: int
    children: tuple[tuple[int, int], ...] = ()

    @property
    def name(self) -> str:
        """The item's name (a record's ID)."""
        if self.kind in ("requirement", "assumption"):
            return self.id
        return text_value(get(self.node, "name")) or self.id

    @property
    def label(self) -> str:
        """``Name (ID)`` for messages (a record: its ID)."""
        name = self.name
        return self.id if name == self.id else f"{name} ({self.id})"

    @property
    def fingerprint(self) -> str:
        """The fingerprint of reference.md "Fingerprints", as the snapshot sends it.

        WBS items, sprint series, tracks and backlog items take the snapshot's own
        (:mod:`project_planner.snapshot._fingerprints`: the entry without the block of its
        children's lines); people and records their entry's lines, as
        :func:`~project_planner.edits.plan_settings.person_fingerprints` and the loader do.
        """
        if self.kind in _SNAPSHOT_KINDS:
            from project_planner.snapshot._fingerprints import _file_prints

            shared = _file_prints(self.file, self.doc.tf.text).get(self.id)
            if shared is not None:
                return shared
        lines = self.doc.tf.lines
        skipped: set[int] = set()
        for first, last in self.children:
            skipped.update(range(first, last + 1))
        kept = [
            lines[n - 1] for n in range(self.first, self.last + 1) if n not in skipped
        ]
        return fingerprint("".join(f"{line}\n" for line in kept))


def _seq_entries(
    doc: Doc, seq: yaml.SequenceNode, stop: int
) -> list[tuple[yaml.Node, int, int]]:
    """``(node, first, last)`` of each entry of a sequence that ends before line ``stop``."""
    if not seq.value:
        return []
    if seq.flow_style:
        return [(item, _line(item), last_line(item)) for item in seq.value]
    lines = doc.tf.lines
    starts = [entry_start(lines, _line(item)) for item in seq.value]
    spans = entry_spans(lines, starts, stop)
    return [(item, first, last) for item, (first, last) in zip(seq.value, spans, strict=True)]


def _key_stop(mapping: yaml.MappingNode, key: str, default: int) -> int:
    """The line of the key written after ``key`` in a block mapping, else ``default``."""
    if mapping.flow_style:
        return default
    found = False
    for name, key_node, _ in pairs(mapping):
        if found:
            return min(_line(key_node), default)
        if name == key:
            found = True
    return default


def _wbs_kind(node: yaml.MappingNode) -> str:
    written = text_value(get(node, "type"))
    if written == "milestone":
        return "milestone"
    if written == "group" or get(node, "items") is not None:
        return "group"
    return "task"


@dataclass
class PlanFiles:
    """The plan's files, parsed, and every item with an ID (the first one of an ID wins).

    ``texts`` maps a file name relative to the plan folder (``plan.yaml``,
    ``wbs/10-design.yaml``, ``backlog.yaml``, ``sprints.yaml``, ``requirements.yaml``) to its
    text, ``None`` for a file that does not exist. A file that cannot be read is in
    :attr:`unreadable` with the reason.
    """

    texts: Mapping[str, str | None]
    docs: dict[str, Doc] = field(init=False, default_factory=dict)
    unreadable: dict[str, str] = field(init=False, default_factory=dict)
    items: dict[str, PlanItem] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        for name in self._order():
            text = self.texts.get(name)
            if text is None:
                continue
            try:
                doc = parse_doc(name, text)
            except NotReadable as exc:
                self.unreadable[name] = str(exc)
                continue
            self.docs[name] = doc
            try:
                self._collect(name, doc)
            except NotReadable as exc:
                self.unreadable[name] = str(exc)

    def _order(self) -> list[str]:
        names = list(self.texts)
        wbs = sorted(n for n in names if n.startswith(WBS_DIR + "/") and n.endswith(".yaml"))
        first = [PLAN_FILE, *wbs, BACKLOG_FILE, SPRINTS_FILE, REQUIREMENTS_FILE]
        return [n for n in first if n in self.texts] + [n for n in names if n not in first]

    # --- collecting

    def _add(self, item: PlanItem) -> None:
        if item.id not in self.items:
            self.items[item.id] = item

    def _collect(self, name: str, doc: Doc) -> None:
        if name.startswith(WBS_DIR + "/"):
            root = doc.root
            if root is None:
                return
            count = len(doc.tf.lines)
            self._tree(name, doc, root, 1, count, "items", _wbs_kind)
            return
        if name == REQUIREMENTS_FILE:
            for entry in doc.list_part("requirements").entries:
                node = entry.node
                rid = text_value(get(node, "id")) if isinstance(node, yaml.MappingNode) else None
                if rid is None or not isinstance(node, yaml.MappingNode):
                    continue
                assumption = text_value(get(node, "kind")) == "assumption"
                kind = "assumption" if assumption else "requirement"
                self._add(PlanItem(rid, kind, name, doc, node, entry.first, entry.last))
            return
        lists: list[tuple[str, str, Callable[[yaml.MappingNode], str]]] = [
            ("wbs", "items", _wbs_kind),
            ("people", "", lambda n: "person"),
            ("deliverables", "", lambda n: "deliverable"),
            ("backlog", "items", lambda n: "backlog_item"),
            ("sprint_series", "tracks", lambda n: "sprint_series"),
        ]
        for key, child_key, kind_of in lists:
            found = doc.key(key)
            if found is None or not isinstance(found[1], yaml.SequenceNode):
                continue
            self._list(name, doc, found[1], doc.next_key_line(key), child_key, kind_of)

    def _list(
        self,
        name: str,
        doc: Doc,
        seq: yaml.SequenceNode,
        stop: int,
        child_key: str,
        kind_of: Callable[[yaml.MappingNode], str],
    ) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        for node, first, last in _seq_entries(doc, seq, stop):
            spans.append((first, last))
            if isinstance(node, yaml.MappingNode):
                self._tree(name, doc, node, first, last, child_key, kind_of)
        return spans

    def _tree(
        self,
        name: str,
        doc: Doc,
        node: yaml.MappingNode,
        first: int,
        last: int,
        child_key: str,
        kind_of: Callable[[yaml.MappingNode], str],
    ) -> None:
        item_id = text_value(get(node, "id"))
        kind = kind_of(node)
        children: list[tuple[int, int]] = []
        if child_key:
            sub = get(node, child_key)
            if isinstance(sub, yaml.SequenceNode):
                stop = _key_stop(node, child_key, last + 1)
                if child_key == "tracks":
                    children = self._list(name, doc, sub, stop, "", lambda n: "track")
                else:
                    children = self._list(name, doc, sub, stop, child_key, kind_of)
        if item_id is not None:
            self._add(PlanItem(item_id, kind, name, doc, node, first, last, tuple(children)))

    # --- lookups

    def find(self, item_id: str) -> PlanItem | None:
        """The item with this ID, or ``None``."""
        return self.items.get(item_id)

    def missing(self, item_id: str) -> Refused:
        """The refusal for an ID that is not in the plan (or in a file that cannot be read)."""
        if self.unreadable:
            file, reason = next(iter(self.unreadable.items()))
            return Refused(
                "FILE_NOT_READABLE",
                f"{item_id} is not in the files that can be read, and {reason}. "
                f"Fix {file} first.",
                items=[item_id],
            )
        return Refused("NOT_FOUND", f"There is no item {item_id} in the plan.", items=[item_id])


def item_fingerprints(texts: Mapping[str, str | None]) -> dict[str, str]:
    """ID -> fingerprint of every plan item of ``texts`` (see :attr:`PlanItem.fingerprint`)."""
    return {item_id: item.fingerprint for item_id, item in PlanFiles(texts).items.items()}


def conflict_kind(kind: str) -> str:
    """``ConflictItemKind`` for an item kind (an assumption is a requirement record)."""
    return "requirement" if kind == "assumption" else kind


# ----------------------------------------------------------------------------- confirming


@dataclass
class _Target:
    """The provenance record a value names, and how to write over it."""

    item: PlanItem
    record: yaml.Node | None  # the record node, None when there is none
    key: yaml.ScalarNode | None  # the key the record is the value of
    what: str  # "the effort of Painting (T-PAINT)"


def _entry_matches(list_name: str, node: yaml.Node, wanted: str) -> bool:
    if isinstance(node, yaml.ScalarNode):
        return list_name in ("people", "after", "members") and text_value(node) == wanted
    if not isinstance(node, yaml.MappingNode):
        return False
    key = {"people": "person", "members": "person", "after": "item", "needs": "role"}[list_name]
    return text_value(get(node, key)) == wanted


def _list_what(list_name: str, entry: str, item: PlanItem) -> str:
    if list_name == "people":
        return f"the assignment of {entry} to {item.label}"
    if list_name == "needs":
        return f"the need for {entry} on {item.label}"
    if list_name == "after":
        return f"the dependency of {item.label} on {entry}"
    return f"{entry} as a member of track {item.label}"


def _target(files: PlanFiles, value: Mapping[str, Any], index: int) -> _Target:
    item_id = str(value["item"])
    field_name = str(value["field"])
    item = files.find(item_id)
    if item is None:
        if "fingerprint" in value:
            raise Conflict(_gone_kind(field_name), item_id, None, None)
        problem = files.missing(item_id)
        problem.index = index
        raise problem
    if "fingerprint" in value and value["fingerprint"] != item.fingerprint:
        raise Conflict(conflict_kind(item.kind), item_id, None, None)
    node = item.node
    if item.kind in ("requirement", "assumption"):
        if field_name != "item":
            raise Refused(
                "NOT_PROPOSED",
                f"{item.id} has one origin for the whole record: confirm its field 'item', "
                f"not {field_name!r}. Nothing was confirmed.",
                items=[item.id],
                index=index,
            )
        key, record = _key_and_value(node, "provenance")
        return _Target(item, record, key, f"{item.id}")
    if ":" in field_name:
        list_name, _, entry = field_name.partition(":")
        if list_name not in LIST_FIELDS or not entry:
            raise Refused(
                "NOT_PROPOSED",
                f"{field_name!r} does not name a value of {item.label}: use a key of its "
                "provenance, or people:<person>, needs:<role>, after:<predecessor>, "
                "members:<person>. Nothing was confirmed.",
                items=[item.id],
                index=index,
            )
        what = _list_what(list_name, entry, item)
        seq = get(node, list_name)
        entries = seq.value if isinstance(seq, yaml.SequenceNode) else []
        match = next((e for e in entries if _entry_matches(list_name, e, entry)), None)
        if match is None:
            raise Refused(
                "NOT_PROPOSED",
                f"There is no {what.removeprefix('the ')}, so there is nothing to confirm. "
                "Nothing was confirmed.",
                items=[item.id],
                index=index,
            )
        if not isinstance(match, yaml.MappingNode):
            return _Target(item, None, None, what)
        key, record = _key_and_value(match, "provenance")
        return _Target(item, record, key, what)
    what = (
        f"{item.label} as a whole" if field_name == "item" else f"the {field_name} of {item.label}"
    )
    _, prov = _key_and_value(node, "provenance")
    if not isinstance(prov, yaml.MappingNode):
        return _Target(item, None, None, what)
    key, record = _key_and_value(prov, field_name)
    return _Target(item, record, key, what)


def _gone_kind(field_name: str) -> str:
    """The kind of an item that is gone, as far as its field tells (``task`` otherwise)."""
    if field_name == "hourly_rate":
        return "person"
    if field_name == "estimate":
        return "backlog_item"
    if field_name.startswith("members:"):
        return "track"
    if field_name in ("sprint_length", "focus_factor"):
        return "sprint_series"
    return "task"


def _key_and_value(
    node: yaml.Node, key: str
) -> tuple[yaml.ScalarNode | None, yaml.Node | None]:
    for name, key_node, value in pairs(node):
        if name == key:
            return key_node, value
    return None, None


def _record_kind(record: yaml.Node | None) -> str | None:
    if not isinstance(record, yaml.MappingNode):
        return None
    return text_value(get(record, "kind"))


def _why_not(record: yaml.Node | None) -> str:
    kind = _record_kind(record)
    if record is None or is_null(record) or kind is None:
        return "no origin is recorded for it"
    if kind == "owner":
        return "it is the owner's own value"
    if kind == "source":
        ref = text_value(get(record, "ref"))
        return f"it is from {ref}" if ref else "it is from a source document"
    return f"its origin is {kind}"


def _confirmed_flow(doc: Doc, record: yaml.MappingNode, today: dt.date) -> str:
    """The confirmed record as one flow mapping; ``ref``, ``quote``, ``note`` keep their text."""
    values: dict[str, str] = {}
    sources: dict[str, yaml.Node] = {}
    for name, _, value in pairs(record):
        text = text_value(value)
        if text is not None:
            values[name] = text
            sources[name] = value
    entry = confirmed_entry(values, on=today)
    items: list[tuple[str, str]] = []
    for key in PROVENANCE_KEYS:
        if key not in entry:
            continue
        if key == "date":
            rendered = today.isoformat()
        elif key in ("ref", "quote", "note"):
            rendered = inline(doc, sources[key])
        else:
            rendered = str(entry[key])
        items.append((key_text(key, flow=True), rendered))
    return flow_mapping(items)


@dataclass
class _Replacement:
    start: int  # character offsets in the file's body
    end: int
    text: str


def _line_offsets(doc: Doc) -> list[int]:
    """Body offset of the start of each line (1-based index: ``offsets[n - 1]``)."""
    offsets: list[int] = []
    pos = 0
    for line, ending in zip(doc.tf.lines, doc.tf.endings, strict=True):
        offsets.append(pos)
        pos += len(line) + len(ending)
    return offsets


def _content_last_line(node: yaml.Node) -> int:
    """The last line holding text of ``node``, found from its last descendant.

    A block collection's end mark is the start of the next token, which may be on a later line
    at any column (``- id: T-NEXT``), so :func:`last_line` alone can overshoot for it.
    """
    while isinstance(node, (yaml.MappingNode, yaml.SequenceNode)) and not node.flow_style:
        if not node.value:
            break
        node = node.value[-1][1] if isinstance(node, yaml.MappingNode) else node.value[-1]
    if isinstance(node, yaml.ScalarNode) and node.style in ("|", ">"):
        return last_line(node)
    return int(node.end_mark.line) + 1


def _record_replacement(doc: Doc, key: yaml.ScalarNode, record: yaml.Node, flow: str) -> _Replacement:
    """From the record's key to the end of the record: ``<key>: <flow>``."""
    start = int(key.start_mark.index)
    if isinstance(record, (yaml.MappingNode, yaml.SequenceNode)) and not record.flow_style:
        offsets = _line_offsets(doc)
        last = _content_last_line(record)
        while last > _line(record) and (doc.tf.is_blank(last) or doc.tf.is_comment(last)):
            last -= 1
        end = offsets[last - 1] + len(doc.tf.line(last))
    else:
        end = int(record.end_mark.index)
    return _Replacement(start, end, f"{doc.slice(key)}: {flow}")


def _apply_replacements(doc: Doc, replacements: list[_Replacement]) -> str:
    """The file's text with the replacements made; only the lines they touch change."""
    offsets = _line_offsets(doc)
    body = doc.tf.body

    def line_of(index: int) -> int:
        lo, hi = 0, len(offsets) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if offsets[mid] <= index:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    ordered = sorted(replacements, key=lambda r: r.start)
    groups: list[list[_Replacement]] = []
    for rep in ordered:
        if groups and line_of(rep.start) <= line_of(max(groups[-1][-1].end - 1, 0)):
            groups[-1].append(rep)
        else:
            groups.append([rep])
    edits = LineEdits(doc.tf)
    for group in groups:
        first = line_of(group[0].start)
        last = line_of(max(group[-1].end - 1, group[-1].start))
        begin = offsets[first - 1]
        stop = offsets[last - 1] + len(doc.tf.line(last))
        pieces: list[str] = []
        pos = begin
        for rep in group:
            if rep.start < pos:
                raise RuntimeError("overlapping provenance records")  # pragma: no cover
            pieces.append(body[pos : rep.start])
            pieces.append(rep.text)
            pos = rep.end
        pieces.append(body[pos:stop])
        edits.replace(first, last, _BREAK.split("".join(pieces)))
    return edits.apply()[0].text


def _validated(request: Mapping[str, Any], ops: frozenset[str]) -> None:
    op = validate_request(request)
    if op not in ops:
        raise InvalidRequest(f"op: expected one of {', '.join(sorted(ops))}")


def apply_confirm_values(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str = OWNER,
    today: dt.date | None = None,
) -> PlanEditResult:
    """Confirm the proposed values a ``confirm_values`` request names.

    Args:
        texts: Every plan file by name relative to the folder (``None``: no such file).
        request: The ``confirm_values`` request (checked here against the schema too).
        author: Who sends it (``assistant``, ``owner-chat``, ``owner-viewer``); not written:
            ``by`` of a confirmation is always ``owner``.
        today: The date written (default: today).

    Returns:
        200 with ``items`` (and ``requirements`` for records) and the files to write; 400
        ``NOT_PROPOSED``/``NOT_FOUND``/``INVALID_REQUEST`` with the value's ``index``; 409.
    """
    del author  # the owner confirms, whoever passes the word on
    on = today or dt.date.today()
    try:
        _validated(request, CONFIRM_OPS)
    except InvalidRequest as exc:
        return PlanEditResult(
            400, {"problem": {"code": "INVALID_REQUEST", "message": str(exc)}}
        )
    files = PlanFiles(texts)
    try:
        targets: list[_Target] = []
        for index, value in enumerate(request["values"]):
            target = _target(files, value, index)
            kind = _record_kind(target.record)
            if kind not in ("proposed", "confirmed"):
                what = target.what[0].upper() + target.what[1:]
                raise Refused(
                    "NOT_PROPOSED",
                    f"{what} is not proposed ({_why_not(target.record)}), so there is nothing "
                    "to confirm. Nothing was confirmed.",
                    items=[target.item.id],
                    index=index,
                )
            targets.append(target)
    except Refused as exc:
        return PlanEditResult(400, exc.answer())
    except Conflict as exc:
        return PlanEditResult(409, {"conflict": exc.body})
    by_file: dict[str, dict[int, _Replacement]] = {}
    changed: list[PlanItem] = []
    for target in targets:
        if _record_kind(target.record) != "proposed":
            continue  # already confirmed: left as it is
        assert isinstance(target.record, yaml.MappingNode) and target.key is not None
        doc = target.item.doc
        rep = _record_replacement(
            doc, target.key, target.record, _confirmed_flow(doc, target.record, on)
        )
        by_file.setdefault(target.item.file, {})[rep.start] = rep
        if target.item not in changed:
            changed.append(target.item)
    writes: list[tuple[str, str]] = []
    for file, reps in by_file.items():
        new_text = _apply_replacements(files.docs[file], list(reps.values()))
        if new_text != files.docs[file].tf.text:
            writes.append((file, new_text))
    answer: dict[str, Any] = {"ok": True}
    if writes:
        after = PlanFiles({**texts, **dict(writes)})
        _check_confirmed(after, request["values"])
        answer["items"] = [
            {
                "kind": item.kind,
                "id": item.id,
                "change": "changed",
                "fingerprint": after.items[item.id].fingerprint,
            }
            for item in changed
        ]
        records = [
            {"id": item.id, "fingerprint": after.items[item.id].fingerprint}
            for item in changed
            if item.kind in ("requirement", "assumption")
        ]
        if records:
            answer["requirements"] = records
    return PlanEditResult(200, answer, tuple(writes))


def _check_confirmed(after: PlanFiles, values: list[Mapping[str, Any]]) -> None:
    """Every value named reads back as confirmed (a bug of this module otherwise)."""
    for index, value in enumerate(values):
        plain = {"item": value["item"], "field": value["field"]}
        target = _target(after, plain, index)
        if _record_kind(target.record) != "confirmed":  # pragma: no cover - a bug
            raise RuntimeError(f"{value['item']} {value['field']} was not written as confirmed")


CONFIRM_OPERATIONS = {"confirm_values": apply_confirm_values}
"""Operation name -> function, for the dispatcher (M07)."""
