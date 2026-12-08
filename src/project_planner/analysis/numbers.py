"""Display formatting of the snapshot: decimal strings, dates and datetimes.

The contract sends every number as a ``DecimalString`` already rounded by the
builder (half-to-even, D9) and not padded (``"5"``, ``"26.5"``, ``"66.67"``), and
every moment as plan-local text without a time zone. Rounding happens only here,
on display; every sum is made from unrounded parts first.
"""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from fractions import Fraction

__all__ = [
    "DAYS",
    "MONEY",
    "PERCENT",
    "UNIT",
    "dec",
    "fmt_date",
    "fmt_datetime",
    "to_decimal",
]

DAYS = 2
"""Decimal places of day values (D9)."""
MONEY = 2
"""Decimal places of money (D9)."""
PERCENT = 2
"""Decimal places of percentages and FTE."""
UNIT = 6
"""Decimal places of work and rates in report units (D13)."""


def to_decimal(value: Decimal | Fraction | int) -> Decimal:
    """Exact ``Decimal`` of an int or a terminating fraction; 40 digits otherwise."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    with localcontext() as ctx:
        ctx.prec = 40
        return Decimal(value.numerator) / Decimal(value.denominator)


def dec(value: Decimal | Fraction | int, places: int = DAYS) -> str:
    """``value`` rounded half-to-even to ``places`` decimals, without padding.

    ``dec(Decimal("5.000"))`` is ``"5"``, ``dec(Decimal("66.6666"))`` is ``"66.67"``,
    ``dec(Decimal("-0.001"))`` is ``"0"``. Never uses an exponent.
    """
    d = to_decimal(value)
    if not d.is_finite():  # never produced by the engine; keep the contract valid
        return "0"
    with localcontext() as ctx:
        # Enough digits for every integer digit plus the decimals, however large.
        ctx.prec = max(80, d.adjusted() + places + 2)
        q = d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
    text = format(q, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", ""):
        return "0"
    return text


def fmt_date(day: dt.date) -> str:
    """``YYYY-MM-DD``."""
    return f"{day.year:04d}-{day.month:02d}-{day.day:02d}"


def fmt_datetime(moment: dt.datetime) -> str:
    """Plan-local ``YYYY-MM-DDTHH:MM`` (no seconds, no zone)."""
    return f"{fmt_date(moment.date())}T{moment.hour:02d}:{moment.minute:02d}"
