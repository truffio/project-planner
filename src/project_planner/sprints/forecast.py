"""Forecast of the unplaced estimated backlog into sprints (D33): pure, exact arithmetic.

Rules (decided for v0.1; see the package docstring for the list given to the owner):

* Items are taken **in backlog order**. Each item may go to one or more candidate
  tracks (its own track, or every track of the first series when it has none).
* Each track is filled **next-fit**: a cursor walks forward through the track's
  sprints and never goes back, so on a track the forecast keeps backlog order
  (an item never lands in an earlier sprint than an item before it).
* Sprints that hold an **explicit placement are not topped up** by the forecast
  (they are the team's own plan); sprints with **no capacity** (no working day,
  or capacity 0) are skipped.
* An item **fits** a sprint when the sprint's forecast load plus the item's
  estimate is at most the sprint's capacity. An item that does not fit an
  **empty** sprint (it is larger than that sprint) is put there alone, never split;
  that sprint is then over capacity. So a forecast sprint is above capacity only
  when it holds a single item larger than the sprint.
* With several candidate tracks, the item goes to the track where it lands in the
  earliest sprint; ties go to the track written first.
* A track without capacity (no people) is never a candidate. An item without any
  candidate is not forecast. The search stops after ``max_sprints`` sprints per
  track; an item that would need more is not forecast either (reported by the caller).

Everything here works on :class:`fractions.Fraction` so comparisons with capacity
are exact (hours estimates and calendars of 7.5 h give non-terminating decimals).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

__all__ = ["DEFAULT_MAX_SPRINTS", "ForecastItem", "ForecastResult", "forecast"]

DEFAULT_MAX_SPRINTS = 1000
"""Safety limit on the number of sprints searched per track."""

CapacityFn = Callable[[str, int], Fraction]
"""``capacity(track_id, index)``: capacity of sprint ``index`` (1-based) of a track."""
ExplicitFn = Callable[[str, int], bool]
"""``explicit(track_id, index)``: whether the sprint holds an explicit placement."""


@dataclass(frozen=True, slots=True)
class ForecastItem:
    """One estimated, unplaced item to forecast.

    Attributes:
        id: Item ID.
        estimate: Person-days, ``>= 0``.
        tracks: Candidate tracks, in preference order for ties.
    """

    id: str
    estimate: Fraction
    tracks: tuple[str, ...]


@dataclass(slots=True)
class ForecastResult:
    """Where each item went.

    Attributes:
        placed: Item ID -> ``(track_id, index)``, in backlog order.
        loads: ``(track_id, index)`` -> forecast load of that sprint.
        not_forecast: IDs of items that could not be forecast, in backlog order
            (no candidate track with capacity, or beyond ``max_sprints``).
        last_index: Track ID -> highest sprint index holding a forecast item.
    """

    placed: dict[str, tuple[str, int]] = field(default_factory=dict)
    loads: dict[tuple[str, int], Fraction] = field(default_factory=dict)
    not_forecast: list[str] = field(default_factory=list)
    last_index: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class _Cursor:
    index: int = 1
    load: Fraction = Fraction(0)
    count: int = 0


def forecast(
    items: Sequence[ForecastItem],
    *,
    capacity: CapacityFn,
    explicit: ExplicitFn,
    usable_tracks: frozenset[str],
    max_sprints: int = DEFAULT_MAX_SPRINTS,
) -> ForecastResult:
    """Forecast ``items`` (already in backlog order) into the tracks' sprints.

    Args:
        items: Items to forecast, in backlog order.
        capacity: Capacity of a sprint (only called for usable tracks).
        explicit: Whether a sprint holds an explicit placement (skipped).
        usable_tracks: Tracks that have capacity (people). Other candidates are ignored.
        max_sprints: Highest sprint index searched per track.

    Returns:
        A :class:`ForecastResult`. Terminates: each cursor only moves forward and
        never beyond ``max_sprints``.
    """
    cursors: dict[str, _Cursor] = {}
    result = ForecastResult()

    def landing(track: str, estimate: Fraction) -> _Cursor | None:
        cur = cursors.setdefault(track, _Cursor())
        index, load, count = cur.index, cur.load, cur.count
        while index <= max_sprints:
            if explicit(track, index):
                index, load, count = index + 1, Fraction(0), 0
                continue
            cap = capacity(track, index)
            if cap <= 0:
                index, load, count = index + 1, Fraction(0), 0
                continue
            if count == 0 or load + estimate <= cap:
                return _Cursor(index, load, count)
            index, load, count = index + 1, Fraction(0), 0
        return None

    for item in items:
        best: tuple[int, int, str, _Cursor] | None = None
        for order, track in enumerate(item.tracks):
            if track not in usable_tracks:
                continue
            land = landing(track, item.estimate)
            if land is None:
                continue
            key = (land.index, order)
            if best is None or key < best[:2]:
                best = (land.index, order, track, land)
        if best is None:
            result.not_forecast.append(item.id)
            continue
        _, _, track, land = best
        cursors[track] = _Cursor(land.index, land.load + item.estimate, land.count + 1)
        result.placed[item.id] = (track, land.index)
        key2 = (track, land.index)
        result.loads[key2] = result.loads.get(key2, Fraction(0)) + item.estimate
        result.last_index[track] = max(result.last_index.get(track, 0), land.index)
    return result
