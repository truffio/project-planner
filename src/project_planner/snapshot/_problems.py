"""Problems of every layer as the contract's "entries not used" list (D35).

The loader, the links layer and the sprint layer each report :class:`Problem` objects.
The snapshot lists those whose entry was **not used as written** (``fallback`` set:
left out or default used), once each, in file / line order, with a plain-language
``fallback_text``. Problems reported only for information (``fallback`` ``None``: a
provenance without ``ref`` or ``by``, the members of a dependency loop besides the one
whose dependency was cut, a series starting before the project...) are not entries
left out. Those of severity *warning* are listed too, with fallback ``reported`` (the
value is used as written; contract change of T17), so the owner sees them; they do not
count as "not shown" and do not make the plan incomplete. The others (errors and
information) explain an item's flags (``cycle``, ``start_moved``) and stay in
``planner check``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from project_planner.planfiles.model import Fallback, Problem, ProblemCode, Severity
from project_planner.snapshot.types import Problem as ProblemDict

__all__ = ["fallback_text", "listed", "not_used", "problem_dict"]

_DEFAULTS = {
    "hours_per_day": "default of 8 h used until fixed",
    "working_days_per_year": "default of 220 days per year used until fixed",
    "working_weekdays": "default working week Mon-Fri used until fixed",
    "workday_start": "default start of 09:00 used until fixed",
    "holidays": "that holiday left out",
    "exceptions": "that exception left out",
    "currency": "default currency USD used until fixed",
    "cost_report_unit": "default unit person_days used until fixed",
    "focus_factor": "default focus factor 1 used until fixed",
    "format": "read as format 0.1",
    "percent": "default of 100% used until fixed",
    "count": "default count of 1 used until fixed",
    "type": "default type FS used until fixed",
    "lag": "default lag 0d used until fixed",
}

_LEFT_OUT = {
    "after": "dependency left out",
    "people": "assignment left out",
    "needs": "staffing need left out",
    "members": "team member left out",
    "duration": "sizing left out; the task is unsized",
    "effort": "sizing left out; the task is unsized",
    "structure": "structure tag left out",
    "produced_by": "link left out",
    "milestone": "milestone link left out",
    "placements": "placement left out",
    "estimate": "estimate left out; the item is unestimated",
    "track": "track left out; forecast into the first series",
    "id": "item left out",
    "parent": "parent left out; placed at the top level",
    "start": "start left out",
    "sprint_length": "series left out",
    "provenance": "provenance left out",
}

_CODE_TEXT = {
    ProblemCode.UNKNOWN_KEY.value: "key ignored",
    ProblemCode.MULTIPLE_PLACEMENTS.value: "counted in no sprint until fixed",
    ProblemCode.DUPLICATE_ID.value: "the later item left out",
    ProblemCode.LINK_NOT_USED.value: "link ignored",
    ProblemCode.REGISTER_UNKNOWN_ID.value: "row left out",
    "DEP_CYCLE": "the loop's dependency left out; the loop's items are not scheduled",
    ProblemCode.YAML_SYNTAX.value: "file left out",
    ProblemCode.FILE_SHAPE.value: "file left out",
}

# A value quoted in a message: 'x' after a space or "(", closed before a space,
# punctuation or the end (so possessives such as "L1's" are not taken for quotes).
_QUOTED = re.compile(r"(?:^|[\s(])'([^'\n]*)'(?=$|[\s,;:.)])")


def fallback_text(problem: Problem) -> str:
    """What was done instead, in a few words (``"dependency left out"``)."""
    if problem.fallback is None:
        return "used as written"
    if problem.code in _CODE_TEXT:
        return _CODE_TEXT[problem.code]
    field = problem.field or ""
    if problem.fallback is Fallback.DEFAULT_USED:
        return _DEFAULTS.get(field, "default used until fixed")
    if field in _LEFT_OUT:
        return _LEFT_OUT[field]
    if not problem.item_id and not field:
        return "file left out" if problem.file else "left out"
    if not field:
        return "item left out"
    return f"{field} left out"


def _value(message: str) -> str | None:
    found = _QUOTED.search(message)
    return found.group(1) if found else None


def problem_dict(problem: Problem, names: Mapping[str, str]) -> ProblemDict:
    """Contract ``Problem`` of one problem that has a fallback."""
    item = problem.item_id
    return {
        "code": problem.code,
        "file": problem.file,
        "line": problem.line,
        "item": item,
        "item_name": names.get(item) if item is not None else None,
        "field": problem.field,
        "value": _value(problem.message),
        "message": problem.message,
        "expected": problem.expected,
        "fallback": (
            "reported"
            if problem.fallback is None
            else "default_used"
            if problem.fallback is Fallback.DEFAULT_USED
            else "left_out"
        ),
        "fallback_text": fallback_text(problem),
    }


def not_used(problems: Iterable[Problem]) -> list[Problem]:
    """Problems with a fallback, de-duplicated, in :meth:`Problem.sort_key` order.

    Two problems are the same when they have the same code, place, item, field and
    message (layers may report one entry twice).
    """
    return _unique(p for p in problems if p.fallback is not None)


def listed(problems: Iterable[Problem]) -> list[Problem]:
    """The snapshot's ``problems``: entries not used, plus warnings about values kept as
    written (fallback ``reported``), de-duplicated, in :meth:`Problem.sort_key` order."""
    return _unique(p for p in problems if p.fallback is not None or p.severity is Severity.WARNING)


def _unique(problems: Iterable[Problem]) -> list[Problem]:
    seen: set[tuple[object, ...]] = set()
    out: list[Problem] = []
    for p in problems:
        key = (p.code, p.file, p.line, p.item_id, p.field, p.message)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    out.sort(key=Problem.sort_key)
    return out
