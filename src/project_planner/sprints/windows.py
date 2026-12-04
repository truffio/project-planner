"""Sprint windows and capacity on the project calendar.

A series starts at an engine axis minute ``m0`` (the first working instant its
predecessors allow, its fixed ``start``, or the project start). Sprint *n* of every
track covers the calendar interval

    [start + (n - 1) * L weeks, start + n * L weeks)

where ``start`` is the datetime of ``m0`` (``workday_start`` of a working day when
``m0`` is on a day boundary) and ``L`` the sprint length. Its working time is the
working minutes of that interval on the engine axis, so sprints follow each other
without gaps in working time and a holiday inside a sprint removes one working day
(D32). Because consecutive windows share their boundary, the sum of the durations
of sprints 1..n-1 is exactly the axis distance from ``m0`` to the start of sprint
*n*: chaining the sprint tasks finish-to-start in the engine reproduces the windows.

Without a start minute (the series' predecessors cannot be scheduled) a sprint has
the nominal working time of ``L`` weeks: the working weekdays times ``L``, holidays
ignored.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from fractions import Fraction

from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.model import Calendar

__all__ = ["SprintClock", "capacity", "nominal_working_days"]


def nominal_working_days(calendar: Calendar, weeks: int) -> int:
    """Working days of ``weeks`` calendar weeks by weekday pattern (no holidays)."""
    return len(calendar.working_weekdays) * weeks


def capacity(
    working_days: Fraction, percents: Iterable[Fraction], focus_factor: Fraction
) -> Fraction:
    """``sum(working_days * percent / 100) * focus_factor``, person-days."""
    return sum((working_days * p / 100 for p in percents), Fraction(0)) * focus_factor


class SprintClock:
    """Windows of the sprints of one series (shared by all its tracks).

    Args:
        axis: The project's working axis.
        calendar: The project calendar.
        weeks: Sprint length in calendar weeks (>= 1).
        start_minute: Axis minute of the series start, or ``None`` (no dates).
    """

    def __init__(
        self, axis: WorkingAxis, calendar: Calendar, weeks: int, start_minute: int | None
    ) -> None:
        self._axis = axis
        self._mpd = calendar.minutes_per_day
        self._weeks = weeks
        self._nominal_minutes = nominal_working_days(calendar, weeks) * self._mpd
        self.start_minute = start_minute
        self._start_dt: dt.datetime | None = (
            axis.to_datetime(start_minute, "start") if start_minute is not None else None
        )
        self._bounds: dict[int, int] = {}

    @property
    def has_dates(self) -> bool:
        """Whether the series has a start (and so sprint dates)."""
        return self._start_dt is not None

    def _boundary(self, k: int) -> int:
        """Axis minute of the start of sprint ``k + 1`` (``k`` sprints after the start)."""
        found = self._bounds.get(k)
        if found is None:
            assert self._start_dt is not None and self.start_minute is not None
            if k == 0:
                found = self.start_minute
            else:
                when = self._start_dt + dt.timedelta(weeks=self._weeks * k)
                found = self._axis.to_axis(when)
            self._bounds[k] = found
        return found

    def window(self, index: int) -> tuple[int, int] | None:
        """``(start, finish)`` axis minutes of sprint ``index`` (1-based), or ``None``."""
        if self._start_dt is None:
            return None
        return self._boundary(index - 1), self._boundary(index)

    def minutes(self, index: int) -> int:
        """Working minutes of sprint ``index`` (nominal without dates)."""
        w = self.window(index)
        if w is None:
            return self._nominal_minutes
        return w[1] - w[0]

    def working_days(self, index: int) -> Fraction:
        """Working days of sprint ``index`` (may be fractional when the series starts
        mid-day)."""
        return Fraction(self.minutes(index), self._mpd)
