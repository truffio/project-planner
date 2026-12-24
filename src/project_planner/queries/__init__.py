"""Questions about the plan, answered from a snapshot only (M06, #328; ``contract/mcp-tools.md``).

The read tools of the assistant (M13) call :func:`answer` with the tool's name and arguments
and pass its JSON on as the tool's answer: ``{ok: true, ...}``, or ``{ok: false, refused:
{code, reason, items?}}`` with ``NO_PROJECT``, ``NOT_FOUND``, ``INVALID_VALUE`` or
``INVALID_REQUEST``. Every value is the snapshot's own, so the assistant's figures are the
viewer's. The typed functions can be called directly as well; they raise :class:`Refused`.

Pass the same snapshot object (or a :class:`PlanView` of it) for every question about one state
of the plan: its lookup maps are built once (:func:`view_of`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from project_planner.queries._view import JSON, PlanView, Refused, view_of
from project_planner.queries.explain import explain_date
from project_planner.queries.item import get_item
from project_planner.queries.overview import find, get_register, list_proposed, plan_overview
from project_planner.queries.results import results

__all__ = [
    "READ_TOOLS",
    "PlanView",
    "Refused",
    "answer",
    "explain_date",
    "find",
    "get_item",
    "get_register",
    "list_proposed",
    "plan_overview",
    "results",
    "view_of",
]

_Snap = Mapping[str, Any] | PlanView


def _str(args: Mapping[str, Any], key: str) -> str | None:
    value = args.get(key)
    if value is not None and not isinstance(value, str):
        raise Refused("INVALID_REQUEST", f"{key} must be text.")
    return value


def _int(args: Mapping[str, Any], key: str, default: int) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise Refused("INVALID_REQUEST", f"{key} must be a whole number.")
    return value


def _kinds(args: Mapping[str, Any]) -> list[str] | None:
    value = args.get("kind")
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list) or not all(isinstance(k, str) for k in value):
        raise Refused("INVALID_REQUEST", "kind must be a list of kinds.")
    return value


def _id(args: Mapping[str, Any]) -> str:
    value = _str(args, "id")
    if not value:
        raise Refused("INVALID_REQUEST", "id is required: the item's ID (use find to look it up).")
    return value


READ_TOOLS: dict[str, tuple[frozenset[str], Callable[[_Snap, Mapping[str, Any]], JSON]]] = {
    "plan_overview": (frozenset(), lambda s, a: plan_overview(s)),
    "find": (
        frozenset({"text", "kind", "within", "limit"}),
        lambda s, a: find(s, _str(a, "text"), _kinds(a), _str(a, "within"), _int(a, "limit", 50)),
    ),
    "get_item": (frozenset({"id"}), lambda s, a: get_item(s, _id(a))),
    "get_register": (
        frozenset({"offset", "limit", "register"}),
        lambda s, a: get_register(
            s, _int(a, "offset", 0), _int(a, "limit", 500), a.get("register", "requirements")
        ),
    ),
    "results": (
        frozenset({"of", "from", "to"}),
        lambda s, a: results(s, _str(a, "of"), _str(a, "from"), _str(a, "to")),
    ),
    "explain_date": (
        frozenset({"id", "which"}),
        lambda s, a: explain_date(s, _str(a, "id"), _str(a, "which") or "finish"),
    ),
    "list_proposed": (frozenset({"within"}), lambda s, a: list_proposed(s, _str(a, "within"))),
}
"""Read tool name -> (accepted argument names, call)."""


def answer(tool: str, snapshot: _Snap, arguments: Mapping[str, Any] | None = None) -> JSON:
    """The answer of a read tool, as the tool sends it (never raises :class:`Refused`)."""
    entry = READ_TOOLS.get(tool)
    if entry is None:
        return Refused("UNKNOWN_TOOL", f"There is no read tool {tool!r}.").answer()
    accepted, call = entry
    args = dict(arguments or {})
    try:
        view = view_of(snapshot)  # no plan open: say so before anything else
        unknown = sorted(set(args) - accepted)
        if unknown:
            raise Refused("INVALID_REQUEST", f"{tool} does not take {', '.join(unknown)}.", ())
        return call(view, args)
    except Refused as refused:
        return refused.answer()
