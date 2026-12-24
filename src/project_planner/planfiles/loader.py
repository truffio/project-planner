"""Tolerant loader and checker of plan folders (format v0.2, D35, D40, D53).

Public API
----------
* :func:`load_folder` ``(path) -> LoadedPlan``: read a plan folder.
* :func:`check_folder` ``(path) -> list[Problem]``: every problem, in one pass.
* :func:`plan_found` ``(plan) -> bool``: whether the folder held a plan to calculate.
* :class:`Loader`: the same with its own parse cache (the two functions above use
  one module-level :class:`Loader`).

What the loader guarantees
--------------------------
* It never raises for file content (unreadable YAML, wrong shapes, wrong types,
  unknown references...). Every entry that cannot be used as written is left out
  or replaced by its documented default, and reported as a
  :class:`~project_planner.planfiles.model.Problem` with file, line, item, field,
  code, message, what is expected and what was done instead.
* The engine ``Project`` it builds passes the engine's validation: duplicate IDs,
  unknown references, self-dependencies, loops, dependencies on groups,
  impossible calendars, allocation limits and duplicate assignments are caught
  here, with the engine's codes where the engine has one, so
  ``engine.schedule(plan.project)`` never raises ``ValidationFailed`` because of
  what the files say. Gaps the format allows (unsized task, effort task without
  people, missing rate) are left to the engine, which flags them.
* Problems are found in one pass and come out sorted (file, line, item, field,
  code); the same files always give the same problems.

How it reads (in this order)
----------------------------
1. Files: ``plan.yaml``, ``wbs/*.yaml`` by file name, ``backlog.yaml``,
   ``sprints.yaml``, ``requirements.yaml``, the old level files
   ``requirements/L*.md`` and ``register.yaml`` (D40, D53). Each YAML file is
   composed with PyYAML's C loader into a tree that keeps the line of every key
   and entry (:mod:`.yamlsource`); level files are read as text.
2. Settings: ``format``, ``project``, ``calendar``.
3. Items, in reading order (files in the order above; inside ``plan.yaml``,
   sections in written order): each item's ``id`` is claimed (a later item with
   the same ID is left out with its children), then its own values are checked.
4. References, once every ID is known: people, dependencies, series parents,
   track members, backlog tracks, placements.
5. Dependency loops: in each loop, the dependencies of one task on the loop are
   left out and that task's sizing too, so the engine reports the loop's items
   as not scheduled (no dates are claimed for them).
6. A guard keeps the schedule within :data:`MAX_SPAN_YEARS` years of the start
   (and before year 9990), so absurd sizes or allocations cannot overflow the
   engine's calendar.
7. The engine ``Project`` and the metadata of :class:`LoadedPlan`.

Requirement records are read here: ``requirements.yaml`` and ``register.yaml`` by
:mod:`.requirements`, old level files by :mod:`.legacy_requirements` (reported,
``REQ_LEGACY_LEVEL_FILES``). Links the format no longer has (a task's
``requirements``, a record's parent field) are ignored and reported
(``LINK_NOT_USED``, D49). Record IDs share the folder's ID registry. Structure tags
and deliverable references are carried as written (checked by the links layer).

Cache
-----
A :class:`Loader` keeps the parsed tree of every file keyed by absolute path,
modification time (ns) and size: loading again after editing one file re-parses
only that file (:attr:`Loader.last_parsed` lists the files parsed by the last
call). A file whose modification time is within the last few seconds is also
compared by content digest (as Git does for "racy" index entries), so an edit
that keeps the size inside one clock tick is never missed. The checks run on
every load. A loader is thread-safe.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
import os
import re
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from project_planner.engine import config as engine_config
from project_planner.engine.config import DEFAULT_CONFIG, Config
from project_planner.engine.errors import Severity
from project_planner.engine.model import (
    Assignment,
    Calendar,
    CalendarException,
    Dependency,
    DependencyType,
    ExceptionKind,
    Holiday,
    NodeKind,
    Project,
    Resource,
    SizingMode,
    TimeQty,
    TimeUnit,
    WbsNode,
    Weekday,
    WorkUnit,
    parse_weekdays,
)
from project_planner.engine.network import DirectedGraph
from project_planner.planfiles.legacy_requirements import level_file_paths, read_level_files
from project_planner.planfiles.model import (
    BACKLOG_FILE,
    OLDER_FORMAT_VERSIONS,
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_DIR,
    REQUIREMENTS_FILE,
    REQUIREMENTS_OUTLINE,
    SPRINTS_FILE,
    SUPPORTED_FORMAT_VERSIONS,
    WBS_DIR,
    BacklogItem,
    BacklogLevel,
    Deliverable,
    EntryInfo,
    Fallback,
    LoadedPlan,
    PersonInfo,
    Placement,
    Problem,
    ProblemCode,
    Provenance,
    ProvenanceKind,
    RecordKind,
    Register,
    Requirement,
    SourceLocation,
    SprintSeries,
    StaffingNeed,
    Structure,
    Track,
    TrackMember,
    WbsItemInfo,
    WbsItemKind,
    dependency_id,
)
from project_planner.planfiles.requirements import (
    _retired,
    read_register_file,
    read_requirements_file,
)
from project_planner.planfiles.values import (
    Bad,
    Quantity,
    date_of,
    describe,
    estimate_of,
    id_of,
    int_of,
    lag_of,
    number_of,
    sizing_of,
    text_of,
    weeks_of,
)
from project_planner.planfiles.yamlsource import (
    ParsedFile,
    YMap,
    YNode,
    YScalar,
    YSeq,
    parse_bytes,
)

__all__ = [
    "MAX_SPAN_YEARS",
    "MAX_WBS_DEPTH",
    "NO_PLAN_ID",
    "Loader",
    "check_folder",
    "load_folder",
    "plan_file_paths",
    "plan_found",
]

NO_PLAN_ID = "(no plan)"
"""ID of the empty engine project returned when the folder holds no plan to calculate.

It is not a valid format ID, so it never collides with a real project.
"""

MAX_SPAN_YEARS = 1000
"""The loader keeps the dependency-only schedule within this many years of the start."""

MAX_WBS_DEPTH = 100
"""Deepest WBS nesting read; deeper items are left out (keeps every layer iterative-safe)."""

_LATEST_END = dt.date(9990, 12, 31)
_LATEST_START = dt.date(9900, 12, 31)
_NO_PLAN_START = dt.date(2000, 1, 3)

_E = Severity.ERROR
_W = Severity.WARNING
_LEFT = Fallback.LEFT_OUT
_DEFAULT = Fallback.DEFAULT_USED

# Registry kinds (what an ID names).
_PERSON = "person"
_STRUCTURE = "structure"
_DELIVERABLE = "deliverable"
_GROUP = "group"
_TASK = "task"
_MILESTONE = "milestone"
_SERIES = "sprint series"
_TRACK = "track"
_BACKLOG = "backlog item"

_PLAN_KEYS = (
    "format",
    "project",
    "calendar",
    "people",
    "structures",
    "deliverables",
    "wbs",
    "backlog",
    "sprint_series",
    "retired_ids",
)
_PROJECT_KEYS = ("id", "name", "description", "start", "currency", "cost_report_unit")
_CALENDAR_KEYS = (
    "hours_per_day",
    "working_days_per_year",
    "working_weekdays",
    "workday_start",
    "holidays",
    "exceptions",
)
_PERSON_KEYS = ("id", "name", "role", "hourly_rate", "description", "provenance")
_STRUCTURE_KEYS = ("id", "name", "tags")
_DELIVERABLE_KEYS = ("id", "name", "description", "produced_by", "milestone", "provenance")
_WBS_KEYS = (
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
_SERIES_KEYS = (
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
_TRACK_KEYS = ("id", "name", "description", "members", "provenance")
_BACKLOG_KEYS = ("id", "name", "description", "estimate", "track", "items", "provenance")
_PROVENANCE_KEYS = ("kind", "ref", "quote", "by", "date", "note")
_DEP_KEYS = ("item", "type", "lag", "provenance")
_PERSON_ENTRY_KEYS = ("person", "percent", "provenance")
_NEED_KEYS = ("role", "count", "percent", "provenance")

_EXPECT_PRED = "the ID of an existing task, milestone or sprint series"
_EXPECT_PERSON = "the ID of a person listed under 'people'"


# =============================================================================
# Public API
# =============================================================================


def plan_file_paths(folder: str | os.PathLike[str]) -> list[str]:
    """Plan files present in ``folder``, relative paths in reading order (D40).

    ``plan.yaml``, ``wbs/*.yaml`` sorted by file name, ``backlog.yaml``,
    ``sprints.yaml``, ``requirements.yaml``, ``requirements/L*.md`` (natural level
    order) and ``register.yaml``. Every other file is ignored.
    """
    root = Path(folder)
    out: list[str] = []
    if (root / PLAN_FILE).is_file():
        out.append(PLAN_FILE)
    wbs_dir = root / WBS_DIR
    if wbs_dir.is_dir():
        try:
            names = sorted(
                p.name for p in wbs_dir.iterdir() if p.name.endswith(".yaml") and p.is_file()
            )
        except OSError:
            names = []
        out.extend(f"{WBS_DIR}/{name}" for name in names)
    for name in (BACKLOG_FILE, SPRINTS_FILE, REQUIREMENTS_FILE):
        if (root / name).is_file():
            out.append(name)
    out.extend(level_file_paths(root))
    if (root / REGISTER_FILE).is_file():
        out.append(REGISTER_FILE)
    return out


def plan_found(plan: LoadedPlan) -> bool:
    """Whether the folder held a plan to calculate (``plan.yaml`` with a project ID and start)."""
    return plan.project.id != NO_PLAN_ID


class Loader:
    """Loads plan folders, keeping parsed files in a cache (path, mtime, size).

    Attributes:
        last_parsed: Relative paths of the files actually parsed (not taken from the
            cache) by the last :meth:`load` call, in reading order.
    """

    def __init__(self) -> None:
        self._cache: dict[str, _CacheEntry] = {}
        self._lock = threading.Lock()
        self.last_parsed: tuple[str, ...] = ()

    def clear(self) -> None:
        """Forget every cached file."""
        with self._lock:
            self._cache.clear()

    def load(self, folder: str | os.PathLike[str], config: Config = DEFAULT_CONFIG) -> LoadedPlan:
        """Read a plan folder into a :class:`LoadedPlan`. Never raises for file content.

        Args:
            folder: The plan folder.
            config: Engine limits; ``max_assignment_percent`` bounds percents.
        """
        root = Path(folder).absolute()
        rels = plan_file_paths(root)
        parsed: list[ParsedFile] = []
        texts: dict[str, str] = {}
        fresh: list[str] = []
        for rel in rels:
            pf, text, was_parsed = self._parsed(root, rel)
            parsed.append(pf)
            if text is not None:
                texts[rel] = text
            if was_parsed:
                fresh.append(rel)
        self.last_parsed = tuple(fresh)
        return _Build(str(root), root.is_dir(), parsed, config, texts).run()

    def check(
        self, folder: str | os.PathLike[str], config: Config = DEFAULT_CONFIG
    ) -> list[Problem]:
        """Every problem of a plan folder, sorted (file, line, item, field, code).

        Includes the problems of the links layer (deliverables, structures), so
        ``planner check`` reports everything the viewer would.
        """
        plan = self.load(folder, config)
        problems = list(plan.problems)
        if plan_found(plan):
            from project_planner.links import link_plan  # lazy: links imports planfiles

            seen = set(problems)
            problems.extend(p for p in link_plan(plan).plan.problems if p not in seen)
        return sorted(dict.fromkeys(problems), key=Problem.sort_key)

    def _parsed(self, root: Path, rel: str) -> tuple[ParsedFile, str | None, bool]:
        """The parsed file, its text (``None`` if not UTF-8) and whether it was parsed now."""
        path = root / rel
        key = str(path)
        try:
            st = path.stat()
        except OSError as exc:
            return _unreadable(rel, exc), None, True
        stamp = (st.st_mtime_ns, st.st_size)
        with self._lock:
            hit = self._cache.get(key)
        racy = time.time_ns() - st.st_mtime_ns < _RACY_NS
        if hit is not None and hit.stamp == stamp and not racy:
            return hit.parsed, hit.text, False
        try:
            data = path.read_bytes()
        except OSError as exc:
            return _unreadable(rel, exc), None, True
        digest = hashlib.blake2b(data, digest_size=16).digest()
        if hit is not None and hit.digest == digest:
            with self._lock:
                self._cache[key] = _CacheEntry(stamp, digest, hit.parsed, hit.text)
            return hit.parsed, hit.text, False
        try:
            text: str | None = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = None
        if _is_level_file(rel):  # Markdown, not YAML: read as text by the legacy reader
            pf = ParsedFile(rel, None, () if text is not None else (_not_utf8(rel, data),))
        else:
            pf = parse_bytes(rel, data)
        with self._lock:
            self._cache[key] = _CacheEntry(stamp, digest, pf, text)
        return pf, text, True


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    stamp: tuple[int, int]
    digest: bytes
    parsed: ParsedFile
    text: str | None = None


_RACY_NS = 3_000_000_000
"""A file modified less than this long ago may change again within the same mtime tick
(coarse file-system clocks): its content digest is compared before the cache is trusted."""


_DEFAULT_LOADER = Loader()


def load_folder(folder: str | os.PathLike[str], config: Config = DEFAULT_CONFIG) -> LoadedPlan:
    """Read a plan folder into a :class:`LoadedPlan` (module-level cache). Never raises."""
    return _DEFAULT_LOADER.load(folder, config)


def check_folder(folder: str | os.PathLike[str], config: Config = DEFAULT_CONFIG) -> list[Problem]:
    """Every problem of a plan folder in one pass, sorted (module-level cache)."""
    return _DEFAULT_LOADER.check(folder, config)


def _is_level_file(rel: str) -> bool:
    """An old requirement level file (``requirements/L*.md``)."""
    return rel.startswith(REQUIREMENTS_DIR + "/") and rel.endswith(".md")


def _not_utf8(rel: str, data: bytes) -> Problem:
    line: int | None = None
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
    return Problem(
        file=rel,
        line=line,
        item_id=None,
        field=None,
        code=ProblemCode.YAML_SYNTAX,
        message="the file is not UTF-8 text; it is left out",
        expected="a UTF-8 text file",
        fallback=_LEFT,
    )


def _unreadable(rel: str, exc: OSError) -> ParsedFile:
    return ParsedFile(
        rel,
        None,
        (
            Problem(
                file=rel,
                line=None,
                item_id=None,
                field=None,
                code=ProblemCode.YAML_SYNTAX,
                message=f"the file cannot be read ({exc.strerror or exc}); it is left out",
                expected="a readable UTF-8 YAML file",
                fallback=_LEFT,
            ),
        ),
    )


# =============================================================================
# Internal records
# =============================================================================


@dataclass
class _Reg:
    """What an ID names, where, and whether the item is used."""

    kind: str
    file: str
    line: int
    pos: tuple[int, int]
    usable: bool = True


@dataclass
class _PersonRef:
    owner: str
    person: str
    percent: Decimal
    file: str
    line: int
    provenance: Provenance | None


@dataclass
class _DepRef:
    succ: str
    pred: str
    type: DependencyType
    lag: TimeQty
    file: str
    line: int
    provenance: Provenance | None
    lag_line: int | None = None
    lag_dropped: bool = False


@dataclass
class _WbsRec:
    id: str
    name: str
    kind: NodeKind
    parent: str | None
    file: str
    line: int
    pos: tuple[int, int]
    children: list[str] = field(default_factory=list)
    sizing_mode: SizingMode = SizingMode.NONE
    sizing: Quantity | None = None
    sizing_key_line: int | None = None
    sizing_text: str | None = None
    objective: str | None = None
    description: str | None = None
    provenance: dict[str, Provenance] = field(default_factory=dict)
    structure_tags: dict[str, str] = field(default_factory=dict)
    people: list[_PersonRef] = field(default_factory=list)
    deps: list[_DepRef] = field(default_factory=list)


@dataclass
class _TrackRec:
    id: str
    name: str
    series: str
    file: str
    line: int
    description: str | None
    provenance: dict[str, Provenance]
    members: list[_PersonRef] = field(default_factory=list)
    usable: bool = True


@dataclass
class _PlacementRef:
    sprint: str
    item: str
    file: str
    line: int


@dataclass
class _SeriesRec:
    id: str
    name: str
    file: str
    line: int
    pos: tuple[int, int]
    weeks: int
    weeks_text: str
    parent_text: str | None = None
    parent_line: int | None = None
    parent: str | None = None
    start: dt.date | None = None
    focus: Decimal | None = None
    description: str | None = None
    provenance: dict[str, Provenance] = field(default_factory=dict)
    tracks: list[_TrackRec] = field(default_factory=list)
    placements: list[_PlacementRef] = field(default_factory=list)
    deps: list[_DepRef] = field(default_factory=list)


@dataclass
class _BacklogRec:
    id: str
    name: str
    level: BacklogLevel
    parent: str | None
    file: str
    line: int
    has_children: bool
    estimate: Quantity | None
    track_text: str | None
    track_line: int | None
    description: str | None
    provenance: dict[str, Provenance]
    track: str | None = None


# =============================================================================
# The build
# =============================================================================


class _Build:
    """One load: checks every file and builds the :class:`LoadedPlan`."""

    def __init__(
        self,
        folder: str,
        folder_exists: bool,
        files: list[ParsedFile],
        config: Config,
        texts: dict[str, str] | None = None,
    ) -> None:
        self.folder = folder
        self.folder_exists = folder_exists
        self.files = files
        self.texts = texts or {}
        self.config = config
        self.max_percent = config.max_assignment_percent
        self.problems: list[Problem] = []
        self.defaults_used: set[str] = set()
        self.registry: dict[str, _Reg] = {}
        self.left_out_ids: dict[str, tuple[str, int]] = {}
        self.file_index: dict[str, int] = {pf.path: i for i, pf in enumerate(files)}
        # settings
        self.format_version: str | None = None
        self.has_plan = False
        self.project_id: str | None = None
        self.project_name = ""
        self.start: dt.date | None = None
        self.currency = engine_config.DEFAULT_CURRENCY
        self.cost_unit = WorkUnit(engine_config.DEFAULT_COST_REPORT_UNIT)
        self.calendar = Calendar()
        # items
        self.wbs: dict[str, _WbsRec] = {}
        self.top_level: list[str] = []
        self.people: list[tuple[Resource, PersonInfo]] = []
        self.structures: list[Structure] = []
        self.deliverables: list[Deliverable] = []
        self.series: list[_SeriesRec] = []
        self.backlog: list[_BacklogRec] = []
        self.needs: list[StaffingNeed] = []
        self.records: list[Requirement] = []
        self.register = Register()
        self.retired_ids: tuple[str, ...] = ()
        # resolved
        self.assignments: list[tuple[Assignment, EntryInfo]] = []
        self.deps: list[_DepRef] = []

    # --- problems ----------------------------------------------------------------

    def report(
        self,
        file: str,
        line: int | None,
        item: str | None,
        key: str | None,
        code: str,
        message: str,
        expected: str | None = None,
        fallback: Fallback | None = None,
        severity: Severity = _E,
    ) -> None:
        self.problems.append(
            Problem(
                file=file,
                line=line,
                item_id=item,
                field=key,
                code=str(code),
                message=message,
                expected=expected,
                fallback=fallback,
                severity=severity,
            )
        )

    def bad(
        self,
        b: Bad,
        file: str,
        line: int | None,
        item: str | None,
        key: str | None,
        fallback: Fallback | None = _LEFT,
        suffix: str = "",
    ) -> None:
        self.report(file, line, item, key, b.code, b.message + suffix, b.expected, fallback)

    def unknown_keys(
        self, m: YMap, allowed: Iterable[str], file: str, item: str | None, where: str
    ) -> None:
        known = set(allowed)
        for key in m.entries:
            if key not in known:
                self.report(
                    file,
                    m.key_line(key),
                    item,
                    key,
                    ProblemCode.UNKNOWN_KEY,
                    f"'{key}' is not a key of {where}; it is ignored",
                    "one of: " + ", ".join(sorted(known)),
                    _LEFT,
                    _W,
                )

    # --- run -----------------------------------------------------------------------

    def run(self) -> LoadedPlan:
        plan_file: ParsedFile | None = None
        for pf in self.files:
            self.problems.extend(pf.problems)
            if pf.path == PLAN_FILE:
                plan_file = pf
        if plan_file is None:
            self._no_plan_file()
        plan_map = self._plan_map(plan_file)
        if plan_map is not None:
            self._format(plan_map)
            self._project(plan_map)
            self._calendar(plan_map.get("calendar"), plan_map)
        self._items(plan_map)
        self._track_clashes()
        self._resolve()
        self._loops()
        if self.has_plan and self.start is not None:
            self._span_guard(self.start)
        return self._result()

    def _no_plan_file(self) -> None:
        if not self.folder_exists:
            message = "the folder does not exist, so there is no plan"
        elif self.files:
            message = "the folder has plan section files but no plan.yaml, so there is no plan"
        else:
            message = "the folder has no plan.yaml, so there is no plan"
        self.report(
            "",
            None,
            None,
            None,
            ProblemCode.PLAN_FILE_MISSING,
            message,
            "a plan.yaml with 'format' and 'project' (see docs/format/guide.md)",
        )

    def _plan_map(self, pf: ParsedFile | None) -> YMap | None:
        if pf is None:
            return None
        if isinstance(pf.root, YMap):
            return pf.root
        if pf.root is None and pf.problems:
            return None  # unreadable: already reported
        self.report(
            PLAN_FILE,
            pf.root.line if pf.root is not None else None,
            None,
            None,
            ProblemCode.FILE_SHAPE,
            "plan.yaml is "
            + ("empty" if pf.root is None else describe(pf.root))
            + ", not a mapping of sections; there is no plan",
            "a mapping with 'format', 'project' and the other sections",
            _LEFT,
        )
        return None

    # --- settings ------------------------------------------------------------------

    def _format(self, m: YMap) -> None:
        node = m.get("format")
        current = SUPPORTED_FORMAT_VERSIONS[-1]
        if node is None or (isinstance(node, YScalar) and node.is_null):
            self.report(
                PLAN_FILE,
                m.line if node is None else m.key_line("format"),
                None,
                "format",
                ProblemCode.FORMAT_MISSING,
                f"plan.yaml does not say its format version; it is read as {current}",
                f'format: "{current}" at the top of plan.yaml',
                _DEFAULT,
                _W,
            )
            return
        version: str | None = None
        if isinstance(node, YScalar):
            version = node.text.strip()
            if node.plain and node.tag == "tag:yaml.org,2002:float":
                try:
                    version = repr(float(node.text))
                except ValueError:
                    version = node.text.strip()
        self.format_version = version
        if version in OLDER_FORMAT_VERSIONS:
            self.report(
                PLAN_FILE,
                m.key_line("format"),
                None,
                "format",
                ProblemCode.FORMAT_OLDER,
                f"format {version} is an older version of the plan format; the folder is read "
                f"as written, old layout included",
                f"format: \"{current}\" (run 'planner migrate <folder>')",
                None,
                _W,
            )
            return
        if version in SUPPORTED_FORMAT_VERSIONS:
            return
        supported = ", ".join(SUPPORTED_FORMAT_VERSIONS)
        found = repr(version) if version is not None else describe(node)
        self.report(
            PLAN_FILE,
            m.key_line("format"),
            None,
            "format",
            ProblemCode.FORMAT_UNSUPPORTED,
            f"format version {found} is not supported (this toolkit reads {supported}); "
            f"the folder is read as {current}",
            f"one of the supported versions: {supported}",
            _DEFAULT,
        )

    def _project(self, m: YMap) -> None:
        node = m.get("project")
        if node is None or (isinstance(node, YScalar) and node.is_null):
            self.report(
                PLAN_FILE,
                m.line,
                None,
                "project",
                ProblemCode.MISSING_KEY,
                "plan.yaml has no 'project', so there is no plan to calculate",
                "project: {id: ..., name: ..., start: YYYY-MM-DD}",
                _LEFT,
            )
            return
        if not isinstance(node, YMap):
            self.report(
                PLAN_FILE,
                m.key_line("project"),
                None,
                "project",
                ProblemCode.BAD_VALUE,
                f"'project' is {describe(node)}, not a mapping; there is no plan to calculate",
                "project: {id: ..., name: ..., start: YYYY-MM-DD}",
                _LEFT,
            )
            return
        self.unknown_keys(node, _PROJECT_KEYS, PLAN_FILE, None, "project")
        ok = True
        no_plan = "; there is no plan to calculate"
        id_node = _present(node, "id")
        if id_node is None:
            self.report(
                PLAN_FILE,
                node.line,
                None,
                "id",
                ProblemCode.MISSING_KEY,
                "the project has no 'id'" + no_plan,
                "an ID such as 'RENO'",
                _LEFT,
            )
            ok = False
        else:
            pid = id_of(id_node, "project id")
            if isinstance(pid, Bad):
                self.bad(pid, PLAN_FILE, node.key_line("id"), None, "id", suffix=no_plan)
                ok = False
            else:
                self.project_id = pid
        name_node = _present(node, "name")
        name = text_of(name_node, "project name") if name_node is not None else None
        if isinstance(name, str):
            self.project_name = name
        else:
            fallback_name = self.project_id or ""
            if name is None:
                self.report(
                    PLAN_FILE,
                    node.line,
                    self.project_id,
                    "name",
                    ProblemCode.MISSING_KEY,
                    "the project has no 'name'; its ID is shown instead",
                    "a project name",
                    _DEFAULT,
                )
            else:
                self.bad(name, PLAN_FILE, node.key_line("name"), None, "name", _DEFAULT)
            self.project_name = fallback_name
        desc = node.get("description")
        if desc is not None and isinstance(text_of(desc, "description"), Bad):
            self.bad(
                Bad(ProblemCode.BAD_VALUE, f"description is {describe(desc)}, not text", "text"),
                PLAN_FILE,
                node.key_line("description"),
                None,
                "description",
            )
        start_node = _present(node, "start")
        if start_node is None:
            self.report(
                PLAN_FILE,
                node.line,
                None,
                "start",
                ProblemCode.MISSING_KEY,
                "the project has no 'start' date" + no_plan,
                "start: YYYY-MM-DD",
                _LEFT,
            )
            ok = False
        else:
            start = date_of(start_node, "start")
            if isinstance(start, Bad):
                self.bad(start, PLAN_FILE, node.key_line("start"), None, "start", suffix=no_plan)
                ok = False
            elif start > _LATEST_START:
                self.report(
                    PLAN_FILE,
                    node.key_line("start"),
                    None,
                    "start",
                    ProblemCode.OUT_OF_RANGE,
                    f"start {start.isoformat()} is too late to calculate a schedule" + no_plan,
                    f"a date up to {_LATEST_START.isoformat()}",
                    _LEFT,
                )
                ok = False
            else:
                self.start = start
        cur_node = _present(node, "currency")
        if cur_node is None:
            self.defaults_used.add("project.currency")
        else:
            cur = text_of(cur_node, "currency")
            if isinstance(cur, str) and re.fullmatch(r"[A-Z]{3}", cur):
                self.currency = cur
            else:
                self.report(
                    PLAN_FILE,
                    node.key_line("currency"),
                    None,
                    "currency",
                    ProblemCode.BAD_VALUE,
                    f"currency {describe(cur_node)} is not three upper-case letters; "
                    f"{engine_config.DEFAULT_CURRENCY} is used",
                    "a currency code such as 'USD'",
                    _DEFAULT,
                )
                self.defaults_used.add("project.currency")
        unit_node = _present(node, "cost_report_unit")
        units = [u.value for u in WorkUnit]
        if unit_node is None:
            self.defaults_used.add("project.cost_report_unit")
        else:
            text = unit_node.text if isinstance(unit_node, YScalar) else None
            if text in units:
                self.cost_unit = WorkUnit(text)
            else:
                self.report(
                    PLAN_FILE,
                    node.key_line("cost_report_unit"),
                    None,
                    "cost_report_unit",
                    ProblemCode.BAD_VALUE,
                    f"cost_report_unit {describe(unit_node)} is not known; "
                    f"{engine_config.DEFAULT_COST_REPORT_UNIT} is used",
                    "one of: " + ", ".join(units),
                    _DEFAULT,
                )
                self.defaults_used.add("project.cost_report_unit")
        self.has_plan = ok

    # --- calendar ------------------------------------------------------------------

    def _calendar(self, node: YNode | None, plan: YMap) -> None:
        f = PLAN_FILE
        hpd: Decimal = engine_config.DEFAULT_HOURS_PER_DAY
        wdpy: int = engine_config.DEFAULT_WORKING_DAYS_PER_YEAR
        weekdays: frozenset[Weekday] | None = None
        ws: dt.time = engine_config.DEFAULT_WORKDAY_START
        holidays: list[Holiday] = []
        exceptions: list[CalendarException] = []
        written: set[str] = set()

        def cal(code: str, line: int, key: str, message: str, expected: str) -> None:
            self.report(f, line, None, key, code, message, expected, _DEFAULT)

        m: YMap | None = None
        if node is not None and not (isinstance(node, YScalar) and node.is_null):
            if isinstance(node, YMap):
                m = node
            else:
                self.report(
                    f,
                    plan.key_line("calendar"),
                    None,
                    "calendar",
                    ProblemCode.BAD_VALUE,
                    f"'calendar' is {describe(node)}, not a mapping; every default is used",
                    "a mapping of calendar settings",
                    _DEFAULT,
                )
        if m is not None:
            self.unknown_keys(m, _CALENDAR_KEYS, f, None, "calendar")
            v = _present(m, "hours_per_day")
            if v is not None:
                line = m.key_line("hours_per_day")
                num = number_of(v, "hours_per_day")
                exp = "a number of hours > 0 and <= 24, a whole number of minutes (e.g. 7.5)"
                if isinstance(num, Bad):
                    cal("CAL_BAD_VALUE", line, "hours_per_day", num.message + "; 8 is used", exp)
                elif not Decimal(0) < num <= Decimal(24):
                    cal(
                        "CAL_HOURS_PER_DAY_RANGE",
                        line,
                        "hours_per_day",
                        f"hours_per_day {num} is not in (0, 24]; 8 is used",
                        exp,
                    )
                elif (num * 60) != (num * 60).to_integral_value():
                    cal(
                        "CAL_HOURS_PER_DAY_PRECISION",
                        line,
                        "hours_per_day",
                        f"hours_per_day {num} is not a whole number of minutes; 8 is used",
                        exp,
                    )
                else:
                    hpd = num
                    written.add("hours_per_day")
            v = _present(m, "working_days_per_year")
            if v is not None:
                line = m.key_line("working_days_per_year")
                exp = "a whole number from 1 to 366"
                whole = int_of(v, "working_days_per_year")
                if isinstance(whole, Bad):
                    cal("CAL_BAD_VALUE", line, "working_days_per_year", whole.message, exp)
                elif not 1 <= whole <= 366:
                    cal(
                        "CAL_DAYS_PER_YEAR_RANGE",
                        line,
                        "working_days_per_year",
                        f"working_days_per_year {whole} is not in 1..366; 220 is used",
                        exp,
                    )
                else:
                    wdpy = whole
                    written.add("working_days_per_year")
            v = m.get("working_weekdays")
            if v is not None:
                line = m.key_line("working_weekdays")
                exp = 'weekdays such as [Mon, Tue, Wed, Thu, Fri] or "Mon-Fri"'
                parsed = _weekdays(v)
                if isinstance(parsed, Bad):
                    cal("CAL_BAD_VALUE", line, "working_weekdays", parsed.message, exp)
                elif not parsed:
                    cal(
                        "CAL_NO_WORKING_WEEKDAYS",
                        line,
                        "working_weekdays",
                        "working_weekdays names no weekday; Monday to Friday is used",
                        "at least one weekday, e.g. [Mon, Tue, Wed, Thu, Fri]",
                    )
                else:
                    weekdays = parsed
                    written.add("working_weekdays")
            v = _present(m, "workday_start")
            if v is not None:
                line = m.key_line("workday_start")
                parsed_time = _hhmm(v)
                if isinstance(parsed_time, Bad):
                    cal("CAL_BAD_VALUE", line, "workday_start", parsed_time.message, '"HH:MM"')
                else:
                    ws = parsed_time
                    written.add("workday_start")
            # A workday must end by midnight; the start is defaulted first (as the
            # engine reports it), then the hours if 09:00 still does not fit.
            minutes = int(hpd * 60)
            if ws.hour * 60 + ws.minute + minutes > 24 * 60:
                if "workday_start" in written:
                    cal(
                        "CAL_WORKDAY_OVERFLOW",
                        m.key_line("workday_start"),
                        "workday_start",
                        f"a workday starting at {ws:%H:%M} with {hpd} hours ends after "
                        f"midnight; 09:00 is used",
                        "a start time so that the working day ends by 24:00",
                    )
                    written.discard("workday_start")
                    ws = engine_config.DEFAULT_WORKDAY_START
                if ws.hour * 60 + ws.minute + minutes > 24 * 60:
                    cal(
                        "CAL_WORKDAY_OVERFLOW",
                        m.key_line("hours_per_day"),
                        "hours_per_day",
                        f"a workday of {hpd} hours starting at {ws:%H:%M} ends after "
                        f"midnight; 8 hours are used",
                        "hours_per_day so that the working day ends by 24:00",
                    )
                    written.discard("hours_per_day")
                    hpd = engine_config.DEFAULT_HOURS_PER_DAY
            holidays = self._holidays(m)
            exceptions = self._exceptions(m, {h.date for h in holidays})
        for key in ("hours_per_day", "working_days_per_year", "working_weekdays", "workday_start"):
            if key not in written:
                self.defaults_used.add(f"calendar.{key}")
        self.calendar = Calendar(
            working_weekdays=weekdays if weekdays is not None else Calendar().working_weekdays,
            hours_per_day=hpd,
            working_days_per_year=wdpy,
            workday_start=ws,
            holidays=tuple(holidays),
            exceptions=tuple(exceptions),
        )

    def _holidays(self, m: YMap) -> list[Holiday]:
        node = m.get("holidays")
        out: list[Holiday] = []
        seen: dict[dt.date, int] = {}
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return out
        exp = "a date YYYY-MM-DD or {date: YYYY-MM-DD, name: ...}"
        if not isinstance(node, YSeq):
            self._cal_left(m.key_line("holidays"), "holidays", f"is {describe(node)}", exp)
            return out
        for entry in node.items:
            date_node: YNode | None = entry
            name = ""
            if isinstance(entry, YMap):
                self.unknown_keys(entry, ("date", "name"), PLAN_FILE, None, "a holiday")
                date_node = _present(entry, "date")
                name_node = _present(entry, "name")
                if name_node is not None:
                    text = text_of(name_node, "holiday name")
                    name = text if isinstance(text, str) else ""
            if date_node is None:
                self._cal_left(entry.line, "holidays", "has no date", exp)
                continue
            day = date_of(date_node, "holiday")
            if isinstance(day, Bad):
                self._cal_left(entry.line, "holidays", day.message.removeprefix("holiday "), exp)
                continue
            if day in seen:
                self.report(
                    PLAN_FILE,
                    entry.line,
                    None,
                    "holidays",
                    "CAL_DUPLICATE_HOLIDAY",
                    f"holiday {day.isoformat()} is listed twice (first on line {seen[day]})",
                    "each holiday date once",
                    _LEFT,
                )
                continue
            seen[day] = entry.line
            out.append(Holiday(day, name))
        return out

    def _exceptions(self, m: YMap, holiday_dates: set[dt.date]) -> list[CalendarException]:
        node = m.get("exceptions")
        out: list[CalendarException] = []
        seen: dict[dt.date, int] = {}
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return out
        exp = "{date: YYYY-MM-DD, kind: working | nonworking, name: ...}"
        if not isinstance(node, YSeq):
            self._cal_left(m.key_line("exceptions"), "exceptions", f"is {describe(node)}", exp)
            return out
        for entry in node.items:
            if not isinstance(entry, YMap):
                self._cal_left(entry.line, "exceptions", f"entry is {describe(entry)}", exp)
                continue
            self.unknown_keys(entry, ("date", "kind", "name"), PLAN_FILE, None, "an exception")
            date_node = _present(entry, "date")
            if date_node is None:
                self._cal_left(entry.line, "exceptions", "entry has no date", exp)
                continue
            day = date_of(date_node, "exception date")
            if isinstance(day, Bad):
                self._cal_left(entry.line, "exceptions", day.message, exp)
                continue
            kind_node = _present(entry, "kind")
            kind_text = kind_node.text if isinstance(kind_node, YScalar) else None
            if kind_text not in ("working", "nonworking"):
                found = describe(kind_node) if kind_node is not None else "missing"
                self._cal_left(entry.line, "exceptions", f"kind {found} is not known", exp)
                continue
            name_node = _present(entry, "name")
            name = text_of(name_node, "name") if name_node is not None else ""
            if day in seen:
                self.report(
                    PLAN_FILE,
                    entry.line,
                    None,
                    "exceptions",
                    "CAL_DUPLICATE_EXCEPTION",
                    f"exception date {day.isoformat()} is listed twice (first on line {seen[day]})",
                    "each exception date once",
                    _LEFT,
                )
                continue
            if day in holiday_dates:
                self.report(
                    PLAN_FILE,
                    entry.line,
                    None,
                    "exceptions",
                    "CAL_HOLIDAY_EXCEPTION_CONFLICT",
                    f"{day.isoformat()} is both a holiday and an exception",
                    "an exception on a date that is not a holiday",
                    _LEFT,
                )
                continue
            seen[day] = entry.line
            out.append(
                CalendarException(
                    day, ExceptionKind(kind_text), name if isinstance(name, str) else ""
                )
            )
        return out

    def _cal_left(self, line: int, key: str, what: str, expected: str) -> None:
        self.report(
            PLAN_FILE,
            line,
            None,
            key,
            "CAL_BAD_VALUE",
            f"{key} entry {what}; it is left out"
            if not what.startswith("is ")
            else f"{key} {what}; it is left out",
            expected,
            _LEFT,
        )

    # --- shared readers --------------------------------------------------------------

    def id_name(self, m: YMap, file: str, what: str) -> tuple[str, str] | None:
        """``id`` and ``name`` of an item, or ``None`` (reported) when it cannot be used."""
        id_node = _present(m, "id")
        name_node = _present(m, "name")
        if id_node is None:
            missing = "'id' and 'name'" if name_node is None else "'id'"
            self.report(
                file,
                m.line,
                None,
                "id",
                ProblemCode.MISSING_KEY,
                f"this {what} has no {missing}, so nothing can refer to it; it is left out",
                "an ID such as 'T-REWIRE' and a name",
                _LEFT,
            )
            return None
        item_id = id_of(id_node, f"{what} id")
        if isinstance(item_id, Bad):
            self.bad(item_id, file, m.key_line("id"), None, "id", suffix="; the item is left out")
            return None
        if name_node is None:
            self.report(
                file,
                m.line,
                item_id,
                "name",
                ProblemCode.MISSING_KEY,
                f"{what} {item_id} has no 'name'; it is left out",
                "a name",
                _LEFT,
            )
            self.left_out_ids.setdefault(item_id, (file, m.line))
            return None
        name = text_of(name_node, "name")
        if isinstance(name, Bad):
            self.bad(
                name, file, m.key_line("name"), item_id, "name", suffix="; the item is left out"
            )
            self.left_out_ids.setdefault(item_id, (file, m.line))
            return None
        return item_id, name

    def claim(self, item_id: str, kind: str, file: str, m: YMap) -> bool:
        """Register an ID; a second use is reported and refused (the later item is left out)."""
        first = self.registry.get(item_id)
        if first is not None:
            self.report(
                file,
                m.key_line("id"),
                item_id,
                "id",
                ProblemCode.DUPLICATE_ID,
                f"{item_id} is already used by a {first.kind} ({first.file}:{first.line}); "
                f"this {kind} is left out",
                "an ID used once in the folder",
                _LEFT,
            )
            return False
        self.registry[item_id] = _Reg(kind, file, m.line, (self.file_index.get(file, 0), m.line))
        return True

    def claim_id(self, item_id: str, kind: str, file: str, line: int) -> bool:
        """:meth:`claim` for an entry located by a line (requirement records)."""
        first = self.registry.get(item_id)
        if first is not None:
            self.report(
                file,
                line,
                item_id,
                "id",
                ProblemCode.DUPLICATE_ID,
                f"{item_id} is already used by a {first.kind} ({first.file}:{first.line}); "
                f"this {kind} is left out",
                "an ID used once in the folder",
                _LEFT,
            )
            return False
        self.registry[item_id] = _Reg(kind, file, line, (self.file_index.get(file, 0), line))
        return True

    def text_field(self, m: YMap, key: str, file: str, item: str | None) -> str | None:
        node = _present(m, key)
        if node is None:
            return None
        text = text_of(node, key)
        if isinstance(text, Bad):
            self.bad(text, file, m.key_line(key), item, key)
            return None
        return text

    def list_field(self, m: YMap, key: str, file: str, item: str | None) -> YSeq | None:
        node = m.get(key)
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return None
        if isinstance(node, YSeq):
            return node
        self.report(
            file,
            m.key_line(key),
            item,
            key,
            ProblemCode.BAD_VALUE,
            f"{key} is {describe(node)}, not a list; it is left out",
            f"a list, e.g. {key}: [...]",
            _LEFT,
        )
        return None

    def provenance_record(
        self, node: YNode, file: str, item: str | None, key: str
    ) -> Provenance | None:
        exp = "{kind: source, ref: ...} or {kind: proposed | confirmed, by: ...}"
        if not isinstance(node, YMap):
            self.report(
                file,
                node.line,
                item,
                key,
                ProblemCode.BAD_VALUE,
                f"provenance of {key} is {describe(node)}, not a record; it is left out",
                exp,
                _LEFT,
            )
            return None
        self.unknown_keys(node, _PROVENANCE_KEYS, file, item, "a provenance record")
        kind_node = _present(node, "kind")
        kinds = [k.value for k in ProvenanceKind]
        if kind_node is None:
            self.report(
                file,
                node.line,
                item,
                key,
                ProblemCode.MISSING_KEY,
                f"provenance of {key} has no 'kind'; it is left out",
                exp,
                _LEFT,
            )
            return None
        if not isinstance(kind_node, YScalar) or kind_node.text not in kinds:
            self.report(
                file,
                node.key_line("kind"),
                item,
                key,
                ProblemCode.BAD_VALUE,
                f"provenance kind {describe(kind_node)} of {key} is not known; "
                f"the record is left out",
                "kind: " + " | ".join(kinds),
                _LEFT,
            )
            return None
        kind = ProvenanceKind(kind_node.text)
        texts: dict[str, str | None] = {}
        for name in ("ref", "quote", "by", "note"):
            sub = _present(node, name)
            if sub is None:
                texts[name] = None
                continue
            value = text_of(sub, name)
            if isinstance(value, Bad):
                self.bad(value, file, node.key_line(name), item, key)
                texts[name] = None
            else:
                texts[name] = value
        day: dt.date | None = None
        date_node = _present(node, "date")
        if date_node is not None:
            parsed = date_of(date_node, "provenance date")
            if isinstance(parsed, Bad):
                self.bad(parsed, file, node.key_line("date"), item, key)
            else:
                day = parsed
        if kind is ProvenanceKind.SOURCE and not texts["ref"]:
            self.report(
                file,
                node.line,
                item,
                key,
                ProblemCode.SOURCE_WITHOUT_REF,
                f"{key} of {item or 'this entry'} is marked as taken from the source "
                f"but says not where",
                "ref: the document and section, e.g. 'brief.md §4'",
                None,
                _W,
            )
        if kind in (ProvenanceKind.PROPOSED, ProvenanceKind.CONFIRMED) and not texts["by"]:
            self.report(
                file,
                node.line,
                item,
                key,
                ProblemCode.PROVENANCE_MISSING_BY,
                f"{key} of {item or 'this entry'} is marked {kind.value} but says not by whom",
                "by: who proposed or confirmed it, e.g. 'estimator-agent' or 'owner'",
                None,
                _W,
            )
        return Provenance(
            kind=kind,
            ref=texts["ref"],
            quote=texts["quote"],
            by=texts["by"],
            date=day,
            note=texts["note"],
        )

    def provenance_map(
        self, m: YMap, file: str, item: str | None, fields: Iterable[str]
    ) -> dict[str, Provenance]:
        node = m.get("provenance")
        out: dict[str, Provenance] = {}
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return out
        if not isinstance(node, YMap):
            self.report(
                file,
                m.key_line("provenance"),
                item,
                "provenance",
                ProblemCode.BAD_VALUE,
                f"provenance is {describe(node)}, not a mapping of field -> record; it is left out",
                "provenance: {<field>: {kind: ..., ...}}",
                _LEFT,
            )
            return out
        allowed = {*fields, "item"} - {"provenance"}
        for key, value in node.entries.items():
            if key not in allowed:
                self.report(
                    file,
                    node.key_line(key),
                    item,
                    key,
                    ProblemCode.UNKNOWN_KEY,
                    f"provenance names '{key}', which is not a key of this item; it is ignored",
                    "a key of the item, or 'item' for the item as a whole",
                    _LEFT,
                    _W,
                )
                continue
            record = self.provenance_record(value, file, item, key)
            if record is not None:
                out[key] = record
        return out

    def entry_provenance(
        self, entry: YMap, file: str, item: str, key: str, inherited: dict[str, Provenance]
    ) -> Provenance | None:
        node = _present(entry, "provenance")
        if node is not None:
            record = self.provenance_record(node, file, item, key)
            if record is not None:
                return record
        return inherited.get(key)

    def percent(
        self, entry: YMap, file: str, item: str, key: str, code: str, who: str
    ) -> Decimal | None:
        """``percent`` of an entry (default 100), or ``None`` (reported) when unusable."""
        node = _present(entry, "percent")
        if node is None:
            return Decimal(100)
        line = entry.key_line("percent")
        maximum = self.max_percent
        exp = f"a percent > 0 and <= {maximum} (80 means 80%)"
        num = number_of(node, "percent")
        if isinstance(num, Bad):
            self.report(
                file,
                line,
                item,
                key,
                ProblemCode.BAD_VALUE,
                f"{who}: {num.message}; the entry is left out",
                exp,
                _LEFT,
            )
            return None
        if num <= 0 or num > maximum:
            self.report(
                file,
                line,
                item,
                key,
                code,
                f"{who}: percent {num} is not in (0, {maximum}]; the entry is left out",
                exp,
                _LEFT,
            )
            return None
        return num

    def person_entries(
        self,
        seq: YSeq,
        file: str,
        item: str,
        key: str,
        inherited: dict[str, Provenance],
        percent_code: str,
    ) -> list[_PersonRef]:
        out: list[_PersonRef] = []
        seen: dict[str, int] = {}
        exp = "a person ID, or {person: <ID>, percent: <number>}"
        for entry in seq.items:
            person_node: YNode | None = entry
            percent: Decimal | None = Decimal(100)
            prov = inherited.get(key)
            if isinstance(entry, YMap):
                self.unknown_keys(entry, _PERSON_ENTRY_KEYS, file, item, f"a {key} entry")
                person_node = _present(entry, "person")
                if person_node is None:
                    self.report(
                        file,
                        entry.line,
                        item,
                        key,
                        ProblemCode.MISSING_KEY,
                        f"a {key} entry of {item} has no 'person'; it is left out",
                        exp,
                        _LEFT,
                    )
                    continue
            person = id_of(person_node, "person") if person_node is not None else None
            if not isinstance(person, str):
                if isinstance(person, Bad):
                    self.bad(person, file, entry.line, item, key, suffix="; the entry is left out")
                continue
            if person in seen:
                self.report(
                    file,
                    entry.line,
                    item,
                    key,
                    ProblemCode.DUPLICATE_ENTRY,
                    f"{person} is listed twice in {key} of {item} (first on line "
                    f"{seen[person]}); this entry is left out",
                    "each person once per task",
                    _LEFT,
                )
                continue
            seen[person] = entry.line
            if isinstance(entry, YMap):
                percent = self.percent(entry, file, item, key, percent_code, f"{person} on {item}")
                prov = self.entry_provenance(entry, file, item, key, inherited)
                if percent is None:
                    continue
            assert percent is not None
            out.append(_PersonRef(item, person, percent, file, entry.line, prov))
        return out

    def dep_entries(
        self, seq: YSeq, file: str, succ: str, inherited: dict[str, Provenance]
    ) -> list[_DepRef]:
        out: list[_DepRef] = []
        exp = "a predecessor ID, or {item: <ID>, type: FS|SS|FF|SF, lag: '2d'}"
        for entry in seq.items:
            pred_node: YNode | None = entry
            dep_type = DependencyType.FS
            lag = TimeQty(Decimal(0), TimeUnit.DAYS)
            prov = inherited.get("after")
            lag_line: int | None = None
            if isinstance(entry, YMap):
                self.unknown_keys(entry, _DEP_KEYS, file, succ, "a dependency")
                pred_node = _present(entry, "item")
                if pred_node is None:
                    self.report(
                        file,
                        entry.line,
                        succ,
                        "after",
                        ProblemCode.MISSING_KEY,
                        f"a dependency of {succ} has no 'item'; it is left out",
                        exp,
                        _LEFT,
                    )
                    continue
            pred = id_of(pred_node, "predecessor") if pred_node is not None else None
            if not isinstance(pred, str):
                if isinstance(pred, Bad):
                    self.bad(pred, file, entry.line, succ, "after", suffix="; it is left out")
                continue
            if isinstance(entry, YMap):
                type_node = _present(entry, "type")
                if type_node is not None:
                    text = type_node.text if isinstance(type_node, YScalar) else None
                    if text in ("FS", "SS", "FF", "SF"):
                        dep_type = DependencyType(text)
                    else:
                        self.report(
                            file,
                            entry.key_line("type"),
                            succ,
                            "after",
                            ProblemCode.BAD_VALUE,
                            f"dependency type {describe(type_node)} on {pred} is not known; "
                            f"FS is used",
                            "FS, SS, FF or SF",
                            _DEFAULT,
                        )
                lag_node = _present(entry, "lag")
                if lag_node is not None:
                    parsed = lag_of(lag_node, "lag")
                    if isinstance(parsed, Bad):
                        self.bad(
                            parsed,
                            file,
                            entry.key_line("lag"),
                            succ,
                            "after",
                            _DEFAULT,
                            suffix=f" (dependency on {pred}); 0d is used",
                        )
                    else:
                        lag = parsed.qty
                        lag_line = entry.key_line("lag")
                prov = self.entry_provenance(entry, file, succ, "after", inherited)
            out.append(_DepRef(succ, pred, dep_type, lag, file, entry.line, prov, lag_line))
        return out

    # --- items -----------------------------------------------------------------------

    def _items(self, plan: YMap | None) -> None:
        if plan is not None:
            self.unknown_keys(plan, _PLAN_KEYS, PLAN_FILE, None, "plan.yaml")
            sections = sorted((key for key in plan.entries if key in _PLAN_KEYS), key=plan.key_line)
            for key in sections:
                if key in ("format", "project", "calendar"):
                    continue
                if key == "retired_ids":  # IDs of deleted plan items (D52, M01)
                    self.retired_ids = _retired(self, plan, PLAN_FILE)
                    continue
                seq = self.list_field(plan, key, PLAN_FILE, None)
                if seq is None:
                    continue
                self._section(key, seq, PLAN_FILE)
        level_files: list[tuple[str, str]] = []
        register: ParsedFile | None = None
        for pf in self.files:
            if pf.path == PLAN_FILE or (pf.root is None and pf.problems):
                continue
            if pf.path == REQUIREMENTS_FILE:
                self.records.extend(read_requirements_file(self, pf, self.texts.get(pf.path)))
                continue
            if _is_level_file(pf.path):
                level_files.append((pf.path, self.texts.get(pf.path, "")))
                continue
            if pf.path == REGISTER_FILE:
                register = pf
                continue
            if pf.path.startswith(WBS_DIR + "/"):
                if isinstance(pf.root, YMap):
                    top = self._wbs_item(pf.root, pf.path, None, 0)
                    if top is not None:
                        self.top_level.append(top)
                else:
                    self._file_shape(pf, "one WBS item (a mapping with 'id' and 'name')")
            else:
                key = "backlog" if pf.path == BACKLOG_FILE else "sprint_series"
                if not isinstance(pf.root, YMap) or key not in pf.root:
                    self._file_shape(pf, f"a mapping with a '{key}' list")
                    continue
                self.unknown_keys(pf.root, (key,), pf.path, None, pf.path)
                seq = self.list_field(pf.root, key, pf.path, None)
                if seq is not None:
                    self._section(key, seq, pf.path)
        if level_files:
            self.records.extend(read_level_files(self, level_files))
        if register is not None:
            self.register = read_register_file(
                self,
                register,
                self.texts.get(REGISTER_FILE),
                {r.id for r in self.records if r.kind in REQUIREMENTS_OUTLINE.kinds},
                {r.id for r in self.records if r.kind is RecordKind.SOW},
                {r.id for r in self.records if r.kind is RecordKind.STANDARD},
            )
        elif any(pf.path == REGISTER_FILE for pf in self.files):  # unreadable: reported
            self.register = Register(file=REGISTER_FILE)

    def _file_shape(self, pf: ParsedFile, expected: str) -> None:
        what = "empty" if pf.root is None else describe(pf.root)
        self.report(
            pf.path,
            pf.root.line if pf.root is not None else None,
            None,
            None,
            ProblemCode.FILE_SHAPE,
            f"{pf.path} is {what}, not {expected}; the file is left out",
            expected,
            _LEFT,
        )

    def _section(self, key: str, seq: YSeq, file: str) -> None:
        for node in seq.items:
            if not isinstance(node, YMap):
                self.report(
                    file,
                    node.line,
                    None,
                    key,
                    ProblemCode.BAD_VALUE,
                    f"an entry of {key} is {describe(node)}, not a mapping; it is left out",
                    "a mapping with 'id' and 'name'",
                    _LEFT,
                )
                continue
            if key == "people":
                self._person(node, file)
            elif key == "structures":
                self._structure(node, file)
            elif key == "deliverables":
                self._deliverable(node, file)
            elif key == "wbs":
                top = self._wbs_item(node, file, None, 0)
                if top is not None:
                    self.top_level.append(top)
            elif key == "backlog":
                self._backlog_item(node, file, None, 0)
            elif key == "sprint_series":
                self._series(node, file)

    def _person(self, m: YMap, file: str) -> None:
        ids = self.id_name(m, file, "person")
        if ids is None or not self.claim(ids[0], _PERSON, file, m):
            return
        pid, name = ids
        self.unknown_keys(m, _PERSON_KEYS, file, pid, "a person")
        rate: Decimal | None = None
        rate_node = _present(m, "hourly_rate")
        if rate_node is not None:
            num = number_of(rate_node, "hourly_rate")
            line = m.key_line("hourly_rate")
            if isinstance(num, Bad):
                self.bad(num, file, line, pid, "hourly_rate", suffix="; the rate is left out")
            elif num < 0:
                self.report(
                    file,
                    line,
                    pid,
                    "hourly_rate",
                    ProblemCode.NEGATIVE_VALUE,
                    f"hourly_rate {num} is negative; the rate is left out (cost incomplete)",
                    "a rate >= 0 per working hour",
                    _LEFT,
                )
            else:
                rate = num
        info = PersonInfo(
            id=pid,
            location=SourceLocation(file, m.line),
            role=self.text_field(m, "role", file, pid),
            description=self.text_field(m, "description", file, pid),
            provenance=self.provenance_map(m, file, pid, _PERSON_KEYS),
        )
        self.people.append((Resource(pid, name, rate), info))

    def _structure(self, m: YMap, file: str) -> None:
        ids = self.id_name(m, file, "structure")
        if ids is None or not self.claim(ids[0], _STRUCTURE, file, m):
            return
        sid, name = ids
        self.unknown_keys(m, _STRUCTURE_KEYS, file, sid, "a structure")
        tags: list[str] | None = None
        seq = self.list_field(m, "tags", file, sid)
        if seq is not None:
            tags = []
            for entry in seq.items:
                tag = text_of(entry, "tag")
                if isinstance(tag, Bad):
                    self.bad(tag, file, entry.line, sid, "tags")
                elif tag in tags:
                    self.report(
                        file,
                        entry.line,
                        sid,
                        "tags",
                        ProblemCode.DUPLICATE_ENTRY,
                        f"tag {tag!r} is listed twice; the second is left out",
                        "each tag once",
                        _LEFT,
                        _W,
                    )
                else:
                    tags.append(tag)
        self.structures.append(
            Structure(
                sid, name, SourceLocation(file, m.line), tuple(tags) if tags is not None else None
            )
        )

    def _deliverable(self, m: YMap, file: str) -> None:
        ids = self.id_name(m, file, "deliverable")
        if ids is None or not self.claim(ids[0], _DELIVERABLE, file, m):
            return
        did, name = ids
        self.unknown_keys(m, _DELIVERABLE_KEYS, file, did, "a deliverable")
        produced: list[str] = []
        seq = self.list_field(m, "produced_by", file, did)
        if seq is not None:
            for entry in seq.items:
                ref = id_of(entry, "produced_by entry")
                if isinstance(ref, Bad):
                    self.bad(ref, file, entry.line, did, "produced_by")
                elif ref not in produced:
                    produced.append(ref)
        milestone: str | None = None
        ms_node = _present(m, "milestone")
        if ms_node is not None:
            ref = id_of(ms_node, "milestone")
            if isinstance(ref, Bad):
                self.bad(ref, file, m.key_line("milestone"), did, "milestone")
            else:
                milestone = ref
        self.deliverables.append(
            Deliverable(
                id=did,
                name=name,
                location=SourceLocation(file, m.line),
                description=self.text_field(m, "description", file, did),
                produced_by=tuple(produced),
                milestone_id=milestone,
                provenance=self.provenance_map(m, file, did, _DELIVERABLE_KEYS),
            )
        )

    # --- WBS -----------------------------------------------------------------------

    def _wbs_item(self, m: YMap, file: str, parent: str | None, depth: int) -> str | None:
        ids = self.id_name(m, file, "WBS item")
        if ids is None:
            return None
        item_id, name = ids
        if depth >= MAX_WBS_DEPTH:
            self.report(
                file,
                m.line,
                item_id,
                None,
                ProblemCode.BAD_VALUE,
                f"{item_id} is nested more than {MAX_WBS_DEPTH} levels deep; it is left out",
                f"at most {MAX_WBS_DEPTH} levels",
                _LEFT,
            )
            return None
        has_items = "items" in m
        type_node = _present(m, "type")
        type_text = type_node.text if isinstance(type_node, YScalar) else None
        kinds = {"group": NodeKind.GROUP, "task": NodeKind.TASK, "milestone": NodeKind.MILESTONE}
        inferred = NodeKind.GROUP if has_items else NodeKind.TASK
        kind = kinds.get(type_text or "", inferred) if type_node is not None else inferred
        if has_items:
            kind = NodeKind.GROUP
        reg_kind = {NodeKind.GROUP: _GROUP, NodeKind.TASK: _TASK, NodeKind.MILESTONE: _MILESTONE}
        if not self.claim(item_id, reg_kind[kind], file, m):
            return None
        self.unknown_keys(m, _WBS_KEYS, file, item_id, "a WBS item")
        if type_node is not None and type_text not in kinds:
            self.report(
                file,
                m.key_line("type"),
                item_id,
                "type",
                ProblemCode.BAD_VALUE,
                f"type {describe(type_node)} is not known; {item_id} is read as a {kind.value}",
                "group, task or milestone",
                _DEFAULT,
            )
        elif type_text in ("task", "milestone") and has_items:
            self.report(
                file,
                m.key_line("type"),
                item_id,
                "type",
                ProblemCode.BAD_VALUE,
                f"{item_id} says type {type_text} but has 'items'; it is read as a group",
                "type: group for an item with items",
                _DEFAULT,
            )
        rec = _WbsRec(
            id=item_id,
            name=name,
            kind=kind,
            parent=parent,
            file=file,
            line=m.line,
            pos=(self.file_index.get(file, 0), m.line),
        )
        self.wbs[item_id] = rec
        rec.objective = self.text_field(m, "objective", file, item_id)
        rec.description = self.text_field(m, "description", file, item_id)
        rec.provenance = self.provenance_map(m, file, item_id, _WBS_KEYS)
        self._structure_tags(m, file, rec)
        self._wbs_fields(m, file, rec)
        if kind is NodeKind.GROUP:
            seq = self.list_field(m, "items", file, item_id)
            if seq is not None:
                for child in seq.items:
                    if not isinstance(child, YMap):
                        self.report(
                            file,
                            child.line,
                            item_id,
                            "items",
                            ProblemCode.BAD_VALUE,
                            f"an entry of items of {item_id} is {describe(child)}, not a WBS "
                            f"item; it is left out",
                            "a mapping with 'id' and 'name'",
                            _LEFT,
                        )
                        continue
                    child_id = self._wbs_item(child, file, item_id, depth + 1)
                    if child_id is not None:
                        rec.children.append(child_id)
        return item_id

    def _structure_tags(self, m: YMap, file: str, rec: _WbsRec) -> None:
        node = m.get("structure")
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return
        if not isinstance(node, YMap):
            self.report(
                file,
                m.key_line("structure"),
                rec.id,
                "structure",
                ProblemCode.BAD_VALUE,
                f"structure is {describe(node)}, not a mapping of structure -> tag; it is left out",
                "structure: {<structure ID>: <tag>}",
                _LEFT,
            )
            return
        for key, value in node.entries.items():
            tag = text_of(value, f"tag of structure {key}")
            if isinstance(tag, Bad):
                self.bad(tag, file, node.key_line(key), rec.id, "structure")
            else:
                rec.structure_tags[key] = tag

    def _requirement_links(self, m: YMap, file: str, rec: _WbsRec) -> None:
        """A ``requirements`` list (format 0.1) links nothing any more (D49): reported once."""
        rec.provenance.pop("requirements", None)  # the link's provenance goes with it
        if "requirements" not in m:
            return
        self.report(
            file,
            m.key_line("requirements"),
            rec.id,
            "requirements",
            ProblemCode.LINK_NOT_USED,
            f"{rec.id} lists requirements it serves; WBS items no longer link to "
            f"requirements (D49), so the list is ignored",
            "no 'requirements' on WBS items (the register shows the requirements)",
            _LEFT,
            _W,
        )

    def _wbs_fields(self, m: YMap, file: str, rec: _WbsRec) -> None:
        item_id, kind = rec.id, rec.kind
        self._requirement_links(m, file, rec)
        # keys a group or milestone cannot have
        not_allowed = ["duration", "effort", "people", "needs"]
        if kind is not NodeKind.TASK:
            for key in not_allowed:
                if key in m:
                    self.report(
                        file,
                        m.key_line(key),
                        item_id,
                        key,
                        ProblemCode.SIZING_NOT_ALLOWED,
                        f"a {kind.value} has no {key} (its figures come from its "
                        f"{'tasks' if kind is NodeKind.GROUP else 'predecessors'}); "
                        f"{key} is left out",
                        f"{key} on the tasks only",
                        _LEFT,
                    )
        if kind is NodeKind.GROUP:
            if "after" in m:
                self.report(
                    file,
                    m.key_line("after"),
                    item_id,
                    "after",
                    "DEP_GROUP_ENDPOINT",
                    f"{item_id} is a group: dependencies attach to tasks and milestones only; "
                    f"its 'after' is left out",
                    "'after' on the group's tasks or milestones",
                    _LEFT,
                )
            return
        seq = self.list_field(m, "after", file, item_id)
        if seq is not None:
            rec.deps = self.dep_entries(seq, file, item_id, rec.provenance)
        if kind is not NodeKind.TASK:
            return
        self._sizing(m, file, rec)
        seq = self.list_field(m, "people", file, item_id)
        if seq is not None:
            rec.people = self.person_entries(
                seq, file, item_id, "people", rec.provenance, "ASSIGN_PERCENT_RANGE"
            )
        seq = self.list_field(m, "needs", file, item_id)
        if seq is not None:
            self._needs(seq, file, rec)

    def _sizing(self, m: YMap, file: str, rec: _WbsRec) -> None:
        found: list[tuple[str, Quantity | None]] = []
        for key in ("duration", "effort"):
            node = m.get(key)
            if node is None:
                continue
            if isinstance(node, YScalar) and not node.is_null:
                rec.sizing_text = node.text
            parsed = sizing_of(node, key)
            if isinstance(parsed, Bad):
                self.bad(parsed, file, m.key_line(key), rec.id, key, suffix="; the task is unsized")
                found.append((key, None))
            else:
                found.append((key, parsed))
        if len(found) == 2:
            rec.sizing_text = None
            later = max(("duration", "effort"), key=m.key_line)
            self.report(
                file,
                m.key_line(later),
                rec.id,
                later,
                ProblemCode.SIZING_CONFLICT,
                f"{rec.id} has both a duration and an effort; both are left out "
                f"(the task is unsized)",
                "either duration (working time) or effort (person time), not both",
                _LEFT,
            )
            return
        if found and found[0][1] is not None:
            key, qty = found[0]
            assert qty is not None
            rec.sizing = qty
            rec.sizing_mode = SizingMode.DURATION if key == "duration" else SizingMode.EFFORT
            rec.sizing_key_line = m.key_line(key)

    def _needs(self, seq: YSeq, file: str, rec: _WbsRec) -> None:
        exp = "{role: <text>, count: <whole number >= 1>, percent: <number>}"
        for entry in seq.items:
            if not isinstance(entry, YMap):
                self.report(
                    file,
                    entry.line,
                    rec.id,
                    "needs",
                    ProblemCode.BAD_VALUE,
                    f"a need of {rec.id} is {describe(entry)}, not a mapping; it is left out",
                    exp,
                    _LEFT,
                )
                continue
            self.unknown_keys(entry, _NEED_KEYS, file, rec.id, "a staffing need")
            role_node = _present(entry, "role")
            if role_node is None:
                self.report(
                    file,
                    entry.line,
                    rec.id,
                    "needs",
                    ProblemCode.MISSING_KEY,
                    f"a need of {rec.id} has no 'role'; it is left out",
                    exp,
                    _LEFT,
                )
                continue
            role = text_of(role_node, "role")
            if isinstance(role, Bad):
                self.bad(role, file, entry.line, rec.id, "needs", suffix="; the need is left out")
                continue
            count = 1
            count_node = _present(entry, "count")
            if count_node is not None:
                parsed = int_of(count_node, "count")
                if isinstance(parsed, Bad):
                    self.bad(
                        parsed,
                        file,
                        entry.key_line("count"),
                        rec.id,
                        "needs",
                        suffix="; the need is left out",
                    )
                    continue
                if parsed < 1:
                    self.report(
                        file,
                        entry.key_line("count"),
                        rec.id,
                        "needs",
                        ProblemCode.OUT_OF_RANGE,
                        f"need count {parsed} is below 1; the need is left out",
                        exp,
                        _LEFT,
                    )
                    continue
                count = parsed
            percent = self.percent(
                entry, file, rec.id, "needs", ProblemCode.OUT_OF_RANGE, f"need {role!r}"
            )
            if percent is None:
                continue
            prov = self.entry_provenance(entry, file, rec.id, "needs", rec.provenance)
            self.needs.append(
                StaffingNeed(
                    task_id=rec.id,
                    role=role,
                    count=count,
                    location=SourceLocation(file, entry.line),
                    percent=percent,
                    provenance=prov,
                )
            )

    # --- sprint series -------------------------------------------------------------

    def _series(self, m: YMap, file: str) -> None:
        ids = self.id_name(m, file, "sprint series")
        if ids is None or not self.claim(ids[0], _SERIES, file, m):
            return
        sid, name = ids
        self.unknown_keys(m, _SERIES_KEYS, file, sid, "a sprint series")
        length_node = _present(m, "sprint_length")
        if length_node is None:
            self.report(
                file,
                m.line,
                sid,
                "sprint_length",
                ProblemCode.MISSING_KEY,
                f"sprint series {sid} has no sprint_length; the series is left out",
                "sprint_length: 2w",
                _LEFT,
            )
            self.registry[sid].usable = False
            return
        weeks = weeks_of(length_node)
        if isinstance(weeks, Bad):
            self.bad(
                weeks,
                file,
                m.key_line("sprint_length"),
                sid,
                "sprint_length",
                suffix="; the series is left out",
            )
            self.registry[sid].usable = False
            return
        rec = _SeriesRec(
            id=sid,
            name=name,
            file=file,
            line=m.line,
            pos=(self.file_index.get(file, 0), m.line),
            weeks=weeks[0],
            weeks_text=weeks[1],
        )
        rec.description = self.text_field(m, "description", file, sid)
        rec.provenance = self.provenance_map(m, file, sid, _SERIES_KEYS)
        parent_node = _present(m, "parent")
        if parent_node is not None:
            parent = id_of(parent_node, "parent")
            if isinstance(parent, Bad):
                self.bad(
                    parent,
                    file,
                    m.key_line("parent"),
                    sid,
                    "parent",
                    _DEFAULT,
                    suffix="; the series is shown at the top level",
                )
            else:
                rec.parent_text = parent
                rec.parent_line = m.key_line("parent")
        start_node = _present(m, "start")
        if start_node is not None:
            start = date_of(start_node, "start")
            if isinstance(start, Bad):
                self.bad(start, file, m.key_line("start"), sid, "start")
            elif _present(m, "after") is not None:
                self.report(
                    file,
                    m.key_line("start"),
                    sid,
                    "start",
                    ProblemCode.BAD_VALUE,
                    f"sprint series {sid} has both 'start' and 'after'; start is left out",
                    "either start or after, not both",
                    _LEFT,
                )
            elif start > _LATEST_START:
                self.report(
                    file,
                    m.key_line("start"),
                    sid,
                    "start",
                    ProblemCode.OUT_OF_RANGE,
                    f"start {start.isoformat()} is too late; it is left out",
                    f"a date up to {_LATEST_START.isoformat()}",
                    _LEFT,
                )
            else:
                rec.start = start
        seq = self.list_field(m, "after", file, sid)
        if seq is not None:
            rec.deps = self.dep_entries(seq, file, sid, rec.provenance)
        ff_node = _present(m, "focus_factor")
        if ff_node is not None:
            ff = number_of(ff_node, "focus_factor")
            line = m.key_line("focus_factor")
            if isinstance(ff, Bad):
                self.bad(ff, file, line, sid, "focus_factor", _DEFAULT, suffix="; 1 is used")
            elif not Decimal(0) < ff <= Decimal(1):
                self.report(
                    file,
                    line,
                    sid,
                    "focus_factor",
                    ProblemCode.OUT_OF_RANGE,
                    f"focus_factor {ff} is not in (0, 1]; 1 is used",
                    "a number > 0 and <= 1, e.g. 0.8",
                    _DEFAULT,
                )
            else:
                rec.focus = ff
        tracks = self.list_field(m, "tracks", file, sid)
        if tracks is None or not tracks.items:
            if "tracks" not in m or tracks is not None:
                self.report(
                    file,
                    m.key_line("tracks"),
                    sid,
                    "tracks",
                    ProblemCode.MISSING_KEY,
                    f"sprint series {sid} has no tracks, so it has no sprints",
                    "tracks: [{id: A, name: ..., members: [...]}]",
                )
        else:
            for node in tracks.items:
                self._track(node, file, rec)
        self._placements(m, file, rec)
        self.series.append(rec)

    def _track(self, node: YNode, file: str, series: _SeriesRec) -> None:
        if not isinstance(node, YMap):
            self.report(
                file,
                node.line,
                series.id,
                "tracks",
                ProblemCode.BAD_VALUE,
                f"a track of {series.id} is {describe(node)}, not a mapping; it is left out",
                "{id: A, name: ..., members: [...]}",
                _LEFT,
            )
            return
        ids = self.id_name(node, file, "track")
        if ids is None or not self.claim(ids[0], _TRACK, file, node):
            return
        tid, name = ids
        self.unknown_keys(node, _TRACK_KEYS, file, tid, "a track")
        prov = self.provenance_map(node, file, tid, _TRACK_KEYS)
        track = _TrackRec(
            id=tid,
            name=name,
            series=series.id,
            file=file,
            line=node.line,
            description=self.text_field(node, "description", file, tid),
            provenance=prov,
        )
        seq = self.list_field(node, "members", file, tid)
        if seq is not None:
            track.members = self.person_entries(
                seq, file, tid, "members", prov, ProblemCode.OUT_OF_RANGE
            )
        series.tracks.append(track)

    def _placements(self, m: YMap, file: str, series: _SeriesRec) -> None:
        node = m.get("placements")
        if node is None or (isinstance(node, YScalar) and node.is_null):
            return
        if not isinstance(node, YMap):
            self.report(
                file,
                m.key_line("placements"),
                series.id,
                "placements",
                ProblemCode.BAD_VALUE,
                f"placements is {describe(node)}, not a mapping of sprint -> items; it is left out",
                "placements: {A1: [<backlog item ID>, ...]}",
                _LEFT,
            )
            return
        for sprint, value in node.entries.items():
            line = node.key_line(sprint)
            if not isinstance(value, YSeq):
                self.report(
                    file,
                    line,
                    series.id,
                    "placements",
                    ProblemCode.BAD_VALUE,
                    f"placements of {sprint} is {describe(value)}, not a list; it is left out",
                    f"{sprint}: [<backlog item ID>, ...]",
                    _LEFT,
                )
                continue
            seen: set[str] = set()
            for entry in value.items:
                item = id_of(entry, "placed item")
                if isinstance(item, Bad):
                    self.bad(item, file, entry.line, series.id, "placements")
                    continue
                if item in seen:
                    self.report(
                        file,
                        entry.line,
                        series.id,
                        "placements",
                        ProblemCode.DUPLICATE_ENTRY,
                        f"{item} is listed twice in sprint {sprint}; the second is left out",
                        "each item once",
                        _LEFT,
                    )
                    continue
                seen.add(item)
                series.placements.append(_PlacementRef(sprint, item, file, entry.line))

    # --- backlog -------------------------------------------------------------------

    def _backlog_item(self, m: YMap, file: str, parent: str | None, depth: int) -> None:
        ids = self.id_name(m, file, "backlog item")
        if ids is None or not self.claim(ids[0], _BACKLOG, file, m):
            return
        bid, name = ids
        self.unknown_keys(m, _BACKLOG_KEYS, file, bid, "a backlog item")
        level = (BacklogLevel.EPIC, BacklogLevel.FEATURE, BacklogLevel.SUB_FEATURE)[depth]
        children: YSeq | None = None
        if "items" in m:
            if depth >= 2:
                self.report(
                    file,
                    m.key_line("items"),
                    bid,
                    "items",
                    ProblemCode.BAD_VALUE,
                    f"{bid} is a sub-feature: the backlog has three levels (epic, feature, "
                    f"sub-feature); its items are left out",
                    "sub-features without items",
                    _LEFT,
                )
            else:
                children = self.list_field(m, "items", file, bid)
        has_children = children is not None and len(children.items) > 0
        estimate: Quantity | None = None
        est_node = _present(m, "estimate")
        if est_node is not None:
            line = m.key_line("estimate")
            if has_children:
                self.report(
                    file,
                    line,
                    bid,
                    "estimate",
                    ProblemCode.ESTIMATE_NOT_LEAF,
                    f"{bid} has sub-items: its total is the sum of theirs, so its own estimate "
                    f"is left out (it would count twice)",
                    "estimates on the smallest items only",
                    _LEFT,
                )
            else:
                parsed = estimate_of(est_node)
                if isinstance(parsed, Bad):
                    self.bad(
                        parsed, file, line, bid, "estimate", suffix="; the item is unestimated"
                    )
                else:
                    estimate = parsed
        track_text: str | None = None
        track_line: int | None = None
        track_node = _present(m, "track")
        if track_node is not None:
            track = id_of(track_node, "track")
            if isinstance(track, Bad):
                self.bad(track, file, m.key_line("track"), bid, "track")
            else:
                track_text, track_line = track, m.key_line("track")
        self.backlog.append(
            _BacklogRec(
                id=bid,
                name=name,
                level=level,
                parent=parent,
                file=file,
                line=m.line,
                has_children=has_children,
                estimate=estimate,
                track_text=track_text,
                track_line=track_line,
                description=self.text_field(m, "description", file, bid),
                provenance=self.provenance_map(m, file, bid, _BACKLOG_KEYS),
            )
        )
        if children is not None:
            for child in children.items:
                if not isinstance(child, YMap):
                    self.report(
                        file,
                        child.line,
                        bid,
                        "items",
                        ProblemCode.BAD_VALUE,
                        f"an entry of items of {bid} is {describe(child)}, not a backlog item; "
                        f"it is left out",
                        "a mapping with 'id' and 'name'",
                        _LEFT,
                    )
                    continue
                self._backlog_item(child, file, bid, depth + 1)

    # --- references ------------------------------------------------------------------

    def _track_clashes(self) -> None:
        """Sprint IDs (track ID + number) share the ID space: refuse tracks that would clash."""
        tracks = [t for s in self.series for t in s.tracks]
        if not tracks:
            return
        number = re.compile(r"[1-9][0-9]*")
        for track in tracks:
            clash: tuple[str, _Reg] | None = None
            for other_id, reg in self.registry.items():
                if other_id == track.id or not other_id.startswith(track.id):
                    continue
                if number.fullmatch(other_id[len(track.id) :]) is None:
                    continue
                if reg.kind == _TRACK and reg.pos < self.registry[track.id].pos:
                    continue  # the other track is earlier: it is the one that stays
                clash = (other_id, reg)
                break
            if clash is None:
                continue
            other_id, reg = clash
            track.usable = False
            self.registry[track.id].usable = False
            self.report(
                track.file,
                track.line,
                track.id,
                "id",
                ProblemCode.DUPLICATE_ID,
                f"the sprints of track {track.id} ({track.id}1, {track.id}2...) would take the "
                f"ID {other_id} of a {reg.kind} ({reg.file}:{reg.line}); the track is left out",
                "a track ID whose sprint IDs (track ID + number) are used nowhere else",
                _LEFT,
            )

    def _ref_problem(
        self, ref: str, file: str, line: int, item: str, key: str, expected: str, what: str
    ) -> str:
        """Return the kind of ``ref`` or report it as unknown (returns ``""``)."""
        reg = self.registry.get(ref)
        if reg is not None and reg.usable:
            return reg.kind
        if reg is not None or ref in self.left_out_ids:
            where = (reg.file, reg.line) if reg is not None else self.left_out_ids[ref]
            message = (
                f"{what} {ref} was left out ({where[0]}:{where[1]}, see its problem); "
                f"this reference is left out"
            )
        else:
            message = f"{what} {ref} does not exist; this reference is left out"
        self.report(file, line, item, key, ProblemCode.UNKNOWN_REF, message, expected, _LEFT)
        return ""

    def _resolve(self) -> None:
        for rec in self.wbs.values():
            for ref in rec.people:
                if self._person_ok(ref, "people"):
                    a = Assignment(rec.id, ref.person, ref.percent)
                    self.assignments.append(
                        (a, EntryInfo(SourceLocation(ref.file, ref.line), ref.provenance))
                    )
            self.deps.extend(self._deps_ok(rec.deps))
        for series in self.series:
            if series.parent_text is not None:
                self._series_parent(series)
            self.deps.extend(self._deps_ok(series.deps))
            for track in series.tracks:
                track.members = [m for m in track.members if self._person_ok(m, "members")]
        for b in self.backlog:
            if b.track_text is None or b.track_line is None:
                continue
            kind = self._ref_problem(
                b.track_text,
                b.file,
                b.track_line,
                b.id,
                "track",
                "the ID of a track of a sprint series",
                "track",
            )
            if kind == _TRACK:
                b.track = b.track_text
            elif kind:
                self._wrong_kind(b.file, b.track_line, b.id, "track", b.track_text, kind, "a track")
        self._resolve_placements()

    def _wrong_kind(
        self, file: str, line: int, item: str, key: str, ref: str, kind: str, expected: str
    ) -> None:
        self.report(
            file,
            line,
            item,
            key,
            ProblemCode.WRONG_REF_KIND,
            f"{ref} is a {kind}, not {expected}; this reference is left out",
            f"the ID of {expected}",
            _LEFT,
        )

    def _person_ok(self, ref: _PersonRef, key: str) -> bool:
        kind = self._ref_problem(
            ref.person, ref.file, ref.line, ref.owner, key, _EXPECT_PERSON, "person"
        )
        if kind == _PERSON:
            return True
        if kind:
            self._wrong_kind(ref.file, ref.line, ref.owner, key, ref.person, kind, "a person")
        return False

    def _deps_ok(self, refs: list[_DepRef]) -> list[_DepRef]:
        out: list[_DepRef] = []
        seen: dict[str, int] = {}
        for dep in refs:
            if dep.pred == dep.succ:
                self.report(
                    dep.file,
                    dep.line,
                    dep.succ,
                    "after",
                    "DEP_SELF",
                    f"{dep.succ} depends on itself; this dependency is left out",
                    _EXPECT_PRED + " other than the item itself",
                    _LEFT,
                )
                continue
            kind = self._ref_problem(
                dep.pred, dep.file, dep.line, dep.succ, "after", _EXPECT_PRED, "item"
            )
            if not kind:
                continue
            if kind == _GROUP:
                self.report(
                    dep.file,
                    dep.line,
                    dep.succ,
                    "after",
                    "DEP_GROUP_ENDPOINT",
                    f"{dep.succ} depends on group {dep.pred}; dependencies attach to tasks and "
                    f"milestones only, so this one is left out",
                    f"a task or milestone of {dep.pred} instead of the group",
                    _LEFT,
                )
                continue
            if kind not in (_TASK, _MILESTONE, _SERIES):
                self._wrong_kind(
                    dep.file,
                    dep.line,
                    dep.succ,
                    "after",
                    dep.pred,
                    kind,
                    "a task, milestone or sprint series",
                )
                continue
            if dep.pred in seen:
                self.report(
                    dep.file,
                    dep.line,
                    dep.succ,
                    "after",
                    ProblemCode.DUPLICATE_ENTRY,
                    f"{dep.succ} depends on {dep.pred} twice (first on line {seen[dep.pred]}); "
                    f"this one is left out",
                    "one dependency per pair of items",
                    _LEFT,
                )
                continue
            seen[dep.pred] = dep.line
            out.append(dep)
        return out

    def _series_parent(self, series: _SeriesRec) -> None:
        assert series.parent_text is not None and series.parent_line is not None
        kind = self._ref_problem(
            series.parent_text,
            series.file,
            series.parent_line,
            series.id,
            "parent",
            "the ID of a WBS group",
            "group",
        )
        if kind == _GROUP:
            series.parent = series.parent_text
            return
        if kind:
            self._wrong_kind(
                series.file,
                series.parent_line,
                series.id,
                "parent",
                series.parent_text,
                kind,
                "a group",
            )
        # the reference problem said "left out"; the series itself goes to the top level
        self.problems[-1] = _with(
            self.problems[-1],
            message=self.problems[-1].message.replace(
                "this reference is left out", "the series is shown at the top level"
            ),
            fallback=_DEFAULT,
        )

    def _resolve_placements(self) -> None:
        backlog = {b.id: b for b in self.backlog}
        first: dict[str, tuple[str, str, int]] = {}
        number = re.compile(r"[1-9][0-9]*")
        for series in self.series:
            kept: list[_PlacementRef] = []
            tracks = [t.id for t in series.tracks if t.usable]
            for p in series.placements:
                track = next(
                    (
                        t
                        for t in tracks
                        if p.sprint.startswith(t) and number.fullmatch(p.sprint[len(t) :])
                    ),
                    None,
                )
                if track is None:
                    self.report(
                        p.file,
                        p.line,
                        series.id,
                        "placements",
                        ProblemCode.UNKNOWN_REF,
                        f"sprint {p.sprint} is not a sprint of series {series.id} (its sprints "
                        f"are a track ID followed by a number); this placement is left out",
                        "a sprint ID such as " + (f"{tracks[0]}1" if tracks else "A1"),
                        _LEFT,
                    )
                    continue
                kind = self._ref_problem(
                    p.item,
                    p.file,
                    p.line,
                    series.id,
                    "placements",
                    "the ID of a backlog item without sub-items",
                    "backlog item",
                )
                if not kind:
                    continue
                if kind != _BACKLOG:
                    self._wrong_kind(
                        p.file, p.line, series.id, "placements", p.item, kind, "a backlog item"
                    )
                    continue
                if backlog[p.item].has_children:
                    self.report(
                        p.file,
                        p.line,
                        series.id,
                        "placements",
                        ProblemCode.WRONG_REF_KIND,
                        f"{p.item} has sub-items; place its sub-items instead. This placement "
                        f"is left out",
                        "a backlog item without sub-items",
                        _LEFT,
                    )
                    continue
                if p.item in first:
                    other_series, other_sprint, other_line = first[p.item]
                    self.report(
                        p.file,
                        p.line,
                        series.id,
                        "placements",
                        ProblemCode.MULTIPLE_PLACEMENTS,
                        f"{p.item} is placed in {other_sprint} (line {other_line}) and in "
                        f"{p.sprint}; it is counted in neither",
                        "each backlog item placed in one sprint at most",
                        _LEFT,
                    )
                else:
                    first[p.item] = (series.id, p.sprint, p.line)
                kept.append(p)
            series.placements = kept

    # --- loops -------------------------------------------------------------------

    def _loops(self) -> None:
        """Break every dependency loop; the loop's items are left unscheduled."""
        while True:
            edges = [(d.pred, d.succ) for d in self.deps]
            nodes = {n for e in edges for n in e}
            cycles = DirectedGraph(sorted(nodes), edges).cycles()
            if not cycles:
                return
            for comp in cycles:
                self._break_loop(set(comp))

    def _pos(self, item: str) -> tuple[int, int]:
        reg = self.registry.get(item)
        return reg.pos if reg is not None else (0, 0)

    def _break_loop(self, comp: set[str]) -> None:
        members = sorted(comp, key=lambda i: (self._pos(i), i))
        tasks = [i for i in members if i in self.wbs and self.wbs[i].kind is NodeKind.TASK]
        chosen = tasks[0] if tasks else members[0]
        into = [d for d in self.deps if d.succ == chosen and d.pred in comp]
        succs: dict[str, list[str]] = {}
        for d in self.deps:
            if d.pred in comp and d.succ in comp:
                succs.setdefault(d.pred, []).append(d.succ)
        path = _cycle_path(chosen, succs, {d.pred for d in into})
        loop_text = " → ".join(path)
        names = ", ".join(sorted(comp, key=lambda i: (self._pos(i), i)))
        rec = self.wbs.get(chosen)
        unsized = rec is not None and rec.kind is NodeKind.TASK
        if unsized and rec is not None:
            rec.sizing = None
            rec.sizing_mode = SizingMode.NONE
        detail = (
            f"; {chosen}'s dependencies on the loop and its sizing are left out, so the loop's "
            f"items are not scheduled"
            if unsized
            else f"; {chosen}'s dependencies on the loop are left out"
        )
        first = min(into, key=lambda d: d.line)
        self.report(
            first.file,
            first.line,
            chosen,
            "after",
            "DEP_CYCLE",
            f"dependency loop {loop_text} (items in the loop: {names}){detail}",
            "dependencies without a loop",
            _LEFT,
        )
        for member in members:
            if member == chosen:
                continue
            dep = min(
                (d for d in self.deps if d.succ == member and d.pred in comp),
                key=lambda d: d.line,
            )
            self.report(
                dep.file,
                dep.line,
                member,
                "after",
                "DEP_CYCLE",
                f"{member} is in the dependency loop {loop_text} (items in the loop: {names}); "
                + ("it is not scheduled" if unsized else "the loop is broken at " + chosen),
                "dependencies without a loop",
                None,
            )
        removed = {id(d) for d in into}
        self.deps = [d for d in self.deps if id(d) not in removed]

    # --- span guard ------------------------------------------------------------------

    def _span_guard(self, start: dt.date) -> None:
        """Leave out the largest sizes and lags if the schedule would pass the window."""
        cal = self.calendar
        mpd = cal.minutes_per_day
        end = min(
            _LATEST_END,
            dt.date.fromordinal(
                min(dt.date.max.toordinal(), start.toordinal() + 366 * MAX_SPAN_YEARS)
            ),
        )
        window = (end - start).days
        k = len(cal.working_weekdays)
        lost = sum(1 for h in cal.holidays if h.date >= start) + sum(
            1 for e in cal.exceptions if e.date >= start and e.kind is ExceptionKind.NONWORKING
        )
        budget_days = (window // 7) * k - lost - 2
        budget = max(0, budget_days) * mpd
        capacity: dict[str, Fraction] = {}
        for a, _info in self.assignments:
            capacity[a.task_id] = capacity.get(a.task_id, Fraction(0)) + Fraction(a.percent) / 100
        for _round in range(1000):
            durations: dict[str, int] = {}
            for rec in self.wbs.values():
                durations[rec.id] = _duration_minutes(rec, mpd, capacity.get(rec.id, Fraction(0)))
            finish, via = _longest_path(durations, self.deps, mpd)
            if not finish:
                return
            last = max(finish, key=lambda n: (finish[n], n))
            if finish[last] <= budget:
                return
            # contributions along the critical path, largest first
            contributions: list[tuple[int, str, _DepRef | None]] = []
            node: str | None = last
            while node is not None:
                if durations.get(node, 0) > 0:
                    contributions.append((durations[node], node, None))
                dep = via.get(node)
                if dep is not None and dep.lag.value > 0:
                    contributions.append((dep.lag.to_minutes(mpd), node, dep))
                node = dep.pred if dep is not None else None
            contributions.sort(key=lambda c: (-c[0], c[1]))
            excess = finish[last] - budget
            for minutes, node_id, dep in contributions:
                if excess <= 0:
                    break
                self._drop(node_id, dep, end)
                excess -= minutes

    def _drop(self, node_id: str, dep: _DepRef | None, end: dt.date) -> None:
        why = f"the schedule would run past {end.isoformat()}"
        if dep is not None:
            self.report(
                dep.file,
                dep.lag_line or dep.line,
                dep.succ,
                "after",
                ProblemCode.OUT_OF_RANGE,
                f"lag {dep.lag} on {dep.pred}: {why}; 0d is used",
                "a lag that keeps the plan within the calendar",
                _DEFAULT,
            )
            dep.lag = TimeQty(Decimal(0), TimeUnit.DAYS)
            return
        rec = self.wbs[node_id]
        key = "duration" if rec.sizing_mode is SizingMode.DURATION else "effort"
        self.report(
            rec.file,
            rec.sizing_key_line or rec.line,
            rec.id,
            key,
            ProblemCode.OUT_OF_RANGE,
            f"{key} {rec.sizing.text if rec.sizing else ''} of {rec.id} with its people: {why}; "
            f"it is left out (the task is unsized)",
            "a size that keeps the plan within the calendar",
            _LEFT,
        )
        rec.sizing = None
        rec.sizing_mode = SizingMode.NONE

    # --- result --------------------------------------------------------------------

    def _result(self) -> LoadedPlan:
        files = tuple(pf.path for pf in self.files)
        if not self.has_plan or self.project_id is None or self.start is None:
            project = Project(id=NO_PLAN_ID, name="No plan", start=_NO_PLAN_START)
            return LoadedPlan(
                folder=self.folder,
                format_version=self.format_version,
                project=project,
                files=files,
                problems=tuple(self.problems),
                requirement_records=tuple(self.records),
                register=self.register,
                retired_ids=self.retired_ids,
            )
        nodes: list[WbsNode] = []
        infos: dict[str, WbsItemInfo] = {}
        series_by_parent: dict[str | None, list[_SeriesRec]] = {}
        for s in self.series:
            series_by_parent.setdefault(s.parent, []).append(s)

        def add_children(parent: str | None, ids: list[str]) -> None:
            order = 0
            for item_id in ids:
                rec = self.wbs[item_id]
                nodes.append(
                    WbsNode(
                        id=rec.id,
                        name=rec.name,
                        kind=rec.kind,
                        parent_id=parent,
                        order=order,
                        sizing_mode=rec.sizing_mode,
                        sizing=rec.sizing.qty if rec.sizing is not None else None,
                    )
                )
                infos[rec.id] = WbsItemInfo(
                    id=rec.id,
                    kind=WbsItemKind(rec.kind.value),
                    location=SourceLocation(rec.file, rec.line),
                    objective=rec.objective,
                    description=rec.description,
                    sizing_text=rec.sizing_text,
                    provenance=rec.provenance,
                    structure_tags=rec.structure_tags,
                )
                order += 1
                if rec.kind is NodeKind.GROUP:
                    pending.append((rec.id, rec.children))
            for s in series_by_parent.get(parent, []):
                nodes.append(WbsNode(s.id, s.name, NodeKind.GROUP, parent, order))
                infos[s.id] = WbsItemInfo(
                    id=s.id,
                    kind=WbsItemKind.SPRINT_SERIES,
                    location=SourceLocation(s.file, s.line),
                    description=s.description,
                    provenance=s.provenance,
                )
                order += 1
                for t_order, t in enumerate(x for x in s.tracks if x.usable):
                    nodes.append(WbsNode(t.id, t.name, NodeKind.GROUP, s.id, t_order))
                    infos[t.id] = WbsItemInfo(
                        id=t.id,
                        kind=WbsItemKind.TRACK,
                        location=SourceLocation(t.file, t.line),
                        description=t.description,
                        provenance=t.provenance,
                    )

        pending: list[tuple[str | None, list[str]]] = [(None, self.top_level)]
        while pending:
            parent, ids = pending.pop(0)
            add_children(parent, ids)

        series_ids = {s.id for s in self.series}
        dependencies: list[Dependency] = []
        series_deps: list[Dependency] = []
        dep_infos: dict[str, EntryInfo] = {}
        for d in self.deps:
            dep = Dependency(dependency_id(d.pred, d.succ), d.pred, d.succ, d.type, d.lag)
            (series_deps if d.pred in series_ids or d.succ in series_ids else dependencies).append(
                dep
            )
            dep_infos[dep.id] = EntryInfo(SourceLocation(d.file, d.line), d.provenance)
        project = Project(
            id=self.project_id,
            name=self.project_name,
            start=self.start,
            currency=self.currency,
            cost_report_unit=self.cost_unit,
            calendar=self.calendar,
            nodes=tuple(nodes),
            resources=tuple(r for r, _ in self.people),
            assignments=tuple(a for a, _ in self.assignments),
            dependencies=tuple(dependencies),
        )
        series = []
        for s in self.series:
            tracks = tuple(
                Track(
                    id=t.id,
                    name=t.name,
                    series_id=s.id,
                    location=SourceLocation(t.file, t.line),
                    members=tuple(
                        TrackMember(
                            m.person, SourceLocation(m.file, m.line), m.percent, m.provenance
                        )
                        for m in t.members
                    ),
                    provenance=t.provenance,
                )
                for t in s.tracks
                if t.usable
            )
            series.append(
                SprintSeries(
                    id=s.id,
                    name=s.name,
                    location=SourceLocation(s.file, s.line),
                    sprint_length_weeks=s.weeks,
                    sprint_length_text=s.weeks_text,
                    parent_id=s.parent,
                    start=s.start,
                    focus_factor=s.focus,
                    tracks=tracks,
                    placements=tuple(
                        Placement(p.item, p.sprint, s.id, SourceLocation(p.file, p.line))
                        for p in s.placements
                    ),
                    description=s.description,
                    provenance=s.provenance,
                )
            )
        backlog = tuple(
            BacklogItem(
                id=b.id,
                name=b.name,
                level=b.level,
                location=SourceLocation(b.file, b.line),
                order=i,
                parent_id=b.parent,
                estimate=b.estimate.qty if b.estimate is not None else None,
                estimate_text=b.estimate.text if b.estimate is not None else None,
                track_id=b.track,
                description=b.description,
                provenance=b.provenance,
            )
            for i, b in enumerate(self.backlog)
        )
        return LoadedPlan(
            folder=self.folder,
            format_version=self.format_version,
            project=project,
            defaults_used=frozenset(self.defaults_used),
            files=files,
            wbs=infos,
            people={info.id: info for _, info in self.people},
            dependencies=dep_infos,
            assignments={a.key_text: info for a, info in self.assignments},
            series_dependencies=tuple(series_deps),
            needs=tuple(self.needs),
            structures=tuple(self.structures),
            deliverables=tuple(self.deliverables),
            sprint_series=tuple(series),
            backlog=backlog,
            problems=tuple(self.problems),
            requirement_records=tuple(self.records),
            register=self.register,
            retired_ids=self.retired_ids,
        )


# =============================================================================
# Helpers
# =============================================================================


def _present(m: YMap, key: str) -> YNode | None:
    """The value of ``key`` unless absent or empty (``key:`` / ``key: ~``)."""
    node = m.get(key)
    if node is None or (isinstance(node, YScalar) and node.is_null):
        return None
    return node


def _with(problem: Problem, **changes: object) -> Problem:
    data = problem.to_dict()
    data.update(changes)
    return Problem.from_dict(data)


def _weekdays(node: YNode) -> frozenset[Weekday] | Bad:
    try:
        if isinstance(node, YScalar) and not node.is_null:
            return parse_weekdays(node.text)
        if isinstance(node, YSeq):
            out: set[Weekday] = set()
            for item in node.items:
                if not isinstance(item, YScalar) or item.is_null:
                    return Bad(
                        "CAL_BAD_VALUE",
                        f"working_weekdays entry {describe(item)} is not "
                        f"a weekday; Monday to Friday is used",
                    )
                out.add(Weekday.parse(item.text))
            return frozenset(out)
        if isinstance(node, YScalar):
            return frozenset()
    except ValueError as exc:
        return Bad("CAL_BAD_VALUE", f"working_weekdays: {exc}; Monday to Friday is used")
    return Bad(
        "CAL_BAD_VALUE",
        f"working_weekdays is {describe(node)}; Monday to Friday is used",
    )


_HHMM = re.compile(r"(\d{1,2}):(\d{2})")


def _hhmm(node: YNode) -> dt.time | Bad:
    if isinstance(node, YScalar) and node.plain and node.tag == "tag:yaml.org,2002:int":
        return Bad(
            "CAL_BAD_VALUE",
            f"workday_start {node.text} was read by YAML as a number (unquoted time); "
            f"09:00 is used",
        )
    if isinstance(node, YScalar):
        match = _HHMM.fullmatch(node.text.strip())
        if match is not None and int(match.group(1)) <= 23 and int(match.group(2)) <= 59:
            return dt.time(int(match.group(1)), int(match.group(2)))
    return Bad(
        "CAL_BAD_VALUE", f"workday_start {describe(node)} is not a time HH:MM; 09:00 is used"
    )


def _cycle_path(start: str, succs: dict[str, list[str]], ends: set[str]) -> list[str]:
    """A loop through ``start``: ``start -> ... -> e -> start`` with ``e`` in ``ends``."""
    previous: dict[str, str | None] = {start: None}
    queue = [start]
    found: str | None = start if start in ends else None
    i = 0
    while found is None and i < len(queue):
        node = queue[i]
        i += 1
        for nxt in sorted(succs.get(node, [])):
            if nxt in previous:
                continue
            previous[nxt] = node
            if nxt in ends:
                found = nxt
                break
            queue.append(nxt)
    path: list[str] = []
    cur: str | None = found
    while cur is not None:
        path.append(cur)
        cur = previous[cur]
    path.reverse()
    path.append(start)
    return path


def _duration_minutes(rec: _WbsRec, mpd: int, capacity: Fraction) -> int:
    if rec.sizing is None:
        return 0
    qty = rec.sizing.qty
    if rec.sizing_mode is SizingMode.DURATION:
        return max(0, qty.to_minutes(mpd))
    factor = 60 if qty.unit is TimeUnit.HOURS else mpd
    effort = Fraction(qty.value) * factor
    if capacity <= 0 or effort <= 0:
        return 0
    return math.ceil(effort / capacity)


def _longest_path(
    durations: dict[str, int], deps: list[_DepRef], mpd: int
) -> tuple[dict[str, int], dict[str, _DepRef]]:
    """Upper bound of every node's finish (working minutes) and the binding predecessor.

    For every dependency type, ``start(succ) <= finish(pred) + max(lag, 0)``.
    """
    incoming: dict[str, list[_DepRef]] = {}
    outgoing: dict[str, list[str]] = {}
    nodes = set(durations)
    for d in deps:
        incoming.setdefault(d.succ, []).append(d)
        outgoing.setdefault(d.pred, []).append(d.succ)
        nodes.add(d.pred)
        nodes.add(d.succ)
    indegree = {n: len(incoming.get(n, [])) for n in nodes}
    ready = sorted(n for n in nodes if indegree[n] == 0)
    finish: dict[str, int] = {}
    via: dict[str, _DepRef] = {}
    while ready:
        node = ready.pop()
        start = 0
        for d in incoming.get(node, []):
            candidate = finish.get(d.pred, 0) + max(0, d.lag.to_minutes(mpd))
            if candidate > start:
                start = candidate
                via[node] = d
        finish[node] = start + durations.get(node, 0)
        for nxt in outgoing.get(node, []):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
    return finish, via
