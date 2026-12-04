"""The snapshot's day axis: whole weeks around the plan, shared by every daily series.

``calendar.start`` is the Monday of the week holding the earliest date of the plan
(project start or first scheduled start), ``calendar.end`` the Sunday of the week
holding the latest scheduled finish. Daily arrays have one entry per date of the
axis; non-working dates are ``null`` there and listed as shading spans.

A plan whose dates run over more than :data:`MAX_AXIS_DAYS` (only possible with
absurd sizes or lags, which the loader bounds at 1000 years) gets an axis cut at
that length: rows keep their real dates, the daily series stop at the cut.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from project_planner.analysis.numbers import fmt_date
from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.model import Calendar, ExceptionKind

__all__ = ["MAX_AXIS_DAYS", "DayAxis", "day_axis", "non_working_spans"]

MAX_AXIS_DAYS = 366 * 40
"""Longest day axis sent (about 40 years); longer plans are cut (see module docstring)."""

_ONE = dt.timedelta(days=1)


@dataclass(frozen=True, slots=True)
class DayAxis:
    """Dates ``start`` .. ``end`` inclusive and which of them are working days.

    Attributes:
        start: First date (a Monday unless clamped at ``date.min``).
        end: Last date (a Sunday unless clamped at ``date.max`` or cut).
        working: One flag per date, ``True`` for a working date.
    """

    start: dt.date
    end: dt.date
    working: tuple[bool, ...]

    def __len__(self) -> int:
        return len(self.working)

    def index(self, day: dt.date) -> int:
        """Position of ``day`` (may be outside ``0 .. len - 1``)."""
        return (day - self.start).days


def _monday(day: dt.date) -> dt.date:
    back = day.weekday()
    return day - dt.timedelta(days=back) if day.toordinal() - back >= 1 else dt.date.min


def _sunday(day: dt.date) -> dt.date:
    ahead = 6 - day.weekday()
    if day.toordinal() + ahead > dt.date.max.toordinal():
        return dt.date.max
    return day + dt.timedelta(days=ahead)


def day_axis(axis: WorkingAxis, first: dt.date, last: dt.date) -> DayAxis:
    """Whole weeks from the week of ``first`` to the week of ``last`` (cut if too long)."""
    if last < first:
        last = first
    start = _monday(first)
    end = _sunday(last)
    if (end - start).days + 1 > MAX_AXIS_DAYS:
        end = start + dt.timedelta(days=MAX_AXIS_DAYS - 1)
    n = (end - start).days + 1
    working: list[bool] = []
    day = start
    for i in range(n):
        working.append(axis.is_working_day(day))
        if i < n - 1:
            day += _ONE
    return DayAxis(start=start, end=end, working=tuple(working))


def _kind(calendar: Calendar, day: dt.date) -> tuple[str, str]:
    for e in calendar.exceptions:
        if e.date == day and e.kind is ExceptionKind.NONWORKING:
            return "nonworking", e.name
    for h in calendar.holidays:
        if h.date == day:
            return "holiday", h.name
    return "weekend", ""


def non_working_spans(calendar: Calendar, days: DayAxis) -> list[dict[str, str]]:
    """Non-working dates of the axis merged into ``NonWorkingSpan`` dicts.

    Consecutive dates of the same kind (and, for holidays and exceptions, the same
    name) form one span. Working exceptions are simply working dates.
    """
    special = {h.date for h in calendar.holidays} | {e.date for e in calendar.exceptions}
    spans: list[dict[str, str]] = []
    run: tuple[dt.date, dt.date, str, str] | None = None
    day = days.start
    for i, working in enumerate(days.working):
        if i:
            day += _ONE
        if working:
            if run is not None:
                spans.append(_span(run))
                run = None
            continue
        kind, name = _kind(calendar, day) if day in special else ("weekend", "")
        if run is not None and run[2] == kind and run[3] == name:
            run = (run[0], day, kind, name)
        else:
            if run is not None:
                spans.append(_span(run))
            run = (day, day, kind, name)
    if run is not None:
        spans.append(_span(run))
    return spans


def _span(run: tuple[dt.date, dt.date, str, str]) -> dict[str, str]:
    out = {"start": fmt_date(run[0]), "end": fmt_date(run[1]), "kind": run[2]}
    if run[2] != "weekend" and run[3]:
        out["name"] = run[3]
    return out
