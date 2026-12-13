"""``results``: dates, effort, costs, loading and overloads, gaps (TO #268, #270, #271).

Every figure is the snapshot's own (decimals as strings, datetimes plan-local). Each result says
whether it is complete; an incomplete one gives the known part and names, in ``missing``, the
items that lack an input and what they lack. Loading follows the viewer's rules (contract
README, "Loading summaries"): *average* is the mean of the daily ``avg`` over the working days of
the period, *peak* the highest daily ``peak`` (or ``avg``), and overloads come as the snapshot
lists them, kept when they overlap the period.

Answer for the plan (``of`` absent)::

    {ok, of: null, kind: "plan", complete, start, finish, finish_complete, working_span_days,
     calendar_span_days, effort_days, effort_complete, cost, cost_complete, currency, work,
     work_unit, period: {from, to}, people: [loading], missing: [...], gaps: [...]}

for a group, task, milestone, sprint series or track::

    {ok, of, kind, name, complete, status, reason, start, finish, duration_days, calendar_days,
     effort_days, cost, cost_complete, currency, assignments: [{id, name, percent, work, cost}],
     needs: [{role, count, percent}], missing: [...]}

for a person::

    {ok, of, kind: "person", name, complete, start, finish, work, work_unit, cost,
     cost_complete, currency, rate, hourly_rate, tasks: [{id, name, start, finish, percent,
     work, cost}], period, people: [loading], missing: [...]}

``loading`` is ``{id, name, average, peak, overloaded, overloads: [{from, to, percent, tasks:
[{id, name, percent}]}], tasks: [id]}``. Without ``from``/``to`` the period is the plan's span
(schedule start to finish date) and ``peak`` is the snapshot's ``peak_percent``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from project_planner.queries._facts import gap_entry, missing_for, row_complete
from project_planner.queries._view import JSON, PlanView, Refused, view_of

__all__ = ["results"]

_OF_KINDS = ("group", "task", "milestone", "sprint_series", "track", "person")
_CENT = Decimal("0.01")


def results(
    snapshot: Mapping[str, Any] | PlanView,
    of: str | None = None,
    from_: str | None = None,
    to: str | None = None,
) -> JSON:
    """What the planner calculated for the plan, a row or a person (see the module docstring).

    Raises:
        Refused: ``NO_PROJECT``; ``NOT_FOUND`` for an unknown ID; ``INVALID_VALUE`` for an
            item that has no results (requirement, backlog item) or a bad period.
    """
    view = view_of(snapshot)
    period = _period(view, from_, to)
    if of is None:
        return _plan(view, period)
    kind = view.require(of, _OF_KINDS, "results")
    if kind == "person":
        return _person(view, of, period)
    return _row(view, of)


# ------------------------------------------------------------------------- period


def _date(value: str, what: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise Refused(
            "INVALID_VALUE", f"{what} must be a date YYYY-MM-DD, not {value!r}."
        ) from None


def _period(view: PlanView, from_: str | None, to: str | None) -> tuple[dt.date, dt.date] | None:
    """The period asked for, or ``None`` for the plan's span."""
    if from_ is None and to is None:
        return None
    first = _date(from_, "from") if from_ is not None else _plan_span(view)[0]
    last = _date(to, "to") if to is not None else _plan_span(view)[1]
    if first > last:
        raise Refused(
            "INVALID_VALUE",
            f"The period starts after it ends ({first.isoformat()} to {last.isoformat()}).",
        )
    return first, last


def _plan_span(view: PlanView) -> tuple[dt.date, dt.date]:
    start = dt.datetime.fromisoformat(view.project["schedule_start"]).date()
    finish = view.totals.get("finish")
    end_text = view.calendar_axis.get("end")
    if finish is not None:
        end = dt.datetime.fromisoformat(finish).date()
    elif end_text is not None:
        end = dt.date.fromisoformat(end_text)
    else:
        end = start
    return start, max(start, end)


def _period_json(view: PlanView, period: tuple[dt.date, dt.date] | None) -> JSON:
    first, last = period if period is not None else _plan_span(view)
    return {"from": first.isoformat(), "to": last.isoformat()}


# ------------------------------------------------------------------------ loading


def _fmt(value: Decimal) -> str:
    """A percent as the snapshot writes it: up to 2 places, no padding."""
    q = value.quantize(_CENT, rounding=ROUND_HALF_EVEN).normalize()
    text = format(q, "f")
    return "0" if text in ("-0", "") else text


def _loading(view: PlanView, person_id: str, period: tuple[dt.date, dt.date] | None) -> JSON | None:
    entry = view.loading_by_person.get(person_id)
    if entry is None:
        return None
    first, last = period if period is not None else _plan_span(view)
    axis_start = view.calendar_axis.get("start")
    avg: Sequence[str | None] = entry.get("avg", ())
    peak: Sequence[str | None] = entry.get("peak") or avg
    days = 0  # working days of the period (non-working days are null: no capacity)
    total = Decimal(0)
    top_value = Decimal(0)
    if axis_start is not None:
        origin = dt.date.fromisoformat(axis_start)
        lo = max(0, (first - origin).days)
        hi = min(len(avg), (last - origin).days + 1)
        for i in range(lo, hi):
            value = avg[i]
            if value is None:
                continue
            days += 1
            if value != "0":
                total += Decimal(value)
            if period is not None:
                p = peak[i] if i < len(peak) else None
                p = value if p is None else p
                if p != "0":
                    top_value = max(top_value, Decimal(p))
    average = _fmt(total / days) if days else "0"
    # Without a period, the snapshot's own figure for the whole plan.
    top = str(entry["peak_percent"]) if period is None else _fmt(top_value)
    overloads = []
    for o in entry.get("overloads", ()):
        o_first = dt.datetime.fromisoformat(o["start"]).date()
        o_last = dt.datetime.fromisoformat(o["finish"]).date()
        if o_last < first or o_first > last:
            continue
        overloads.append(
            {
                "from": o["start"],
                "to": o["finish"],
                "percent": o["peak"],
                "tasks": [
                    {"id": t["task"], "name": view.name_of(t["task"]), "percent": t["percent"]}
                    for t in o.get("tasks", ())
                ],
            }
        )
    return {
        "id": person_id,
        "name": view.name_of(person_id),
        "average": average,
        "peak": top,
        "overloaded": bool(overloads) if period is not None else bool(entry["overloaded"]),
        "overloads": overloads,
        "tasks": list(entry.get("tasks", ())),
    }


# ---------------------------------------------------------------------- the plan


def _plan(view: PlanView, period: tuple[dt.date, dt.date] | None) -> JSON:
    t = view.totals
    complete = bool(t["finish_complete"] and t["effort_complete"] and t["cost_complete"])
    people = [_loading(view, p["id"], period) for p in view.people]
    all_rows = [r["id"] for r in view.rows]
    return {
        "ok": True,
        "of": None,
        "kind": "plan",
        "name": view.project["name"],
        "complete": complete,
        "start": t.get("start"),
        "finish": t.get("finish"),
        "finish_complete": t["finish_complete"],
        "working_span_days": t.get("working_span_days"),
        "calendar_span_days": t.get("calendar_span_days"),
        "effort_days": t.get("effort_days"),
        "effort_complete": t["effort_complete"],
        "cost": t.get("cost"),
        "cost_complete": t["cost_complete"],
        "currency": view.settings["currency"]["value"],
        "work": t.get("work"),
        "work_unit": view.settings["cost_report_unit"]["value"],
        "missing_rates": list(t.get("missing_rates", ())),
        "period": _period_json(view, period),
        "people": [p for p in people if p is not None],
        "missing": [] if complete else missing_for(view, all_rows, whole_plan=True),
        "gaps": [gap_entry(g) for g in view.gaps],
    }


# --------------------------------------------------------------------------- rows


def _row(view: PlanView, row_id: str) -> JSON:
    row = view.row_by_id[row_id]
    res = row["results"]
    complete = row_complete(row)
    scope = [row_id, *view.descendants(row_id)]
    inputs = row.get("inputs") or {}
    percents = {a["person"]: a["percent"] for a in inputs.get("assignments", ())}
    if row["kind"] == "track":
        team = view.track_by_id.get(row_id, {}).get("team", ())
        percents = {m["person"]: m["percent"] for m in team}
    assignments = [
        {
            "id": p["person"],
            "name": view.name_of(p["person"]),
            "percent": percents.get(p["person"]),
            "work": p["work"],
            "cost": p["cost"],
        }
        for p in res.get("people", ())
    ]
    answer: JSON = {
        "ok": True,
        "of": row_id,
        "kind": row["kind"],
        "name": row["name"],
        "complete": complete,
        "status": res["status"],
        "reason": res.get("reason"),
        "start": res["start"],
        "finish": res["finish"],
        "duration_days": res.get("duration_days"),
        "calendar_days": res.get("calendar_days"),
        "effort_days": res.get("effort_days"),
        "cost": res.get("cost"),
        "cost_complete": res["cost_complete"],
        "currency": view.settings["currency"]["value"],
        "assignments": assignments,
        "needs": [
            {"role": n["role"], "count": n["count"], "percent": n.get("percent", "100")}
            for n in inputs.get("needs", ())
        ],
        "missing": [] if complete else missing_for(view, scope),
    }
    return answer


# ------------------------------------------------------------------------- people


def _person(view: PlanView, person_id: str, period: tuple[dt.date, dt.date] | None) -> JSON:
    person = view.person_by_id[person_id]
    tasks: list[JSON] = []
    rows_of_person: list[str] = []
    total = Decimal(0)
    work = Decimal(0)
    cost_known = person.get("hourly_rate") is not None
    for row in view.rows:
        res = row["results"]
        for p in res.get("people", ()):
            if p["person"] != person_id:
                continue
            rows_of_person.append(row["id"])
            if row["kind"] == "track":
                team = view.track_by_id.get(row["id"], {}).get("team", ())
                percent = next((m["percent"] for m in team if m["person"] == person_id), None)
            else:
                assigned = (row.get("inputs") or {}).get("assignments", ())
                percent = next((a["percent"] for a in assigned if a["person"] == person_id), None)
            tasks.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "kind": row["kind"],
                    "start": res["start"],
                    "finish": res["finish"],
                    "percent": percent,
                    "work": p["work"],
                    "cost": p["cost"],
                }
            )
            work += Decimal(p["work"])
            if p["cost"] is None or res["start"] is None:
                cost_known = False
            else:
                total += Decimal(p["cost"])
    scheduled = [t for t in tasks if t["start"] is not None]
    complete = cost_known and len(scheduled) == len(tasks)
    missing = missing_for(view, rows_of_person)
    gap = view.gap_by_item.get(person_id)
    if gap is not None and all(m["id"] != person_id for m in missing):
        missing.insert(0, gap_entry(gap))
    loading = _loading(view, person_id, period)
    return {
        "ok": True,
        "of": person_id,
        "kind": "person",
        "name": person["name"],
        "role": person.get("role"),
        "complete": complete,
        "start": min((t["start"] for t in scheduled), default=None),
        "finish": max((t["finish"] for t in scheduled), default=None),
        "work": _plain(work),
        "work_unit": view.settings["cost_report_unit"]["value"],
        "cost": _plain(total),
        "cost_complete": cost_known,
        "currency": view.settings["currency"]["value"],
        "hourly_rate": person.get("hourly_rate"),
        "rate": person.get("rate"),
        "tasks": tasks,
        "period": _period_json(view, period),
        "people": [loading] if loading is not None else [],
        "missing": [] if complete and gap is None else missing,
    }


def _plain(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text
