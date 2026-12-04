"""Reading single values of the plan format from parsed YAML scalars.

Each reader takes a :class:`~project_planner.planfiles.yamlsource.YNode` and
returns the value, or a :class:`Bad` saying what is wrong (code, message,
expected). Readers never raise. Numbers are exact ``Decimal`` built from the text
as written, never from a binary float.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from project_planner.engine.errors import ValidationFailed
from project_planner.engine.model import TimeQty, TimeUnit
from project_planner.planfiles.model import ProblemCode
from project_planner.planfiles.yamlsource import YMap, YNode, YScalar, YSeq

__all__ = [
    "ID_PATTERN",
    "Bad",
    "Quantity",
    "date_of",
    "describe",
    "estimate_of",
    "id_of",
    "int_of",
    "lag_of",
    "number_of",
    "sizing_of",
    "text_of",
    "weeks_of",
]

ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
"""Format IDs: letters, digits, ``_``, ``.``, ``-``, starting with a letter or digit."""

INT_TAG = "tag:yaml.org,2002:int"
FLOAT_TAG = "tag:yaml.org,2002:float"
BOOL_TAG = "tag:yaml.org,2002:bool"
TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"


@dataclass(frozen=True, slots=True)
class Bad:
    """Why a value cannot be used: a problem code, a message and what is expected."""

    code: str
    message: str
    expected: str | None = None


@dataclass(frozen=True, slots=True)
class Quantity:
    """A time quantity read from the files: the engine value and the text as written."""

    qty: TimeQty
    text: str


def describe(node: YNode) -> str:
    """Short description of a value for messages: ``'6m'``, ``a list``, ``a mapping``."""
    if isinstance(node, YScalar):
        if node.is_null:
            return "an empty value"
        text = node.text if len(node.text) <= 40 else node.text[:37] + "..."
        return repr(text)
    if isinstance(node, YSeq):
        return "a list"
    if isinstance(node, YMap):
        return "a mapping"
    return "a value"  # pragma: no cover


def text_of(node: YNode, what: str) -> str | Bad:
    """Free text: any non-empty scalar, taken exactly as written."""
    if isinstance(node, YScalar) and not node.is_null:
        return node.text
    return Bad(ProblemCode.BAD_VALUE, f"{what} is {describe(node)}, not text", "text")


def id_of(node: YNode, what: str = "ID") -> str | Bad:
    """An ID as written: letters, digits, ``_``, ``.``, ``-``, starting with a letter or digit."""
    if not isinstance(node, YScalar) or node.is_null:
        return Bad(
            ProblemCode.BAD_VALUE,
            f"{what} is {describe(node)}, not an ID",
            "an ID such as 'T-REWIRE' (letters, digits, '_', '.', '-')",
        )
    text = node.text
    if ID_PATTERN.fullmatch(text) is None:
        return Bad(
            ProblemCode.BAD_VALUE,
            f"{what} {text!r} is not a valid ID",
            "an ID of letters, digits, '_', '.', '-', starting with a letter or digit",
        )
    return text


def _yaml_int(text: str) -> int | None:
    """Value of a YAML 1.1 integer as PyYAML reads it (``0x``, ``0o``/``0``, ``0b``, ``:``)."""
    value = text.replace("_", "")
    sign = 1
    if value[:1] in "+-":
        if value[0] == "-":
            sign = -1
        value = value[1:]
    try:
        if value == "0":
            return 0
        if value.startswith("0b"):
            return sign * int(value[2:], 2)
        if value.startswith("0x"):
            return sign * int(value[2:], 16)
        if value.startswith("0o"):
            return sign * int(value[2:], 8)
        if value.startswith("0"):
            return sign * int(value, 8)
        if ":" in value:
            total = 0
            for part in value.split(":"):
                total = total * 60 + int(part)
            return sign * total
        return sign * int(value)
    except ValueError:
        return None


def _yaml_float(text: str) -> Decimal | None:
    value = text.replace("_", "")
    if ":" in value:
        sign = Decimal(1)
        if value[:1] in "+-":
            sign = Decimal(-1) if value[0] == "-" else Decimal(1)
            value = value[1:]
        total = Decimal(0)
        try:
            for part in value.split(":"):
                total = total * 60 + Decimal(part)
        except InvalidOperation:
            return None
        return sign * total
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def number_of(node: YNode, what: str) -> Decimal | Bad:
    """A YAML number (int or decimal), exact. Text, booleans and non-finite values are refused."""
    if isinstance(node, YScalar) and node.plain:
        if node.tag == INT_TAG:
            value = _yaml_int(node.text)
            if value is not None:
                return Decimal(value)
        elif node.tag == FLOAT_TAG:
            number = _yaml_float(node.text)
            if number is not None:
                return number
    return Bad(ProblemCode.BAD_VALUE, f"{what} is {describe(node)}, not a number", "a number")


def int_of(node: YNode, what: str) -> int | Bad:
    """A whole number."""
    number = number_of(node, what)
    if isinstance(number, Bad):
        return Bad(number.code, number.message, "a whole number")
    if number != number.to_integral_value():
        return Bad(
            ProblemCode.BAD_VALUE, f"{what} {number} is not a whole number", "a whole number"
        )
    return int(number)


_DATE_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}")


def date_of(node: YNode, what: str) -> dt.date | Bad:
    """A date ``YYYY-MM-DD`` (unquoted or quoted)."""
    expected = "a date YYYY-MM-DD such as 2027-03-01"
    if isinstance(node, YScalar) and not node.is_null:
        text = node.text.strip()
        if (node.tag == TIMESTAMP_TAG or not node.plain) and _DATE_TEXT.fullmatch(text):
            try:
                return dt.date.fromisoformat(text)
            except ValueError:
                return Bad(ProblemCode.BAD_VALUE, f"{what} {text!r} is not a real date", expected)
    return Bad(ProblemCode.BAD_VALUE, f"{what} is {describe(node)}, not a date", expected)


_QTY = re.compile(r"\s*([+-]?)(\d+(?:\.\d+)?|\.\d+)\s*([A-Za-z]*)\s*")
_TIME_UNITS = {
    "h": TimeUnit.HOURS,
    "hour": TimeUnit.HOURS,
    "hours": TimeUnit.HOURS,
    "d": TimeUnit.DAYS,
    "day": TimeUnit.DAYS,
    "days": TimeUnit.DAYS,
}
_ESTIMATE_UNITS = {"pd": TimeUnit.DAYS, "d": TimeUnit.DAYS, "h": TimeUnit.HOURS}


def _quantity(
    node: YNode,
    what: str,
    units: dict[str, TimeUnit],
    *,
    signed: bool,
    expected: str,
    unit_text: str,
) -> Quantity | Bad:
    if not isinstance(node, YScalar) or node.is_null:
        return Bad(ProblemCode.BAD_VALUE, f"{what} is {describe(node)}, not a quantity", expected)
    text = node.text
    if node.plain and node.tag in (INT_TAG, FLOAT_TAG):
        return Bad(
            ProblemCode.UNITLESS,
            f"{what} {text} has no unit, so its meaning would be a guess",
            expected,
        )
    match = _QTY.fullmatch(text)
    if match is None:
        return Bad(ProblemCode.BAD_VALUE, f"{what} {text!r} is not a quantity", expected)
    sign, number, unit = match.groups()
    if unit == "":
        return Bad(
            ProblemCode.UNITLESS,
            f"{what} {text!r} has no unit, so its meaning would be a guess",
            expected,
        )
    if unit not in units:
        hint = " (units are lower case)" if unit.lower() in units else ""
        return Bad(
            ProblemCode.BAD_UNIT,
            f"unit {unit!r} in {what} {text!r} is not accepted{hint}",
            unit_text,
        )
    value = Decimal(number)
    if sign == "-":
        value = -value
    if value < 0 and not signed:
        return Bad(ProblemCode.NEGATIVE_VALUE, f"{what} {text!r} is negative", expected)
    try:
        qty = TimeQty(value, units[unit])
    except ValidationFailed:
        return Bad(
            ProblemCode.OUT_OF_RANGE,
            f"{what} {text!r} is too large (more than about 100 years of working time)",
            expected,
        )
    return Quantity(qty, text)


def sizing_of(node: YNode, what: str) -> Quantity | Bad:
    """A task ``duration`` or ``effort``: >= 0 with ``h``/``hour(s)`` or ``d``/``day(s)``."""
    example = "'2d'" if what == "duration" else "'12d'"
    return _quantity(
        node,
        what,
        _TIME_UNITS,
        signed=False,
        expected=f"a {what} >= 0 with a unit, such as {example} or '40h'",
        unit_text="hours (h, hour, hours) or days (d, day, days)",
    )


def lag_of(node: YNode, what: str = "lag") -> Quantity | Bad:
    """A dependency ``lag``: signed, ``h``/``hour(s)`` or ``d``/``day(s)``."""
    return _quantity(
        node,
        what,
        _TIME_UNITS,
        signed=True,
        expected="a signed working time such as '2d', '-1d' or '+4h'",
        unit_text="hours (h, hour, hours) or days (d, day, days)",
    )


def estimate_of(node: YNode, what: str = "estimate") -> Quantity | Bad:
    """A backlog ``estimate``: >= 0 in person-days (``pd`` or ``d``) or person-hours (``h``)."""
    return _quantity(
        node,
        what,
        _ESTIMATE_UNITS,
        signed=False,
        expected="an estimate >= 0 such as '16pd' or '84h'",
        unit_text="person-days (pd or d) or person-hours (h)",
    )


_WEEKS = re.compile(r"\s*(\d+(?:\.\d+)?)\s*([A-Za-z]*)\s*")
_WEEK_UNITS = ("w", "week", "weeks")


def weeks_of(node: YNode, what: str = "sprint_length") -> tuple[int, str] | Bad:
    """A sprint length in whole calendar weeks >= 1 (``2w``, ``3 weeks``)."""
    expected = "whole calendar weeks >= 1 such as '2w' or '3 weeks'"
    if not isinstance(node, YScalar) or node.is_null:
        return Bad(ProblemCode.BAD_VALUE, f"{what} is {describe(node)}, not a length", expected)
    text = node.text
    if node.plain and node.tag in (INT_TAG, FLOAT_TAG):
        return Bad(ProblemCode.UNITLESS, f"{what} {text} has no unit", expected)
    match = _WEEKS.fullmatch(text)
    if match is None:
        return Bad(ProblemCode.BAD_VALUE, f"{what} {text!r} is not a length", expected)
    number, unit = match.groups()
    if unit == "":
        return Bad(ProblemCode.UNITLESS, f"{what} {text!r} has no unit", expected)
    if unit not in _WEEK_UNITS:
        return Bad(
            ProblemCode.BAD_UNIT,
            f"unit {unit!r} in {what} {text!r} is not accepted",
            "weeks (w, week, weeks)",
        )
    value = Decimal(number)
    if value != value.to_integral_value():
        return Bad(
            ProblemCode.BAD_VALUE, f"{what} {text!r} is not a whole number of weeks", expected
        )
    if value < 1 or value > 520:
        return Bad(ProblemCode.OUT_OF_RANGE, f"{what} {text!r} is out of range", expected)
    return int(value), text
