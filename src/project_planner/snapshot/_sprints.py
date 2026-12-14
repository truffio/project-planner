"""Sprint board data and the sprint bars of track rows.

Maps the sprint layer's results (:mod:`project_planner.sprints.model`) onto the
contract: ``sprints.series`` (summary figures, tracks, the track x sprint grid),
``sprints.backlog`` (every backlog item in backlog order) and the top-level ``bars``
(one per sprint, on its track row). Sprint IDs are the plan's (``A1``), not
prefixed with the series.

A sprint whose series has no dates (its predecessors cannot be scheduled) has no
start or finish: its grid cell is listed with ``start`` / ``finish`` null (capacity
and load still shown), but it has no bar, since a bar cannot be drawn without dates.

A backlog item that cannot be forecast because its track has no people carries the
sprint layer's ``no_team`` flag as a *warning*: the missing input (the people) is the
track's gap, listed once on the track.
"""

from __future__ import annotations

from decimal import Decimal

from project_planner.analysis.numbers import DAYS, PERCENT, UNIT, dec, fmt_datetime
from project_planner.planfiles.model import BacklogItem as PlanBacklogItem
from project_planner.planfiles.model import TrackMember
from project_planner.snapshot._context import Context, flag, provenance_dict
from project_planner.snapshot._fingerprints import PlanPrints
from project_planner.snapshot._rows import _not_used_flags, _sprint_flag, time_qty
from project_planner.snapshot.types import (
    BacklogItem,
    Bar,
    Card,
    Flag,
    Sprint,
    Sprints,
    SprintSeries,
    TeamMember,
    Track,
)
from project_planner.sprints.model import SprintResult

__all__ = ["sprint_parts"]


def _sprint(s: SprintResult) -> Sprint:
    cards: list[Card] = [{"item": c.item_id, "forecast": c.forecast} for c in s.cards]
    return {
        "id": s.id,
        "label": s.id,
        "track": s.track_id,
        "index": s.index,
        "start": fmt_datetime(s.start) if s.start is not None else None,
        "finish": fmt_datetime(s.finish) if s.finish is not None else None,
        "working_days": dec(s.working_days, DAYS),
        "capacity": dec(s.capacity, DAYS) if s.capacity is not None else None,
        "load": dec(s.load, DAYS),
        "room": dec(s.room, DAYS) if s.room is not None else None,
        "state": s.state.value,
        "forecast": s.forecast,
        "cards": cards,
    }


def _bar(cell: Sprint) -> Bar | None:
    if cell["start"] is None or cell["finish"] is None:
        return None
    return {
        "row": cell["track"],
        "sprint": cell["id"],
        "label": cell["label"],
        "start": cell["start"],
        "finish": cell["finish"],
        "load": cell["load"],
        "capacity": cell["capacity"],
        "state": cell["state"],
        "forecast": cell["forecast"],
    }


def _team(ctx: Context, track_id: str, members: tuple[TrackMember, ...]) -> list[TeamMember]:
    """The track's people, each with the provenance written for them (own or for the list)."""
    written = {
        m.person_id: m
        for series in ctx.plan.sprint_series
        for track in series.tracks
        if track.id == track_id
        for m in track.members
    }
    team: list[TeamMember] = []
    for m in members:
        member: TeamMember = {"person": m.person_id, "percent": dec(m.percent, UNIT)}
        entry = written.get(m.person_id)
        prov = provenance_dict(entry.provenance if entry is not None else None)
        if prov is not None:
            member["provenance"] = prov
        team.append(member)
    return team


def _series(ctx: Context) -> tuple[list[SprintSeries], list[Bar]]:
    out: list[SprintSeries] = []
    bars: list[Bar] = []
    for res in ctx.sprints.series:
        tracks: list[Track] = []
        for t in res.tracks:
            team = _team(ctx, t.id, t.members)
            track: Track = {
                "id": t.id,
                "name": t.name,
                "team": team,
                "team_fte": dec(t.team_fte, PERCENT),
                "capacity_per_sprint": (
                    dec(t.capacity_per_sprint, DAYS) if t.capacity_per_sprint is not None else None
                ),
                "sprints_needed": t.sprints_needed,
                "finish": fmt_datetime(t.finish) if t.finish is not None else None,
            }
            flags = [_sprint_flag(f) for f in t.flags]
            if flags:
                track["flags"] = flags
            tracks.append(track)
        cells: list[Sprint] = []
        for s in res.sprints:
            cell = _sprint(s)
            cells.append(cell)
            bar = _bar(cell) if cell["track"] in ctx.row_ids else None
            if bar is not None:
                bars.append(bar)
        out.append(
            {
                "id": res.id,
                "name": res.name,
                "sprint_length": {"value": str(res.sprint_length_weeks), "unit": "w"},
                "focus_factor": dec(res.focus_factor, UNIT)
                if res.focus_factor is not None
                else None,
                "start": fmt_datetime(res.start) if res.start is not None else None,
                "finish": fmt_datetime(res.finish) if res.finish is not None else None,
                "finish_forecast": res.finish_forecast,
                "backlog_days": dec(res.backlog_days, DAYS),
                "unplaced_days": dec(res.unplaced_days, DAYS),
                "unestimated": res.unestimated,
                "tracks": tracks,
                "sprints": cells,
            }
        )
    bars.sort(key=lambda b: (ctx.row_ids.get(b["row"], 0), b["start"]))
    return out, bars


def _depths(items: tuple[PlanBacklogItem, ...]) -> dict[str, int]:
    parent = {b.id: b.parent_id for b in items}
    out: dict[str, int] = {}
    for b in items:
        depth = 0
        p = b.parent_id
        seen = {b.id}
        while p is not None and p in parent and p not in seen:
            seen.add(p)
            depth += 1
            p = parent[p]
        out[b.id] = depth
    return out


def _backlog(ctx: Context, prints: PlanPrints | None) -> list[BacklogItem]:
    items = ctx.plan.backlog
    depths = _depths(items)
    has_children = {b.parent_id for b in items if b.parent_id is not None}
    hpd = ctx.project.calendar.hours_per_day
    out: list[BacklogItem] = []
    for b in items:
        res = ctx.sprints.backlog.get(b.id)
        estimate_days: Decimal | None
        if res is not None:
            estimate_days = res.estimate_days
            total = res.total_days
        elif b.estimate is not None and b.id not in has_children:
            v = b.estimate.value
            estimate_days = v / hpd if b.estimate.unit.symbol == "h" else v
            total = estimate_days
        else:
            estimate_days, total = None, Decimal(0)
        item: BacklogItem = {
            "id": b.id,
            "kind": b.level.value,
            "name": b.name,
            "parent": b.parent_id,
            "depth": depths[b.id],
            "series": res.series_id if res is not None else None,
            "estimate": (
                time_qty(b.estimate)
                if b.estimate is not None and b.id not in has_children
                else None
            ),
            "estimate_days": dec(estimate_days, DAYS) if estimate_days is not None else None,
            "total_days": dec(total, DAYS),
            "placement": res.placement.value if res is not None else "none",
            "sprint": res.sprint_id if res is not None else None,
            "file": b.location.file,
        }
        prov = provenance_dict(b.provenance.get("estimate") or b.provenance.get("item"))
        if prov is not None:
            item["provenance"] = prov
        if prints is not None:
            fingerprint = prints.item(b.location.file, b.id)
            if fingerprint is not None:
                item["fingerprint"] = fingerprint
        flags: list[Flag] = []
        for f in res.flags if res is not None else ():
            fd = _sprint_flag(f)
            if fd["code"] == "no_team":
                fd = flag("no_team", "warning", fd["label"], fd["text"])
            flags.append(fd)
        flags.extend(_not_used_flags(ctx, b.id))
        if flags:
            item["flags"] = flags
        out.append(item)
    return out


def sprint_parts(ctx: Context, prints: PlanPrints | None = None) -> tuple[Sprints, list[Bar]]:
    """``(sprints, bars)`` of the snapshot; ``prints`` gives backlog items their fingerprint."""
    series, bars = _series(ctx)
    return {"series": series, "backlog": _backlog(ctx, prints)}, bars
