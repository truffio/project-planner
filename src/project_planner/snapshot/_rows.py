"""WBS rows, their flags and the dependencies list of the snapshot.

Rows
----
The rows are the engine nodes of the *expanded* project (the sprint layer's) in WBS
display order, minus what the sprint layer generated: sprint tasks (shown as bars on
their track row), series start/end milestones (the series row already shows the
span, and dependencies name the series itself) and ``#anchor`` milestones. Backlog
items are never rows (D31).

WBS numbers are recomputed over the visible rows (the engine's numbers count the
hidden series milestones): ``1``, ``1.2``, ``1.2.3``; a track is numbered with its
series' number and its own ID (``2.1.A``).

Flags
-----
Gap flags say what is missing; nothing is invented (B05):

* ``missing_sizing``: a task without duration or effort (engine ``TASK_UNSIZED``).
  When the sizing *was written* but could not be used, the row gets a ``not_used``
  flag with the problem instead.
* ``missing_people``: an effort task with no named people (engine
  ``TASK_NO_CAPACITY``); a staffing need is mentioned but never counts (D42).
* ``no_team``: a track without people (sprint layer).

Warnings: ``cycle`` (the item is in a dependency loop; explained with the
``DEP_CYCLE`` problem), ``blocked`` (a predecessor has no dates), ``overload``
(a person on the task is above 100 %), ``over_capacity`` (a sprint of the track),
``not_used`` (an entry of the item was left out or defaulted; one flag per problem).

Information: ``incomplete`` (a rollup with descendants lacking dates or costs, or a
task whose cost misses a rate), ``forecast`` (a series' end depends on forecast
placements), ``start_moved`` (a series' fixed start moved to the project start).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from project_planner.analysis.numbers import DAYS, MONEY, UNIT, dec, fmt_datetime
from project_planner.engine.model import NodeKind, SizingMode, TimeQty, WbsNode
from project_planner.engine.results import NodeResult
from project_planner.planfiles.model import Fallback, WbsItemKind
from project_planner.snapshot._context import Context, flag, provenance_dict
from project_planner.snapshot._fingerprints import PlanPrints
from project_planner.snapshot._origins import own_provenance
from project_planner.snapshot._problems import fallback_text
from project_planner.snapshot.types import (
    AssignmentInput,
    Dependency,
    Flag,
    Need,
    PersonResult,
    Row,
    RowInputs,
    RowKind,
    RowResults,
    Sizing,
)
from project_planner.snapshot.types import TimeQty as TimeQtyDict

__all__ = ["RowSlot", "dependency_dicts", "layout_rows", "row_dicts", "time_qty"]

_ZERO = Decimal(0)
_MAX_LISTED = 5
_DASH = "—"


@dataclass(frozen=True, slots=True)
class RowSlot:
    """Place of one row: node, kind, parent row, depth, WBS number, file."""

    node: WbsNode
    kind: RowKind
    parent: str | None
    depth: int
    wbs: str
    file: str


def time_qty(q: TimeQty) -> TimeQtyDict:
    """Contract ``TimeQty`` of an entered quantity (value and unit as written)."""
    return {"value": dec(q.value, 12), "unit": "h" if q.unit.symbol == "h" else "d"}


def _kind(ctx: Context, node: WbsNode, series: set[str], tracks: set[str]) -> RowKind:
    if node.id in series:
        return "sprint_series"
    if node.id in tracks:
        return "track"
    info = ctx.plan.wbs.get(node.id)
    if info is not None:
        k = info.kind
        if k is WbsItemKind.SPRINT_SERIES:
            return "sprint_series"
        if k is WbsItemKind.TRACK:
            return "track"
    if node.kind is NodeKind.TASK:
        return "task"
    if node.kind is NodeKind.MILESTONE:
        return "milestone"
    return "group"


def layout_rows(ctx: Context) -> list[RowSlot]:
    """Visible rows in display order; fills ``ctx.row_ids`` and ``ctx.wbs_numbers``."""
    series = {s.id for s in ctx.plan.sprint_series}
    tracks = {t.id for s in ctx.plan.sprint_series for t in s.tracks}
    files: dict[str, str] = {}
    for s in ctx.plan.sprint_series:
        files[s.id] = s.location.file
        for t in s.tracks:
            files[t.id] = t.location.file
    out: list[RowSlot] = []
    project = ctx.project
    # Iterative pre-order walk: (node, parent row, depth, wbs prefix) per pending child list.
    # Iterative pre-order walk; each frame: children, next index, parent, depth, prefix, count.
    stack: list[tuple[tuple[WbsNode, ...], list[int], str | None, int, str]] = [
        (project.children(None), [0, 0], None, 0, "")
    ]
    while stack:
        children, counter, parent, depth, prefix = stack[-1]
        if counter[0] >= len(children):
            stack.pop()
            continue
        node = children[counter[0]]
        counter[0] += 1
        if node.id in ctx.hidden:
            continue
        kind = _kind(ctx, node, series, tracks)
        if kind == "track":
            number = f"{prefix}.{node.id}" if prefix else node.id
        else:
            counter[1] += 1
            number = f"{prefix}.{counter[1]}" if prefix else str(counter[1])
        info = ctx.plan.wbs.get(node.id)
        file = info.location.file if info is not None else files.get(node.id, "")
        out.append(RowSlot(node, kind, parent, depth, number, file))
        ctx.row_ids[node.id] = len(out) - 1
        ctx.wbs_numbers[node.id] = number
        kids = project.children(node.id)
        if kids:
            stack.append((kids, [0, 0], node.id, depth + 1, number))
    return out


# --------------------------------------------------------------------------- inputs


def _inputs(ctx: Context, node: WbsNode, assignment_ids: list[str]) -> RowInputs:
    info = ctx.plan.wbs.get(node.id)
    prov = info.provenance if info is not None else {}
    sizing: Sizing | None = None
    if node.sizing is not None and node.sizing_mode is not SizingMode.NONE:
        effort = node.sizing_mode is SizingMode.EFFORT
        made: Sizing = {
            "mode": "effort" if effort else "duration",
            "qty": time_qty(node.sizing),
        }
        p = provenance_dict(prov.get("effort" if effort else "duration"))
        if p is not None:
            made["provenance"] = p
        sizing = made
    out: RowInputs = {"sizing": sizing}
    needs: list[Need] = []
    for n in ctx.plan.needs_for(node.id):
        need: Need = {"role": n.role, "count": str(n.count)}
        if n.percent != Decimal(100):
            need["percent"] = dec(n.percent, UNIT)
        p = provenance_dict(n.provenance)
        if p is not None:
            need["provenance"] = p
        needs.append(need)
    if needs:
        out["needs"] = needs
    assignments: list[AssignmentInput] = []
    for person in assignment_ids:
        a = ctx.project.assignment(node.id, person)
        entry: AssignmentInput = {"person": person, "percent": dec(a.percent, UNIT)}
        e = ctx.plan.assignments.get(a.key_text)
        p = provenance_dict(e.provenance if e is not None else None)
        if p is not None:
            entry["provenance"] = p
        assignments.append(entry)
    if assignments:
        out["assignments"] = assignments
    return out


# -------------------------------------------------------------------------- results


def _calendar_days(r: NodeResult) -> str | None:
    if r.start is None or r.finish is None:
        return None
    if r.finish_minutes is not None and r.start_minutes == r.finish_minutes:
        return "0"
    return str((r.finish.date() - r.start.date()).days + 1)


def _person_results(
    ctx: Context, task_id: str, people: list[str]
) -> tuple[list[PersonResult], bool]:
    """Per-person work and cost of a task; and whether any part has a known cost."""
    out: list[PersonResult] = []
    costed = False
    for person in people:
        ar = ctx.schedule.assignments.get((task_id, person))
        if ar is None:
            continue
        cost = None if ar.cost is None else dec(ar.cost, MONEY)
        costed = costed or ar.cost is not None
        out.append(
            {
                "person": person,
                "work": dec(ar.assignment_hours / ctx.hours_per_unit, UNIT),
                "cost": cost,
            }
        )
    return out, costed


def _track_people(ctx: Context, track_id: str) -> list[PersonResult]:
    """Work and cost of each track member summed over the track's sprints."""
    hours: dict[str, Decimal] = {}
    cost: dict[str, Decimal | None] = {}
    for sprint_id, track in ctx.sprint_track.items():
        if track != track_id:
            continue
        for a in ctx.project.assignments_for(sprint_id):
            ar = ctx.schedule.assignments.get((sprint_id, a.resource_id))
            if ar is None:
                continue
            pid = a.resource_id
            hours[pid] = hours.get(pid, _ZERO) + ar.assignment_hours
            prev = cost.get(pid, _ZERO)
            cost[pid] = None if prev is None or ar.cost is None else prev + ar.cost
    order: list[str] = []
    for s in ctx.plan.sprint_series:
        for t in s.tracks:
            if t.id == track_id:
                order = [m.person_id for m in t.members]
    order += [p for p in hours if p not in order]
    return [
        {
            "person": p,
            "work": dec(hours[p] / ctx.hours_per_unit, UNIT),
            "cost": None if cost[p] is None else dec(cost[p] or _ZERO, MONEY),
        }
        for p in dict.fromkeys(order)
        if p in hours
    ]


def _results(
    ctx: Context, slot: RowSlot, people: list[str]
) -> tuple[RowResults, list[PersonResult], bool]:
    r = ctx.schedule.nodes.get(slot.node.id)
    if r is None:  # cannot happen: every node is scheduled or explained
        return (
            {
                "status": "unschedulable",
                "start": None,
                "finish": None,
                "duration_days": None,
                "calendar_days": None,
                "effort_days": None,
                "cost": None,
                "cost_complete": False,
            },
            [],
            False,
        )
    status = "rollup" if r.status == "group" else r.status
    results: RowResults = {
        "status": status,
        "start": fmt_datetime(r.start) if r.start is not None else None,
        "finish": fmt_datetime(r.finish) if r.finish is not None else None,
        "duration_days": dec(r.duration_days, DAYS) if r.duration_days is not None else None,
        "calendar_days": _calendar_days(r),
        "effort_days": dec(r.effort_days, DAYS) if r.effort_days is not None else None,
        "cost": dec(r.cost, MONEY),
        "cost_complete": r.cost_complete,
    }
    person_results: list[PersonResult] = []
    costed = True
    if slot.kind == "task":
        person_results, costed = _person_results(ctx, slot.node.id, people)
        unscheduled = r.start is None
        if (unscheduled and r.cost == 0) or (not r.cost_complete and not costed):
            results["cost"] = None
    elif slot.kind == "track":
        person_results = _track_people(ctx, slot.node.id)
    if person_results:
        results["people"] = person_results
    return results, person_results, costed


# ---------------------------------------------------------------------------- flags


def _not_used_flags(ctx: Context, item_id: str, skip_codes: tuple[str, ...] = ()) -> list[Flag]:
    out: list[Flag] = []
    for p in ctx.not_used_of(item_id):
        if p.code in skip_codes:
            continue
        what = "default used" if p.fallback is Fallback.DEFAULT_USED else "not used"
        out.append(
            flag("not_used", "warning", what, f"{p.message} ({fallback_text(p)}; {p.where()}).")
        )
    return out


def _blocking_pred(ctx: Context, node_id: str) -> str | None:
    for d in ctx.project.dependencies_to(node_id):
        pr = ctx.schedule.nodes.get(d.pred_id)
        if pr is not None and pr.start is None:
            row = ctx.row_of(d.pred_id)
            if row is None:
                gen = ctx.sprints.generated.get(d.pred_id)
                row = gen.series_id if gen is not None else d.pred_id
            return row
    return None


def _task_flags(
    ctx: Context, slot: RowSlot, r: NodeResult | None, costed: bool, people: list[str]
) -> tuple[list[Flag], str | None]:
    """Flags of a task or milestone, and the reason it has no dates."""
    nid = slot.node.id
    flags: list[Flag] = []
    reason: str | None = None
    issues = ctx.issues_by_node.get(nid, set())
    loops = [p for p in ctx.problems_of(nid) if p.code == "DEP_CYCLE"]
    sizing_not_used = any(
        p.field in ("duration", "effort") or p.code == "SIZING_CONFLICT"
        for p in ctx.not_used_of(nid)
    )
    no_dates = r is None or r.start is None
    if loops:
        flags.append(flag("cycle", "warning", "loop", loops[0].message))
        reason = f"Not scheduled {_DASH} in a dependency loop"
    elif no_dates and "TASK_UNSIZED" in issues:
        if sizing_not_used:
            reason = f"Not scheduled {_DASH} its sizing could not be used (see entries not used)"
        else:
            flags.append(
                flag(
                    "missing_sizing",
                    "gap",
                    "sizing",
                    "No duration or effort is given, so this task cannot be scheduled.",
                )
            )
            reason = f"Not scheduled {_DASH} sizing missing"
    elif no_dates and "TASK_NO_CAPACITY" in issues:
        needs = ctx.plan.needs_for(nid)
        need_text = ""
        if needs:
            listed = ", ".join(f"{n.role} × {n.count}" for n in needs)
            word = "need" if len(needs) == 1 else "needs"
            verb = "does" if len(needs) == 1 else "do"
            need_text = f" The staffing {word} ({listed}) {verb} not count as people."
        flags.append(
            flag(
                "missing_people",
                "gap",
                "people",
                "Not scheduled: effort task with no named people, so its duration cannot be "
                f"worked out.{need_text}",
            )
        )
        reason = f"Not scheduled {_DASH} people missing"
    elif no_dates and r is not None and r.status == "blocked":
        pred = _blocking_pred(ctx, nid)
        what = ctx.label(pred) if pred is not None and pred in ctx.row_ids else pred
        text = (
            f"Not scheduled: it waits for {what}, which has no dates."
            if what
            else "Not scheduled: a predecessor has no dates."
        )
        flags.append(flag("blocked", "warning", "blocked", text))
        reason = f"Not scheduled {_DASH} waits for {what or 'a predecessor'}, which has no dates"
    elif no_dates:
        reason = f"Not scheduled {_DASH} {r.reason}" if r is not None and r.reason else None
    if not no_dates and r is not None and not r.cost_complete and slot.kind == "task":
        missing = [
            ctx.names.get(p, p)
            for p in people
            if ctx.project.has_resource(p) and ctx.project.resource(p).hourly_rate is None
        ]
        if missing:
            flags.append(
                flag(
                    "incomplete",
                    "info",
                    "cost incomplete",
                    f"Cost incomplete: no hourly rate for {', '.join(missing)}.",
                )
            )
    flags.extend(_not_used_flags(ctx, nid, ("DEP_CYCLE",) if loops else ()))
    return flags, reason


def _listed(ctx: Context, ids: list[str], total: int) -> str:
    text = ", ".join(ctx.label(i) for i in ids[:_MAX_LISTED])
    if total > _MAX_LISTED:
        text += f" and {total - _MAX_LISTED} more"
    return text


def _rollup_flags(
    ctx: Context, slot: RowSlot, r: NodeResult | None, incomplete: tuple[list[str], int]
) -> list[Flag]:
    nid = slot.node.id
    flags: list[Flag] = []
    if slot.kind == "track":
        try:
            track = ctx.sprints.track(nid)
            flags.extend(_sprint_flag(f) for f in track.flags)
        except KeyError:
            pass
    if slot.kind == "sprint_series":
        try:
            series = ctx.sprints.series_result(nid)
            flags.extend(_sprint_flag(f) for f in series.flags)
            if series.finish_forecast and series.finish is not None:
                flags.append(
                    flag(
                        "forecast",
                        "info",
                        "forecast",
                        "The end of the series depends on forecast placements.",
                    )
                )
        except KeyError:
            pass
        for p in ctx.problems_of(nid):
            if p.code == "START_BEFORE_PROJECT":
                flags.append(flag("start_moved", "info", "start moved", p.message))
    ids, total = incomplete
    if total:
        flags.append(
            flag(
                "incomplete",
                "info",
                "incomplete",
                f"Includes tasks with missing inputs: {_listed(ctx, ids, total)}.",
            )
        )
    elif (
        r is not None and not r.cost_complete and not any(f["code"] == "incomplete" for f in flags)
    ):
        flags.append(
            flag(
                "incomplete",
                "info",
                "cost incomplete",
                "Cost incomplete: some people working on it have no hourly rate.",
            )
        )
    flags.extend(_not_used_flags(ctx, nid))
    return flags


def _sprint_flag(f: object) -> Flag:
    code = str(getattr(f, "code"))  # noqa: B009
    severity = str(getattr(f, "severity"))  # noqa: B009
    return flag(code, severity, str(getattr(f, "label")), str(getattr(f, "text")))  # type: ignore[arg-type]  # noqa: B009


# ---------------------------------------------------------------------------- rows


def _assignment_order(ctx: Context) -> dict[str, list[str]]:
    """Task ID -> person IDs in written order."""
    out: dict[str, list[str]] = {}
    for key in ctx.plan.assignments:
        task, _, person = key.rpartition("/")
        if ctx.project.has_node(task) and ctx.project.has_resource(person):
            out.setdefault(task, []).append(person)
    for a in ctx.project.assignments:
        lst = out.setdefault(a.task_id, [])
        if a.resource_id not in lst:
            lst.append(a.resource_id)
    return out


def row_dicts(
    ctx: Context,
    slots: list[RowSlot],
    overload_flags: Mapping[str, list[Flag]],
    prints: PlanPrints | None = None,
) -> list[Row]:
    """Contract rows, in display order.

    ``prints`` gives each row its ``fingerprint`` (the plan files' lines of the item); without
    it the rows have none.
    """
    order = _assignment_order(ctx)
    rows: list[Row] = []
    # Tasks without dates or with an incomplete cost, for the rollups' flags.
    incomplete_leaves: list[str] = []
    pending_rollups: list[tuple[int, RowSlot, NodeResult | None]] = []
    for slot in slots:
        nid = slot.node.id
        info = ctx.plan.wbs.get(nid)
        r = ctx.schedule.nodes.get(nid)
        people = order.get(nid, [])
        results, _, costed = _results(ctx, slot, people)
        row: Row = {
            "id": nid,
            "wbs": slot.wbs,
            "parent": slot.parent,
            "depth": slot.depth,
            "kind": slot.kind,
            "name": slot.node.name,
            "file": slot.file,
            "results": results,
        }
        description = info.description if info is not None else None
        if description is None and slot.kind == "sprint_series":
            for s in ctx.plan.sprint_series:
                if s.id == nid:
                    description = s.description
        if description:
            row["description"] = description
        if info is not None and info.objective:
            row["objective"] = info.objective
        if prints is not None:
            fingerprint = prints.item(slot.file, nid)
            if fingerprint is not None:
                row["fingerprint"] = fingerprint
        if info is not None:
            own = own_provenance(info.provenance)
            if own:
                row["provenance"] = own
        flags: list[Flag] = []
        if slot.kind in ("task", "milestone"):
            row["inputs"] = _inputs(ctx, slot.node, people)
            flags, reason = _task_flags(ctx, slot, r, costed, people)
            if reason is not None and results["start"] is None:
                results["reason"] = reason
            if slot.kind == "task" and (results["start"] is None or not results["cost_complete"]):
                incomplete_leaves.append(nid)
        else:
            pending_rollups.append((len(rows), slot, r))
        flags.extend(overload_flags.get(nid, []))
        tags = ctx.structures.by_node.get(nid)
        if tags:
            row["structures"] = dict(tags)
        dels = ctx.deliverables.by_task.get(nid)
        if dels:
            row["deliverables"] = list(dels)
        if flags:
            row["flags"] = flags
        rows.append(row)
    # Rollups: propagate incomplete leaves up the parents (deepest rows first).
    parent_of = {s.node.id: s.parent for s in slots}
    below: dict[str, tuple[list[str], int]] = {}
    for leaf in incomplete_leaves:
        p = parent_of.get(leaf)
        while p is not None:
            lst, n = below.get(p, ([], 0))
            if len(lst) < _MAX_LISTED:
                lst.append(leaf)
            below[p] = (lst, n + 1)
            p = parent_of.get(p)
    for index, slot, r in pending_rollups:
        found = below.get(slot.node.id, ([], 0))
        flags = _rollup_flags(ctx, slot, r, found)
        flags.extend(rows[index].get("flags", []))
        if flags:
            rows[index]["flags"] = flags
    return rows


# --------------------------------------------------------------------- dependencies


def dependency_dicts(ctx: Context) -> list[Dependency]:
    """Dependencies used by the schedule, as written, in file order."""
    series_deps = {d.id: d for d in ctx.plan.series_dependencies}
    mpd = ctx.axis.minutes_per_day
    out: list[Dependency] = []
    for dep_id, entry in ctx.plan.dependencies.items():
        if dep_id in ctx.sprints.rewired:
            d = series_deps.get(dep_id)
            if d is None:
                continue
            pred, succ = ctx.sprints.rewired[dep_id]
        elif ctx.project.has_dependency(dep_id) and dep_id not in series_deps:
            d = ctx.project.dependency(dep_id)
            pred, succ = d.pred_id, d.succ_id
        else:
            continue
        if pred not in ctx.row_ids or succ not in ctx.row_ids:
            continue
        item: Dependency = {"id": dep_id, "pred": pred, "succ": succ, "type": d.type.value}
        if d.lag.value != 0:
            item["lag"] = time_qty(d.lag)
            try:
                minutes = d.lag.to_minutes(mpd)
            except (ArithmeticError, ValueError, OverflowError):
                minutes = 0
            item["lag_days"] = dec(Decimal(minutes) / Decimal(mpd), DAYS)
        p = provenance_dict(entry.provenance)
        if p is not None:
            item["provenance"] = p
        out.append(item)
    return out
