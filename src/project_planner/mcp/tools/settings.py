"""``change_settings``: the plan's name, start, currency and cost report unit (M14).

The changes are ``set_setting`` operations of ``contract/edit.schema.json`` with the same fields,
so each goes to the batch as written. The format keeps no provenance for settings, so the
changes take no origin.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from project_planner.mcp.tools import Answer, Tool, copy_change, run_change

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = ["CHANGE_SETTINGS", "TOOLS"]


async def change_settings(access: PlanAccess, arguments: Mapping[str, Any]) -> Answer:
    """Apply the settings changes of one call as one batch."""
    return await run_change(access, arguments, CHANGE_SETTINGS, copy_change)


# ============================================================================ catalogue entries
# The tools' entries in contract/mcp-tools.json, word for word (the conformance test of
# tests/mcp/test_tools_m6_catalogue.py compares tools/list with the JSON).

CHANGE_SETTINGS: Final[dict[str, Any]] = {
    "name": "change_settings",
    "title": "Change plan settings",
    "description": (
        "Changes the plan's settings: name; start (YYYY-MM-DD; a non-working"
        " day means work starts on the next working day); currency (three"
        " capital letters, e.g. EUR; amounts are not converted);"
        " cost_report_unit (person_hours, person_days or person_years; it"
        " changes only how work and rates are reported). null resets currency"
        " and cost_report_unit to their defaults (USD, person_days); name and"
        " start cannot be removed. Settings carry no origin. All changes of one"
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
                    "The settings changes to make, applied in order as one"
                    " batch: all saved, or none."
                ),
                "type": "array",
                "minItems": 1,
                "maxItems": 500,
                "items": {
                    "anyOf": [
                        {
                            "description": "Sets or resets one plan setting.",
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "op",
                                "key",
                                "value",
                            ],
                            "properties": {
                                "op": {
                                    "const": "set_setting",
                                },
                                "key": {
                                    "type": "string",
                                    "enum": [
                                        "name",
                                        "start",
                                        "currency",
                                        "cost_report_unit",
                                    ],
                                },
                                "value": {
                                    "description": (
                                        "The value as text; null resets the"
                                        " default (currency, cost_report_unit)."
                                    ),
                                    "type": [
                                        "string",
                                        "null",
                                    ],
                                },
                            },
                        },
                    ],
                },
            },
        },
    },
    "annotations": {
        "title": "Change plan settings",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
}

TOOLS: Final[tuple[Tool, ...]] = (Tool(CHANGE_SETTINGS, change_settings),)
