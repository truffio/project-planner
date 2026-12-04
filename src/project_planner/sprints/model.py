"""Result types of the sprint layer: what :func:`~project_planner.sprints.plan_sprints` returns.

Everything is a frozen dataclass or a ``str``-valued enum. Quantities of work and
capacity are ``Decimal`` person-days (exact whenever the value is a terminating
decimal; the calculation itself runs on exact fractions). Dates are ``datetime``
values on the engine's display conventions (a sprint starts at ``workday_start``
of its first working day and finishes at the end of its last working day).

The snapshot builder maps these types onto the viewer contract
(``contract/snapshot.schema.json``: ``sprints``, ``bars`` and track rows):

=========================  =============================================
Contract                   Here
=========================  =============================================
``Sprints.series[]``       :class:`SeriesResult`
``SprintSeries.tracks[]``  :class:`TrackResult`
``SprintSeries.sprints[]`` :class:`SprintResult` (also one ``Bar`` each)
``Sprint.cards[]``         :class:`SprintCard`
``Sprints.backlog[]``      :class:`BacklogItemResult`
``Flag``                   :class:`Flag` (same code / severity / label / text)
``SprintState``            :class:`SprintState`
=========================  =============================================
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import Project
from project_planner.engine.results import ScheduleResult
from project_planner.planfiles.model import Problem, TrackMember

__all__ = [
    "Flag",
    "FlagCode",
    "FlagSeverity",
    "GeneratedNode",
    "GeneratedRole",
    "PlacementKind",
    "BacklogItemResult",
    "SeriesResult",
    "SprintCard",
    "SprintPlan",
    "SprintResult",
    "SprintState",
    "TrackResult",
]


class SprintState(StrEnum):
    """Load of a sprint against its capacity (contract ``SprintState``)."""

    ROOM = "room"
    """Load below capacity."""
    FULL = "full"
    """Load equal to capacity."""
    OVER = "over"
    """Load above capacity (flagged ``over_capacity``)."""
    NO_CAPACITY = "no_capacity"
    """The track has no people: the sprint has no capacity at all."""


class PlacementKind(StrEnum):
    """How a backlog item got into a sprint (contract ``BacklogItem.placement``)."""

    EXPLICIT = "explicit"
    """Placed in the files (``placements``); it stays there (D33)."""
    FORECAST = "forecast"
    """Placed by the forecast."""
    NONE = "none"
    """Not in any sprint: a parent item, an unestimated item that is not placed, an item
    placed twice, or an item whose track has no capacity."""


class FlagCode(StrEnum):
    """Flag codes used by the sprint layer (a subset of the contract ``FlagCode``)."""

    MISSING_ESTIMATE = "missing_estimate"
    NO_TEAM = "no_team"
    OVER_CAPACITY = "over_capacity"
    INCOMPLETE = "incomplete"
    FORECAST = "forecast"


class FlagSeverity(StrEnum):
    """Contract ``Flag.severity``."""

    GAP = "gap"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class Flag:
    """A status flag with its explanation (contract ``Flag``).

    Attributes:
        code: :class:`FlagCode`.
        severity: :class:`FlagSeverity`.
        label: Short label for a status column (``"A3 over"``, ``"estimate"``).
        text: Plain-language explanation.
    """

    code: FlagCode
    severity: FlagSeverity
    label: str
    text: str


@dataclass(frozen=True, slots=True)
class SprintCard:
    """One backlog item in a sprint.

    Attributes:
        item_id: Backlog item ID.
        forecast: ``True`` when placed by the forecast, ``False`` when placed in the files.
        estimate_days: Its estimate in person-days, or ``None`` (an unestimated item
            placed in the files: shown, flagged, not counted in the load).
    """

    item_id: str
    forecast: bool
    estimate_days: Decimal | None


@dataclass(frozen=True, slots=True)
class SprintResult:
    """One sprint of one track.

    Attributes:
        id: Sprint ID (``"A3"``), also the ID of its engine task.
        series_id: Its series.
        track_id: Its track (the parent of its engine task).
        index: 1-based position in its track.
        start: First working instant, or ``None`` when the series has no dates
            (its predecessors cannot be scheduled).
        finish: End of its last working period, or ``None``.
        start_minutes: Engine axis minute of ``start``, or ``None``.
        finish_minutes: Engine axis minute of ``finish``, or ``None``.
        working_days: Working days inside the sprint's calendar weeks (a holiday
            removes one). Without dates: the working weekdays of
            ``sprint_length`` weeks, holidays ignored.
        capacity: Person-days: sum over members of ``working_days * percent / 100``,
            times the focus factor. ``None`` when the track has no people.
        load: Sum of the estimates of the items in the sprint, person-days.
        room: ``capacity - load`` (negative when over), or ``None`` without capacity.
        state: :class:`SprintState`.
        forecast: ``True`` when the sprint holds no explicit placement (it is
            filled by the forecast, or empty).
        cards: Items in the sprint: explicit placements in written order, then
            forecast placements in backlog order.
        flags: ``over_capacity`` when over.
    """

    id: str
    series_id: str
    track_id: str
    index: int
    start: dt.datetime | None
    finish: dt.datetime | None
    start_minutes: int | None
    finish_minutes: int | None
    working_days: Decimal
    capacity: Decimal | None
    load: Decimal
    room: Decimal | None
    state: SprintState
    forecast: bool
    cards: tuple[SprintCard, ...] = ()
    flags: tuple[Flag, ...] = ()


@dataclass(frozen=True, slots=True)
class TrackResult:
    """One track of a series.

    Attributes:
        id: Track ID (an engine group node).
        name: Display name.
        series_id: Its series.
        members: The team as used for capacity and loading (entries that could not
            be used are left out and reported as problems).
        team_fte: Sum of the members' percentages / 100.
        capacity_per_sprint: Capacity of a sprint without holidays (working weekdays
            of ``sprint_length`` weeks), person-days; ``None`` without people.
        sprints_needed: Number of sprints of this track: the last sprint holding
            an explicit or forecast placement (0 when the track has no work).
        finish: Finish of its last sprint, or ``None`` (no sprint, or no dates).
        sprint_ids: IDs of its sprints in time order.
        flags: ``no_team`` without people; one ``over_capacity`` per sprint over
            capacity.
    """

    id: str
    name: str
    series_id: str
    members: tuple[TrackMember, ...]
    team_fte: Decimal
    capacity_per_sprint: Decimal | None
    sprints_needed: int
    finish: dt.datetime | None
    sprint_ids: tuple[str, ...] = ()
    flags: tuple[Flag, ...] = ()


@dataclass(frozen=True, slots=True)
class SeriesResult:
    """One sprint series.

    Attributes:
        id: Series ID (an engine group node).
        name: Display name.
        sprint_length_weeks: Calendar weeks per sprint.
        focus_factor: As written, or ``None`` (no reduction).
        start_node_id: Engine milestone at the series start (carries the series'
            ``after`` dependencies; ``SS``/``SF`` dependants of the series hang on it).
        end_node_id: Engine milestone at the series end (``FS``/``FF`` dependants of
            the series hang on it).
        start: Start of the series (the first sprints of all tracks), or ``None``.
        finish: End of development: end of the last sprint of any track (equal to
            ``start`` when no track has a sprint), or ``None``.
        start_minutes: Engine axis minute of ``start``, or ``None``.
        finish_minutes: Engine axis minute of ``finish``, or ``None``.
        finish_forecast: ``True`` when the finish depends on forecast placements.
        backlog_days: Estimated work of the items of this series (placed or not),
            person-days. Unestimated items are not counted.
        explicit_days: Estimated work placed in the files (items placed twice excluded).
        forecast_days: Estimated work placed by the forecast.
        unplaced_days: ``backlog_days - explicit_days``: the board's backlog column.
        not_planned_days: Estimated work neither placed nor forecast (items placed
            twice; items whose tracks have no people).
        unestimated: Number of smallest items of this series without an estimate.
        tracks: Tracks in written order.
        sprints: All sprints, by track then in time order.
        flags: ``incomplete`` when ``not_planned_days`` > 0.
    """

    id: str
    name: str
    sprint_length_weeks: int
    focus_factor: Decimal | None
    start_node_id: str
    end_node_id: str
    start: dt.datetime | None
    finish: dt.datetime | None
    start_minutes: int | None
    finish_minutes: int | None
    finish_forecast: bool
    backlog_days: Decimal
    explicit_days: Decimal
    forecast_days: Decimal
    unplaced_days: Decimal
    not_planned_days: Decimal
    unestimated: int
    tracks: tuple[TrackResult, ...] = ()
    sprints: tuple[SprintResult, ...] = ()
    flags: tuple[Flag, ...] = ()


@dataclass(frozen=True, slots=True)
class BacklogItemResult:
    """Sprint-layer view of one backlog item.

    Attributes:
        id: Item ID.
        series_id: Series it belongs to: the series of its explicit placement, else
            of its (inherited) track, else the first series; ``None`` without series.
        track_id: Track of its sprint, else its (inherited) track if known, else ``None``.
        is_leaf: ``True`` for a smallest item (no sub-items): only these carry estimates.
        estimate_days: Its estimate in person-days (hours divided by the calendar's
            hours per day), or ``None`` (parent item, or no estimate).
        total_days: Sum of the estimates of its smallest items, counted once (equals
            ``estimate_days`` for an estimated leaf; 0 for an unestimated leaf).
        placement: :class:`PlacementKind`.
        sprint_id: Its sprint, or ``None``.
        flags: ``missing_estimate`` on an unestimated smallest item; ``no_team`` when
            its track has no people so it cannot be forecast; ``incomplete`` when the
            forecast stopped before reaching it.
    """

    id: str
    series_id: str | None
    track_id: str | None
    is_leaf: bool
    estimate_days: Decimal | None
    total_days: Decimal
    placement: PlacementKind
    sprint_id: str | None
    flags: tuple[Flag, ...] = ()


class GeneratedRole(StrEnum):
    """Why the sprint layer added a node to the engine project."""

    SPRINT = "sprint"
    """A sprint: a duration task under its track group, the track's team assigned."""
    SERIES_START = "series_start"
    """Milestone at the series start, under the series group."""
    SERIES_END = "series_end"
    """Milestone at the series end, under the series group."""
    ANCHOR = "anchor"
    """Top-level milestone at the project start, only for a series with a fixed
    ``start`` date (the start milestone follows it with a lag). Not a WBS line."""
    GROUP = "group"
    """A series or track group node missing from the loaded project, added back."""


@dataclass(frozen=True, slots=True)
class GeneratedNode:
    """A node of :attr:`SprintPlan.project` that is not written in the plan files.

    Attributes:
        id: Node ID. Sprints use their sprint ID (``"A3"``); the other roles use a
            ``#``, which plan IDs cannot contain: ``"DEV#start"``, ``"DEV#end"``,
            ``"DEV#anchor"``.
        role: :class:`GeneratedRole`.
        series_id: The series it belongs to.
    """

    id: str
    role: GeneratedRole
    series_id: str


@dataclass(frozen=True, slots=True)
class SprintPlan:
    """Everything the sprint layer computes for a plan.

    Attributes:
        project: The loaded engine project expanded with the sprint series: sprint
            tasks, series start/end milestones, the series dependencies rewired onto
            them (keeping their IDs ``"<pred>-><succ>"``), and the internal chains.
            Schedule this project to get every date (or use :attr:`schedule`).
        schedule: The engine schedule of :attr:`project` (dependency-only, default
            or given config). Sprint dates in the results are taken from it.
        series: One result per series, in file order.
        backlog: Backlog item ID -> result, in backlog order.
        generated: Node ID -> :class:`GeneratedNode` for every node added to the
            loaded project.
        rewired: Dependency ID -> ``(pred_id, succ_id)`` as written (a series at one
            end), for every series dependency used in :attr:`project`.
        problems: Problems found by the sprint layer (placements, team entries,
            dependency loops through a series), not already reported by the loader.
        schedules_run: Number of engine schedules computed (including the final one),
            for diagnostics and performance tests.
    """

    project: Project
    schedule: ScheduleResult
    series: tuple[SeriesResult, ...] = ()
    backlog: Mapping[str, BacklogItemResult] = field(default_factory=ReadOnlyMap)
    generated: Mapping[str, GeneratedNode] = field(default_factory=ReadOnlyMap)
    rewired: Mapping[str, tuple[str, str]] = field(default_factory=ReadOnlyMap)
    problems: tuple[Problem, ...] = ()
    schedules_run: int = 0

    def series_result(self, series_id: str) -> SeriesResult:
        """The result of one series. Raises ``KeyError`` if unknown."""
        for s in self.series:
            if s.id == series_id:
                return s
        raise KeyError(series_id)

    def sprint(self, sprint_id: str) -> SprintResult:
        """One sprint by ID. Raises ``KeyError`` if unknown."""
        for s in self.series:
            for sp in s.sprints:
                if sp.id == sprint_id:
                    return sp
        raise KeyError(sprint_id)

    def track(self, track_id: str) -> TrackResult:
        """One track by ID. Raises ``KeyError`` if unknown."""
        for s in self.series:
            for t in s.tracks:
                if t.id == track_id:
                    return t
        raise KeyError(track_id)
