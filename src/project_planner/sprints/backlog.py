"""Backlog analysis: smallest items, estimates, where each item may go, explicit placements.

Pure functions of a :class:`~project_planner.planfiles.model.LoadedPlan`; no dates.

* A **smallest item** (leaf) is a backlog item without sub-items. Only leaves carry
  estimates; totals of epics and features are sums of their leaves, counted once.
* An estimate in hours is converted with the calendar's ``hours_per_day``.
* The **series and tracks** an item may be forecast into: its own ``track`` or the
  nearest ancestor's, if that track exists; otherwise every track of the first
  series (reference §9).
* **Explicit placements** are checked here: an unknown sprint or item, a placement of
  an item that has sub-items, or a sprint number beyond the search limit is left out
  and reported; the same item twice in one sprint counts once (``DUPLICATE_ENTRY``);
  an item placed in two or more different sprints is reported once
  (``MULTIPLE_PLACEMENTS``, naming every sprint) and counted in none of them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from fractions import Fraction

from project_planner.engine.model import TimeQty, TimeUnit
from project_planner.planfiles.model import (
    BacklogItem,
    Fallback,
    LoadedPlan,
    Placement,
    Problem,
    ProblemCode,
    SourceLocation,
    SprintSeries,
    Track,
)
from project_planner.sprints.forecast import DEFAULT_MAX_SPRINTS

__all__ = [
    "BacklogAnalysis",
    "SprintKey",
    "analyse_backlog",
    "estimate_days",
    "parse_sprint_id",
]

SprintKey = tuple[str, int]
"""``(track_id, index)`` of a sprint (track IDs are unique across the folder)."""


def estimate_days(estimate: TimeQty, hours_per_day: Fraction) -> Fraction:
    """An estimate in person-days: days as written, hours divided by ``hours_per_day``."""
    value = Fraction(estimate.value)
    if estimate.unit is TimeUnit.HOURS:
        return value / hours_per_day
    return value


def parse_sprint_id(series: SprintSeries, sprint_id: str) -> SprintKey | None:
    """``(track_id, index)`` of a sprint ID of ``series`` (``"A12"`` -> ``("A", 12)``).

    The sprint ID is a track ID of the series followed by a number >= 1 written
    without leading zeros. When two track IDs could match (``A`` and ``A1`` for
    ``"A12"``), the longer track ID wins. ``None`` when nothing matches.
    """
    best: SprintKey | None = None
    for track in series.tracks:
        if not sprint_id.startswith(track.id):
            continue
        rest = sprint_id[len(track.id) :]
        if not rest.isascii() or not rest.isdigit() or rest.startswith("0"):
            continue
        if best is None or len(track.id) > len(best[0]):
            best = (track.id, int(rest))
    return best


@dataclass(slots=True)
class BacklogAnalysis:
    """What the forecast and the results need to know about the backlog.

    Attributes:
        items: Backlog items in backlog order.
        leaves: IDs of the smallest items.
        estimates: Leaf ID -> estimate in person-days (estimated leaves only).
        totals: Item ID -> sum of the estimates of its leaves (every item).
        target_series: Item ID -> series it is forecast into (``None``: no series).
        target_tracks: Item ID -> candidate tracks (``()`` without series).
        own_track: Item ID -> its inherited ``track`` if it names a known track.
        explicit: Item ID -> ``(series_id, sprint key)`` of its valid explicit placement.
        sprint_items: Sprint key -> item IDs explicitly placed there, in written order.
        conflicted: Item ID -> sprint IDs it is placed in (two or more): counted in none.
        problems: Problems found (placements), not already reported by the loader.
    """

    items: tuple[BacklogItem, ...]
    leaves: frozenset[str]
    estimates: dict[str, Fraction]
    totals: dict[str, Fraction]
    target_series: dict[str, str | None]
    target_tracks: dict[str, tuple[str, ...]]
    own_track: dict[str, str | None]
    explicit: dict[str, tuple[str, SprintKey]] = field(default_factory=dict)
    sprint_items: dict[SprintKey, list[str]] = field(default_factory=dict)
    conflicted: dict[str, tuple[str, ...]] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)

    def series_of(self, item_id: str) -> str | None:
        """Series an item belongs to: its explicit placement's, else its target series."""
        placed = self.explicit.get(item_id)
        if placed is not None:
            return placed[0]
        return self.target_series.get(item_id)


def already_reported(plan: LoadedPlan, code: str, item_id: str | None) -> bool:
    """Whether the loader already reported ``code`` for ``item_id``."""
    return any(p.code == code and p.item_id == item_id for p in plan.problems)


def _problem(
    location: SourceLocation,
    item_id: str | None,
    code: str,
    message: str,
    *,
    expected: str | None = None,
    fallback: Fallback | None = Fallback.LEFT_OUT,
    field: str | None = "placements",
) -> Problem:
    return Problem(
        file=location.file,
        line=location.line,
        item_id=item_id,
        field=field,
        code=code,
        message=message,
        expected=expected,
        fallback=fallback,
    )


def analyse_backlog(
    plan: LoadedPlan, hours_per_day: Fraction, *, max_sprints: int = DEFAULT_MAX_SPRINTS
) -> BacklogAnalysis:
    """Analyse the backlog and the explicit placements of ``plan`` (no dates needed)."""
    items = tuple(sorted(plan.backlog, key=lambda b: b.order))
    by_id = {b.id: b for b in items}
    parents = {b.parent_id for b in items if b.parent_id is not None}
    leaves = frozenset(b.id for b in items if b.id not in parents)

    estimates: dict[str, Fraction] = {}
    for b in items:
        if b.id in leaves and b.estimate is not None:
            estimates[b.id] = estimate_days(b.estimate, hours_per_day)

    totals: dict[str, Fraction] = {b.id: Fraction(0) for b in items}
    for leaf_id, est in estimates.items():
        seen: set[str] = set()
        current: str | None = leaf_id
        while current is not None and current in by_id and current not in seen:
            seen.add(current)
            totals[current] += est
            current = by_id[current].parent_id

    series_list = plan.sprint_series
    track_series: dict[str, str] = {}
    for s in series_list:
        for t in s.tracks:
            track_series.setdefault(t.id, s.id)
    first = series_list[0] if series_list else None

    own_track: dict[str, str | None] = {}
    target_series: dict[str, str | None] = {}
    target_tracks: dict[str, tuple[str, ...]] = {}
    for b in items:  # backlog order: a parent comes before its sub-items
        written = b.track_id if b.track_id in track_series else None
        inherited = written
        if inherited is None and b.parent_id is not None:
            inherited = own_track.get(b.parent_id)
        own_track[b.id] = inherited
        if inherited is not None:
            target_series[b.id] = track_series[inherited]
            target_tracks[b.id] = (inherited,)
        elif first is not None:
            target_series[b.id] = first.id
            target_tracks[b.id] = tuple(t.id for t in first.tracks)
        else:
            target_series[b.id] = None
            target_tracks[b.id] = ()

    analysis = BacklogAnalysis(
        items=items,
        leaves=leaves,
        estimates=estimates,
        totals=totals,
        target_series=target_series,
        target_tracks=target_tracks,
        own_track=own_track,
    )
    _placements(plan, analysis, by_id, max_sprints)
    return analysis


def _placements(
    plan: LoadedPlan,
    analysis: BacklogAnalysis,
    by_id: dict[str, BacklogItem],
    max_sprints: int,
) -> None:
    problems: list[Problem] = []
    # item -> list of (series_id, key, sprint_id, placement) in written order, distinct sprints
    found: dict[str, list[tuple[str, SprintKey, str, Placement]]] = {}

    for series in plan.sprint_series:
        for p in _placements_of(series):
            item = by_id.get(p.item_id)
            key = parse_sprint_id(series, p.sprint_id)
            if key is None:
                problems.append(
                    _problem(
                        p.location,
                        series.id,
                        ProblemCode.UNKNOWN_REF,
                        f"sprint {p.sprint_id!r} is not a sprint of series {series.id} "
                        f"(tracks: {', '.join(t.id for t in series.tracks) or 'none'})",
                        expected="a track ID followed by a sprint number, e.g. 'A1'",
                    )
                )
                continue
            if key[1] > max_sprints:
                problems.append(
                    _problem(
                        p.location,
                        p.item_id,
                        ProblemCode.OUT_OF_RANGE,
                        f"sprint {p.sprint_id} is beyond the {max_sprints} sprints a track "
                        f"may have; the placement of {p.item_id} is not used",
                        expected=f"a sprint number up to {max_sprints}",
                    )
                )
                continue
            if item is None:
                problems.append(
                    _problem(
                        p.location,
                        p.item_id,
                        ProblemCode.UNKNOWN_REF,
                        f"{p.item_id!r} placed in {p.sprint_id} is not a backlog item",
                        expected="the ID of a backlog item without sub-items",
                    )
                )
                continue
            if item.id not in analysis.leaves:
                problems.append(
                    _problem(
                        p.location,
                        p.item_id,
                        ProblemCode.WRONG_REF_KIND,
                        f"{p.item_id} placed in {p.sprint_id} has sub-items; only items "
                        f"without sub-items are placed (its sub-items are forecast instead)",
                        expected="the ID of a backlog item without sub-items",
                    )
                )
                continue
            entries = found.setdefault(item.id, [])
            if any(e[1] == key for e in entries):
                problems.append(
                    _problem(
                        p.location,
                        p.item_id,
                        ProblemCode.DUPLICATE_ENTRY,
                        f"{p.item_id} is placed in {p.sprint_id} more than once; it counts once",
                    )
                )
                continue
            entries.append((series.id, key, p.sprint_id, p))

    for item_id, entries in found.items():
        if len(entries) == 1:
            series_id, key, _, _ = entries[0]
            analysis.explicit[item_id] = (series_id, key)
            analysis.sprint_items.setdefault(key, []).append(item_id)
            continue
        sprint_ids = tuple(e[2] for e in entries)
        analysis.conflicted[item_id] = sprint_ids
        last = entries[-1][3]
        names = ", ".join(sprint_ids[:-1]) + " and " + sprint_ids[-1]
        problems.append(
            _problem(
                last.location,
                item_id,
                ProblemCode.MULTIPLE_PLACEMENTS,
                f"{item_id} is placed in {names}; it is counted in none of them until "
                f"it is placed in one sprint only",
                expected="each backlog item in one sprint at most",
            )
        )

    # ``found`` is in the order of each item's first placement, so every sprint's
    # list is in written order.
    analysis.problems = [p for p in problems if not already_reported(plan, p.code, p.item_id)]


def _placements_of(series: SprintSeries) -> Iterable[Placement]:
    return series.placements


def track_of(series: SprintSeries, track_id: str) -> Track | None:
    """The track of ``series`` with this ID, or ``None``."""
    for t in series.tracks:
        if t.id == track_id:
            return t
    return None
