"""What a plan folder becomes once loaded: :class:`LoadedPlan` and :class:`Problem`.

This module is the contract between the plan-file format v0.2
(``docs/format/reference.md``) and every Python layer built on it: the tolerant
loader and checker, the deliverables/structures links, the sprint layer, the
snapshot builder and the edit layer. It holds data only: no file reading, no
validation across items and no calculation.

Format v0.2 (D53) keeps every v0.1 key except task ``requirements`` and adds the
requirements register: the records of ``requirements.yaml``
(:class:`Requirement`) and the arrangement of ``register.yaml``
(:class:`Register`). The ReqViewer types :class:`RequirementKind` and
:class:`RequirementRecord` describe the old ``requirements/L*.md`` layout and are
kept only until the links layer stops using them.

Overview
--------
A :class:`LoadedPlan` is

* an engine :class:`~project_planner.engine.model.Project` holding everything the
  engine schedules as written in the files (calendar, WBS nodes, people as
  resources, assignments, dependencies), **plus**
* the metadata the engine does not know about: where each item was written (file
  and line), provenance per field, requirement links, structure tags, staffing
  needs, deliverables, sprint series and their tracks, the backlog and its
  placements, the requirement records and the register, the settings that took
  their default, and the list of :class:`Problem` found while loading.

Mapping of the plan files onto the engine ``Project``
-----------------------------------------------------
* ``project`` / ``calendar`` keys -> ``Project`` fields and its ``Calendar``.
  Invalid calendar values are replaced by their defaults (D35) and reported.
* ``people`` -> ``Resource(id, name, hourly_rate)``; a missing ``hourly_rate`` is
  ``None`` (cost incomplete), never invented.
* WBS ``group`` / ``task`` / ``milestone`` items -> ``WbsNode``; ``order`` is the
  0-based position among the siblings, after the folder's ordering rules
  (reference section "Order").
* A **sprint series** is a ``WbsNode`` of kind ``group`` with the series ID; each
  of its **tracks** is a ``group`` node (ID = track ID) whose parent is the series.
  The sprints themselves are *not* in ``project``: the sprint layer adds them.
* Task ``people`` -> ``Assignment(task_id, person_id, percent)``.
* Task ``after`` entries -> ``Dependency`` with the ID
  :func:`dependency_id` ``(pred, succ)`` = ``"<pred>-><succ>"``. A dependency
  with a sprint series at either end is **not** in ``project``; it is kept in
  :attr:`LoadedPlan.series_dependencies` for the sprint layer, which rewires it to
  the series' first or last sprint.
* Staffing needs never become assignments or capacity (D42).

Everything a loader leaves out is recorded as a :class:`Problem` with
``fallback=Fallback.LEFT_OUT``; every value replaced by its documented default
has ``fallback=Fallback.DEFAULT_USED`` (D35).

Conventions
-----------
* All types are frozen, slotted dataclasses or ``str``-valued enums. Collections
  are ``tuple`` and mappings are read-only :class:`~project_planner.engine.frozen.ReadOnlyMap`
  (plain ``dict`` / ``list`` arguments are converted on construction).
  Equality is by value. Types holding a mapping are not hashable.
* File paths are relative to the plan folder, with ``/`` separators
  (``"wbs/20-works.yaml"``). Lines are 1-based; ``None`` when unknown.
* Numbers are ``Decimal``; dates are ``datetime.date``.
* ``to_dict()`` gives a JSON-ready ``dict`` (``Decimal`` and ``TimeQty`` as text,
  dates as ISO text, enums as their values, ``None`` kept). :class:`Problem` and
  :class:`Provenance` also have ``from_dict()``; the round trip is exact.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, TypeVar

from project_planner.engine.errors import Severity
from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import (
    Calendar,
    Dependency,
    Project,
    TimeQty,
)

__all__ = [
    "BACKLOG_FILE",
    "DEPENDENCY_ID_SEPARATOR",
    "FORMAT_VERSION",
    "OLDER_FORMAT_VERSIONS",
    "PLAN_FILE",
    "REGISTER_FILE",
    "REQUIREMENTS_DIR",
    "REQUIREMENTS_FILE",
    "SPRINTS_FILE",
    "SUPPORTED_FORMAT_VERSIONS",
    "WBS_DIR",
    "BacklogItem",
    "BacklogLevel",
    "Deliverable",
    "EntryInfo",
    "Fallback",
    "LoadedPlan",
    "PersonInfo",
    "Placement",
    "Problem",
    "ProblemCode",
    "Provenance",
    "ProvenanceKind",
    "OUTLINES",
    "Outline",
    "REQUIREMENTS_OUTLINE",
    "SOW_OUTLINE",
    "STANDARDS_OUTLINE",
    "outline_named",
    "outline_of_kind",
    "RecordKind",
    "Register",
    "RegisterColumn",
    "RegisterRow",
    "RegisterRowKind",
    "Requirement",
    "RequirementKind",
    "RequirementRecord",
    "Severity",
    "SourceLocation",
    "SprintSeries",
    "StaffingNeed",
    "Structure",
    "Track",
    "TrackMember",
    "WbsItemInfo",
    "WbsItemKind",
    "dependency_id",
    "project_to_dict",
    "sprint_id",
]

# =============================================================================
# Format constants
# =============================================================================

FORMAT_VERSION = "0.2"
"""The format version this toolkit writes and documents (D53: the requirements register)."""

SUPPORTED_FORMAT_VERSIONS: tuple[str, ...] = ("0.1", "0.2")
"""Every ``format`` value the loader reads, oldest first; the last is :data:`FORMAT_VERSION`.

Anything else is reported (``FORMAT_UNSUPPORTED``) and read as the current version.
"""

OLDER_FORMAT_VERSIONS: tuple[str, ...] = ("0.1",)
"""Supported versions older than :data:`FORMAT_VERSION`.

A folder declaring one is still read in full and reported (``FORMAT_OLDER``);
``planner migrate`` raises it to the current version.
"""

PLAN_FILE = "plan.yaml"
"""The one required file of a plan folder."""
WBS_DIR = "wbs"
"""Folder of WBS section files (``wbs/*.yaml``, one top-level item each, by file name)."""
BACKLOG_FILE = "backlog.yaml"
"""Optional backlog section file."""
SPRINTS_FILE = "sprints.yaml"
"""Optional sprint-series section file."""
REQUIREMENTS_FILE = "requirements.yaml"
"""Optional file of requirement and assumption records (:class:`Requirement`), at the root."""
REGISTER_FILE = "register.yaml"
"""Optional file of the register (:class:`Register`): columns, rows and retired IDs."""
REQUIREMENTS_DIR = "requirements"
"""Folder of the old requirement level files (``requirements/L*.md``, ReqViewer format).

Format v0.1 only: still read and reported (``REQ_LEGACY_LEVEL_FILES``) in v0.2.
"""

DEPENDENCY_ID_SEPARATOR = "->"
"""Separator in generated dependency IDs: ``"<pred>-><succ>"``."""


def dependency_id(pred_id: str, succ_id: str) -> str:
    """ID of the engine ``Dependency`` written as ``after: [pred_id]`` on ``succ_id``.

    Plan files never write dependency IDs; one pair of items has at most one
    dependency, so the pair identifies it: ``dependency_id("T-DEMO", "T-REWIRE")``
    is ``"T-DEMO->T-REWIRE"``.
    """
    return f"{pred_id}{DEPENDENCY_ID_SEPARATOR}{succ_id}"


def sprint_id(track_id: str, number: int) -> str:
    """ID of sprint ``number`` (1-based) of a track: the track ID followed by the number.

    ``sprint_id("A", 2)`` is ``"A2"``. Placements in the files use these IDs.

    Raises:
        ValueError: if ``number`` is not an ``int`` >= 1.
    """
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError(f"sprint number must be an int >= 1, got {number!r}")
    return f"{track_id}{number}"


# =============================================================================
# Small helpers
# =============================================================================

_T = TypeVar("_T")
_K = TypeVar("_K")
_V = TypeVar("_V")


def _set(obj: object, name: str, value: object) -> None:
    object.__setattr__(obj, name, value)


def _freeze_map(value: Mapping[_K, _V] | None) -> ReadOnlyMap[_K, _V]:
    if value is None:
        return ReadOnlyMap()
    if isinstance(value, ReadOnlyMap):
        return value
    if not isinstance(value, Mapping):
        raise TypeError(f"expected a mapping, got {type(value).__name__}")
    return ReadOnlyMap(value)


def _freeze_tuple(value: Iterable[_T], what: str) -> tuple[_T, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Iterable):
        raise TypeError(f"{what} must be a collection, got {type(value).__name__}")
    return tuple(value)


def _dec(value: object, what: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    raise TypeError(f"{what} must be a Decimal (or int), got {type(value).__name__} {value!r}")


def _jsonable(value: Any) -> Any:
    """Turn model values into JSON-ready values (see module docstring)."""
    if value is None or isinstance(value, bool | int | str):
        return value.value if isinstance(value, StrEnum) else value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, TimeQty):
        return str(value)
    if isinstance(value, dt.date):  # also datetime, never used here
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.strftime("%H:%M")
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {str(_jsonable(k)): _jsonable(v) for k, v in value.items()}
    if isinstance(value, frozenset | set):
        return sorted(_jsonable(v) for v in value)
    if isinstance(value, tuple | list):
        return [_jsonable(v) for v in value]
    raise TypeError(f"cannot serialise {type(value).__name__}")


def _fields_dict(obj: Any) -> dict[str, Any]:
    return {name: _jsonable(getattr(obj, name)) for name in obj.__dataclass_fields__}


# =============================================================================
# Problems
# =============================================================================


class Fallback(StrEnum):
    """What the loader did instead of using an entry as written (D35)."""

    LEFT_OUT = "left out"
    """The entry (item, dependency, assignment, link...) is not used at all."""
    DEFAULT_USED = "default used"
    """The value was replaced by its documented default (e.g. ``hours_per_day`` 8)."""


class ProblemCode(StrEnum):
    """Codes of problems found in plan files (stable; tests match on codes).

    The loader may also report engine ``Issue`` codes verbatim (``DEP_CYCLE``,
    ``DEP_GROUP_ENDPOINT``, ``CAL_HOURS_PER_DAY_RANGE``, ``ASSIGN_PERCENT_RANGE``,
    ``TASK_UNSIZED``...), so :attr:`Problem.code` is a ``str``, not only these.
    """

    YAML_SYNTAX = "YAML_SYNTAX"
    """A file is not readable YAML (or not UTF-8). The whole file is left out."""
    FILE_SHAPE = "FILE_SHAPE"
    """A file's top level has the wrong shape (e.g. a list where a mapping is expected)."""
    PLAN_FILE_MISSING = "PLAN_FILE_MISSING"
    """The folder has section files but no ``plan.yaml``."""
    FORMAT_MISSING = "FORMAT_MISSING"
    """``plan.yaml`` has no ``format`` key; read as the current version."""
    FORMAT_UNSUPPORTED = "FORMAT_UNSUPPORTED"
    """``format`` names a version this toolkit does not read; message names both."""
    UNKNOWN_KEY = "UNKNOWN_KEY"
    """A key the format does not define (warning; the key is ignored)."""
    MISSING_KEY = "MISSING_KEY"
    """A required key is absent (e.g. an item without ``id``)."""
    BAD_VALUE = "BAD_VALUE"
    """A value of the wrong type or form (e.g. a date that is not a date)."""
    OUT_OF_RANGE = "OUT_OF_RANGE"
    """A number outside its documented range (e.g. ``percent`` 0, ``focus_factor`` 1.5)."""
    NEGATIVE_VALUE = "NEGATIVE_VALUE"
    """A duration, effort or estimate below zero."""
    UNITLESS = "UNITLESS"
    """A quantity without a unit (``duration: 5``)."""
    BAD_UNIT = "BAD_UNIT"
    """A quantity with a unit the field does not accept (``duration: 3w``)."""
    SIZING_CONFLICT = "SIZING_CONFLICT"
    """A task has both ``duration`` and ``effort``; both are left out."""
    SIZING_NOT_ALLOWED = "SIZING_NOT_ALLOWED"
    """A group or milestone has ``duration``/``effort``/``people``."""
    DUPLICATE_ID = "DUPLICATE_ID"
    """An ID already used in the folder; the later item is left out."""
    DUPLICATE_ENTRY = "DUPLICATE_ENTRY"
    """The same dependency, person, tag or placement twice in one place."""
    UNKNOWN_REF = "UNKNOWN_REF"
    """A reference to an ID that exists nowhere in the folder."""
    WRONG_REF_KIND = "WRONG_REF_KIND"
    """A reference to an existing ID of the wrong kind (e.g. ``people: [T-DEMO]``)."""
    SOURCE_WITHOUT_REF = "SOURCE_WITHOUT_REF"
    """Provenance ``kind: source`` without ``ref`` (the value itself is still used)."""
    PROVENANCE_MISSING_BY = "PROVENANCE_MISSING_BY"
    """Provenance ``proposed``/``confirmed`` without ``by`` (the value is still used)."""
    MULTIPLE_PLACEMENTS = "MULTIPLE_PLACEMENTS"
    """A backlog item placed in more than one sprint; counted in none."""
    ESTIMATE_NOT_LEAF = "ESTIMATE_NOT_LEAF"
    """An estimate on a backlog item that has sub-items; left out (would count twice)."""
    FORMAT_OLDER = "FORMAT_OLDER"
    """``format`` names an older supported version (``0.1``); read in full, reported only."""
    REQ_LEGACY_LEVEL_FILES = "REQ_LEGACY_LEVEL_FILES"
    """Requirements in old level files (``requirements/L*.md``); read, reported only."""
    REQ_TYPE_RENAMED = "REQ_TYPE_RENAMED"
    """A record says ``type`` (``Type``): read as ``requirement_type``, reported only."""
    LINK_NOT_USED = "LINK_NOT_USED"
    """A link the format no longer has (task ``requirements``, ``Parent(s)``); left out (D49)."""
    REGISTER_UNKNOWN_ID = "REGISTER_UNKNOWN_ID"
    """A register row names a requirement that does not exist; the row is left out."""


@dataclass(frozen=True, slots=True)
class Problem:
    """One problem found in the plan files, located as precisely as possible.

    The same type serves ``planner check`` (agents: every problem, one pass) and
    the viewer's "items not shown" list (D35).

    Attributes:
        file: File the problem is in, relative to the plan folder with ``/``
            separators (``"wbs/20-works.yaml"``); ``""`` for the folder itself
            (e.g. ``PLAN_FILE_MISSING``).
        line: 1-based line of the offending key or entry, or ``None`` if unknown.
        item_id: ID of the item concerned (task, person, series, backlog item,
            requirement...), or ``None`` (file-level or settings problems).
        field: Key concerned, as written in the file (``"effort"``, ``"after"``,
            ``"hours_per_day"``), or ``None`` for whole-item problems. For an
            entry of a list, the list key (``"after"``, ``"people"``).
        code: Stable code: a :class:`ProblemCode` value or an engine ``Issue`` code.
        message: What is wrong, in plain words, naming the value found.
        expected: What would be accepted (``"a duration such as '5d' or '40h'"``),
            or ``None``.
        fallback: What was done instead: :attr:`Fallback.LEFT_OUT`,
            :attr:`Fallback.DEFAULT_USED`, or ``None`` when the entry is still
            used as written (the problem is reported only).
        severity: ``error`` (the plan is wrong), ``warning`` (probably wrong, e.g.
            an unknown key) or ``info`` (e.g. start moved off a weekend).
    """

    file: str
    line: int | None
    item_id: str | None
    field: str | None
    code: str
    message: str
    expected: str | None = None
    fallback: Fallback | None = None
    severity: Severity = Severity.ERROR

    def __post_init__(self) -> None:
        for name in ("file", "code", "message"):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"Problem.{name} must be a str")
        if self.line is not None and (
            isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1
        ):
            raise ValueError(f"Problem.line must be an int >= 1 or None, got {self.line!r}")
        if self.fallback is not None and not isinstance(self.fallback, Fallback):
            _set(self, "fallback", Fallback(self.fallback))
        if not isinstance(self.severity, Severity):
            _set(self, "severity", Severity(self.severity))

    @property
    def is_error(self) -> bool:
        """True for :attr:`Severity.ERROR`."""
        return self.severity is Severity.ERROR

    def sort_key(self) -> tuple[str, int, str, str, str]:
        """Order used when listing problems: file, line, item, field, code."""
        return (
            self.file,
            self.line if self.line is not None else 0,
            self.item_id or "",
            self.field or "",
            self.code,
        )

    def where(self) -> str:
        """``"wbs/20-works.yaml:14 T-REWIRE.effort"``: file, line, item and field."""
        text = self.file or "."
        if self.line is not None:
            text += f":{self.line}"
        target = self.item_id or ""
        if self.field:
            target = f"{target}.{self.field}" if target else self.field
        return f"{text} {target}" if target else text

    def __str__(self) -> str:
        """``"<where>: <severity> <code>: <message> (expected ...) [left out]"``."""
        text = f"{self.where()}: {self.severity.value} {self.code}: {self.message}"
        if self.expected:
            text += f" (expected {self.expected})"
        if self.fallback is not None:
            text += f" [{self.fallback.value}]"
        return text

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict with exactly the attribute names as keys."""
        return _fields_dict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Problem:
        """Inverse of :meth:`to_dict`. Missing optional keys take their defaults."""
        return cls(
            file=data["file"],
            line=data.get("line"),
            item_id=data.get("item_id"),
            field=data.get("field"),
            code=data["code"],
            message=data["message"],
            expected=data.get("expected"),
            fallback=Fallback(data["fallback"]) if data.get("fallback") is not None else None,
            severity=Severity(data.get("severity", Severity.ERROR)),
        )


# =============================================================================
# Provenance and locations
# =============================================================================


class ProvenanceKind(StrEnum):
    """Where a value comes from (REQ-005, D59)."""

    SOURCE = "source"
    """Taken from the project definition; ``ref`` says where (document and section)."""
    PROPOSED = "proposed"
    """An estimate or assumption made by an author (``by``): not a fact."""
    CONFIRMED = "confirmed"
    """A proposal the owner accepted (``by``). Written only on the owner's word: by an author,
    or by the toolkit's ``confirm_values`` (D67)."""
    OWNER = "owner"
    """Stated by the owner, in the chat or in the viewer (``by: owner``); shown as "yours"
    (D67)."""


@dataclass(frozen=True, slots=True)
class Provenance:
    """Provenance of one value (or of a whole item, field ``"item"``).

    Attributes:
        kind: :class:`ProvenanceKind`.
        ref: Reference in the project definition, e.g. ``"brief.md §4"``. Required
            for ``source`` (else ``SOURCE_WITHOUT_REF``); optional otherwise (a
            confirmed value may keep the reference it was checked against).
        quote: Optional quotation from the source.
        by: Who proposed (``proposed``) or confirmed (``confirmed``) the value, or
            who extracted it (``source``, optional): ``"estimator-agent"``, ``"owner"``.
        date: Optional date the value was proposed or confirmed.
        note: Optional free text (reasoning, assumption behind an estimate).
    """

    kind: ProvenanceKind
    ref: str | None = None
    quote: str | None = None
    by: str | None = None
    date: dt.date | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ProvenanceKind):
            _set(self, "kind", ProvenanceKind(self.kind))
        if self.date is not None and (
            isinstance(self.date, dt.datetime) or not isinstance(self.date, dt.date)
        ):
            raise TypeError("Provenance.date must be a datetime.date or None")

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict with the attribute names as keys."""
        return _fields_dict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Provenance:
        """Inverse of :meth:`to_dict` (``date`` as ISO text or ``None``)."""
        raw_date = data.get("date")
        return cls(
            kind=ProvenanceKind(data["kind"]),
            ref=data.get("ref"),
            quote=data.get("quote"),
            by=data.get("by"),
            date=dt.date.fromisoformat(raw_date) if isinstance(raw_date, str) else raw_date,
            note=data.get("note"),
        )


ProvenanceMap = Mapping[str, Provenance]
"""Field name as written (``"effort"``, ``"after"``, ``"item"``...) -> its provenance."""


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """Where something is written.

    Attributes:
        file: Path relative to the plan folder, ``/`` separators.
        line: 1-based line of the item's first key (or of the entry), or ``None``.
    """

    file: str
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """``{"file": ..., "line": ...}``."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class EntryInfo:
    """Location and provenance of an entry without an ID of its own.

    Used for dependencies (keyed by :func:`dependency_id`) and assignments (keyed
    by ``Assignment.key_text``, ``"<task>/<person>"``).

    Attributes:
        location: Where the entry is written (the successor's ``after`` entry, the
            task's ``people`` entry).
        provenance: The entry's own provenance, else the provenance written for the
            whole list on the item (``provenance: {after: ...}``), else ``None``.
    """

    location: SourceLocation
    provenance: Provenance | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


# =============================================================================
# WBS metadata, people, needs, structures, deliverables
# =============================================================================


class WbsItemKind(StrEnum):
    """Kind of a WBS item as written. Series and tracks are ``group`` nodes in the engine."""

    GROUP = "group"
    TASK = "task"
    MILESTONE = "milestone"
    SPRINT_SERIES = "sprint_series"
    TRACK = "track"


@dataclass(frozen=True, slots=True)
class WbsItemInfo:
    """Metadata of one WBS node of :attr:`LoadedPlan.project` (any kind).

    Attributes:
        id: The node ID (same as ``WbsNode.id``).
        kind: :class:`WbsItemKind` as written.
        location: File and line of the item.
        objective: ``objective`` text as written, or ``None``.
        description: ``description`` text as written, or ``None``.
        sizing_text: The ``duration``/``effort`` value exactly as written
            (``"12d"``, ``"40 h"``), or ``None``. The parsed value is on the node.
        provenance: Field name -> provenance, for the item's own fields
            (``"duration"``, ``"effort"``, ``"after"``, ``"people"``, ``"needs"``,
            ``"requirements"``, ``"item"`` for the item as a whole...).
        requirement_ids: Requirement IDs listed in ``requirements``, in written
            order, duplicates removed. Unknown IDs are kept here; checking them is
            the links layer's job.
        structure_tags: Structure ID -> tag, as written on this item (not
            inherited; see the reference for inheritance).
    """

    id: str
    kind: WbsItemKind
    location: SourceLocation
    objective: str | None = None
    description: str | None = None
    sizing_text: str | None = None
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)
    requirement_ids: tuple[str, ...] = ()
    structure_tags: Mapping[str, str] = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        if not isinstance(self.kind, WbsItemKind):
            _set(self, "kind", WbsItemKind(self.kind))
        _set(self, "provenance", _freeze_map(self.provenance))
        _set(self, "requirement_ids", _freeze_tuple(self.requirement_ids, "requirement_ids"))
        _set(self, "structure_tags", _freeze_map(self.structure_tags))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class PersonInfo:
    """Metadata of one person (the engine ``Resource`` holds ID, name and rate).

    Attributes:
        id: Person ID (same as ``Resource.id``).
        location: File and line.
        role: ``role`` as written (``"Electrician"``), or ``None``. Matched against
            staffing-need roles for display only.
        description: Free text, or ``None``.
        provenance: Field name -> provenance (``"hourly_rate"``, ``"item"``...).
    """

    id: str
    location: SourceLocation
    role: str | None = None
    description: str | None = None
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        _set(self, "provenance", _freeze_map(self.provenance))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class StaffingNeed:
    """An estimated need for unnamed people on a task: ``count`` x ``role`` at ``percent``.

    Shown and counted in team loading as a separate part; never an assignment,
    never in a named person's loading and never capacity for scheduling (D42).

    Attributes:
        task_id: The task with the need.
        role: Role as written (``"Plasterer"``).
        count: Number of people, ``int`` >= 1.
        percent: Allocation of each, ``> 0`` (default 100).
        location: File and line of the ``needs`` entry.
        provenance: The entry's provenance, else the item's ``provenance.needs``.
    """

    task_id: str
    role: str
    count: int
    location: SourceLocation
    percent: Decimal = Decimal(100)
    provenance: Provenance | None = None

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"StaffingNeed.count must be an int >= 1, got {self.count!r}")
        percent = _dec(self.percent, "StaffingNeed.percent")
        if not percent.is_finite() or percent <= 0:
            raise ValueError(f"StaffingNeed.percent must be > 0, got {percent}")
        _set(self, "percent", percent)

    @property
    def fte(self) -> Decimal:
        """Full-time equivalents: ``count * percent / 100``."""
        return self.count * self.percent / 100

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class Structure:
    """An alternative top-level structure (technical, contractual, management...).

    Attributes:
        id: Structure ID, used as key in items' ``structure`` mappings.
        name: Display name (column header).
        tags: Allowed tags in written order, or ``None`` when any text is allowed.
        location: File and line.
    """

    id: str
    name: str
    location: SourceLocation
    tags: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.tags is not None:
            _set(self, "tags", _freeze_tuple(self.tags, "tags"))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class Deliverable:
    """An output produced by tasks, optionally marked by a milestone.

    Attributes:
        id: Deliverable ID.
        name: Display name.
        location: File and line.
        description: Free text, or ``None``.
        produced_by: IDs of the tasks (or milestones) that produce it, as written.
            Unknown IDs are kept; checking is the links layer's job.
        milestone_id: Milestone marking its delivery, or ``None``. Its date is the
            deliverable's date; without it, the latest finish of ``produced_by``.
        provenance: Field name -> provenance.
    """

    id: str
    name: str
    location: SourceLocation
    description: str | None = None
    produced_by: tuple[str, ...] = ()
    milestone_id: str | None = None
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        _set(self, "produced_by", _freeze_tuple(self.produced_by, "produced_by"))
        _set(self, "provenance", _freeze_map(self.provenance))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


# =============================================================================
# Sprints and backlog
# =============================================================================


@dataclass(frozen=True, slots=True)
class TrackMember:
    """A named person working on a track at a percentage during each of its sprints.

    Attributes:
        person_id: Person ID.
        percent: Allocation, ``> 0`` (default 100).
        location: File and line of the entry.
        provenance: The entry's provenance, or ``None``.
    """

    person_id: str
    location: SourceLocation
    percent: Decimal = Decimal(100)
    provenance: Provenance | None = None

    def __post_init__(self) -> None:
        _set(self, "percent", _dec(self.percent, "TrackMember.percent"))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class Track:
    """A team running its own sequence of sprints in a series.

    Its sprints have IDs :func:`sprint_id` ``(track.id, n)``: ``A1``, ``A2``...

    Attributes:
        id: Track ID (also a ``group`` node in the engine project).
        name: Display name.
        series_id: The series it belongs to.
        location: File and line.
        members: The track's people. Empty means no capacity (flagged, not guessed).
        provenance: Field name -> provenance.
    """

    id: str
    name: str
    series_id: str
    location: SourceLocation
    members: tuple[TrackMember, ...] = ()
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        _set(self, "members", _freeze_tuple(self.members, "members"))
        _set(self, "provenance", _freeze_map(self.provenance))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class Placement:
    """A backlog item placed explicitly in a sprint (D33: it stays there).

    Attributes:
        item_id: Backlog item ID.
        sprint_id: Sprint ID (``"A2"``).
        series_id: The series whose ``placements`` hold the entry.
        location: File and line of the entry.
    """

    item_id: str
    sprint_id: str
    series_id: str
    location: SourceLocation

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class SprintSeries:
    """A WBS element made of periodic fixed-length sprints on parallel tracks (D31, D32).

    Attributes:
        id: Series ID (also a ``group`` node in the engine project).
        name: Display name.
        location: File and line.
        parent_id: WBS group containing it, or ``None`` for top level.
        sprint_length_weeks: Calendar weeks per sprint (``sprint_length: 2w`` -> 2).
            A sprint covers that many whole calendar weeks; its capacity counts the
            working days inside it, so a holiday removes one day per person.
        sprint_length_text: ``sprint_length`` exactly as written.
        start: Fixed first day, or ``None`` when it follows its predecessors (see
            :attr:`LoadedPlan.series_dependencies`) or, with neither, the project start.
        focus_factor: Share of capacity usable for backlog work, ``0 < f <= 1``;
            ``None`` when not written (no reduction).
        tracks: Tracks in written order.
        placements: Explicit placements in written order.
        description: Free text, or ``None``.
        provenance: Field name -> provenance.
    """

    id: str
    name: str
    location: SourceLocation
    sprint_length_weeks: int
    sprint_length_text: str
    parent_id: str | None = None
    start: dt.date | None = None
    focus_factor: Decimal | None = None
    tracks: tuple[Track, ...] = ()
    placements: tuple[Placement, ...] = ()
    description: str | None = None
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        weeks = self.sprint_length_weeks
        if isinstance(weeks, bool) or not isinstance(weeks, int) or weeks < 1:
            raise ValueError(f"sprint_length_weeks must be an int >= 1, got {weeks!r}")
        if self.focus_factor is not None:
            _set(self, "focus_factor", _dec(self.focus_factor, "focus_factor"))
        _set(self, "tracks", _freeze_tuple(self.tracks, "tracks"))
        _set(self, "placements", _freeze_tuple(self.placements, "placements"))
        _set(self, "provenance", _freeze_map(self.provenance))

    @property
    def effective_focus_factor(self) -> Decimal:
        """:attr:`focus_factor`, or ``1`` when not written."""
        return self.focus_factor if self.focus_factor is not None else Decimal(1)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


class BacklogLevel(StrEnum):
    """Level of a backlog item, from its depth in ``backlog``."""

    EPIC = "epic"
    FEATURE = "feature"
    SUB_FEATURE = "sub_feature"


@dataclass(frozen=True, slots=True)
class BacklogItem:
    """One epic, feature or sub-feature of the technical backlog (not a WBS line, D31).

    Attributes:
        id: Item ID.
        name: Display name.
        level: :class:`BacklogLevel`.
        location: File and line.
        parent_id: Parent item ID, ``None`` for an epic.
        order: 0-based position in backlog order (depth-first, file order); the
            forecast fills sprints in this order (D33).
        estimate: Effort in person-days (``TimeUnit.DAYS``, written ``pd`` or ``d``)
            or person-hours (``TimeUnit.HOURS``, written ``h``), or ``None``. Only
            items without sub-items carry one.
        estimate_text: The estimate exactly as written (``"16pd"``, ``"84h"``).
        track_id: ``track`` as written on this item (not inherited), or ``None``.
        description: Free text, or ``None``.
        provenance: Field name -> provenance (``"estimate"``, ``"item"``...).
    """

    id: str
    name: str
    level: BacklogLevel
    location: SourceLocation
    order: int
    parent_id: str | None = None
    estimate: TimeQty | None = None
    estimate_text: str | None = None
    track_id: str | None = None
    description: str | None = None
    provenance: ProvenanceMap = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        if not isinstance(self.level, BacklogLevel):
            _set(self, "level", BacklogLevel(self.level))
        if self.estimate is not None and not isinstance(self.estimate, TimeQty):
            raise TypeError("BacklogItem.estimate must be a TimeQty or None")
        _set(self, "provenance", _freeze_map(self.provenance))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


# =============================================================================
# Requirements register (format v0.2: requirements.yaml and register.yaml)
# =============================================================================


class RecordKind(StrEnum):
    """Kind of a record of ``requirements.yaml`` (``kind:``; default ``requirement``, D53).

    ``sow`` is an item of the customer's statement of work (#359): a record like the others,
    shown in its own outline (``sow_rows`` of ``register.yaml``), never in the requirements
    register. ``standard`` is a requirement of an industry standard (#363), shown in the
    industry-standards outline (``std_rows``).
    """

    REQUIREMENT = "requirement"
    ASSUMPTION = "assumption"
    SOW = "sow"
    STANDARD = "standard"


@dataclass(frozen=True, slots=True)
class Outline:
    """One outline of ``register.yaml`` (#359, #363): its tag columns, its rows and the record
    kinds it shows. Each record kind is shown in exactly one outline.

    Attributes:
        name: ``requirements``, ``sow`` or ``standards``: the ``register`` of an edit and of
            ``get_register``.
        columns_key: Its key of tag columns in ``register.yaml``.
        rows_key: Its key of rows in ``register.yaml``.
        kinds: The record kinds whose rows it holds.
        title: What it is called in a message ("the requirements register").
    """

    name: str
    columns_key: str
    rows_key: str
    kinds: frozenset[RecordKind]
    title: str


REQUIREMENTS_OUTLINE = Outline(
    "requirements",
    "columns",
    "rows",
    frozenset({RecordKind.REQUIREMENT, RecordKind.ASSUMPTION}),
    "the requirements register",
)
SOW_OUTLINE = Outline(
    "sow", "sow_columns", "sow_rows", frozenset({RecordKind.SOW}), "the statement of work"
)
STANDARDS_OUTLINE = Outline(
    "standards",
    "std_columns",
    "std_rows",
    frozenset({RecordKind.STANDARD}),
    "the industry standards",
)
OUTLINES: tuple[Outline, ...] = (REQUIREMENTS_OUTLINE, SOW_OUTLINE, STANDARDS_OUTLINE)
"""Every outline of ``register.yaml``, in the order of its keys."""


def outline_named(name: str) -> Outline | None:
    """The outline called ``name`` (``requirements``, ``sow``, ``standards``), or ``None``."""
    for outline in OUTLINES:
        if outline.name == name:
            return outline
    return None


def outline_of_kind(kind: RecordKind | str) -> Outline:
    """The outline that shows records of this kind (an unknown kind: the requirements register)."""
    for outline in OUTLINES:
        if kind in outline.kinds:
            return outline
    return REQUIREMENTS_OUTLINE


@dataclass(frozen=True, slots=True)
class Requirement:
    """One record of ``requirements.yaml``: a requirement or an assumption (D50, D52).

    A record read from an old level file (``requirements/L*.md``) has the same
    type: its level comes from the file name, ``Type`` becomes
    ``requirement_type``, ``asm`` blocks are assumptions and links are dropped
    (reference section "Requirements", D49, D50).

    Attributes:
        id: ``id`` as written: permanent, unique in the plan folder.
        location: File and first line of the record (the line of its list entry's
            ``-``; for an old level file, the line of its fence).
        statement: ``statement`` text as written; ``""`` when missing (reported).
        kind: :class:`RecordKind`; ``requirement`` when not written.
        level: ``level`` as text (``"L0"``, ``"L1"``...), or ``None`` when not
            written (no problem: the level is optional).
        requirement_type: ``requirement_type`` (D46, shown as "Requirement type":
            ``"Functional"``, ``"Constraint"``...), or ``None``.
        rationale: ``rationale`` text, or ``None``.
        status: ``status`` as written (``"Draft"``, ``"Approved"``...), or ``None``.
        provenance: The record's ``provenance`` (one record for the requirement
            as a whole), or ``None``.
        other_fields: Every other key, as written and in file order (key ->
            text: a single value as its text, a list or mapping in YAML flow
            style). Shown as written; never interpreted.
        layout: Key -> the value's lines as written, for each value written as a
            folded block (``>-``) over several lines; the value itself (above)
            joins those lines with spaces as YAML does. Lets an editor keep the
            lines (feature #230). Empty when no value is folded.
        last_line: Last line of the record (inclusive), per the entry rule of
            :func:`project_planner.planfiles.fingerprint.entry_span`, or ``None``
            when unknown.
        fingerprint: :func:`project_planner.planfiles.fingerprint.fingerprint` of
            the record's lines, or ``None`` when not read from ``requirements.yaml``
            (old level files are not edited in place).
    """

    id: str
    location: SourceLocation
    statement: str
    kind: RecordKind = RecordKind.REQUIREMENT
    level: str | None = None
    requirement_type: str | None = None
    rationale: str | None = None
    status: str | None = None
    provenance: Provenance | None = None
    other_fields: Mapping[str, str] = field(default_factory=ReadOnlyMap)
    layout: Mapping[str, str] = field(default_factory=ReadOnlyMap)
    last_line: int | None = None
    fingerprint: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RecordKind):
            _set(self, "kind", RecordKind(self.kind))
        if not isinstance(self.statement, str):
            raise TypeError("Requirement.statement must be a str")
        if self.provenance is not None and not isinstance(self.provenance, Provenance):
            raise TypeError("Requirement.provenance must be a Provenance or None")
        _check_last_line(self.last_line, self.location, "Requirement")
        _set(self, "other_fields", _freeze_map(self.other_fields))
        _set(self, "layout", _freeze_map(self.layout))

    @property
    def is_assumption(self) -> bool:
        """True for ``kind: assumption``."""
        return self.kind is RecordKind.ASSUMPTION

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict with the attribute names as keys."""
        return _fields_dict(self)


@dataclass(frozen=True, slots=True)
class RegisterColumn:
    """A tag column of the register, declared in ``register.yaml`` ``columns``.

    Attributes:
        id: Stable column ID, the key of the column's values in a row's ``tags``.
            Column IDs are unique among the columns; they are not plan item IDs.
        name: Header shown in the register; renaming changes only this.
        location: File and line of the column's entry.
    """

    id: str
    name: str
    location: SourceLocation

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


class RegisterRowKind(StrEnum):
    """Kind of a register row, from its key in ``register.yaml`` (D46: not the requirement type)."""

    REQ = "req"
    """A requirement or assumption, named by ID (``{req: PRJ-004}``)."""
    TITLE = "title"
    """A title (``{title: Commercial}``): a heading of the outline."""
    NOTE = "note"
    """A note (``{note: "..."}``): free text that is not a requirement."""


@dataclass(frozen=True, slots=True)
class RegisterRow:
    """One row of the register, in display order.

    Rows written in ``register.yaml`` are *arranged* (``index`` is set). A record
    of ``requirements.yaml`` that no row names is shown after the last row,
    unindented, in file order, as an *unarranged* row (``index`` ``None``, no
    location, no tags; see :meth:`LoadedPlan.register_rows`).

    Attributes:
        kind: :class:`RegisterRowKind`.
        indent: Outline level, ``0`` for the left margin. At most one more than
            the row above (a deeper indent in the file is reported and clamped).
            Layout only: it never links anything (D45).
        req_id: The record's ID for a ``req`` row, else ``None``.
        text: The text of a ``title`` or ``note`` row, else ``None``.
        tags: Column ID -> value, in written order. Empty values are not kept.
        index: 0-based position of the row's entry in the file's ``rows`` list,
            counting every entry as written (also entries left out), or ``None``
            for an unarranged row. With :attr:`fingerprint`, it addresses the row
            for an edit (implementation plan §3).
        location: File and line of the entry, or ``None`` for an unarranged row.
        last_line: Last line of the entry (inclusive; the same as the first line
            for a row written on one line), or ``None``.
        fingerprint: Fingerprint of the entry's lines, or ``None`` for an
            unarranged row.
    """

    kind: RegisterRowKind
    indent: int = 0
    req_id: str | None = None
    text: str | None = None
    tags: Mapping[str, str] = field(default_factory=ReadOnlyMap)
    index: int | None = None
    location: SourceLocation | None = None
    last_line: int | None = None
    fingerprint: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RegisterRowKind):
            _set(self, "kind", RegisterRowKind(self.kind))
        indent = self.indent
        if isinstance(indent, bool) or not isinstance(indent, int) or indent < 0:
            raise ValueError(f"RegisterRow.indent must be an int >= 0, got {indent!r}")
        if self.kind is RegisterRowKind.REQ:
            if not isinstance(self.req_id, str) or self.text is not None:
                raise ValueError("a req row has a req_id and no text")
        elif not isinstance(self.text, str) or self.req_id is not None:
            raise ValueError(f"a {self.kind.value} row has a text and no req_id")
        index = self.index
        if index is not None and (
            isinstance(index, bool) or not isinstance(index, int) or index < 0
        ):
            raise ValueError(f"RegisterRow.index must be an int >= 0 or None, got {index!r}")
        if self.location is not None:
            _check_last_line(self.last_line, self.location, "RegisterRow")
        _set(self, "tags", _freeze_map(self.tags))

    @property
    def arranged(self) -> bool:
        """True for a row written in ``register.yaml``; False for an unarranged requirement."""
        return self.index is not None

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict with the attribute names as keys, plus ``arranged``."""
        out = _fields_dict(self)
        out["arranged"] = self.arranged
        return out


@dataclass(frozen=True, slots=True)
class Register:
    """The contents of ``register.yaml`` as loaded (D45, D52).

    Attributes:
        file: ``"register.yaml"`` when the folder has one, else ``None`` (then
            every record is unarranged).
        columns: Tag columns in written order (unusable entries left out).
        rows: Usable rows in written order: entries that cannot be used (wrong
            shape, unknown or repeated requirement ID) are left out, indents
            deeper than allowed are clamped. Every row here is arranged.
        retired_ids: IDs of deleted records, in written order, duplicates removed.
            They are never given to a new record (reference "New IDs").
        sow_columns: Tag columns of the statement-of-work outline (``sow_columns``, #359).
        sow_rows: Usable rows of the statement-of-work outline (``sow_rows``): the same rules
            as ``rows``, for the records of kind ``sow``.
        std_columns: Tag columns of the industry-standards outline (``std_columns``, #363).
        std_rows: Usable rows of the industry-standards outline (``std_rows``), for the records
            of kind ``standard``.
    """

    file: str | None = None
    columns: tuple[RegisterColumn, ...] = ()
    rows: tuple[RegisterRow, ...] = ()
    retired_ids: tuple[str, ...] = ()
    sow_columns: tuple[RegisterColumn, ...] = ()
    sow_rows: tuple[RegisterRow, ...] = ()
    std_columns: tuple[RegisterColumn, ...] = ()
    std_rows: tuple[RegisterRow, ...] = ()

    def __post_init__(self) -> None:
        _set(self, "columns", _freeze_tuple(self.columns, "columns"))
        _set(self, "rows", _freeze_tuple(self.rows, "rows"))
        _set(self, "retired_ids", _freeze_tuple(self.retired_ids, "retired_ids"))
        _set(self, "sow_columns", _freeze_tuple(self.sow_columns, "sow_columns"))
        _set(self, "sow_rows", _freeze_tuple(self.sow_rows, "sow_rows"))
        _set(self, "std_columns", _freeze_tuple(self.std_columns, "std_columns"))
        _set(self, "std_rows", _freeze_tuple(self.std_rows, "std_rows"))
        for row in self.rows + self.sow_rows + self.std_rows:
            if not row.arranged:
                raise ValueError("Register.rows holds arranged rows only (index set)")

    def column(self, column_id: str) -> RegisterColumn | None:
        """The column with this ID, or ``None``."""
        for column in self.columns:
            if column.id == column_id:
                return column
        return None

    @property
    def arranged_ids(self) -> frozenset[str]:
        """IDs of the records that have a row in the requirements register."""
        return frozenset(r.req_id for r in self.rows if r.req_id is not None)

    @property
    def sow_arranged_ids(self) -> frozenset[str]:
        """IDs of the statement-of-work items that have a row in the SOW outline."""
        return frozenset(r.req_id for r in self.sow_rows if r.req_id is not None)

    def columns_of(self, outline: Outline) -> tuple[RegisterColumn, ...]:
        """The tag columns of one outline."""
        columns: tuple[RegisterColumn, ...] = getattr(self, outline.columns_key)
        return columns

    def rows_of(self, outline: Outline) -> tuple[RegisterRow, ...]:
        """The usable rows of one outline, in written order."""
        rows: tuple[RegisterRow, ...] = getattr(self, outline.rows_key)
        return rows

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


def _check_last_line(last_line: int | None, location: SourceLocation, what: str) -> None:
    if last_line is None:
        return
    if isinstance(last_line, bool) or not isinstance(last_line, int) or last_line < 1:
        raise ValueError(f"{what}.last_line must be an int >= 1 or None, got {last_line!r}")
    if location.line is not None and last_line < location.line:
        raise ValueError(f"{what}.last_line {last_line} is before its first line {location.line}")


# =============================================================================
# Requirements (ReqViewer records, format v0.1)
# =============================================================================


class RequirementKind(StrEnum):
    """Kind of a ReqViewer record: the fence it is written in."""

    REQ = "req"
    ASM = "asm"


@dataclass(frozen=True, slots=True)
class RequirementRecord:
    """One record of ``requirements/L*.md`` in ReqViewer format (D36; format v0.1).

    Superseded by :class:`Requirement` (D50, D52); kept while the links layer reads
    the old layout.

    Attributes:
        id: ``ID`` field.
        kind: ``req`` or ``asm`` (assumption).
        level: The ``Level`` field if present, else the file's level (``"L0"``).
        location: File and line of the fence.
        section: Section marker name, or ReqViewer's default ``"General"``.
        type: ``Type`` field (``"Feature"``, ``"Functional"``...), or ``None``.
        statement: ``Statement`` (req) or ``Assumption`` (asm) text.
        parent_ids: IDs in ``Parent(s)``, in written order (``—`` gives ``()``).
        status: ``Status`` field, or ``None``.
        provenance: From ``Confirmed by`` (confirmed), else a non-empty ``Source``
            (source, ``ref`` = its text), else ``Proposed by`` (proposed), else ``None``.
        fields: Every field as written, in file order (name -> text).
    """

    id: str
    kind: RequirementKind
    level: str
    location: SourceLocation
    statement: str
    section: str = "General"
    type: str | None = None
    parent_ids: tuple[str, ...] = ()
    status: str | None = None
    provenance: Provenance | None = None
    fields: Mapping[str, str] = field(default_factory=ReadOnlyMap)

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RequirementKind):
            _set(self, "kind", RequirementKind(self.kind))
        _set(self, "parent_ids", _freeze_tuple(self.parent_ids, "parent_ids"))
        _set(self, "fields", _freeze_map(self.fields))

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict."""
        return _fields_dict(self)


# =============================================================================
# Engine project serialisation
# =============================================================================


def _calendar_to_dict(calendar: Calendar) -> dict[str, Any]:
    from project_planner.engine.model import Weekday

    return {
        "hours_per_day": str(calendar.hours_per_day),
        "working_days_per_year": calendar.working_days_per_year,
        "working_weekdays": [w.value for w in Weekday.ordered(calendar.working_weekdays)],
        "workday_start": calendar.workday_start.strftime("%H:%M"),
        "holidays": [{"date": h.date.isoformat(), "name": h.name} for h in calendar.holidays],
        "exceptions": [
            {"date": e.date.isoformat(), "kind": e.kind.value, "name": e.name}
            for e in calendar.exceptions
        ],
    }


def project_to_dict(project: Project) -> dict[str, Any]:
    """JSON-ready dict of an engine ``Project`` (collections in the project's key order)."""
    return {
        "id": project.id,
        "name": project.name,
        "start": project.start.isoformat(),
        "currency": project.currency,
        "cost_report_unit": project.cost_report_unit.value,
        "calendar": _calendar_to_dict(project.calendar),
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "kind": n.kind.value,
                "parent_id": n.parent_id,
                "order": n.order,
                "sizing_mode": n.sizing_mode.value,
                "sizing": str(n.sizing) if n.sizing is not None else None,
            }
            for n in project.nodes
        ],
        "resources": [
            {
                "id": r.id,
                "name": r.name,
                "hourly_rate": str(r.hourly_rate) if r.hourly_rate is not None else None,
            }
            for r in project.resources
        ],
        "assignments": [
            {"task_id": a.task_id, "resource_id": a.resource_id, "percent": str(a.percent)}
            for a in project.assignments
        ],
        "dependencies": [_dependency_to_dict(d) for d in project.dependencies],
    }


def _dependency_to_dict(d: Dependency) -> dict[str, Any]:
    return {
        "id": d.id,
        "pred_id": d.pred_id,
        "succ_id": d.succ_id,
        "type": d.type.value,
        "lag": str(d.lag),
    }


# =============================================================================
# The loaded plan
# =============================================================================


@dataclass(frozen=True, slots=True)
class LoadedPlan:
    """A plan folder after loading: the engine project plus everything else written.

    Built by the loader; never changed afterwards (use ``dataclasses.replace``).
    The loader is tolerant (D35): ``project`` holds every usable entry and
    ``problems`` lists every entry left out or defaulted, so a ``LoadedPlan``
    always exists, even for an empty or broken folder.

    Attributes:
        folder: The plan folder as given to the loader (absolute path text).
        format_version: ``format`` as declared in ``plan.yaml`` (as text), or
            ``None`` when absent or unreadable.
        project: Engine project (see the module docstring for the mapping).
        defaults_used: Settings that took their default because they were not
            written or not usable, as dotted key paths: ``"project.currency"``,
            ``"project.cost_report_unit"``, ``"calendar.hours_per_day"``,
            ``"calendar.working_days_per_year"``, ``"calendar.working_weekdays"``,
            ``"calendar.workday_start"``.
        files: Every plan file read, relative paths, in reading order
            (``plan.yaml``, ``wbs/*.yaml`` by name, ``backlog.yaml``,
            ``sprints.yaml``, ``requirements.yaml``, ``requirements/L*.md``,
            ``register.yaml``). Other files are ignored.
        wbs: Node ID -> :class:`WbsItemInfo`, one per node of ``project`` (groups,
            tasks, milestones, sprint series and tracks).
        people: Person ID -> :class:`PersonInfo`, one per ``project`` resource.
        dependencies: Dependency ID -> :class:`EntryInfo`, one per ``project``
            dependency and per :attr:`series_dependencies` entry.
        assignments: ``"<task>/<person>"`` -> :class:`EntryInfo`, one per
            ``project`` assignment.
        series_dependencies: Dependencies with a sprint series at one end (kept out
            of ``project``; the sprint layer rewires them).
        needs: Staffing needs, in file order.
        structures: Structure definitions, in file order.
        deliverables: Deliverables, in file order.
        sprint_series: Sprint series, in file order.
        backlog: Backlog items in backlog order (``BacklogItem.order``).
        requirements: Old ReqViewer records (format v0.1, ``requirements/L*.md``)
            as read by the links layer, L0 first. Superseded by
            :attr:`requirement_records`.
        problems: Every problem found, sorted by :meth:`Problem.sort_key`.
        requirement_records: Records of ``requirements.yaml`` in file order, then
            records of old level files (``L0.md``, ``L1.md``... natural order), as
            :class:`Requirement` (format v0.2).
        register: The register as loaded (an empty :class:`Register` when the
            folder has no ``register.yaml``). See :meth:`register_rows` for the
            rows in display order.
        retired_ids: ``retired_ids`` of ``plan.yaml``: IDs of deleted plan items
            (WBS items, sprint series, tracks, backlog items, people), never given
            again (D52), in file order without repeats. The register's own
            retired record IDs are in :attr:`Register.retired_ids`.
    """

    folder: str
    format_version: str | None
    project: Project
    defaults_used: frozenset[str] = frozenset()
    files: tuple[str, ...] = ()
    wbs: Mapping[str, WbsItemInfo] = field(default_factory=ReadOnlyMap)
    people: Mapping[str, PersonInfo] = field(default_factory=ReadOnlyMap)
    dependencies: Mapping[str, EntryInfo] = field(default_factory=ReadOnlyMap)
    assignments: Mapping[str, EntryInfo] = field(default_factory=ReadOnlyMap)
    series_dependencies: tuple[Dependency, ...] = ()
    needs: tuple[StaffingNeed, ...] = ()
    structures: tuple[Structure, ...] = ()
    deliverables: tuple[Deliverable, ...] = ()
    sprint_series: tuple[SprintSeries, ...] = ()
    backlog: tuple[BacklogItem, ...] = ()
    requirements: tuple[RequirementRecord, ...] = ()
    problems: tuple[Problem, ...] = ()
    requirement_records: tuple[Requirement, ...] = ()
    register: Register = field(default_factory=Register)
    retired_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.project, Project):
            raise TypeError("LoadedPlan.project must be an engine Project")
        _set(self, "defaults_used", frozenset(self.defaults_used))
        _set(self, "files", _freeze_tuple(self.files, "files"))
        for name in ("wbs", "people", "dependencies", "assignments"):
            _set(self, name, _freeze_map(getattr(self, name)))
        for name in (
            "series_dependencies",
            "needs",
            "structures",
            "deliverables",
            "sprint_series",
            "backlog",
            "requirements",
            "requirement_records",
            "retired_ids",
        ):
            _set(self, name, _freeze_tuple(getattr(self, name), name))
        if not isinstance(self.register, Register):
            raise TypeError("LoadedPlan.register must be a Register")
        _set(
            self,
            "problems",
            tuple(sorted(_freeze_tuple(self.problems, "problems"), key=Problem.sort_key)),
        )

    # --- problems --------------------------------------------------------------

    @property
    def errors(self) -> tuple[Problem, ...]:
        """Problems of severity ``error``."""
        return tuple(p for p in self.problems if p.is_error)

    @property
    def not_used(self) -> tuple[Problem, ...]:
        """Problems whose entry was left out or defaulted (the viewer's "items not shown")."""
        return tuple(p for p in self.problems if p.fallback is not None)

    # --- lookups ---------------------------------------------------------------

    def _located(self) -> Iterator[tuple[str, SourceLocation]]:
        for wid, info in self.wbs.items():
            yield wid, info.location
        for pid, person in self.people.items():
            yield pid, person.location
        for d in self.deliverables:
            yield d.id, d.location
        for s in self.structures:
            yield s.id, s.location
        for series in self.sprint_series:
            yield series.id, series.location
            for track in series.tracks:
                yield track.id, track.location
        for b in self.backlog:
            yield b.id, b.location
        for r in self.requirements:
            yield r.id, r.location
        for rec in self.requirement_records:
            yield rec.id, rec.location

    def location_of(self, item_id: str) -> SourceLocation | None:
        """Where an item with an ID (any kind) is written, or ``None`` if unknown."""
        for iid, location in self._located():
            if iid == item_id:
                return location
        return None

    def source_file(self, item_id: str) -> str | None:
        """File an item with an ID is written in, or ``None`` if unknown."""
        location = self.location_of(item_id)
        return location.file if location is not None else None

    def requirement_record(self, record_id: str) -> Requirement | None:
        """The record of ``requirements.yaml`` (or an old level file) with this ID, or ``None``."""
        for record in self.requirement_records:
            if record.id == record_id:
                return record
        return None

    def register_rows(self) -> tuple[RegisterRow, ...]:
        """The register's rows in display order (reference "The register").

        The arranged rows of :attr:`register` (``register.yaml``) as loaded, then
        one unarranged ``req`` row per record that no row names: unindented,
        without tags, in the order of :attr:`requirement_records`.
        Statement-of-work items and standard requirements are not in it: see
        :meth:`outline_rows`.
        """
        return self.outline_rows(REQUIREMENTS_OUTLINE)

    def sow_register_rows(self) -> tuple[RegisterRow, ...]:
        """The statement-of-work outline in display order (#359): the arranged ``sow_rows``,
        then one unarranged row per ``sow`` record that no row names, in file order."""
        return self.outline_rows(SOW_OUTLINE)

    def outline_rows(self, outline: Outline) -> tuple[RegisterRow, ...]:
        """One outline in display order (#359, #363): its arranged rows as loaded, then one
        unarranged ``req`` row per record of its kinds that no row names, unindented, without
        tags, in the order of :attr:`requirement_records`."""
        rows = self.register.rows_of(outline)
        arranged = frozenset(r.req_id for r in rows if r.req_id is not None)
        extra = tuple(
            RegisterRow(RegisterRowKind.REQ, 0, req_id=r.id)
            for r in self.requirement_records
            if r.id not in arranged and r.kind in outline.kinds
        )
        return rows + extra

    def needs_for(self, task_id: str) -> tuple[StaffingNeed, ...]:
        """Staffing needs of one task, in file order."""
        return tuple(n for n in self.needs if n.task_id == task_id)

    def backlog_item(self, item_id: str) -> BacklogItem | None:
        """The backlog item with this ID, or ``None``."""
        for item in self.backlog:
            if item.id == item_id:
                return item
        return None

    def backlog_children(self, item_id: str | None) -> tuple[BacklogItem, ...]:
        """Direct sub-items of a backlog item (``None``: the epics), in backlog order."""
        return tuple(b for b in self.backlog if b.parent_id == item_id)

    def effective_track(self, item_id: str) -> str | None:
        """``track`` of a backlog item, inherited from its nearest ancestor that has one."""
        item = self.backlog_item(item_id)
        seen: set[str] = set()
        while item is not None and item.id not in seen:
            if item.track_id is not None:
                return item.track_id
            seen.add(item.id)
            item = self.backlog_item(item.parent_id) if item.parent_id is not None else None
        return None

    def effective_structure_tag(self, node_id: str, structure_id: str) -> str | None:
        """Tag of a WBS node in one structure, inherited from its nearest tagged ancestor."""
        seen: set[str] = set()
        current: str | None = node_id
        while current is not None and current not in seen:
            seen.add(current)
            info = self.wbs.get(current)
            if info is not None and structure_id in info.structure_tags:
                return info.structure_tags[structure_id]
            current = (
                self.project.node(current).parent_id if self.project.has_node(current) else None
            )
        return None

    # --- serialisation ---------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready dict of the whole plan (one way: there is no ``from_dict``).

        Keys are the attribute names; ``project`` uses :func:`project_to_dict`,
        ``defaults_used`` is a sorted list, mappings keep their keys.
        """
        out: dict[str, Any] = {}
        for name in self.__dataclass_fields__:
            value = getattr(self, name)
            if name == "project":
                out[name] = project_to_dict(value)
            elif name == "series_dependencies":
                out[name] = [_dependency_to_dict(d) for d in value]
            else:
                out[name] = _jsonable(value)
        return out
