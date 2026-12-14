"""Facts shared by several questions: what is missing, and whether a row's results are complete.

"Incomplete never looks complete" (contract README): a result the snapshot marks incomplete is
answered as incomplete, with the items that lack an input and what they lack (the snapshot's
``gaps``). A task that waits for an unscheduled predecessor is not itself missing anything: the
inputs missing are those of the predecessor, which is named instead.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from project_planner.queries._view import JSON, PlanView

__all__ = ["gap_entry", "missing_for", "row_complete", "row_people"]

_DATED = ("task", "milestone", "sprint_series", "track")


def gap_entry(gap: Mapping[str, Any]) -> JSON:
    """A snapshot gap as ``{id, name, kind, missing: [what], text}``."""
    flags = gap.get("missing", ())
    return {
        "id": gap["item"],
        "name": gap["name"],
        "kind": gap["item_kind"],
        "missing": [f["label"] for f in flags],
        "text": " ".join(f["text"] for f in flags),
    }


def row_complete(row: Mapping[str, Any]) -> bool:
    """Whether a row's dates and cost are final (no gap in it or below it)."""
    res = row["results"]
    if res["start"] is None or not res["cost_complete"]:
        return False
    if row["kind"] in ("group", "sprint_series", "track"):
        return not any(f["code"] == "incomplete" for f in row.get("flags", ()))
    return bool(res["status"] == "scheduled")


def row_people(view: PlanView, row: Mapping[str, Any]) -> list[str]:
    """The people on a row: a task's assignments, a track's team."""
    if row["kind"] == "track":
        track = view.track_by_id.get(row["id"], {})
        return [m["person"] for m in track.get("team", ())]
    return [a["person"] for a in row.get("inputs", {}).get("assignments", ())]


def _blockers(view: PlanView, row_id: str) -> set[str]:
    """The unscheduled items upstream of a blocked row that have a gap of their own."""
    found: set[str] = set()
    seen = {row_id}
    todo = [row_id]
    while todo:
        current = todo.pop()
        for dep in view.deps_in.get(current, ()):
            pred = dep["pred"]
            if pred in seen:
                continue
            seen.add(pred)
            row = view.row_by_id.get(pred)
            if row is None or row["results"]["start"] is not None:
                continue
            if pred in view.gap_by_item:
                found.add(pred)
            todo.append(pred)
    return found


def missing_for(view: PlanView, row_ids: Iterable[str], *, whole_plan: bool = False) -> list[JSON]:
    """Why results over ``row_ids`` are incomplete: ``[{id, name, kind, missing, text}]``.

    Collected: gaps of the rows themselves; for a row waiting on an unscheduled predecessor, the
    gaps upstream that hold it back; people without a rate on rows whose cost is incomplete;
    backlog items without an estimate in a series among the rows. ``whole_plan`` adds every
    other gap that bears on a result (all but deliverables). In the snapshot's gap order.
    """
    wanted: set[str] = set()
    series: set[str] = set()
    for rid in row_ids:
        row = view.row_by_id.get(rid)
        if row is None or row["kind"] not in _DATED:
            continue
        if rid in view.gap_by_item:
            wanted.add(rid)
        res = row["results"]
        if res["start"] is None and rid not in view.gap_by_item:
            wanted |= _blockers(view, rid)
        if not res["cost_complete"]:
            wanted.update(p for p in row_people(view, row) if p in view.gap_by_item)
        if row["kind"] == "sprint_series":
            series.add(rid)
    for b in view.backlog:
        if b.get("series") in series and b["id"] in view.gap_by_item:
            wanted.add(b["id"])
    out: list[JSON] = []
    for gap in view.gaps:
        if gap["item"] in wanted or (whole_plan and gap["item_kind"] != "deliverable"):
            out.append(gap_entry(gap))
    return out
