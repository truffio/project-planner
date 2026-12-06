"""Unit tests of ``project_planner.analysis``: formatting, day axis, loading and FTE."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction

import pytest

from project_planner.analysis.axis import MAX_AXIS_DAYS, day_axis, non_working_spans
from project_planner.analysis.loading import (
    daily_sum,
    overload_spans,
    person_daily,
    spread,
)
from project_planner.analysis.numbers import dec, fmt_date, fmt_datetime
from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.loading import LoadSegment
from project_planner.engine.model import Calendar, CalendarException, ExceptionKind, Holiday

MON = dt.date(2026, 10, 5)
MPD = 480  # 8 h days


def _axis(**kw: object) -> WorkingAxis:
    return WorkingAxis(Calendar(**kw), MON)  # type: ignore[arg-type]


# --------------------------------------------------------------------- numbers


@pytest.mark.parametrize(
    ("value", "places", "text"),
    [
        (Decimal("5.000"), 2, "5"),
        (Decimal("26.50"), 2, "26.5"),
        (Decimal("66.6666"), 2, "66.67"),
        (Decimal("0.125"), 2, "0.12"),  # half to even
        (Decimal("0.135"), 2, "0.14"),
        (Decimal("-0.001"), 2, "0"),
        (Decimal("100"), 2, "100"),
        (Decimal("1E+3"), 2, "1000"),
        (Fraction(5, 220), 6, "0.022727"),
        (7, 2, "7"),
        (Decimal("12345678901234567890123.456"), 2, "12345678901234567890123.46"),
    ],
)
def test_dec(value: Decimal | Fraction | int, places: int, text: str) -> None:
    assert dec(value, places) == text


def test_dec_handles_very_large_values() -> None:
    """A huge rate (found by the corrupted-plan property test) still formats."""
    huge = Fraction(125 * 10**72) * 8
    assert dec(huge, 6) == str(10**75)
    assert dec(Decimal("1.25e73"), 2) == "125" + "0" * 71


def test_dates_formatting() -> None:
    assert fmt_date(dt.date(1, 2, 3)) == "0001-02-03"
    assert fmt_datetime(dt.datetime(2027, 4, 28, 16, 0)) == "2027-04-28T16:00"


# ------------------------------------------------------------------------ axis


def test_axis_whole_weeks_and_spans() -> None:
    cal = Calendar(
        holidays=(Holiday(dt.date(2026, 10, 8), "Feast"),),
        exceptions=(
            CalendarException(dt.date(2026, 10, 10), ExceptionKind.WORKING, "Sat shift"),
            CalendarException(dt.date(2026, 10, 14), ExceptionKind.NONWORKING, "Closed"),
        ),
    )
    axis = WorkingAxis(cal, dt.date(2026, 10, 7))
    days = day_axis(axis, dt.date(2026, 10, 7), dt.date(2026, 10, 14))
    assert (days.start, days.end) == (dt.date(2026, 10, 5), dt.date(2026, 10, 18))
    assert len(days) == 14
    spans = non_working_spans(cal, days)
    assert spans == [
        {"start": "2026-10-08", "end": "2026-10-08", "kind": "holiday", "name": "Feast"},
        {"start": "2026-10-11", "end": "2026-10-11", "kind": "weekend"},
        {"start": "2026-10-14", "end": "2026-10-14", "kind": "nonworking", "name": "Closed"},
        {"start": "2026-10-17", "end": "2026-10-18", "kind": "weekend"},
    ]


def test_axis_is_cut_and_clamped() -> None:
    axis = _axis()
    long = day_axis(axis, MON, dt.date(2400, 1, 1))
    assert len(long) == MAX_AXIS_DAYS
    end = day_axis(
        WorkingAxis(Calendar(), dt.date(9999, 12, 27)), dt.date(9999, 12, 27), dt.date.max
    )
    assert end.end == dt.date.max


# --------------------------------------------------------------------- loading


def test_person_daily_average_and_peak() -> None:
    axis = _axis()
    days = day_axis(axis, MON, MON)
    # Mon: 80% all day + 50% all day = 130; Tue: 100% for half a day only.
    segs = [
        LoadSegment("P", 0, MPD, Decimal(130), ("A", "B")),
        LoadSegment("P", MPD, MPD + 240, Decimal(100), ("C",)),
    ]
    avg, peak = person_daily(segs, axis, days)
    assert avg[:3] == [Decimal(130), Decimal(50), Decimal(0)]
    assert peak[:3] == [Decimal(130), Decimal(100), Decimal(0)]
    assert avg[5] is None and avg[6] is None  # weekend: no capacity


def test_spread_needs_fte_pro_rata() -> None:
    axis = _axis()
    days = day_axis(axis, MON, MON)
    fte = spread([(240, 240 + MPD, Decimal(2))], axis, days)
    assert fte[:3] == [Decimal(1), Decimal(1), Decimal(0)]


def test_daily_sum_fte() -> None:
    axis = _axis()
    days = day_axis(axis, MON, MON)
    a = spread([(0, 5 * MPD, Decimal(50))], axis, days)
    b = spread([(0, 5 * MPD, Decimal(50))], axis, days)
    named = daily_sum([a, b], days, Decimal("0.01"))
    assert named[:5] == [Decimal(1)] * 5
    assert named[5] is None


def test_holiday_counts_no_work() -> None:
    axis = WorkingAxis(Calendar(holidays=(Holiday(dt.date(2026, 10, 8), ""),)), MON)
    days = day_axis(axis, MON, dt.date(2026, 10, 12))
    avg, _ = person_daily([LoadSegment("P", 0, 5 * MPD, Decimal(100), ("T",))], axis, days)
    assert avg[3] is None  # Thu 8: holiday
    assert avg[4] == Decimal(100) and avg[7] == Decimal(100)  # Fri 9, Mon 12


def test_overload_spans_join_touching_segments() -> None:
    segs = [
        LoadSegment("P", 0, 100, Decimal(80), ("A",)),
        LoadSegment("P", 100, 200, Decimal(130), ("A", "B")),
        LoadSegment("P", 200, 300, Decimal(150), ("A", "B", "C")),
        LoadSegment("P", 300, 400, Decimal(80), ("A",)),
        LoadSegment("P", 500, 600, Decimal(120), ("D", "E")),
    ]
    spans = overload_spans(segs)
    assert [(s.start, s.end, s.peak, s.task_ids) for s in spans] == [
        (100, 300, Decimal(150), ("A", "B", "C")),
        (500, 600, Decimal(120), ("D", "E")),
    ]
    assert overload_spans([]) == []
