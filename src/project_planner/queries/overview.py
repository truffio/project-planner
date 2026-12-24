"""``plan_overview``, ``find``, ``list_proposed`` and ``get_register``: lists from the snapshot.

``plan_overview``::

    {ok, project: {id, name, folder, start, schedule_start, finish, finish_complete, currency,
     cost_report_unit, in_git?, calendar: {hours_per_day, working_weekdays, workday_start,
     working_days_per_year, holidays, exceptions}}, state, counts: {groups, tasks, milestones,
     people, requirements, assumptions, sprint_series, backlog_items}, gaps: {count, first},
     problems: {count, first: [{item, code, message}]}, proposed}

``find``: ``{ok, items: [{id, kind, name, parent}], more}`` in plan order (rows, people,
backlog items, requirement records). ``list_proposed``: ``{ok, proposed: [{item, item_kind,
name, field, value, by, date, note}]}``, the snapshot's ``proposed`` list (empty until the
builder writes it). ``get_register``: ``{ok, columns, rows, more}``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from project_planner.queries._facts import gap_entry
from project_planner.queries._view import JSON, PlanView, Refused, view_of

__all__ = ["find", "get_register", "list_proposed", "plan_overview"]

FIRST = 20
"""How many gaps and problems the overview lists (their counts are always complete)."""

FIND_KINDS = (
    "group",
    "task",
    "milestone",
    "person",
    "requirement",
    "assumption",
    "sprint_series",
    "track",
    "backlog_item",
)


def plan_overview(snapshot: Mapping[str, Any] | PlanView) -> JSON:
    """The plan at a glance (see the module docstring).

    Raises:
        Refused: ``NO_PROJECT`` when no plan is open.
    """
    view = view_of(snapshot)
    s = view.settings
    t = view.totals
    project: JSON = {
        "id": view.project["id"],
        "name": view.project["name"],
        "folder": view.snapshot.get("meta", {}).get("folder"),
        "start": s["start"]["value"],
        "schedule_start": view.project.get("schedule_start"),
        "finish": t.get("finish"),
        "finish_complete": t.get("finish_complete", False),
        "currency": s["currency"]["value"],
        "cost_report_unit": s["cost_report_unit"]["value"],
        "calendar": {
            "hours_per_day": s["hours_per_day"]["value"],
            "working_weekdays": list(s["working_weekdays"]["value"]),
            "workday_start": s["workday_start"]["value"],
            "working_days_per_year": s["working_days_per_year"]["value"],
            "holidays": list(s["holidays"]["value"]),
            "exceptions": list(s["exceptions"]["value"]),
        },
    }
    if "in_git" in view.project:
        project["in_git"] = view.project["in_git"]
    kinds: dict[str, int] = {}
    for row in view.rows:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    records = {"requirement": 0, "assumption": 0}
    for r in view.records:
        records[r["kind"]] = records.get(r["kind"], 0) + 1
    problems = list(view.snapshot.get("problems", ()))
    return {
        "ok": True,
        "project": project,
        "state": view.snapshot.get("meta", {}).get("state"),
        "counts": {
            "groups": kinds.get("group", 0),
            "tasks": kinds.get("task", 0),
            "milestones": kinds.get("milestone", 0),
            "people": len(view.people),
            "requirements": records["requirement"],
            "assumptions": records["assumption"],
            "sprint_series": len(view.series),
            "backlog_items": len(view.backlog),
        },
        "gaps": {"count": len(view.gaps), "first": [gap_entry(g) for g in view.gaps[:FIRST]]},
        "problems": {
            "count": len(problems),
            "first": [
                {"item": p.get("item"), "code": p.get("code"), "message": p.get("message")}
                for p in problems[:FIRST]
            ],
        },
        "proposed": len(view.snapshot.get("proposed") or ()),
    }


def _all_items(view: PlanView) -> Iterator[tuple[str, str, str, str | None, str]]:
    """``(id, kind, name, parent, searchable text)`` of every item, in plan order."""
    for row in view.rows:
        yield row["id"], row["kind"], row["name"], row["parent"], row["name"]
    for p in view.people:
        yield p["id"], "person", p["name"], None, f"{p['name']} {p.get('role') or ''}"
    for b in view.backlog:
        yield b["id"], "backlog_item", b["name"], b.get("parent") or b.get("series"), b["name"]
    for r in view.records:
        yield r["id"], r["kind"], r["statement"], None, r["statement"]


def find(
    snapshot: Mapping[str, Any] | PlanView,
    text: str | None = None,
    kind: Sequence[str] | None = None,
    within: str | None = None,
    limit: int = 50,
) -> JSON:
    """Items whose ID, name or statement contains ``text`` (ignoring case).

    Raises:
        Refused: ``NO_PROJECT``; ``NOT_FOUND`` / ``INVALID_VALUE`` for a bad ``within``;
            ``INVALID_VALUE`` for an unknown kind or a limit below 1.
    """
    view = view_of(snapshot)
    if kind is not None:
        unknown = [k for k in kind if k not in FIND_KINDS]
        if unknown:
            raise Refused(
                "INVALID_VALUE",
                f"Unknown kind {', '.join(unknown)}; the kinds are {', '.join(FIND_KINDS)}.",
            )
    if limit < 1:
        raise Refused("INVALID_VALUE", "limit must be at least 1.")
    scope = view.within(within)
    needle = text.casefold() if text else None
    kinds = frozenset(kind) if kind else None
    items: list[JSON] = []
    more = False
    for item_id, item_kind, name, parent, searchable in _all_items(view):
        if kinds is not None and item_kind not in kinds:
            continue
        if scope is not None and item_id not in scope:
            continue
        if needle is not None and (
            needle not in item_id.casefold() and needle not in searchable.casefold()
        ):
            continue
        if len(items) == limit:
            more = True
            break
        items.append({"id": item_id, "kind": item_kind, "name": name, "parent": parent})
    return {"ok": True, "items": items, "more": more}


def list_proposed(snapshot: Mapping[str, Any] | PlanView, within: str | None = None) -> JSON:
    """The values still proposed, as the viewer's "n proposed" list (TO #294).

    Raises:
        Refused: ``NO_PROJECT``; ``NOT_FOUND`` / ``INVALID_VALUE`` for a bad ``within``.
    """
    view = view_of(snapshot)
    scope = view.within(within)
    out: list[JSON] = []
    for p in view.snapshot.get("proposed") or ():
        if scope is not None and p["item"] not in scope:
            continue
        out.append(
            {
                "item": p["item"],
                "item_kind": p["item_kind"],
                "name": p["name"],
                "field": p["field"],
                "value": p["value"],
                "by": p.get("by"),
                "date": p.get("on"),
                "note": p.get("note"),
            }
        )
    return {"ok": True, "proposed": out}


def get_register(
    snapshot: Mapping[str, Any] | PlanView,
    offset: int = 0,
    limit: int = 500,
    register: str = "requirements",
) -> JSON:
    """The requirements register in display order, with statements and fingerprints; with
    ``register="sow"``, the statement-of-work outline (#359), with ``register="standards"`` the
    industry standards (#363), the same way.

    Raises:
        Refused: ``NO_PROJECT``; ``INVALID_VALUE`` for a negative offset or a limit below 1, or
            a register other than requirements, sow or standards.
    """
    view = view_of(snapshot)
    if offset < 0 or limit < 1:
        raise Refused("INVALID_VALUE", "offset must be 0 or more and limit at least 1.")
    outlines = {
        "requirements": (view.register_rows, view.register_columns),
        "sow": (view.sow_register_rows, view.sow_register_columns),
        "standards": (view.std_register_rows, view.std_register_columns),
    }
    if register not in outlines:
        raise Refused("INVALID_VALUE", "register is requirements (the default), sow or standards.")
    all_rows, columns = outlines[register]
    rows = all_rows[offset : offset + limit]
    out: list[JSON] = []
    for r in rows:
        record = view.record_by_id.get(r.get("id", "")) if r["kind"] == "req" else None
        out.append(
            {
                "index": r["index"],
                "kind": r["kind"],
                "id": r.get("id"),
                "statement": record["statement"] if record is not None else None,
                "text": r.get("text"),
                "indent": r["indent"],
                "tags": dict(r.get("tags", {})),
                "fingerprint": r.get("fingerprint"),
            }
        )
    return {
        "ok": True,
        "columns": [{"id": c["id"], "name": c["name"]} for c in columns],
        "rows": out,
        "more": offset + limit < len(all_rows),
    }
