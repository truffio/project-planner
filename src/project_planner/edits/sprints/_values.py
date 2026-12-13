"""Checking the values of a sprint or backlog request as the loader reads them.

An edit never writes a value the loader would replace by its default or leave out
(``docs/format/reference.md`` sections 8 and 9): a bad value is ``INVALID_VALUE`` and nothing is
written. The rules are those of :mod:`project_planner.planfiles.values`, applied to the text of
the request.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

import yaml

from project_planner.planfiles.values import (
    Bad,
    estimate_of,
    number_of,
    weeks_of,
)
from project_planner.planfiles.yamlsource import YScalar

__all__ = [
    "ValueProblem",
    "check_date",
    "check_estimate",
    "check_focus",
    "check_percent",
    "check_weeks",
]

STR_TAG = "tag:yaml.org,2002:str"
_LATEST_START = dt.date(9900, 12, 31)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ValueProblem(ValueError):
    """A value the plan files cannot take (``INVALID_VALUE``)."""


def _text_node(text: str) -> YScalar:
    return YScalar(1, STR_TAG, text, False)


def check_weeks(text: str) -> str:
    """A sprint length in whole calendar weeks (``2w``, ``3 weeks``), as given (trimmed)."""
    text = text.strip()
    found = weeks_of(_text_node(text), "sprint_length")
    if isinstance(found, Bad):
        raise ValueProblem(f"{found.message}; use {found.expected}.")
    return text


def check_estimate(text: str) -> str:
    """An estimate in person-days (``pd``, ``d``) or person-hours (``h``), as given (trimmed)."""
    text = text.strip()
    found = estimate_of(_text_node(text), "estimate")
    if isinstance(found, Bad):
        raise ValueProblem(f"{found.message}; use {found.expected}.")
    return text


def check_date(text: str) -> str:
    """A date ``YYYY-MM-DD`` that exists and that the plan can use."""
    text = text.strip()
    if _DATE.fullmatch(text) is None:
        raise ValueProblem(f"{text!r} is not a date (YYYY-MM-DD).")
    try:
        day = dt.date.fromisoformat(text)
    except ValueError:
        raise ValueProblem(f"{text!r} is not a date that exists (YYYY-MM-DD).") from None
    if day > _LATEST_START:
        raise ValueProblem(f"{text} is too late: use a date up to {_LATEST_START.isoformat()}.")
    return text


def _number_text(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value) if value == value and abs(value) != float("inf") else None
    if isinstance(value, str):
        return value.strip()
    return None


def _plain_number(value: object) -> tuple[str, Decimal] | None:
    """``(text as written, exact value)`` of a number or its text, else ``None``."""
    text = _number_text(value)
    if not text:
        return None
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return None
    if not isinstance(node, yaml.ScalarNode) or node.style not in (None, ""):
        return None
    if node.tag not in ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float"):
        return None
    number = number_of(YScalar(1, node.tag, str(node.value), True), "number")
    if isinstance(number, Bad):
        return None
    return str(node.value), number


def check_focus(value: object) -> str:
    """A focus factor: a number > 0 and <= 1, as written."""
    found = _plain_number(value)
    if found is None or not Decimal(0) < found[1] <= Decimal(1):
        raise ValueProblem(
            f"The focus factor must be a number more than 0 and at most 1 (0.8 means 80%); "
            f"{value!r} is not."
        )
    return found[0]


def check_percent(value: object, maximum: Decimal) -> str:
    """A share of a person's working time: a number > 0 and <= ``maximum``, as written."""
    found = _plain_number(value)
    if found is None or not Decimal(0) < found[1] <= maximum:
        raise ValueProblem(
            f"A percent must be a number more than 0 and at most {maximum:f} "
            f"(80 means 80%); {value!r} is not."
        )
    return found[0]
