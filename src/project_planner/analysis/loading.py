"""Daily loading per person, overload spans and team loading in FTE (§7.7, D37, D42).

Inputs are the engine's load segments (maximal spans of constant summed percent on
one person, axis minutes, never capped) and scheduled task intervals. Everything is
spread over the :class:`~project_planner.analysis.axis.DayAxis`:

* ``avg[i]`` of a person: assigned person-minutes on that date / working minutes of
  a day x 100, i.e. the day's average loading in percent (assigned work that day in
  person-days x 100). Two overlapping tasks at 80 % and 50 % give 130, never capped.
* ``peak[i]``: the highest instantaneous loading that day (equal to ``avg`` for
  whole-day work; higher for part-day work, so a brief overload is never averaged away).
* Team ``named[i]``: the sum of every person's ``avg[i]`` / 100, in FTE (two people at
  50 % count as one). Track members count during their sprints because the sprint
  layer assigns them to the sprint tasks.
* Team ``needs[i]``: unnamed staffing needs (count x percent / 100 FTE) of the
  scheduled tasks active that day, pro rata of the working time; never part of anyone's
  loading and never capacity (D42).

Non-working dates are ``None``: they offer no capacity and are never counted.
The viewer derives period summaries (average, peak, assigned work) from these values.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from project_planner.analysis.axis import DayAxis
from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.loading import LoadSegment

__all__ = [
    "Daily",
    "OverloadSpan",
    "daily_sum",
    "overload_spans",
    "person_daily",
    "spread",
]

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)

Daily = list[Decimal | None]
"""One value per axis date, ``None`` on non-working dates."""


def _blank(days: DayAxis) -> Daily:
    return [_ZERO if w else None for w in days.working]


def spread(
    intervals: Iterable[tuple[int, int, Decimal]],
    axis: WorkingAxis,
    days: DayAxis,
    *,
    peaks: Daily | None = None,
) -> Daily:
    """Spread weighted intervals over the axis dates.

    Args:
        intervals: ``(start, end, weight)`` in axis minutes; ``weight`` per full day
            (a percent, or an FTE). Empty intervals contribute nothing.
        axis: The engine's working axis of the schedule.
        days: The day axis.
        peaks: If given (same length as ``days``), receives the highest weight active
            on each date (``max``, not summed: pass segments that are already sums).

    Returns:
        Per date: sum over intervals of weight x (minutes on that date / minutes per day).
    """
    mpd = axis.minutes_per_day
    n = len(days)
    acc: list[Decimal | None] = _blank(days)
    for start, end, weight in intervals:
        t = start
        while t < end:
            idx = t // mpd
            piece_end = min(end, (idx + 1) * mpd)
            pos = days.index(axis.working_date(idx))
            if pos >= n:
                break
            if pos >= 0:
                value = acc[pos]
                if value is not None:
                    acc[pos] = value + Decimal(piece_end - t) * weight
                    if peaks is not None:
                        old = peaks[pos]
                        if old is not None and weight > old:
                            peaks[pos] = weight
            t = piece_end
    md = Decimal(mpd)
    return [None if v is None else v / md for v in acc]


def person_daily(
    segments: Sequence[LoadSegment], axis: WorkingAxis, days: DayAxis
) -> tuple[Daily, Daily]:
    """``(avg, peak)`` daily loading in percent of one person."""
    peaks = _blank(days)
    avg = spread(((s.start, s.end, s.percent) for s in segments), axis, days, peaks=peaks)
    return avg, peaks


def daily_sum(series: Iterable[Daily], days: DayAxis, scale: Decimal = Decimal(1)) -> Daily:
    """Date-wise sum of several daily series, each value multiplied by ``scale``."""
    out = _blank(days)
    for s in series:
        for i, v in enumerate(s):
            if v is not None:
                cur = out[i]
                if cur is not None:
                    out[i] = cur + v * scale
    return out


@dataclass(frozen=True, slots=True)
class OverloadSpan:
    """A maximal span above 100 % on one person.

    Attributes:
        start: First axis minute above 100 %.
        end: Axis minute where it ends.
        peak: Highest summed percent in the span.
        task_ids: Tasks active in any part of the span (sorted, each once).
    """

    start: int
    end: int
    peak: Decimal
    task_ids: tuple[str, ...]


def overload_spans(segments: Sequence[LoadSegment]) -> list[OverloadSpan]:
    """Join touching overloaded segments (``> 100 %``) into maximal spans."""
    out: list[OverloadSpan] = []
    cur: tuple[int, int, Decimal, set[str]] | None = None
    for seg in sorted(segments, key=lambda s: s.start):
        if seg.percent <= _HUNDRED:
            if cur is not None:
                out.append(OverloadSpan(cur[0], cur[1], cur[2], tuple(sorted(cur[3]))))
                cur = None
            continue
        if cur is not None and cur[1] == seg.start:
            cur = (cur[0], seg.end, max(cur[2], seg.percent), cur[3] | set(seg.task_ids))
        else:
            if cur is not None:
                out.append(OverloadSpan(cur[0], cur[1], cur[2], tuple(sorted(cur[3]))))
            cur = (seg.start, seg.end, seg.percent, set(seg.task_ids))
    if cur is not None:
        out.append(OverloadSpan(cur[0], cur[1], cur[2], tuple(sorted(cur[3]))))
    return out
