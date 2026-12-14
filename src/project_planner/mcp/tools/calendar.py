"""``change_calendar``: the working week, hours, holidays and exceptions (M14).

The changes are the operations ``set_calendar`` and ``set_calendar_days`` of
``contract/edit.schema.json``. The edit layer asks for the fingerprint of the calendar block of
``plan.yaml``; the tool sends the one the snapshot shows (``null`` when the plan has no calendar
block yet), as the viewer does. Values are checked as in the viewer's Working calendar view.

``working_weekdays`` also takes ranges as the catalogue says (``"Mon-Fri"``, ``"Sun-Thu"``, the
latter running over the end of the week): the tool writes them out day by day, since the viewer's
own field takes a list of days only. Anything it does not recognise goes to the edit layer as it
is, which refuses it with its reason.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Call, Tool, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_CALENDAR", "TOOLS"]


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_RANGE = re.compile(r"([A-Za-z]{3,9})\s*-\s*([A-Za-z]{3,9})")


def _day(name: str) -> int | None:
    return next((i for i, d in enumerate(_DAYS) if d.lower() == name[:3].lower()), None)


def _expanded(match: re.Match[str]) -> str:
    first, last = _day(match[1]), _day(match[2])
    if first is None or last is None:
        return match[0]
    count = (last - first) % 7 + 1
    return ", ".join(_DAYS[(first + k) % 7] for k in range(count))


def expand_weekday_ranges(text: str) -> str:
    """``"Sun-Thu"`` as ``"Sun, Mon, Tue, Wed, Thu"`` (a range may run over the week's end)."""
    return _RANGE.sub(_expanded, text)


def _translate(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """One change of ``change_calendar`` as its edit operation."""
    out = dict(change)
    if change.get("key") == "working_weekdays" and isinstance(change.get("value"), str):
        out["value"] = expand_weekday_ranges(change["value"])
    if "fingerprint" not in out:
        project = call.snapshot.get("project") or {}
        out["fingerprint"] = project.get("calendar_fingerprint")
    return out


async def change_calendar(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the calendar changes of one call as one batch."""
    return await run_change(access, arguments, CHANGE_CALENDAR, _translate)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m6_catalogue.py compares tools/list with the JSON).

CHANGE_CALENDAR: Final[dict[str, Any]] = {
    "name": "change_calendar",
    "title": "Change the working calendar",
    "description": (
        "Changes the plan's working calendar, one for everyone. set_calendar:"
        ' hours_per_day (more than 0, at most 24, whole minutes, e.g. "7.5"),'
        ' working_days_per_year (1 to 366), working_weekdays ("Mon-Fri",'
        ' "Sun-Thu", "Mon, Wed, Fri"), workday_start ("08:30"); null resets a'
        " setting to its default. set_calendar_days replaces the whole list of"
        " holidays ({date, name}) or exceptions ({date, kind: working or"
        " nonworking, name}): to add one, send the current list (from"
        " plan_overview) with it; an empty list removes them all. Checked as in"
        " the viewer's Working calendar view: the workday must end before"
        " midnight, dates must be valid and unique, and an exception cannot"
        " fall on a holiday. The calendar carries no origin. All changes of one"
        " call are applied together, or none; a refusal gives the index of the"
        " refused change and the reason in plain words, to pass on to the"
        " owner. Changes are saved at once; there is no undo."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "changes",
        ],
        "properties": {
            "changes": {
                "description": (
                    "The calendar changes to make, applied in order as one"
                    " batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Sets or resets one calendar setting.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "key",
                                "value",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_calendar",
                                },
                                "key": {
                                    "type": "string",
                                    "enum": [
                                        "hours_per_day",
                                        "working_days_per_year",
                                        "working_weekdays",
                                        "workday_start",
                                    ],
                                },
                                "value": {
                                    "description": ("The value as text; null resets the default."),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                },
                            },
                        },
                        {
                            "description": "Replaces the holidays or the exceptions.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "key",
                                "days",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_calendar_days",
                                },
                                "key": {
                                    "type": "string",
                                    "enum": [
                                        "holidays",
                                        "exceptions",
                                    ],
                                },
                                "days": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": [
                                            "date",
                                        ],
                                        "properties": {
                                            "date": {
                                                "type": "string",
                                                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
                                            },
                                            "name": {
                                                "type": "string",
                                            },
                                            "kind": {
                                                "description": "Exceptions only.",
                                                "type": "string",
                                                "enum": [
                                                    "working",
                                                    "nonworking",
                                                ],
                                            },
                                        },
                                    },
                                },
                            },
                        },
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Change the working calendar",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_CALENDAR, change_calendar),)
