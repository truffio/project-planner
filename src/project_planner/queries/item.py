"""``get_item``: one item with its values and their origins, links, people and results.

``origin`` is ``{kind, by?, date?, ref?, quote?, note?}`` or null (no provenance recorded).
Answer ``{ok, item}`` where ``item`` is, for a WBS row (group, task, milestone, sprint series,
track)::

    {id, kind, name, parent, wbs, file, fingerprint, origin,
     values: {name, description?, objective?, effort | duration?, (series) sprint_length,
              focus_factor: {value, origin}},
     predecessors: [{id, name, type, lag, origin}], successors: [...],
     people: [{person, name, percent, origin}], needs: [{role, count, percent, origin}],
     children: [id], flags: [{code, label, text}], deliverables: [id], structures: {...},
     results: {status, start, finish, duration_days, effort_days, cost, cost_complete,
               complete, reason, missing}}

for a person: ``{id, kind, name, file, fingerprint, values: {name, role, hourly_rate,
description?}, tasks: [{id, name, percent}], results}``; for a record (requirement, assumption,
sow item or requirement of a standard): ``{id, kind, statement, level, requirement_type, fields,
origin, file, line, fingerprint, register: requirements | sow | standards, register_row: {index,
indent, tags} | null}``; for a backlog item: ``{id, kind, name, parent,
series, file, fingerprint, origin, values: {estimate}, estimate_days, total_days, placement,
sprint, children}``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from project_planner.queries._facts import gap_entry, missing_for, row_complete
from project_planner.queries._view import JSON, PlanView, origin_of, qty_text, view_of

__all__ = ["get_item"]

#: The kinds of the records of requirements.yaml, in whichever register they are (#377).
RECORD_KINDS = ("requirement", "assumption", "sow", "standard")


def get_item(snapshot: Mapping[str, Any] | PlanView, id: str) -> JSON:
    """Everything the snapshot holds about one item (see the module docstring).

    Raises:
        Refused: ``NO_PROJECT``; ``NOT_FOUND`` for an unknown ID.
    """
    view = view_of(snapshot)
    kind = view.require(id)
    if kind == "person":
        return {"ok": True, "item": _person(view, id)}
    if kind in RECORD_KINDS:
        return {"ok": True, "item": _record(view, id)}
    if kind == "backlog_item":
        return {"ok": True, "item": _backlog(view, id)}
    return {"ok": True, "item": _row(view, id)}


def _value(value: Any, provenance: Mapping[str, Any] | None) -> JSON:
    return {"value": value, "origin": origin_of(provenance)}


def _dep(view: PlanView, dep: Mapping[str, Any], other: str) -> JSON:
    return {
        "id": other,
        "name": view.name_of(other),
        "type": dep["type"],
        "lag": qty_text(dep.get("lag")),
        "origin": origin_of(dep.get("provenance")),
    }


def _row(view: PlanView, row_id: str) -> JSON:
    row = view.row_by_id[row_id]
    prov: Mapping[str, Any] = row.get("provenance") or {}
    inputs: Mapping[str, Any] = row.get("inputs") or {}
    values: JSON = {"name": _value(row["name"], prov.get("name"))}
    for key in ("description", "objective"):
        if key in row:
            values[key] = _value(row[key], prov.get(key))
    sizing = inputs.get("sizing")
    if sizing is not None:
        values[sizing["mode"]] = _value(qty_text(sizing["qty"]), sizing.get("provenance"))
    people = [
        {
            "person": a["person"],
            "name": view.name_of(a["person"]),
            "percent": a["percent"],
            "origin": origin_of(a.get("provenance")),
        }
        for a in inputs.get("assignments", ())
    ]
    series = view.series_by_id.get(row_id)
    if series is not None:
        length = series["sprint_length"]
        values["sprint_length"] = _value(
            f"{length['value']}{length['unit']}", prov.get("sprint_length")
        )
        values["focus_factor"] = _value(series.get("focus_factor"), prov.get("focus_factor"))
    track = view.track_by_id.get(row_id)
    if track is not None and row["kind"] == "track":
        people = [
            {
                "person": m["person"],
                "name": view.name_of(m["person"]),
                "percent": m["percent"],
                "origin": origin_of(m.get("provenance")),
            }
            for m in track.get("team", ())
        ]
    res = row["results"]
    complete = row_complete(row)
    return {
        "id": row_id,
        "kind": row["kind"],
        "name": row["name"],
        "parent": row["parent"],
        "wbs": row["wbs"],
        "file": row["file"],
        "fingerprint": row.get("fingerprint"),
        "origin": origin_of(prov.get("item")),
        "values": values,
        "predecessors": [_dep(view, d, d["pred"]) for d in view.deps_in.get(row_id, ())],
        "successors": [_dep(view, d, d["succ"]) for d in view.deps_out.get(row_id, ())],
        "people": people,
        "needs": [
            {
                "role": n["role"],
                "count": n["count"],
                "percent": n.get("percent", "100"),
                "origin": origin_of(n.get("provenance")),
            }
            for n in inputs.get("needs", ())
        ],
        "children": list(view.children.get(row_id, ())),
        "flags": [
            {"code": f["code"], "label": f["label"], "text": f["text"]}
            for f in row.get("flags", ())
        ],
        "deliverables": list(row.get("deliverables", ())),
        "structures": dict(row.get("structures", {})),
        "results": {
            "status": res["status"],
            "start": res["start"],
            "finish": res["finish"],
            "duration_days": res.get("duration_days"),
            "effort_days": res.get("effort_days"),
            "cost": res.get("cost"),
            "cost_complete": res["cost_complete"],
            "complete": complete,
            "reason": res.get("reason"),
            "missing": [] if complete else missing_for(view, [row_id, *view.descendants(row_id)]),
        },
    }


def _person(view: PlanView, person_id: str) -> JSON:
    p = view.person_by_id[person_id]
    values: JSON = {
        "name": _value(p["name"], None),
        "role": _value(p.get("role"), None),
        "hourly_rate": _value(p.get("hourly_rate"), p.get("provenance")),
    }
    if "description" in p:
        values["description"] = _value(p["description"], None)
    tasks: list[JSON] = []
    for row in view.rows:
        for a in (row.get("inputs") or {}).get("assignments", ()):
            if a["person"] == person_id:
                tasks.append({"id": row["id"], "name": row["name"], "percent": a["percent"]})
        if row["kind"] == "track":
            for m in view.track_by_id.get(row["id"], {}).get("team", ()):
                if m["person"] == person_id:
                    tasks.append({"id": row["id"], "name": row["name"], "percent": m["percent"]})
    loading = view.loading_by_person.get(person_id) or {}
    return {
        "id": person_id,
        "kind": "person",
        "name": p["name"],
        "file": p["file"],
        "fingerprint": p.get("fingerprint"),
        "values": values,
        "rate": p.get("rate"),
        "tasks": tasks,
        "flags": [
            {"code": f["code"], "label": f["label"], "text": f["text"]} for f in p.get("flags", ())
        ],
        "results": {
            "peak_percent": loading.get("peak_percent"),
            "overloaded": loading.get("overloaded", False),
            "complete": p.get("hourly_rate") is not None,
            "missing": _person_missing(view, person_id),
        },
    }


def _person_missing(view: PlanView, person_id: str) -> list[JSON]:
    gap = view.gap_by_item.get(person_id)
    return [gap_entry(gap)] if gap is not None else []


_REGISTER_OF_KIND = {"sow": "sow", "standard": "standards"}


def _record(view: PlanView, record_id: str) -> JSON:
    r = view.record_by_id[record_id]
    row = view.register_row_of.get(record_id)
    return {
        "id": record_id,
        "kind": r["kind"],
        "statement": r["statement"],
        "level": r.get("level"),
        "requirement_type": r.get("requirement_type"),
        "fields": dict(r.get("fields", {})),
        "origin": origin_of(r.get("provenance")),
        "file": r["file"],
        "line": r["line"],
        "fingerprint": r["fingerprint"],
        "register": view.register_of.get(
            record_id, _REGISTER_OF_KIND.get(str(r["kind"]), "requirements")
        ),
        "register_row": None
        if row is None or not row.get("arranged", row.get("index") is not None)
        else {"index": row["index"], "indent": row["indent"], "tags": dict(row.get("tags", {}))},
    }


def _backlog(view: PlanView, item_id: str) -> JSON:
    b = view.backlog_by_id[item_id]
    return {
        "id": item_id,
        "kind": "backlog_item",
        "level": b["kind"],
        "name": b["name"],
        "parent": b.get("parent"),
        "series": b.get("series"),
        "file": b["file"],
        "fingerprint": b.get("fingerprint"),
        "origin": origin_of(b.get("provenance")),
        "values": {"estimate": _value(qty_text(b.get("estimate")), b.get("provenance"))},
        "estimate_days": b.get("estimate_days"),
        "total_days": b["total_days"],
        "placement": b["placement"],
        "sprint": b.get("sprint"),
        "children": list(view.backlog_children.get(item_id, ())),
        "flags": [
            {"code": f["code"], "label": f["label"], "text": f["text"]} for f in b.get("flags", ())
        ],
    }
