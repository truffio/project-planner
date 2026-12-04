"""Orchestration: :func:`plan_sprints`.

Algorithm
---------
1. **Backlog** (:mod:`.backlog`): leaves, estimates in person-days, the series and
   tracks each item may go to, explicit placements (checked; an item placed twice
   counts nowhere).
2. **Teams**: each track's usable members (known person, percent within the
   engine's range, once per track). A track without any has no capacity.
3. **Series dependencies** are rewired onto the series' start/end milestones
   (:mod:`.expand`); those closing a loop through a series are left out and reported.
4. **Series starts**, in rounds. A series' start minute depends only on what its
   start milestone depends on. In each round, the series whose start does not
   depend on any series still unresolved are *ready*; the nodes their start
   milestones depend on are scheduled as a sub-project (no schedule at all when a
   start depends on nothing but the project start or its fixed date). For each
   ready series the start gives the sprint windows, hence capacities, hence the
   forecast, hence the number of sprints per track and their durations: the series
   is resolved and expanded for later rounds. Loops through series having been
   removed, the relation "depends on" between series is acyclic, so each round
   resolves at least one series: at most one round per series (one in the common
   case of a single series or independent series).
5. **Final**: the fully expanded project is scheduled once; sprint and series dates
   come from that schedule (checked against the windows computed in step 4).

Typical cost: two engine schedules (a small sub-project, then the whole project);
one when no series start depends on other items.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.config import DEFAULT_CONFIG, Config
from project_planner.engine.errors import Severity
from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import Calendar, Dependency
from project_planner.engine.results import ScheduleResult
from project_planner.engine.schedule import schedule
from project_planner.planfiles.model import (
    Fallback,
    LoadedPlan,
    Problem,
    ProblemCode,
    SprintSeries,
    Track,
    TrackMember,
    sprint_id,
)
from project_planner.sprints.backlog import (
    BacklogAnalysis,
    SprintKey,
    already_reported,
    analyse_backlog,
)
from project_planner.sprints.expand import (
    SeriesLayout,
    ancestors,
    anchor_node_id,
    break_loops,
    end_node_id,
    expand_project,
    start_node_id,
    subproject,
    usable_series_dependencies,
)
from project_planner.sprints.forecast import (
    DEFAULT_MAX_SPRINTS,
    ForecastItem,
    ForecastResult,
    forecast,
)
from project_planner.sprints.model import (
    BacklogItemResult,
    Flag,
    FlagCode,
    FlagSeverity,
    PlacementKind,
    SeriesResult,
    SprintCard,
    SprintPlan,
    SprintResult,
    SprintState,
    TrackResult,
)
from project_planner.sprints.windows import SprintClock, capacity, nominal_working_days

__all__ = ["plan_sprints"]


def _dec(value: Fraction) -> Decimal:
    """Exact when the fraction is a terminating decimal; else 28 significant digits."""
    if value.denominator == 1:
        return Decimal(value.numerator)
    return Decimal(value.numerator) / Decimal(value.denominator)


def fmt(value: Decimal) -> str:
    """``Decimal`` as short plain text: ``24``, ``26.5``, ``-2.5``."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


@dataclass(slots=True)
class _SeriesCalc:
    """Everything computed for one resolved series."""

    series: SprintSeries
    clock: SprintClock
    members: dict[str, tuple[TrackMember, ...]]
    usable: frozenset[str]
    focus: Fraction
    counts: dict[str, int]
    explicit_last: dict[str, int]
    result: ForecastResult
    not_forecast_reason: dict[str, str]

    def capacity(self, track_id: str, index: int) -> Fraction:
        if track_id not in self.usable:
            return Fraction(0)
        percents = [Fraction(m.percent) for m in self.members[track_id]]
        return capacity(self.clock.working_days(index), percents, self.focus)

    def layout(self, anchor_minutes: int | None) -> SeriesLayout:
        return SeriesLayout(
            series=self.series,
            sprint_minutes={
                t.id: tuple(self.clock.minutes(i) for i in range(1, self.counts[t.id] + 1))
                for t in self.series.tracks
            },
            members=self.members,
            anchor_minutes=anchor_minutes,
        )


def _members(
    plan: LoadedPlan, track: Track, config: Config
) -> tuple[tuple[TrackMember, ...], list[Problem]]:
    """Usable members of a track and the problems of the others."""
    out: list[TrackMember] = []
    problems: list[Problem] = []
    seen: set[str] = set()
    top = config.max_assignment_percent
    for m in track.members:
        code: str | None = None
        message = ""
        if not plan.project.has_resource(m.person_id):
            code = ProblemCode.UNKNOWN_REF
            message = f"{m.person_id!r} in track {track.id} is not a person of the plan"
        elif not Decimal(0) < m.percent <= top:
            code = "ASSIGN_PERCENT_RANGE"
            message = (
                f"{m.person_id} in track {track.id} at {fmt(m.percent)}% is outside (0, {fmt(top)}]"
            )
        elif m.person_id in seen:
            code = ProblemCode.DUPLICATE_ENTRY
            message = f"{m.person_id} is listed twice in track {track.id}; the first entry is used"
        if code is None:
            seen.add(m.person_id)
            out.append(m)
            continue
        problems.append(
            Problem(
                file=m.location.file,
                line=m.location.line,
                item_id=track.id,
                field="members",
                code=code,
                message=message,
                fallback=Fallback.LEFT_OUT,
            )
        )
    return tuple(out), problems


def _anchor_minutes(series: SprintSeries, plan: LoadedPlan, axis: WorkingAxis) -> int | None:
    if series.start is None:
        return None
    minutes = axis.first_working_minute(series.start)
    return minutes if minutes > 0 else None


def _resolve(
    series: SprintSeries,
    start_minute: int | None,
    analysis: BacklogAnalysis,
    members: dict[str, tuple[TrackMember, ...]],
    plan: LoadedPlan,
    axis: WorkingAxis,
) -> _SeriesCalc:
    """Windows, capacities and forecast of one series starting at ``start_minute``."""
    clock = SprintClock(axis, plan.project.calendar, series.sprint_length_weeks, start_minute)
    track_ids = [t.id for t in series.tracks]
    usable = frozenset(t for t in track_ids if members.get(t))
    explicit_keys = set(analysis.sprint_items)
    calc = _SeriesCalc(
        series=series,
        clock=clock,
        members={t: members.get(t, ()) for t in track_ids},
        usable=usable,
        focus=Fraction(series.effective_focus_factor),
        counts={},
        explicit_last={},
        result=ForecastResult(),
        not_forecast_reason={},
    )
    items: list[ForecastItem] = []
    for b in analysis.items:
        if (
            b.id not in analysis.estimates
            or b.id in analysis.explicit
            or b.id in analysis.conflicted
            or analysis.target_series.get(b.id) != series.id
        ):
            continue
        items.append(ForecastItem(b.id, analysis.estimates[b.id], analysis.target_tracks[b.id]))
    calc.result = forecast(
        items,
        capacity=calc.capacity,
        explicit=lambda t, i: (t, i) in explicit_keys,
        usable_tracks=usable,
    )
    for item_id in calc.result.not_forecast:
        tracks = analysis.target_tracks[item_id]
        if not any(t in usable for t in tracks):
            calc.not_forecast_reason[item_id] = "no_team"
        else:
            calc.not_forecast_reason[item_id] = "limit"
    for t in track_ids:
        explicit_last = max((i for (tt, i) in explicit_keys if tt == t), default=0)
        calc.explicit_last[t] = explicit_last
        calc.counts[t] = max(explicit_last, calc.result.last_index.get(t, 0))
    return calc


def plan_sprints(plan: LoadedPlan, config: Config = DEFAULT_CONFIG) -> SprintPlan:
    """Compute the sprint layer of a loaded plan and the expanded engine project.

    Args:
        plan: The loaded plan (from the tolerant loader, or built in code).
        config: Engine limits (assignment percent maximum) used for scheduling.

    Returns:
        A :class:`~project_planner.sprints.model.SprintPlan`.

    Raises:
        ValidationFailed: only if the loaded project itself cannot be scheduled by
            the engine (the loader is expected to leave such entries out, D35).
    """
    project = plan.project
    calendar = project.calendar
    axis = WorkingAxis(calendar, project.start)
    hpd = Fraction(calendar.hours_per_day)
    analysis = analyse_backlog(plan, hpd, max_sprints=DEFAULT_MAX_SPRINTS)
    problems: list[Problem] = list(analysis.problems)

    members: dict[str, tuple[TrackMember, ...]] = {}
    for s in plan.sprint_series:
        for t in s.tracks:
            usable, found = _members(plan, t, config)
            members[t.id] = usable
            problems.extend(found)

    series_ids = frozenset(s.id for s in plan.sprint_series)
    pairs, found_deps = usable_series_dependencies(plan, series_ids)
    problems.extend(found_deps)
    pairs, loop_problems = break_loops(plan, pairs, series_ids)
    problems.extend(loop_problems)
    rewired_deps: list[Dependency] = [new for _, new in pairs]

    for s in plan.sprint_series:
        if s.start is not None and s.start < project.start:
            problems.append(
                Problem(
                    file=s.location.file,
                    line=s.location.line,
                    item_id=s.id,
                    field="start",
                    code="START_BEFORE_PROJECT",
                    message=(
                        f"series {s.id} starts {s.start.isoformat()}, before the project "
                        f"start {project.start.isoformat()}; it starts with the project"
                    ),
                    severity=Severity.INFO,
                )
            )

    anchors = {s.id: _anchor_minutes(s, plan, axis) for s in plan.sprint_series}
    calcs: dict[str, _SeriesCalc] = {}
    starts: dict[str, int | None] = {}
    schedules_run = 0

    def layouts() -> list[SeriesLayout]:
        out: list[SeriesLayout] = []
        for s in plan.sprint_series:
            calc = calcs.get(s.id)
            if calc is not None:
                out.append(calc.layout(anchors[s.id]))
            else:
                out.append(SeriesLayout(s, {}, members, anchors[s.id]))
        return out

    while len(calcs) < len(plan.sprint_series):
        unresolved = [s for s in plan.sprint_series if s.id not in calcs]
        current, _ = expand_project(plan, layouts(), rewired_deps)
        other_nodes = {s.id: {start_node_id(s.id), end_node_id(s.id)} for s in unresolved}
        ready: list[tuple[SprintSeries, set[str]]] = []
        for s in unresolved:
            anc = ancestors(current, [start_node_id(s.id)])
            if any(anc & nodes for sid, nodes in other_nodes.items() if sid != s.id):
                continue
            ready.append((s, anc))
        if not ready:  # cannot happen once loops are broken; never loop forever
            raise RuntimeError("sprint series depend on each other in a loop")
        trivial = {start_node_id(s.id), anchor_node_id(s.id)}
        need = [(s, anc) for s, anc in ready if not anc <= trivial]
        result: ScheduleResult | None = None
        if need:
            keep: set[str] = set().union(*(anc for _, anc in need))
            result = schedule(subproject(current, keep), config)
            schedules_run += 1
        for s, anc in ready:
            if anc <= trivial:
                m: int | None = anchors[s.id] or 0
            else:
                assert result is not None
                m = result.node(start_node_id(s.id)).start_minutes
            starts[s.id] = m
            calcs[s.id] = _resolve(s, m, analysis, members, plan, axis)

    final_project, generated = expand_project(plan, layouts(), rewired_deps)
    final = schedule(final_project, config)
    schedules_run += 1

    series_results = tuple(
        _series_result(calcs[s.id], analysis, final, axis, calendar) for s in plan.sprint_series
    )
    backlog_results = _backlog_results(plan, analysis, calcs)
    return SprintPlan(
        project=final_project,
        schedule=final,
        series=series_results,
        backlog=ReadOnlyMap(backlog_results),
        generated=ReadOnlyMap(generated),
        rewired=ReadOnlyMap({old.id: (old.pred_id, old.succ_id) for old, _ in pairs}),
        problems=tuple(
            sorted(
                (p for p in problems if not already_reported(plan, p.code, p.item_id)),
                key=Problem.sort_key,
            )
        ),
        schedules_run=schedules_run,
    )


# --------------------------------------------------------------------------- results


def _state(load: Fraction, cap: Fraction | None) -> SprintState:
    if cap is None:
        return SprintState.NO_CAPACITY
    if load < cap:
        return SprintState.ROOM
    if load == cap:
        return SprintState.FULL
    return SprintState.OVER


def _series_result(
    calc: _SeriesCalc,
    analysis: BacklogAnalysis,
    final: ScheduleResult,
    axis: WorkingAxis,
    calendar: Calendar,
) -> SeriesResult:
    s = calc.series
    forecast_by_sprint: dict[SprintKey, list[str]] = {}
    for item_id, key in calc.result.placed.items():  # backlog order
        forecast_by_sprint.setdefault(key, []).append(item_id)

    tracks: list[TrackResult] = []
    sprints: list[SprintResult] = []
    for t in s.tracks:
        members = calc.members[t.id]
        has_team = t.id in calc.usable
        fte = sum((Fraction(m.percent) / 100 for m in members), Fraction(0))
        nominal = Fraction(nominal_working_days(calendar, s.sprint_length_weeks))
        per_sprint = _dec(fte * nominal * calc.focus) if has_team else None
        track_flags: list[Flag] = []
        if not has_team:
            track_flags.append(
                Flag(
                    FlagCode.NO_TEAM,
                    FlagSeverity.GAP,
                    "people",
                    f"Track {t.name} has no people: its sprints have no capacity and nothing "
                    f"is forecast into them. No team size is assumed.",
                )
            )
        ids: list[str] = []
        finish = None
        for index in range(1, calc.counts[t.id] + 1):
            sid = sprint_id(t.id, index)
            ids.append(sid)
            key = (t.id, index)
            explicit_ids = analysis.sprint_items.get(key, [])
            forecast_ids = forecast_by_sprint.get(key, [])
            cards = [
                SprintCard(
                    i,
                    False,
                    _dec(analysis.estimates[i]) if i in analysis.estimates else None,
                )
                for i in explicit_ids
            ] + [SprintCard(i, True, _dec(analysis.estimates[i])) for i in forecast_ids]
            load = sum(
                (analysis.estimates.get(i, Fraction(0)) for i in explicit_ids + forecast_ids),
                Fraction(0),
            )
            cap = calc.capacity(t.id, index) if has_team else None
            state = _state(load, cap)
            node = final.node(sid)
            window = calc.clock.window(index)
            if (
                window is not None
                and node.scheduled
                and (
                    node.start_minutes,
                    node.finish_minutes,
                )
                != window
            ):
                raise RuntimeError(
                    f"sprint {sid}: engine dates {node.start_minutes}-{node.finish_minutes} "
                    f"differ from its window {window}"
                )
            flags: tuple[Flag, ...] = ()
            if state is SprintState.OVER:
                assert cap is not None
                flag = Flag(
                    FlagCode.OVER_CAPACITY,
                    FlagSeverity.WARNING,
                    f"{sid} over",
                    f"Sprint {sid} holds {fmt(_dec(load))} pd for {fmt(_dec(cap))} pd of capacity.",
                )
                flags = (flag,)
                track_flags.append(flag)
            sprints.append(
                SprintResult(
                    id=sid,
                    series_id=s.id,
                    track_id=t.id,
                    index=index,
                    start=node.start if node.scheduled else None,
                    finish=node.finish if node.scheduled else None,
                    start_minutes=node.start_minutes,
                    finish_minutes=node.finish_minutes,
                    working_days=_dec(calc.clock.working_days(index)),
                    capacity=_dec(cap) if cap is not None else None,
                    load=_dec(load),
                    room=_dec(cap - load) if cap is not None else None,
                    state=state,
                    forecast=not explicit_ids,
                    cards=tuple(cards),
                    flags=flags,
                )
            )
            finish = node.finish if node.scheduled else None
        tracks.append(
            TrackResult(
                id=t.id,
                name=t.name,
                series_id=s.id,
                members=members,
                team_fte=_dec(fte),
                capacity_per_sprint=per_sprint,
                sprints_needed=calc.counts[t.id],
                finish=finish,
                sprint_ids=tuple(ids),
                flags=tuple(track_flags),
            )
        )

    # Totals of the series' items.
    backlog = explicit = forecast_days = not_planned = Fraction(0)
    unestimated = 0
    for b in analysis.items:
        if b.id not in analysis.leaves or analysis.series_of(b.id) != s.id:
            continue
        est = analysis.estimates.get(b.id)
        if est is None:
            unestimated += 1
            continue
        backlog += est
        if b.id in analysis.explicit:
            explicit += est
        elif b.id in calc.result.placed:
            forecast_days += est
        else:
            not_planned += est

    start_node = final.node(start_node_id(s.id))
    end_node = final.node(end_node_id(s.id))
    start_m = start_node.start_minutes
    end_m = end_node.finish_minutes
    longest = max(calc.counts.values(), default=0)
    finish_forecast = any(
        n == longest and n > calc.explicit_last[t] for t, n in calc.counts.items() if n > 0
    )
    series_flags: list[Flag] = []
    if not_planned > 0:
        series_flags.append(
            Flag(
                FlagCode.INCOMPLETE,
                FlagSeverity.INFO,
                "incomplete",
                f"{fmt(_dec(not_planned))} pd of estimated work is neither placed nor "
                f"forecast (items placed twice, or tracks without people); the end of "
                f"the series does not include it.",
            )
        )
    return SeriesResult(
        id=s.id,
        name=s.name,
        sprint_length_weeks=s.sprint_length_weeks,
        focus_factor=s.focus_factor,
        start_node_id=start_node_id(s.id),
        end_node_id=end_node_id(s.id),
        start=axis.to_datetime(start_m, "start") if start_m is not None else None,
        finish=axis.to_datetime(end_m, "finish") if end_m is not None else None,
        start_minutes=start_m,
        finish_minutes=end_m,
        finish_forecast=finish_forecast,
        backlog_days=_dec(backlog),
        explicit_days=_dec(explicit),
        forecast_days=_dec(forecast_days),
        unplaced_days=_dec(backlog - explicit),
        not_planned_days=_dec(not_planned),
        unestimated=unestimated,
        tracks=tuple(tracks),
        sprints=tuple(sprints),
        flags=tuple(series_flags),
    )


def _backlog_results(
    plan: LoadedPlan, analysis: BacklogAnalysis, calcs: Mapping[str, _SeriesCalc]
) -> dict[str, BacklogItemResult]:
    out: dict[str, BacklogItemResult] = {}
    for b in analysis.items:
        is_leaf = b.id in analysis.leaves
        est = analysis.estimates.get(b.id)
        flags: list[Flag] = []
        placement = PlacementKind.NONE
        sprint: str | None = None
        track: str | None = analysis.own_track.get(b.id)
        series_id = analysis.series_of(b.id)
        if b.id in analysis.explicit:
            placement = PlacementKind.EXPLICIT
            track, index = analysis.explicit[b.id][1]
            sprint = sprint_id(track, index)
        elif series_id is not None and series_id in calcs:
            calc = calcs[series_id]
            placed = calc.result.placed.get(b.id)
            if placed is not None:
                placement = PlacementKind.FORECAST
                track = placed[0]
                sprint = sprint_id(*placed)
            reason = calc.not_forecast_reason.get(b.id)
            if reason == "no_team":
                flags.append(
                    Flag(
                        FlagCode.NO_TEAM,
                        FlagSeverity.GAP,
                        "no team",
                        f"{b.id} cannot be forecast: its track has no people.",
                    )
                )
            elif reason == "limit":
                flags.append(
                    Flag(
                        FlagCode.INCOMPLETE,
                        FlagSeverity.INFO,
                        "not forecast",
                        f"{b.id} is not forecast: it would need more than "
                        f"{DEFAULT_MAX_SPRINTS} sprints.",
                    )
                )
        if is_leaf and est is None:
            flags.append(
                Flag(
                    FlagCode.MISSING_ESTIMATE,
                    FlagSeverity.GAP,
                    "estimate",
                    f"{b.id} has no estimate: it is not counted in loads, totals or the forecast.",
                )
            )
        out[b.id] = BacklogItemResult(
            id=b.id,
            series_id=series_id,
            track_id=track,
            is_leaf=is_leaf,
            estimate_days=_dec(est) if est is not None else None,
            total_days=_dec(analysis.totals[b.id]),
            placement=placement,
            sprint_id=sprint,
            flags=tuple(flags),
        )
    return out
