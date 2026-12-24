"""``build_snapshot(folder)``: a plan folder -> the viewer snapshot (``contract/``).

Pipeline
--------
1. **Load** the folder with the tolerant loader (:func:`~project_planner.planfiles.load_folder`,
   cached per file). A folder without a plan gives a normal snapshot in state ``empty``.
2. **Link** deliverables and structures (:func:`~project_planner.links.attach_deliverables`,
   :func:`~project_planner.links.attach_structures`). Requirements and the register are not
   linked to anything (D48): they are read as the loader gave them (:mod:`._register`).
3. **Plan sprints** (:func:`~project_planner.sprints.plan_sprints`): it expands the sprint series
   into engine nodes and **schedules** the expanded project; that schedule is the one used
   everywhere (no second engine run).
4. **Analyse**: rows and flags (:mod:`._rows`), the day axis, loading per person and team loading
   (:mod:`project_planner.analysis`), costs in the report unit, deliverable dates, sprint board
   (:mod:`._sprints`), gaps, totals with their completeness, the not-used list (:mod:`._problems`).

The result is a plain ``dict`` (the generated ``Snapshot`` TypedDict) that validates against
``contract/snapshot.schema.json`` for every folder, broken ones included: entries that cannot be
used are left out or defaulted by the layers below and listed in ``problems`` (D35). It is
deterministic: the same files (and ``meta_extra``) give the same snapshot; only
``meta.generated_at`` follows the clock when ``meta_extra`` does not give it.

``meta``
--------
``folder``, ``branch``, ``last_change``, ``generated_at`` and ``snapshot_id`` may be supplied by
the service in ``meta_extra`` (it overwrites ``snapshot_id``, ``folder`` and ``branch`` anyway).
Standalone: ``folder`` is the absolute folder, ``branch`` and ``last_change`` are null,
``snapshot_id`` is derived from the fingerprint (a hash of the plan files' paths and bytes).

State: ``empty`` without a plan; ``incomplete`` when any gap, entry not used, or incomplete
finish or cost exists; ``ready`` otherwise.

Regenerating the golden files of the tests: ``python tests/snapshot/make_golden.py``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from project_planner.analysis.axis import DayAxis, day_axis, non_working_spans
from project_planner.analysis.loading import (
    Daily,
    daily_sum,
    overload_spans,
    person_daily,
    spread,
)
from project_planner.analysis.numbers import (
    DAYS,
    MONEY,
    PERCENT,
    UNIT,
    dec,
    fmt_date,
    fmt_datetime,
)
from project_planner.edits.plan_settings import calendar_fingerprint, person_fingerprints
from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.config import DEFAULT_CONFIG
from project_planner.engine.model import (
    NodeKind,
    Project,
    SizingMode,
    WbsNode,
    Weekday,
    WorkUnit,
)
from project_planner.engine.schedule import schedule as engine_schedule
from project_planner.links import (
    DeliverableLinks,
    StructureLinks,
    attach_deliverables,
    attach_structures,
    deliverable_dates,
)
from project_planner.planfiles import load_folder, plan_found
from project_planner.planfiles.model import (
    PLAN_FILE,
    Fallback,
    LoadedPlan,
    Problem,
)
from project_planner.snapshot._context import Context, flag, provenance_dict, span_text
from project_planner.snapshot._fingerprints import PlanPrints
from project_planner.snapshot._origins import proposed_values
from project_planner.snapshot._problems import listed, not_used, problem_dict
from project_planner.snapshot._register import (
    empty_register,
    empty_requirements,
    register,
    requirements,
    sow_register,
    std_register,
)
from project_planner.snapshot._rows import (
    _not_used_flags,
    dependency_dicts,
    layout_rows,
    row_dicts,
)
from project_planner.snapshot._sprints import sprint_parts
from project_planner.snapshot.types import (
    BacklogItem,
    Deliverable,
    Flag,
    Gap,
    LastChange,
    Loading,
    Meta,
    NeedSummary,
    Overload,
    OverloadTask,
    Person,
    PersonLoading,
    ProjectSettings,
    Row,
    Snapshot,
    SnapshotState,
    Team,
    Totals,
)
from project_planner.snapshot.types import (
    Project as ProjectDict,
)
from project_planner.sprints import GeneratedRole, SprintPlan, plan_sprints

__all__ = ["SCHEMA_VERSION", "build_snapshot"]

SCHEMA_VERSION: Final = "2.0"
"""Contract version this builder produces (``meta.schema_version``)."""

_CHANGE_AUTHORS = ("assistant", "owner-chat", "owner-viewer", "file")
_ZERO = Decimal(0)
_HUNDRED = Decimal(100)
_HIDDEN_ROLES = (
    GeneratedRole.SPRINT,
    GeneratedRole.SERIES_START,
    GeneratedRole.SERIES_END,
    GeneratedRole.ANCHOR,
)


def build_snapshot(folder: str | Path, *, meta_extra: Mapping[str, Any] | None = None) -> Snapshot:
    """Build the viewer snapshot of a plan folder.

    Args:
        folder: The plan folder.
        meta_extra: Optional ``meta`` values from the service: ``folder``, ``branch``,
            ``last_change`` (``{file, time, author}``, and ``by`` and ``summary`` when the
            service knows them), ``generated_at``, ``snapshot_id``, ``in_git`` (a bool;
            else found by looking for ``.git`` in the folder and its parents).

    Returns:
        A schema-valid :class:`~project_planner.snapshot.types.Snapshot`. Never raises for
        file content: entries that cannot be used are listed in ``problems``.
    """
    extra = dict(meta_extra or {})
    plan = load_folder(folder)
    fingerprint = _fingerprint(Path(plan.folder), plan.files)
    if not plan_found(plan):
        return _empty(plan, fingerprint, extra)
    ctx = _context(plan)
    return _assemble(ctx, fingerprint, extra)


# ------------------------------------------------------------------------- pipeline


def _link(plan: LoadedPlan) -> tuple[LoadedPlan, DeliverableLinks, StructureLinks]:
    dels = attach_deliverables(plan)
    structs = attach_structures(dels.plan)
    return structs.plan, dels, structs


def _calc_problem(file: str, exc: BaseException) -> Problem:
    return Problem(
        file=file,
        line=None,
        item_id=None,
        field=None,
        code="CALCULATION_FAILED",
        message=f"this part of the plan could not be calculated ({type(exc).__name__}: {exc})",
        expected=None,
        fallback=Fallback.LEFT_OUT,
    )


def _plan_sprints(plan: LoadedPlan) -> tuple[SprintPlan, tuple[Problem, ...]]:
    """The sprint layer's plan, with fallbacks so a schedule always exists."""
    try:
        return plan_sprints(plan), ()
    except Exception as exc:
        failed = _calc_problem(PLAN_FILE, exc)
    try:
        return SprintPlan(project=plan.project, schedule=engine_schedule(plan.project)), (failed,)
    except Exception:
        bare = _bare(plan.project)
        return SprintPlan(project=bare, schedule=engine_schedule(bare)), (failed,)


def _bare(project: Project) -> Project:
    nodes = tuple(
        WbsNode(n.id, n.name, n.kind, n.parent_id, n.order, SizingMode.NONE, None)
        for n in project.nodes
    )
    return replace(project, nodes=nodes, assignments=(), dependencies=())


def _context(plan: LoadedPlan) -> Context:
    lp, dels, structs = _link(plan)
    sp, extra_problems = _plan_sprints(lp)
    project = sp.project
    problems = (*lp.problems, *sp.problems, *extra_problems)
    names: dict[str, str] = {}
    for n in project.nodes:
        names[n.id] = n.name
    for r in project.resources:
        names[r.id] = r.name
    for d in lp.deliverables:
        names[d.id] = d.name
    for s in lp.structures:
        names[s.id] = s.name
    for series in lp.sprint_series:
        names[series.id] = series.name
        for t in series.tracks:
            names[t.id] = t.name
    for b in lp.backlog:
        names[b.id] = b.name
    hidden = frozenset(g for g, gen in sp.generated.items() if gen.role in _HIDDEN_ROLES)
    sprint_track: dict[str, str] = {}
    for g, gen in sp.generated.items():
        if gen.role is GeneratedRole.SPRINT and project.has_node(g):
            parent = project.node(g).parent_id
            if parent is not None:
                sprint_track[g] = parent
    return Context(
        plan=lp,
        deliverables=dels,
        structures=structs,
        sprints=sp,
        project=project,
        schedule=sp.schedule,
        axis=WorkingAxis(project.calendar, project.start),
        hours_per_unit=WorkUnit(project.cost_report_unit).hours_per_unit(project.calendar),
        problems=problems,
        not_used=tuple(not_used(problems)),
        names=names,
        hidden=hidden,
        sprint_track=sprint_track,
    )


def _assemble(ctx: Context, fingerprint: str, extra: dict[str, Any]) -> Snapshot:
    slots = layout_rows(ctx)
    days = _days(ctx)
    people_order = _people_order(ctx)
    loading, team, row_overloads, person_overloads = _loading(ctx, days, people_order)
    prints = PlanPrints(ctx.plan.folder)
    rows = row_dicts(ctx, slots, row_overloads, prints)
    people = _people(ctx, people_order, person_overloads)
    sprints, bars = sprint_parts(ctx, prints)
    deliverables = _deliverables(ctx)
    dependencies = dependency_dicts(ctx)
    problems = [problem_dict(p, ctx.names) for p in listed(ctx.problems)]
    gaps = _gaps(rows, people, sprints["backlog"], deliverables)
    totals = _totals(ctx, rows, gaps, len(ctx.not_used), sprints, len(deliverables))
    state: SnapshotState = "ready"
    if gaps or ctx.not_used or not totals["finish_complete"] or not totals["cost_complete"]:
        state = "incomplete"
    return {
        "meta": _meta(ctx.plan, fingerprint, extra, state),
        "project": _project(ctx, prints, extra),
        "people": people,
        "rows": rows,
        "bars": bars,
        "dependencies": dependencies,
        "calendar": {
            "start": fmt_date(days.start),
            "end": fmt_date(days.end),
            "non_working": non_working_spans(ctx.project.calendar, days),  # type: ignore[typeddict-item]
        },
        "loading": loading,
        "team": team,
        "requirements": requirements(ctx.plan),
        "register": register(ctx.plan),
        "sow_register": sow_register(ctx.plan),
        "std_register": std_register(ctx.plan),
        "deliverables": deliverables,
        "sprints": sprints,
        "problems": problems,
        "gaps": gaps,
        "totals": totals,
        "proposed": proposed_values(
            ctx, rows, dependencies, people, deliverables, sprints["backlog"]
        ),
    }


# ----------------------------------------------------------------------------- meta


def _fingerprint(root: Path, files: tuple[str, ...]) -> str:
    h = hashlib.sha256()
    for rel in files:
        h.update(rel.encode("utf-8") + b"\0")
        try:
            h.update((root / rel).read_bytes())
        except OSError:
            h.update(b"\0unreadable")
        h.update(b"\0")
    return "sha256:" + h.hexdigest()


def _now() -> str:
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def _meta(plan: LoadedPlan, fingerprint: str, extra: dict[str, Any], state: SnapshotState) -> Meta:
    last = extra.get("last_change")
    last_change: LastChange | None = None
    if isinstance(last, Mapping) and {"file", "time"} <= set(last):
        author = last.get("author")
        last_change = {
            "file": str(last["file"]),
            "time": str(last["time"]),
            "author": None if author is None else str(author),
        }
        by = last.get("by")
        if by in _CHANGE_AUTHORS:
            last_change["by"] = by
        summary = last.get("summary")
        if isinstance(summary, str) and summary:
            last_change["summary"] = summary
    branch = extra.get("branch")
    return {
        "schema_version": SCHEMA_VERSION,
        "snapshot_id": str(extra.get("snapshot_id") or fingerprint.removeprefix("sha256:")[:16]),
        "fingerprint": fingerprint,
        "generated_at": str(extra.get("generated_at") or _now()),
        "state": state,
        "folder": str(extra.get("folder") or plan.folder),
        "branch": None if branch is None else str(branch),
        "plan_format": plan.format_version,
        "last_change": last_change,
    }


def _empty(plan: LoadedPlan, fingerprint: str, extra: dict[str, Any]) -> Snapshot:
    problems = [problem_dict(p, {}) for p in listed(plan.problems)]
    not_shown = sum(1 for p in problems if p["fallback"] != "reported")
    return {
        "meta": _meta(plan, fingerprint, extra, "empty"),
        "project": None,
        "people": [],
        "rows": [],
        "bars": [],
        "dependencies": [],
        "calendar": {"start": None, "end": None, "non_working": []},
        "loading": {"people": [], "needs": []},
        "team": {"team_size": "0", "named": [], "needs": []},
        "requirements": empty_requirements(),
        "register": empty_register(),
        "deliverables": [],
        "sprints": {"series": [], "backlog": []},
        "problems": problems,
        "gaps": [],
        "proposed": [],
        "totals": {
            "start": None,
            "finish": None,
            "finish_complete": False,
            "working_span_days": None,
            "calendar_span_days": None,
            "effort_days": None,
            "effort_complete": True,
            "cost": None,
            "cost_complete": True,
            "work": None,
            "missing_rates": [],
            "counts": {
                "nodes": 0,
                "tasks": 0,
                "milestones": 0,
                "gaps": 0,
                "not_shown": not_shown,
                "sprint_series": 0,
                "sprints": 0,
                "deliverables": 0,
            },
        },
    }


# -------------------------------------------------------------------------- project


def _plan_text(ctx: Context, name: str) -> str | None:
    """A plan file's text as on disk (for edit fingerprints), or ``None``."""
    try:
        return (Path(ctx.plan.folder) / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def in_git(folder: str | Path) -> bool:
    """Whether ``folder`` is in a Git repository: it or a parent holds ``.git`` (a directory,
    or the file of a linked worktree). Looks at the file system only; never runs ``git``."""
    try:
        start = Path(folder).resolve()
    except OSError:
        return False
    for candidate in (start, *start.parents):
        try:
            if (candidate / ".git").exists():
                return True
        except OSError:
            return False
    return False


def _project(ctx: Context, prints: PlanPrints, extra: Mapping[str, Any]) -> ProjectDict:
    p = ctx.project
    cal = p.calendar
    used = ctx.plan.defaults_used
    origin = ctx.axis.to_datetime(0, "start")
    note = None
    if origin.date() != p.start:
        note = (
            f"The project start {fmt_date(p.start)} ({Weekday.of(p.start).value}) is not a "
            f"working day; work starts on {Weekday.of(origin.date()).value} "
            f"{fmt_date(origin.date())} at {origin.hour:02d}:{origin.minute:02d}."
        )

    def d(key: str) -> bool:
        return key in used

    settings: ProjectSettings = {
        "start": {"value": fmt_date(p.start), "default": False, "file": PLAN_FILE},
        "working_weekdays": {
            "value": [w.value for w in Weekday.ordered(cal.working_weekdays)],
            "default": d("calendar.working_weekdays"),
            "file": PLAN_FILE,
        },
        "workday_start": {
            "value": f"{cal.workday_start.hour:02d}:{cal.workday_start.minute:02d}",
            "default": d("calendar.workday_start"),
            "file": PLAN_FILE,
        },
        "hours_per_day": {
            "value": dec(cal.hours_per_day, UNIT),
            "default": d("calendar.hours_per_day"),
            "file": PLAN_FILE,
        },
        "working_days_per_year": {
            "value": cal.working_days_per_year,
            "default": d("calendar.working_days_per_year"),
            "file": PLAN_FILE,
        },
        "holidays": {
            "value": [{"date": fmt_date(h.date), "name": h.name} for h in cal.holidays],
            "default": not cal.holidays or d("calendar.holidays"),
            "file": PLAN_FILE,
        },
        "exceptions": {
            "value": [
                {"date": fmt_date(e.date), "kind": e.kind.value, "name": e.name}
                for e in cal.exceptions
            ],
            "default": not cal.exceptions or d("calendar.exceptions"),
            "file": PLAN_FILE,
        },
        "currency": {"value": p.currency, "default": d("project.currency"), "file": PLAN_FILE},
        "cost_report_unit": {
            "value": p.cost_report_unit.value,
            "default": d("project.cost_report_unit"),
            "file": PLAN_FILE,
        },
        "max_assignment_percent": {
            "value": dec(DEFAULT_CONFIG.max_assignment_percent, UNIT),
            "default": True,
            "file": PLAN_FILE,
        },
    }
    out: ProjectDict = {
        "id": p.id,
        "name": p.name,
        "file": PLAN_FILE,
        "settings": settings,
        "schedule_start": fmt_datetime(origin),
        "start_note": note,
    }
    plan_text = _plan_text(ctx, PLAN_FILE)
    calendar_print = calendar_fingerprint(plan_text) if plan_text is not None else None
    if calendar_print is not None:
        out["calendar_fingerprint"] = calendar_print
    project_print = prints.project()
    if project_print is not None:
        out["fingerprint"] = project_print
    given = extra.get("in_git")
    out["in_git"] = given if isinstance(given, bool) else in_git(ctx.plan.folder)
    return out


# --------------------------------------------------------------------- day axis


def _days(ctx: Context) -> DayAxis:
    first = ctx.project.start
    last = ctx.project.start
    for r in ctx.schedule.nodes.values():
        if r.start is not None and r.start.date() < first:
            first = r.start.date()
        if r.finish is not None and r.finish.date() > last:
            last = r.finish.date()
    return day_axis(ctx.axis, first, last)


# -------------------------------------------------------------------------- people


def _people_order(ctx: Context) -> list[str]:
    order = [pid for pid in ctx.plan.people if ctx.project.has_resource(pid)]
    known = set(order)
    order += [r.id for r in ctx.project.resources if r.id not in known]
    return order


def _people(
    ctx: Context, order: list[str], overload_flags: Mapping[str, list[Flag]]
) -> list[Person]:
    out: list[Person] = []
    prints: dict[str, dict[str, str]] = {}

    def person_print(file: str, pid: str) -> str | None:
        if file not in prints:
            text = _plan_text(ctx, file)
            prints[file] = person_fingerprints(text, file) if text is not None else {}
        return prints[file].get(pid)

    for pid in order:
        res = ctx.project.resource(pid)
        info = ctx.plan.people.get(pid)
        rate = res.hourly_rate
        person: Person = {
            "id": pid,
            "name": res.name,
            "role": info.role if info is not None else None,
            "count": 1,
            "hourly_rate": dec(rate, UNIT) if rate is not None else None,
            "rate": dec(rate * ctx.hours_per_unit, UNIT) if rate is not None else None,
            "file": info.location.file if info is not None else PLAN_FILE,
        }
        if info is not None and info.description is not None:
            person["description"] = info.description
        if info is not None:
            fp = person_print(info.location.file, pid)
            if fp is not None:
                person["fingerprint"] = fp
        if info is not None:
            prov = provenance_dict(
                info.provenance.get("hourly_rate") or info.provenance.get("item")
            )
            if prov is not None:
                person["provenance"] = prov
        flags: list[Flag] = []
        if rate is None:
            flags.append(
                flag(
                    "missing_rate",
                    "gap",
                    "rate",
                    f"{res.name} has no hourly rate: the cost of their work is unknown and cost "
                    f"totals are incomplete. No rate is assumed.",
                )
            )
        flags.extend(overload_flags.get(pid, []))
        flags.extend(_not_used_flags(ctx, pid))
        if flags:
            person["flags"] = flags
        out.append(person)
    return out


# ------------------------------------------------------------------------- loading


def _series_text(
    values: Daily, places: int, memo: dict[Decimal, str] | None = None
) -> list[str | None]:
    """Display text of a daily series (most values repeat: formatted once each)."""
    seen: dict[Decimal, str] = {} if memo is None else memo
    out: list[str | None] = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        text = seen.get(v)
        if text is None:
            text = seen[v] = dec(v, places)
        out.append(text)
    return out


def _loading(
    ctx: Context, days: DayAxis, order: list[str]
) -> tuple[Loading, Team, dict[str, list[Flag]], dict[str, list[Flag]]]:
    sched = ctx.schedule
    axis = ctx.axis
    people: list[PersonLoading] = []
    avgs: list[Daily] = []
    # row -> person -> (peak, start, finish, other rows) of the highest overload span
    row_over: dict[str, dict[str, tuple[Decimal, Any, Any, list[str]]]] = {}
    person_flags: dict[str, list[Flag]] = {}
    memo: dict[Decimal, str] = {}
    for pid in order:
        segments = sched.loading.get(pid, ())
        avg, peak = person_daily(segments, axis, days)
        avgs.append(avg)
        avg_text = _series_text(avg, PERCENT, memo)
        peak_text = _series_text(peak, PERCENT, memo)
        overloads: list[Overload] = []
        for span in overload_spans(segments):
            start = axis.to_datetime(span.start, "start")
            finish = axis.to_datetime(span.end, "finish")
            tasks = _overload_tasks(ctx, pid, span.task_ids)
            overloads.append(
                {
                    "start": fmt_datetime(start),
                    "finish": fmt_datetime(finish),
                    "peak": dec(span.peak, PERCENT),
                    "tasks": tasks,
                }
            )
            rows_in = [t["task"] for t in tasks]
            for row in rows_in:
                best = row_over.setdefault(row, {}).get(pid)
                if best is None or span.peak > best[0]:
                    others = [r for r in rows_in if r != row]
                    row_over[row][pid] = (span.peak, start, finish, others)
        top = max((s.percent for s in segments), default=_ZERO)
        task_rows = sorted(
            {
                task_row
                for a in ctx.project.assignments_for_resource(pid)
                if (task_row := ctx.row_of(a.task_id)) is not None
            },
            key=lambda r: ctx.row_ids.get(r, 0),
        )
        entry: PersonLoading = {
            "person": pid,
            "peak_percent": dec(top, PERCENT),
            "overloaded": top > _HUNDRED,
            "avg": avg_text,
            "overloads": overloads,
            "tasks": task_rows,
        }
        if peak_text != avg_text:
            entry["peak"] = peak_text
        people.append(entry)
        if overloads:
            worst = max(overloads, key=lambda o: Decimal(o["peak"]))
            name = ctx.names.get(pid, pid)
            more = f" ({len(overloads)} periods in all)" if len(overloads) > 1 else ""
            person_flags[pid] = [
                flag(
                    "overload",
                    "warning",
                    f"{dec(top, PERCENT)}%",
                    f"{name} is loaded above 100%, up to {worst['peak']}% from "
                    f"{worst['start'].replace('T', ' ')} to {worst['finish'].replace('T', ' ')}"
                    f"{more}. Overloads are shown, never levelled.",
                )
            ]
    row_flags: dict[str, list[Flag]] = {}
    for row, by_person in row_over.items():
        for pid, (top_pct, start, finish, others) in by_person.items():
            with_text = f" (with {', '.join(ctx.label(o) for o in others)})" if others else ""
            row_flags.setdefault(row, []).append(
                flag(
                    "overload",
                    "warning",
                    f"{dec(top_pct, PERCENT)}%",
                    f"{ctx.names.get(pid, pid)} is loaded at {dec(top_pct, PERCENT)}% on "
                    f"{span_text(start, finish)}{with_text}.",
                )
            )
    named = daily_sum(avgs, days, Decimal("0.01"))
    needs_series = spread(_need_intervals(ctx), axis, days)
    team: Team = {
        "team_size": str(len(order)),
        "named": _series_text(named, PERCENT),
        "needs": _series_text(needs_series, PERCENT),
    }
    return {"people": people, "needs": _need_summaries(ctx)}, team, row_flags, person_flags


def _overload_tasks(ctx: Context, pid: str, task_ids: tuple[str, ...]) -> list[OverloadTask]:
    merged: dict[str, list[Any]] = {}  # row -> [percent, start, finish]
    for tid in task_ids:
        row = ctx.row_of(tid)
        r = ctx.schedule.nodes.get(tid)
        if row is None or r is None or r.start is None or r.finish is None:
            continue
        try:
            percent = ctx.project.assignment(tid, pid).percent
        except LookupError:
            continue
        cur = merged.get(row)
        if cur is None:
            merged[row] = [percent, r.start, r.finish]
        else:
            cur[0] = max(cur[0], percent)
            cur[1] = min(cur[1], r.start)
            cur[2] = max(cur[2], r.finish)
    out: list[OverloadTask] = [
        {
            "task": row,
            "percent": dec(v[0], UNIT),
            "start": fmt_datetime(v[1]),
            "finish": fmt_datetime(v[2]),
        }
        for row, v in merged.items()
    ]
    out.sort(key=lambda t: (t["start"], ctx.row_ids.get(t["task"], 0)))
    return out


def _need_intervals(ctx: Context) -> list[tuple[int, int, Decimal]]:
    out: list[tuple[int, int, Decimal]] = []
    for need in ctx.plan.needs:
        r = ctx.schedule.nodes.get(need.task_id)
        if r is None or r.start_minutes is None or r.finish_minutes is None:
            continue
        out.append((r.start_minutes, r.finish_minutes, need.fte))
    return out


def _need_summaries(ctx: Context) -> list[NeedSummary]:
    grouped: dict[tuple[str, str], list[str]] = {}
    for need in ctx.plan.needs:
        if need.task_id not in ctx.row_ids:
            continue
        key = (need.role, dec(need.fte, UNIT))
        tasks = grouped.setdefault(key, [])
        if need.task_id not in tasks:
            tasks.append(need.task_id)
    return [
        {"role": role, "count": count, "tasks": tasks} for (role, count), tasks in grouped.items()
    ]


# ---------------------------------------------------------------------- deliverables


def _deliverables(ctx: Context) -> list[Deliverable]:
    links = ctx.deliverables
    dates = deliverable_dates(links, ctx.schedule)
    out: list[Deliverable] = []
    for item in links.items:
        d = item.deliverable
        date = dates.get(item.id)
        entry: Deliverable = {
            "id": item.id,
            "name": d.name,
            "file": d.location.file,
            "tasks": list(item.task_ids),
            "milestone": item.milestone_id,
            "date": fmt_datetime(date) if date is not None else None,
        }
        prov = provenance_dict(d.provenance.get("item"))
        if prov is not None:
            entry["provenance"] = prov
        flags: list[Flag] = []
        if item.no_producer:
            flags.append(
                flag(
                    "no_producer",
                    "gap",
                    "producer",
                    f"No task or milestone produces {d.name}, so its date is not known.",
                )
            )
        flags.extend(_not_used_flags(ctx, item.id))
        if flags:
            entry["flags"] = flags
        out.append(entry)
    return out


# ----------------------------------------------------------------- gaps and totals


def _gaps(
    rows: list[Row],
    people: list[Person],
    backlog: list[BacklogItem],
    deliverables: list[Deliverable],
) -> list[Gap]:
    out: list[Gap] = []

    def add(item: str, kind: str, name: str, file: str, flags: list[Flag]) -> None:
        missing = [f for f in flags if f["severity"] == "gap"]
        if missing:
            out.append(
                {"item": item, "item_kind": kind, "name": name, "file": file, "missing": missing}  # type: ignore[typeddict-item]
            )

    for row in rows:
        add(
            row["id"],
            "track" if row["kind"] == "track" else "row",
            row["name"],
            row["file"],
            row.get("flags", []),
        )
    for p in people:
        add(p["id"], "person", p["name"], p["file"], p.get("flags", []))
    for b in backlog:
        add(b["id"], "backlog_item", b["name"], b["file"], b.get("flags", []))
    for d in deliverables:
        add(d["id"], "deliverable", d["name"], d["file"], d.get("flags", []))
    return out


def _totals(
    ctx: Context,
    rows: list[Row],
    gaps: list[Gap],
    not_shown: int,
    sprints: Any,
    n_deliverables: int,
) -> Totals:
    sched = ctx.schedule
    first = None
    last = None
    for r in sched.nodes.values():
        if r.start_minutes is not None and (first is None or r.start_minutes < first[0]):
            first = (r.start_minutes, r.start)
        if r.finish_minutes is not None and (last is None or r.finish_minutes > last[0]):
            last = (r.finish_minutes, r.finish)
    series_complete = all(
        s.not_planned_days == 0
        and s.unestimated == 0
        and all(sp.start is not None for sp in s.sprints)
        and s.start is not None
        for s in ctx.sprints.series
    )
    finish_complete = bool(sched.complete and last is not None and series_complete)
    mpd = Decimal(ctx.axis.minutes_per_day)
    tasks = [r for r in rows if r["kind"] == "task"]
    effort_complete = all(r["results"]["effort_days"] is not None for r in tasks)
    finish = last[1] if last is not None else None
    origin = ctx.axis.origin
    missing_rates = [
        pid for pid in _people_order(ctx) if ctx.project.resource(pid).hourly_rate is None
    ]
    n_sprints = sum(len(s["sprints"]) for s in sprints["series"])
    leaf_tasks = [n for n in ctx.project.nodes if n.kind is NodeKind.TASK]
    return {
        "start": fmt_datetime(first[1]) if first is not None and first[1] is not None else None,
        "finish": fmt_datetime(finish) if finish is not None else None,
        "finish_complete": finish_complete,
        "working_span_days": dec(Decimal(last[0]) / mpd, DAYS) if last is not None else None,
        "calendar_span_days": (
            str((finish.date() - origin).days + 1) if finish is not None else None
        ),
        "effort_days": dec(sched.effort_days, DAYS)
        if sched.effort_days is not None
        else ("0" if not leaf_tasks else None),
        "effort_complete": effort_complete,
        "cost": dec(sched.total_cost, MONEY),
        "cost_complete": sched.cost_complete,
        "work": dec(sched.work_qty, UNIT),
        "missing_rates": missing_rates,
        "counts": {
            "nodes": len(rows),
            "tasks": len(tasks),
            "milestones": sum(1 for r in rows if r["kind"] == "milestone"),
            "gaps": sum(len(g["missing"]) for g in gaps),
            "not_shown": not_shown,
            "sprint_series": len(sprints["series"]),
            "sprints": n_sprints,
            "deliverables": n_deliverables,
        },
    }
