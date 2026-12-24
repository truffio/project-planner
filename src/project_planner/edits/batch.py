"""Batches of plan changes: the registry of operations and what a batch needs (M07, D63, D65).

A plan change is applied to :class:`PlanFiles`, the texts of every plan file of a folder held in
memory. Every operation is an :class:`Operation` in one registry; :func:`project_planner.edits.
api.apply_change` looks the operation up, checks it, applies it and, for a ``batch``, does the
same for each operation in order on the texts the previous one left. Nothing here reads or
writes a file.

Plug-in point for operation modules
-----------------------------------
A module that implements operations (``edits/wbs/``, ``edits/staffing.py``, ``edits/sprints/``...)
registers each of them once, at import time::

    from project_planner.edits.batch import Operation, PlanFiles, Step, register_operation

    def _add_item(files: PlanFiles, request: Mapping[str, Any], context: Context) -> Step:
        text = files.text("wbs/20-works.yaml")      # any plan file, None when absent
        plan = files.plan()                        # the plan loaded from these texts (cached)
        used = files.used_ids()                    # every ID of the folder, both retired lists
        ...
        return Step.done({"ok": True, "created_id": "T-001"},
                         changes={"wbs/20-works.yaml": new_text},   # None removes a file
                         order=("wbs/20-works.yaml",))
        # or Step.refused("NOT_FOUND", "There is no item T-X in the plan.", items=["T-X"])
        # or Step.conflict({"kind": "task", "id": "T-X"}, yours="4d", theirs="3d")

    register_operation(Operation("add_item", _add_item, fingerprint_of=_item_fingerprint))

``context.author`` and ``context.today`` give an origin's ``by`` and date. A module written to the
plan-edit convention, ``function(texts, request, *, author, today) -> PlanEditResult``, registers
with :func:`plan_edit_operation` instead (``edits.api`` does so for staffing, settings and
``confirm_values``)::

    register_operation(plan_edit_operation("add_item", apply_wbs_edit, fingerprint_of=...))

and the module is imported by :mod:`project_planner.edits.api` (one import line there), so that it
is registered before the first change. What the registry then gives every operation:

* **Checking**: ``Operation.validate`` (default: :func:`project_planner.edits._validate.
  validate_request`, so a module only appends its schema rules to ``_OPERATIONS`` there).
* **Batches**: the operation joins a ``batch`` with no more code. Its ``created_id`` (or the IDs
  in its ``created``) is what a later ``"@label"`` resolves to; an ``"@label"`` is replaced in
  the request keys that take an item ID (:data:`ID_KEYS`, plus ``Operation.id_keys``).
* **Fingerprints in a batch**: with ``fingerprint_of`` (the current fingerprint of the item the
  request names, or ``None``), a fingerprint the caller read before the batch still matches
  after earlier operations of the same batch changed the item, and an item named by
  ``"@label"`` without a fingerprint gets its current one.
* **Two-step deletion** (D65): for an operation whose name starts with ``delete_`` or
  ``remove_`` (or with ``deletes=True``), ``Operation.dependents`` (default: the lookup of the
  same name in :data:`project_planner.edits.dependents.DEPENDENTS`) is called first unless the
  request has ``confirmed: true``; any dependent gives ``400 NEEDS_CONFIRMATION`` and the
  operation is not called. After it ran, every plan item ID it deleted (an ``id`` written in a
  plan file before and in none after) goes to ``retired_ids`` in ``plan.yaml`` and every
  reference to it left in the plan files is removed (:func:`project_planner.edits.dependents.
  after_delete`); both do nothing when the operation did it already.
* **Answers**: ``items`` (what was added, changed or deleted) are merged with those the engine
  finds itself (records, register rows and columns, people, the calendar, and plan items by
  ``id``), so a module may leave them out; the files are written in a safe order
  (:func:`safe_order`).

The operations of requirements, register, calendar and people are registered by
:mod:`project_planner.edits.api` in the same way.
"""

from __future__ import annotations

import datetime as dt
import difflib
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import yaml

from project_planner.edits._yaml import Doc, NotReadable, get, pairs, parse_doc, string_value
from project_planner.edits._yaml import text_value as _text_value
from project_planner.planfiles.model import (
    BACKLOG_FILE,
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_DIR,
    REQUIREMENTS_FILE,
    SPRINTS_FILE,
    WBS_DIR,
)

if TYPE_CHECKING:
    from project_planner.planfiles.model import LoadedPlan

__all__ = [
    "ID_KEYS",
    "Context",
    "Dependents",
    "Operation",
    "PlanFiles",
    "Step",
    "operation",
    "operation_names",
    "plan_edit_operation",
    "reading_order",
    "register_operation",
    "safe_order",
]

ID_KEYS = frozenset(
    {
        "id",
        "parent",
        "place_after",
        "predecessor",
        "successor",
        "task",
        "person",
        "series",
        "track",
        "item",
    }
)
"""Request keys that take an item ID (``ItemRef``): where a batch replaces ``"@label"``.

They are looked for at every depth of the request (``after: {id: "@row"}``, ``members[].person``,
``values[].item``) except inside ``origin`` and ``fields``, which hold text.
"""

_TEXT_ONLY = frozenset({"origin", "fields"})

# ============================================================================= plan files


def _rank(name: str) -> tuple[int, str]:
    if name == PLAN_FILE:
        return 0, ""
    if name.startswith(WBS_DIR + "/"):
        return 1, name
    if name == BACKLOG_FILE:
        return 2, ""
    if name == SPRINTS_FILE:
        return 3, ""
    if name == REQUIREMENTS_FILE:
        return 4, ""
    if name.startswith(REQUIREMENTS_DIR + "/"):
        return 5, name
    if name == REGISTER_FILE:
        return 6, ""
    return 7, name


def reading_order(names: Iterable[str]) -> list[str]:
    """Plan file names in the loader's reading order (``plan.yaml``, ``wbs/*``, ...)."""
    return sorted(dict.fromkeys(names), key=_rank)


def _is_level_file(name: str) -> bool:
    return name.startswith(REQUIREMENTS_DIR + "/") and name.endswith(".md")


_ID_WRITTEN = re.compile(
    r"""(?:^|[\s{,])id:[ \t]*["']?([A-Za-z0-9][A-Za-z0-9_.-]*)""", re.MULTILINE
)
"""Any ``id: X`` written in a file (a cheap, generous reading: an ID counts as used)."""


@dataclass(frozen=True, eq=False)
class PlanFiles:
    """The texts of every plan file of a folder, in memory: what a change works on.

    Attributes:
        texts: Relative path (``plan.yaml``, ``wbs/20-works.yaml``...) -> text, decoded with
            :func:`project_planner.edits.decode` (a BOM kept as U+FEFF); ``None`` for a file
            that does not exist. Give every plan file (``planfiles.loader.plan_file_paths``):
            dependents, new IDs and references are found in these texts only.
        legacy: The folder still has ``requirements/L*.md`` files: requirement and register
            edits are refused with ``LEGACY_LAYOUT``.
    """

    texts: Mapping[str, str | None]
    legacy: bool = False
    _cache: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "texts", MappingProxyType({n: self.texts[n] for n in reading_order(self.texts)})
        )

    def text(self, name: str) -> str | None:
        """The text of ``name``, or ``None`` when the file does not exist."""
        return self.texts.get(name)

    @property
    def names(self) -> list[str]:
        """The files that exist, in reading order."""
        return [n for n, t in self.texts.items() if t is not None]

    def changed(self, changes: Mapping[str, str | None]) -> PlanFiles:
        """These files with ``changes`` applied (``None`` removes a file)."""
        if not changes:
            return self
        return PlanFiles({**self.texts, **changes}, self.legacy)

    def plan(self) -> LoadedPlan:
        """The plan as the loader reads these texts (computed once per :class:`PlanFiles`)."""
        if "plan" not in self._cache:
            self._cache["plan"] = _load(self)
        plan: LoadedPlan = self._cache["plan"]
        return plan

    def used_ids(self) -> frozenset[str]:
        """Every ID of the folder: plan items, records, both ``retired_ids`` lists.

        A new item, record or person never takes one of them (reference, New IDs).
        """
        if "used" not in self._cache:
            from project_planner.edits._io import other_ids_of

            plan = self.plan()
            ids = set(other_ids_of(plan)) | set(plan.retired_ids)
            ids.update(r.id for r in plan.requirement_records)
            ids.update(plan.register.retired_ids)
            for name in self.names:  # entries the loader left out count too
                ids.update(_ID_WRITTEN.findall(self.text(name) or ""))
            self._cache["used"] = frozenset(ids)
        used: frozenset[str] = self._cache["used"]
        return used

    def other_ids(self) -> frozenset[str]:
        """:meth:`used_ids` but the records (``PlanTexts.other_ids`` of the register edits)."""
        if "other" not in self._cache:
            plan = self.plan()
            records = {r.id for r in plan.requirement_records}
            self._cache["other"] = frozenset(self.used_ids() - records)
        other: frozenset[str] = self._cache["other"]
        return other


def _load(files: PlanFiles) -> LoadedPlan:
    """The loader's reading of in-memory texts (as ``load_folder`` reads the files)."""
    from project_planner.engine.config import DEFAULT_CONFIG
    from project_planner.planfiles.loader import _Build
    from project_planner.planfiles.yamlsource import ParsedFile, parse_bytes

    parsed: list[ParsedFile] = []
    texts: dict[str, str] = {}
    for name in files.names:
        text = files.text(name) or ""
        body = text[1:] if text.startswith("﻿") else text
        texts[name] = body
        if _is_level_file(name):
            parsed.append(ParsedFile(name, None, ()))
        else:
            parsed.append(parse_bytes(name, body.encode("utf-8")))
    return _Build("<memory>", True, parsed, DEFAULT_CONFIG, texts).run()


# ============================================================================= operations


@dataclass(frozen=True)
class Step:
    """What one operation did to the files.

    Attributes:
        status: 200 (done, or already done), 400 (refused) or 409 (conflict).
        answer: The answer body (``EditOk``, ``EditProblemAnswer``, ``EditConflictAnswer``).
        changes: New text of each file changed (``None``: the file is removed). Empty unless 200.
        order: The order the operation needs among the files it changed, first first (e.g. a new
            record before the row naming it). The engine keeps it where it can (:func:`safe_order`).
    """

    status: int
    answer: dict[str, Any]
    changes: Mapping[str, str | None] = field(default_factory=dict)
    order: tuple[str, ...] = ()

    @classmethod
    def of(cls, result: Any) -> Step:
        """A step from a ``PlanEditResult`` (``status``, ``answer``, ``writes`` in order)."""
        writes = tuple(result.writes)
        return cls(result.status, result.answer, dict(writes), tuple(n for n, _ in writes))

    @classmethod
    def done(
        cls,
        answer: dict[str, Any] | None = None,
        changes: Mapping[str, str | None] | None = None,
        order: Sequence[str] = (),
    ) -> Step:
        """A 200 answer (``{"ok": True}`` by default)."""
        return cls(200, answer or {"ok": True}, dict(changes or {}), tuple(order))

    @classmethod
    def refused(cls, code: str, message: str, **extra: Any) -> Step:
        """A 400 answer: ``{problem: {code, message, **extra}}``; nothing is written."""
        return cls(400, {"problem": {"code": code, "message": message, **extra}})

    @classmethod
    def conflict(cls, item: dict[str, Any], yours: str | None, theirs: str | None) -> Step:
        """A 409 answer: the item changed or went since the caller read it."""
        return cls(409, {"conflict": {"item": item, "yours": yours, "theirs": theirs}})

    @property
    def ok(self) -> bool:
        """True for a 200 answer."""
        return self.status == 200


@dataclass(frozen=True)
class Dependents:
    """What depends on an item a delete or removal would take away (``NEEDS_CONFIRMATION``).

    Attributes:
        item: ``{id, name}`` of the item (``ProblemItem``).
        dependents: ``{id, name, how}`` of each dependent (``Dependent``), in plan order.
    """

    item: dict[str, str]
    dependents: list[dict[str, str]]


@dataclass(frozen=True)
class Context:
    """Who sends a change, and the date an origin is written with.

    Attributes:
        author: ``assistant``, ``owner-chat`` or ``owner-viewer`` (the ``by`` of an origin).
        today: The date written with an origin (``None``: today).
    """

    author: str = "owner-viewer"
    today: dt.date | None = None


Applier = Callable[[PlanFiles, Mapping[str, Any], Context], Step]
DependentsLookup = Callable[[PlanFiles, Mapping[str, Any]], "Dependents | None"]
FingerprintOf = Callable[[PlanFiles, Mapping[str, Any]], "str | None"]
Validator = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class Operation:
    """One operation of ``contract/edit.schema.json`` in the registry.

    Attributes:
        name: The ``op``.
        apply: ``(files, request, context) -> Step``. Called with a request already checked
            and with every ``"@label"`` resolved. It must not raise for a bad request or
            file (those are 400 answers); an exception is a bug and nothing is written.
        validate: Checks the request; raises
            :class:`project_planner.edits._validate.InvalidRequest` (``INVALID_REQUEST``).
            ``None`` uses ``validate_request`` (the ``_OPERATIONS`` table of ``_validate.py``).
        dependents: ``(files, request) -> Dependents | None`` for two-step deletion; ``None``
            uses :data:`project_planner.edits.dependents.DEPENDENTS` by name. Return ``None`` or
            an empty list when nothing depends on the item (or it is gone).
        deletes: The operation deletes or removes something (default: its name starts with
            ``delete_`` or ``remove_``): it takes ``confirmed``, asks first, and its deleted IDs
            are retired with their references removed.
        fingerprint_of: ``(files, request) -> str | None``: the current fingerprint of the item
            the request names (``None`` when it has none or is not found).
        id_keys: Request keys taking an item ID besides :data:`ID_KEYS`.
    """

    name: str
    apply: Applier
    validate: Validator | None = None
    dependents: DependentsLookup | None = None
    deletes: bool | None = None
    fingerprint_of: FingerprintOf | None = None
    id_keys: frozenset[str] = frozenset()

    @property
    def is_delete(self) -> bool:
        """Whether the two-step deletion rules apply."""
        if self.deletes is not None:
            return self.deletes
        return self.name.startswith(("delete_", "remove_"))


def plan_edit_operation(name: str, function: Callable[..., Any], **options: Any) -> Operation:
    """An :class:`Operation` from a function of the plan-edit convention (M03, M04, M05)::

        function(texts, request, *, author, today) -> PlanEditResult

    ``texts`` is every plan file by path (``None``: no such file); the result's ``writes`` are
    ``(file, new text)`` in the order to write them. ``options`` are the other fields of
    :class:`Operation` (``fingerprint_of``, ``dependents``...). The function checks the request
    itself, so ``validate`` defaults to the ``_OPERATIONS`` table as for every operation.
    """

    def apply(files: PlanFiles, request: Mapping[str, Any], context: Context) -> Step:
        result = function(dict(files.texts), request, author=context.author, today=context.today)
        return Step.of(result)

    return Operation(name, apply, **options)


_REGISTRY: dict[str, Operation] = {}


def register_operation(op: Operation, *, replace: bool = False) -> Operation:
    """Add ``op`` to the registry (once per name, unless ``replace``)."""
    if op.name == "batch":
        raise ValueError("batch is not an operation of a batch")
    if op.name in _REGISTRY and not replace and _REGISTRY[op.name] is not op:
        raise ValueError(f"operation {op.name!r} is registered already")
    _REGISTRY[op.name] = op
    return op


def operation(name: str) -> Operation | None:
    """The registered operation ``name``, or ``None``."""
    return _REGISTRY.get(name)


def operation_names() -> tuple[str, ...]:
    """Every registered operation, in registration order."""
    return tuple(_REGISTRY)


# ============================================================================= labels


class LabelError(Exception):
    """A label rule of a batch is broken (``INVALID_REQUEST``)."""


@dataclass
class Label:
    """What a label of a batch names: an item ID, or a register row (followed as rows move)."""

    kind: str  # "id" or "row"
    value: str = ""  # the ID
    index: int | None = None  # row: its index in rows now (None once deleted)
    fingerprint: str = ""  # row: its fingerprint when last seen
    key: str = "rows"  # row: the list it is in: rows, sow_rows (#359) or std_rows (#363)


def label_uses(request: Any, id_keys: frozenset[str] = ID_KEYS) -> list[str]:
    """Every ``"@label"`` the request writes where it takes an item ID, in order."""
    found: list[str] = []

    def walk(value: Any, key: str | None) -> None:
        if isinstance(value, Mapping):
            for k, v in value.items():
                if k not in _TEXT_ONLY:
                    walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, str) and key in id_keys and value.startswith("@"):
            found.append(value[1:])

    walk(request, None)
    return found


def check_labels(ops: Sequence[Any], id_keys_of: Callable[[Any], frozenset[str]]) -> None:
    """The label rules of a batch: unique labels; each ``"@label"`` defined by an earlier change.

    Raises:
        LabelError: with ``index`` set to the operation that breaks a rule.
    """
    defined: set[str] = set()
    for index, op in enumerate(ops):
        if not isinstance(op, Mapping):
            continue
        for name in label_uses(op, id_keys_of(op)):
            if name not in defined:
                error = LabelError(
                    f'"@{name}" names no earlier change of the batch: give the label to the '
                    "change that creates the item, before this one."
                )
                error.index = index  # type: ignore[attr-defined]
                raise error
        label = op.get("label")
        if isinstance(label, str):
            if label in defined:
                error = LabelError(f"The label {label!r} is used twice in the batch.")
                error.index = index  # type: ignore[attr-defined]
                raise error
            defined.add(label)


def resolve_labels(
    request: Mapping[str, Any],
    labels: Mapping[str, Label],
    files: PlanFiles,
    id_keys: frozenset[str] = ID_KEYS,
) -> tuple[dict[str, Any], bool]:
    """The request with every ``"@label"`` replaced; and whether its ``id`` was a label.

    A label of an item becomes its ID; a label of a register row, written as a row
    (``{id: "@label"}``), becomes ``{index, fingerprint}`` of where the row is now.

    Raises:
        LabelError: a label that names a row where an item is expected (or the reverse), or a
            row deleted earlier in the batch.
    """
    register_text = files.text(REGISTER_FILE)
    lists = {key: _row_entries(register_text, key) for key in ROW_LISTS}

    def row_ref(name: str) -> dict[str, Any]:
        label = labels[name]
        rows = lists[label.key]
        if label.index is None or label.index >= len(rows):
            raise LabelError(f'The row "@{name}" was deleted earlier in the batch.')
        return {"index": label.index, "fingerprint": rows[label.index][1]}

    def walk(value: Any, key: str | None) -> Any:
        if isinstance(value, Mapping):
            if (
                set(value) == {"id"}
                and isinstance(value["id"], str)
                and value["id"].startswith("@")
                and labels.get(value["id"][1:], Label("id")).kind == "row"
            ):
                return row_ref(value["id"][1:])
            return {k: (v if k in _TEXT_ONLY else walk(v, k)) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if isinstance(value, str) and key in id_keys and value.startswith("@"):
            name = value[1:]
            label = labels.get(name)
            if label is None:
                raise LabelError(f'"@{name}" names no earlier change of the batch.')
            if label.kind == "row":
                raise LabelError(
                    f'"@{name}" is a title or note row: name it as a row ({{"id": "@{name}"}}).'
                )
            return label.value
        return value

    resolved = walk(request, None)
    named = request.get("id")
    return resolved, isinstance(named, str) and named.startswith("@")


ROW_LISTS = ("rows", "sow_rows", "std_rows")
"""The row lists of register.yaml: the requirements register, the statement of work (#359) and the
industry standards (#363)."""


def _row_entries(text: str | None, key: str = "rows") -> list[tuple[str, str]]:
    """``(line text, fingerprint)`` of each entry of ``key`` (``rows``) in register.yaml."""
    if not text:
        return []
    try:
        doc = parse_doc(REGISTER_FILE, text)
        part = doc.list_part(key)
    except NotReadable:
        return []
    lines = doc.tf.lines
    return [("\n".join(lines[e.first - 1 : e.last]), e.fingerprint) for e in part.entries]


def follow_rows(before: str | None, after: str | None, key: str = "rows") -> list[int | None]:
    """For each row index of ``before``, its index in ``after`` (``None``: deleted or rewritten
    beyond recognition). Rows that only moved, or were rewritten in place, are followed."""
    old = _row_entries(before, key)
    new = _row_entries(after, key)
    out: list[int | None] = [None] * len(old)
    matcher = difflib.SequenceMatcher(
        None, [t for t, _ in old], [t for t, _ in new], autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                out[i1 + k] = j1 + k
    # a row that moved away (delete here, insert there) is found by its text when unique
    taken = {j for j in out if j is not None}
    for i, (text, _) in enumerate(old):
        if out[i] is None:
            matches = [j for j, (t, _) in enumerate(new) if t == text and j not in taken]
            if len(matches) == 1:
                out[i] = matches[0]
                taken.add(matches[0])
    return out


def new_row_index(
    before: str | None, after: str | None, kind: str, text: str, key: str = "rows"
) -> int | None:
    """The index of the title or note row ``{kind: text}`` an ``add_row`` wrote, or ``None``."""
    old = _row_entries(before, key)
    new = _row_entries(after, key)
    matcher = difflib.SequenceMatcher(
        None, [t for t, _ in old], [t for t, _ in new], autojunk=False
    )
    candidates: list[int] = []
    for tag, _, _, j1, j2 in matcher.get_opcodes():
        if tag in ("insert", "replace"):
            candidates.extend(range(j1, j2))
    for j in candidates:
        try:
            node = yaml.safe_load(new[j][0].lstrip(" -\t"))
        except yaml.YAMLError:
            continue
        if isinstance(node, dict) and node.get(kind) == text:
            return j
    return None


# ============================================================================= IDs in plan files

_LIST_KINDS = {
    "people": "person",
    "structures": "structure",
    "deliverables": "deliverable",
    "wbs": "wbs",
    "backlog": "backlog_item",
    "sprint_series": "sprint_series",
}
_SKIP_FILES = (REQUIREMENTS_FILE, REGISTER_FILE)


def _wbs_kind(node: yaml.Node) -> str:
    """The kind as the loader reads it: an item with ``items`` is a group whatever its
    ``type``; otherwise ``type`` when it is a kind, else a task."""
    if get(node, "items") is not None:
        return "group"
    written = _text_value(get(node, "type"))
    return written if written in ("group", "task", "milestone") else "task"


def _compose(text: str) -> yaml.Node | None:
    body = text[1:] if text.startswith("﻿") else text
    try:
        return yaml.compose(body, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return None


def item_nodes(name: str, root: yaml.Node | None) -> list[tuple[str, str, yaml.MappingNode]]:
    """``(id, kind, node)`` of every plan item written in a file (not records, rows or columns).

    Kinds: ``group``, ``task``, ``milestone``, ``sprint_series``, ``track``, ``backlog_item``,
    ``person``, ``deliverable``, ``structure``.
    """
    out: list[tuple[str, str, yaml.MappingNode]] = []
    if name in _SKIP_FILES or _is_level_file(name) or not isinstance(root, yaml.MappingNode):
        return out

    def visit(node: yaml.Node, kind: str) -> None:
        if not isinstance(node, yaml.MappingNode):
            return
        real = _wbs_kind(node) if kind == "wbs" else kind
        item_id = string_value(get(node, "id")) or _text_value(get(node, "id"))
        if item_id:
            out.append((item_id, real, node))
        child_kind = {"wbs": "wbs", "backlog_item": "backlog_item"}.get(kind)
        if child_kind is not None:
            children = get(node, "items")
            if isinstance(children, yaml.SequenceNode):
                for child in children.value:
                    visit(child, child_kind)
        if kind == "sprint_series":
            tracks = get(node, "tracks")
            if isinstance(tracks, yaml.SequenceNode):
                for track in tracks.value:
                    visit(track, "track")

    if name.startswith(WBS_DIR + "/"):
        visit(root, "wbs")
        return out
    for key, _, value in pairs(root):
        kind = _LIST_KINDS.get(key)
        if kind is not None and isinstance(value, yaml.SequenceNode):
            for entry in value.value:
                visit(entry, kind)
    return out


def defined_ids(name: str, text: str) -> dict[str, str]:
    """ID -> kind of every plan item written in one file (see :func:`item_nodes`)."""
    if name in _SKIP_FILES or _is_level_file(name) or not text:
        return {}
    out: dict[str, str] = {}
    for item_id, kind, _ in item_nodes(name, _compose(text)):
        out.setdefault(item_id, kind)
    return out


_REF_LISTS = {"after": "item", "people": "person", "members": "person", "produced_by": None}
_REF_SCALARS = ("milestone", "track", "parent")


def referenced_ids(name: str, text: str | None) -> set[str]:
    """IDs a file names without defining them: dependencies, people on tasks and tracks,
    deliverables' work, placements, tracks and parents of series, register rows' records."""
    out: set[str] = set()
    if not text or _is_level_file(name):
        return out
    root = _compose(text)
    if root is None:
        return out
    if name == REGISTER_FILE:
        rows = get(root, "rows") if isinstance(root, yaml.MappingNode) else None
        if isinstance(rows, yaml.SequenceNode):
            for row in rows.value:
                value = _text_value(get(row, "req")) if isinstance(row, yaml.MappingNode) else None
                if value:
                    out.add(value)
        return out

    def ref_of(entry: yaml.Node, key: str | None) -> str | None:
        if isinstance(entry, yaml.ScalarNode):
            return _text_value(entry)
        if key is not None and isinstance(entry, yaml.MappingNode):
            return _text_value(get(entry, key))
        return None

    def walk(node: yaml.Node, top: bool) -> None:
        if isinstance(node, yaml.MappingNode):
            for key, _, value in pairs(node):
                if key in _REF_LISTS and not (top and key == "people"):
                    if isinstance(value, yaml.SequenceNode):
                        for entry in value.value:
                            found = ref_of(entry, _REF_LISTS[key])
                            if found:
                                out.add(found)
                    continue
                if key in _REF_SCALARS:
                    found = _text_value(value)
                    if found:
                        out.add(found)
                    continue
                if key == "placements" and isinstance(value, yaml.MappingNode):
                    for _, _, items in pairs(value):
                        if isinstance(items, yaml.SequenceNode):
                            for entry in items.value:
                                found = ref_of(entry, None)
                                if found:
                                    out.add(found)
                    continue
                walk(value, False)
        elif isinstance(node, yaml.SequenceNode):
            for entry in node.value:
                walk(entry, False)

    walk(root, name == PLAN_FILE)
    return out


def retired_in(name: str, text: str | None) -> set[str]:
    """The entries of a file's top-level ``retired_ids``."""
    if not text or name not in (PLAN_FILE, REGISTER_FILE):
        return set()
    root = _compose(text)
    value = get(root, "retired_ids") if isinstance(root, yaml.MappingNode) else None
    if not isinstance(value, yaml.SequenceNode):
        return set()
    return {t for t in (_text_value(e) for e in value.value) if t}


def _record_ids(text: str | None) -> set[str]:
    if not text:
        return set()
    root = _compose(text)
    value = get(root, "requirements") if isinstance(root, yaml.MappingNode) else None
    if not isinstance(value, yaml.SequenceNode):
        return set()
    out = set()
    for entry in value.value:
        if isinstance(entry, yaml.MappingNode):
            found = _text_value(get(entry, "id"))
            if found:
                out.add(found)
    return out


def _defs(name: str, text: str | None) -> set[str]:
    if text is None:
        return set()
    if name == REQUIREMENTS_FILE:
        return _record_ids(text)
    return set(defined_ids(name, text))


# ============================================================================= write order


def safe_order(
    before: PlanFiles, after: PlanFiles, changed: Sequence[str], wanted: Sequence[str] = ()
) -> list[str]:
    """The order to write the changed files in, so that a plan read between two writes never
    names an item that is not written yet, nor loses an item that is still named.

    * A file that defines a new item goes before the changed files that name it.
    * A file that stops naming a deleted item, or that retires its ID, goes before the file
      that loses the item.
    * A file that gains a moved item goes before the file that loses it.

    Ties (and loops, which no order can satisfy) follow ``wanted`` (the operations' own
    orders), then reading order.
    """
    names = list(dict.fromkeys(changed))
    if len(names) < 2:
        return names
    preference = {n: i for i, n in enumerate(dict.fromkeys([*wanted, *reading_order(names)]))}
    defs_old = {n: _defs(n, before.text(n)) for n in names}
    defs_new = {n: _defs(n, after.text(n)) for n in names}
    refs_old = {n: referenced_ids(n, before.text(n)) for n in names}
    refs_new = {n: referenced_ids(n, after.text(n)) for n in names}
    retired_new = {n: retired_in(n, after.text(n)) - retired_in(n, before.text(n)) for n in names}
    edges: dict[str, set[str]] = {n: set() for n in names}  # n -> files written after n
    for d in names:
        for item in defs_new[d] - defs_old[d]:  # new (or moved in) here
            for r in names:
                if r != d and item in refs_new[r]:
                    edges[d].add(r)
            for o in names:
                if o != d and item in defs_old[o] and item not in defs_new[o]:
                    edges[d].add(o)  # moved: the new place first
        for item in defs_old[d] - defs_new[d]:  # gone from here
            if any(item in defs_new[o] for o in names if o != d):
                continue  # moved, handled above
            for r in names:
                if r == d:
                    continue
                if (item in refs_old[r] and item not in refs_new[r]) or item in retired_new[r]:
                    edges[r].add(d)
    indegree = {n: 0 for n in names}
    for n in names:
        for m in edges[n]:
            indegree[m] += 1
    out: list[str] = []
    remaining = set(names)
    while remaining:
        ready = [n for n in remaining if indegree[n] == 0]
        pick = min(ready or remaining, key=lambda n: preference[n])
        out.append(pick)
        remaining.discard(pick)
        for m in edges[pick]:
            if m in remaining:
                indegree[m] -= 1
    return out


# ============================================================================= items written


def _flat(doc: Doc, node: yaml.Node, skip: tuple[str, ...]) -> str:
    """A mapping's own source text: its pairs but the ``skip`` keys (children), one per line."""
    parts = []
    for key, key_node, value in pairs(node):
        if key in skip:
            continue
        parts.append(doc.slice(key_node) + ": " + _trimmed(doc.slice(value)))
    return "\n".join(parts)


def _trimmed(source: str) -> str:
    """A node's source without the blank and comment lines a block node ends with."""
    lines = source.split("\n")
    while len(lines) > 1 and (not lines[-1].strip() or lines[-1].strip().startswith("#")):
        lines.pop()
    return "\n".join(line.rstrip() for line in lines)


_CHILD_KEYS = {
    "group": ("items",),
    "backlog_item": ("items",),
    "sprint_series": ("tracks",),
}


def _plan_items(name: str, text: str | None) -> dict[tuple[str, str], str]:
    if not text or name in _SKIP_FILES or _is_level_file(name):
        return {}
    try:
        doc = parse_doc(name, text)
    except NotReadable:
        return {}
    out: dict[tuple[str, str], str] = {}
    for item_id, kind, node in item_nodes(name, doc.root):
        if kind in ("person", "structure"):
            continue  # people: by their entry's fingerprint (below)
        out.setdefault((kind, item_id), _flat(doc, node, _CHILD_KEYS.get(kind, ())))
    return out


def _record_prints(text: str | None) -> dict[str, tuple[str, str]]:
    from project_planner.edits._records import Records

    if not text:
        return {}
    try:
        records = Records(parse_doc(REQUIREMENTS_FILE, text))
    except NotReadable:
        return {}
    out: dict[str, tuple[str, str]] = {}
    for record in records.records:
        out.setdefault(record.id, (record.kind, record.entry.fingerprint))
    return out


def _columns(text: str | None) -> dict[str, str]:
    if not text:
        return {}
    try:
        doc = parse_doc(REGISTER_FILE, text)
        part = doc.list_part("columns")
    except NotReadable:
        return {}
    out: dict[str, str] = {}
    for entry in part.entries:
        column = (
            _text_value(get(entry.node, "id")) if isinstance(entry.node, yaml.MappingNode) else None
        )
        if column:
            out.setdefault(column, entry.fingerprint)
    return out


def row_items(before: str | None, after: str | None) -> tuple[list[dict[str, Any]], set[str]]:
    """Title and note rows added, changed or deleted; and the records whose row changed."""
    old = _row_entries(before)
    new = _row_entries(after)

    def kind_of(line: str) -> tuple[str, str | None]:
        try:
            node = yaml.safe_load(line.lstrip(" -\t"))
        except yaml.YAMLError:
            return "", None
        if isinstance(node, dict):
            if "req" in node:
                return "req", str(node["req"])
            if "title" in node or "note" in node:
                return "text", None
        return "", None

    items: list[dict[str, Any]] = []
    records: set[str] = set()
    matcher = difflib.SequenceMatcher(
        None, [t for t, _ in old], [t for t, _ in new], autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        pairs_ = list(zip(range(i1, i2), range(j1, j2), strict=False))
        for i, j in pairs_:
            ki, ri = kind_of(old[i][0])
            kj, rj = kind_of(new[j][0])
            if ki == kj == "text":
                items.append(
                    {
                        "kind": "register_row",
                        "id": new[j][1],
                        "change": "changed",
                        "fingerprint": new[j][1],
                    }
                )
                continue
            for k, r, fp, change in ((ki, ri, old[i][1], "deleted"), (kj, rj, new[j][1], "added")):
                if k == "text":
                    entry = {"kind": "register_row", "id": fp, "change": change}
                    if change == "added":
                        entry["fingerprint"] = fp
                    items.append(entry)
                elif k == "req" and r:
                    records.add(r)
        for i in range(i1 + len(pairs_), i2):
            k, r = kind_of(old[i][0])
            if k == "text":
                items.append({"kind": "register_row", "id": old[i][1], "change": "deleted"})
            elif r:
                records.add(r)
        for j in range(j1 + len(pairs_), j2):
            k, r = kind_of(new[j][0])
            if k == "text":
                items.append(
                    {
                        "kind": "register_row",
                        "id": new[j][1],
                        "change": "added",
                        "fingerprint": new[j][1],
                    }
                )
            elif r:
                records.add(r)
    return items, records


def written_items(
    before: PlanFiles, after: PlanFiles, changed: Iterable[str]
) -> list[dict[str, Any]]:
    """``ItemWritten`` of every item a change added, changed or deleted, found in the texts.

    Records, register titles and notes, columns, people, the calendar, the project settings and
    plan items by ``id`` (a group is changed when its own keys change, not its children's).
    Plan items carry no fingerprint here (their module gives it).
    """
    from project_planner.edits.plan_settings import calendar_fingerprint, person_fingerprints

    changed = set(changed)
    items: list[dict[str, Any]] = []

    def add(kind: str, item_id: str, change: str, fingerprint: str | None = None) -> None:
        entry: dict[str, Any] = {"kind": kind, "id": item_id, "change": change}
        if fingerprint is not None and change != "deleted":
            entry["fingerprint"] = fingerprint
        items.append(entry)

    def diff(old: Mapping[Any, Any], new: Mapping[Any, Any], emit: Callable[..., None]) -> None:
        for key in new:
            if key not in old:
                emit(key, "added")
            elif old[key] != new[key]:
                emit(key, "changed")
        for key in old:
            if key not in new:
                emit(key, "deleted")

    project_id = ""
    if PLAN_FILE in changed:
        b, a = before.text(PLAN_FILE), after.text(PLAN_FILE)
        project_id = _project_id(a) or _project_id(b) or ""
        cal_b = calendar_fingerprint(b) if b else None
        cal_a = calendar_fingerprint(a) if a else None
        if cal_b != cal_a:
            add("calendar", project_id, "changed", cal_a)
        if _section(b, "project") != _section(a, "project"):
            add("settings", project_id, "changed")
        pb = person_fingerprints(b) if b else {}
        pa = person_fingerprints(a) if a else {}
        diff(pb, pa, lambda key, change: add("person", key, change, pa.get(key)))
    for name in reading_order(changed):
        if name in _SKIP_FILES or _is_level_file(name):
            continue
        ob, oa = _plan_items(name, before.text(name)), _plan_items(name, after.text(name))
        moved_in = {k for k in oa if k not in ob}
        moved_out = {k for k in ob if k not in oa}
        for key in sorted(moved_in, key=list(oa).index):
            if not _defined_elsewhere(after, name, key, changed):
                add(key[0], key[1], "added")
        for key in oa:
            if key in ob and ob[key] != oa[key]:
                add(key[0], key[1], "changed")
        for key in sorted(moved_out, key=list(ob).index):
            if not _defined_elsewhere(after, name, key, changed):
                add(key[0], key[1], "deleted")
    records_touched: set[str] = set()
    if REGISTER_FILE in changed:
        rows, records_touched = row_items(before.text(REGISTER_FILE), after.text(REGISTER_FILE))
        cb, ca = _columns(before.text(REGISTER_FILE)), _columns(after.text(REGISTER_FILE))
        diff(cb, ca, lambda key, change: add("column", key, change, ca.get(key)))
        items.extend(rows)
    if REQUIREMENTS_FILE in changed or records_touched:
        rb = _record_prints(before.text(REQUIREMENTS_FILE))
        ra = _record_prints(after.text(REQUIREMENTS_FILE))
        listed: set[str] = set()

        def record(key: str, change: str) -> None:
            listed.add(key)
            kind = (ra.get(key) or rb.get(key) or ("requirement", ""))[0]
            add(kind, key, change, ra[key][1] if key in ra else None)

        diff(rb, ra, record)
        for record_id in sorted(records_touched - listed):
            if record_id in ra:
                add(ra[record_id][0], record_id, "changed", ra[record_id][1])
    return items


def _defined_elsewhere(
    files: PlanFiles, name: str, key: tuple[str, str], changed: set[str]
) -> bool:
    """A plan item that left ``name`` but is written in another changed file (a move)."""
    return any(other != name and key in _plan_items(other, files.text(other)) for other in changed)


def _project_id(text: str | None) -> str | None:
    root = _compose(text) if text else None
    project = get(root, "project") if isinstance(root, yaml.MappingNode) else None
    return _text_value(get(project, "id")) if isinstance(project, yaml.MappingNode) else None


def _section(text: str | None, key: str) -> str | None:
    if not text:
        return None
    try:
        doc = parse_doc(PLAN_FILE, text)
    except NotReadable:
        return None
    found = doc.key(key)
    return None if found is None else doc.slice(found[1])


def merge_items(steps: Sequence[Sequence[Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """The items of several operations as one list: one entry per item, in the order the
    operations first touched it, with the net change (added then changed: added; added then
    deleted: left out; changed then deleted: deleted) and the last fingerprint."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for items in steps:
        for item in items:
            key = (str(item["kind"]), str(item["id"]))
            new = dict(item)
            old = out.get(key)
            if old is None:
                out[key] = new
                continue
            if old["change"] == "added" and new["change"] == "deleted":
                out[key] = {**new, "change": "gone"}
                continue
            if old["change"] == "added" or old["change"] == "gone" and new["change"] != "deleted":
                new["change"] = "added"
            out[key] = new
    result = []
    for item in out.values():
        if item["change"] == "gone":
            continue
        if item["change"] == "deleted":
            item.pop("fingerprint", None)
        result.append(item)
    return result
