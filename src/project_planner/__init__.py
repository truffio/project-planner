"""Project Planner: the scheduling engine API.

The engine is pure and file-agnostic: build a :class:`Project`, then call
:func:`schedule`, :func:`level` and :func:`validate` from ``project_planner.engine``.
Plans are authored as YAML files (loader and viewer live in other modules); the
SQLite workspace, CSV and notebook API were removed (decision D39).

Typical use::

    import project_planner as pp
    from project_planner.engine.schedule import schedule

    result = schedule(project)
    effort = pp.hours(40)
"""

import re
from decimal import Decimal

from project_planner.engine import model as _model
from project_planner.engine.config import Config
from project_planner.engine.errors import (
    Cancelled,
    Conflict,
    ImportFailed,
    Issue,
    NotFound,
    ObjectType,
    PlannerError,
    Severity,
    UnsavedChanges,
    ValidationFailed,
)
from project_planner.engine.model import (
    Assignment,
    CalendarException,
    CalendarSettings,
    Dependency,
    DependencyType,
    ExceptionKind,
    Holiday,
    NodeKind,
    Project,
    Resource,
    SizingMode,
    TimeQty,
    TimeUnit,
    WbsNode,
    Weekday,
    WorkUnit,
)
from project_planner.engine.results import (
    AssignmentResult,
    DependencyResult,
    LevelingResult,
    NodeResult,
    ScheduleResult,
)
from project_planner.engine.schedule import level, schedule
from project_planner.engine.validation import validate

__version__ = "2.0.0"

_FLOAT_LITERAL = re.compile(r"-?\d+(\.\d+)?")


def hours(x: int | str | Decimal | float) -> TimeQty:
    """A quantity in hours: ``pp.hours(40)``, ``pp.hours("1.5")``.

    Unlike :func:`project_planner.engine.model.hours`, a ``float`` literal such as ``0.5``
    is accepted when its shortest ``repr`` has at most 6 decimal places and no exponent
    (decision D14); ``pp.days(0.1 + 0.2)`` raises ``TypeError``: pass a string. ``bool``
    is rejected.
    """
    return _model.hours(_exact(x))


def days(x: int | str | Decimal | float) -> TimeQty:
    """A quantity in days: ``pp.days(2)``, ``pp.days(-0.5)``, ``pp.days("-0.5")``.

    Floats are accepted; see :func:`hours`.
    """
    return _model.days(_exact(x))


def _exact(x: int | str | Decimal | float) -> int | str | Decimal:
    if isinstance(x, float):
        text = repr(x)
        _, _, frac = text.partition(".")
        if not _FLOAT_LITERAL.fullmatch(text) or len(frac) > 6:
            raise TypeError(
                f"float {text} is not a short decimal literal (at most 6 decimal places, "
                f"no exponent); pass a string such as {_suggest(x)!r} instead"
            )
        return Decimal(text)
    return x


def _suggest(x: float) -> str:
    return format(x, ".6f").rstrip("0").rstrip(".") if x == x and abs(x) < 1e15 else str(x)


__all__ = [
    "Assignment",
    "AssignmentResult",
    "CalendarException",
    "CalendarSettings",
    "Cancelled",
    "Config",
    "Conflict",
    "Dependency",
    "DependencyResult",
    "DependencyType",
    "ExceptionKind",
    "Holiday",
    "ImportFailed",
    "Issue",
    "LevelingResult",
    "NodeKind",
    "NodeResult",
    "NotFound",
    "ObjectType",
    "PlannerError",
    "Project",
    "Resource",
    "ScheduleResult",
    "Severity",
    "SizingMode",
    "TimeQty",
    "TimeUnit",
    "UnsavedChanges",
    "ValidationFailed",
    "WbsNode",
    "Weekday",
    "WorkUnit",
    "__version__",
    "days",
    "hours",
    "level",
    "schedule",
    "validate",
]
