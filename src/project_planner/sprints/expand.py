"""Expansion of sprint series into engine nodes and dependencies.

For each series ``S`` with tracks ``A``, ``B``... the expanded project holds

* ``S#start``: a milestone under the series group. It carries the series' own
  predecessors (``after``), rewired from ``S`` onto it.
* For each track, sprint tasks ``A1``, ``A2``... under the track group: duration
  tasks whose duration is the working time of the sprint's calendar weeks, with the
  track's members assigned at their percent (so they count in loading and cost).
  ``S#start -> A1`` and ``A(n) -> A(n+1)`` are finish-to-start without lag, so
  the sprints follow each other without gaps in working time and all tracks start
  together.
* ``S#end``: a milestone under the series group after the last sprint of every
  track (and after ``S#start``, so a series without sprints ends where it starts).
* ``S#anchor``: only for a series with a fixed ``start`` date after the project
  start: a top-level milestone with no predecessors (minute 0); ``S#start``
  follows it with a lag equal to the working time up to that date.

A dependency with a series at one end keeps its ID (``"<pred>-><succ>"``) and is
rewired: a series **predecessor** becomes ``S#end`` for ``FS``/``FF`` (its end)
and ``S#start`` for ``SS``/``SF`` (its start); a series **successor** becomes
``S#start`` for ``FS``/``SS`` (constraints on its start) and ``S#end`` for
``FF``/``SF`` (constraints on its finish, which hold back the end milestone and
what follows it, not the sprints).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

from project_planner.engine.model import (
    Assignment,
    Dependency,
    DependencyType,
    NodeKind,
    Project,
    SizingMode,
    TimeQty,
    TimeUnit,
    WbsNode,
)
from project_planner.engine.network import DirectedGraph
from project_planner.planfiles.model import (
    Fallback,
    LoadedPlan,
    Problem,
    SourceLocation,
    SprintSeries,
    TrackMember,
    dependency_id,
    sprint_id,
)
from project_planner.sprints.model import GeneratedNode, GeneratedRole

__all__ = [
    "SeriesLayout",
    "ancestors",
    "anchor_node_id",
    "break_loops",
    "end_node_id",
    "expand_project",
    "minutes_qty",
    "rewire",
    "start_node_id",
    "subproject",
]

_ZERO_LAG = TimeQty(Decimal(0), TimeUnit.DAYS)
_START_TYPES = (DependencyType.FS, DependencyType.SS)
"""Successor-side types constraining the successor's start."""
_FINISH_SIDE_PRED = (DependencyType.FS, DependencyType.FF)
"""Predecessor-side types measured from the predecessor's finish."""
_ANCHOR_ORDER = 1_000_000_000


def start_node_id(series_id: str) -> str:
    """ID of the start milestone of a series (``"DEV#start"``)."""
    return f"{series_id}#start"


def end_node_id(series_id: str) -> str:
    """ID of the end milestone of a series (``"DEV#end"``)."""
    return f"{series_id}#end"


def anchor_node_id(series_id: str) -> str:
    """ID of the anchor milestone of a series with a fixed start (``"DEV#anchor"``)."""
    return f"{series_id}#anchor"


def minutes_qty(minutes: int, minutes_per_day: int) -> TimeQty:
    """A ``TimeQty`` whose ``to_minutes(minutes_per_day)`` is exactly ``minutes`` (>= 0).

    Whole days are written in days, whole hours in hours, anything else in hours
    rounded down at 1e-9 h (the engine rounds working time up to the next minute,
    which gives back ``minutes`` exactly).
    """
    if minutes % minutes_per_day == 0:
        qty = TimeQty(Decimal(minutes // minutes_per_day), TimeUnit.DAYS)
    elif minutes % 60 == 0:
        qty = TimeQty(Decimal(minutes // 60), TimeUnit.HOURS)
    else:
        value = (Decimal(minutes) / Decimal(60)).quantize(Decimal("1e-9"), rounding=ROUND_FLOOR)
        qty = TimeQty(value, TimeUnit.HOURS)
    assert qty.to_minutes(minutes_per_day) == minutes
    return qty


@dataclass(frozen=True, slots=True)
class SeriesLayout:
    """What the expansion needs to know about one series.

    Attributes:
        series: The series as loaded.
        sprint_minutes: Track ID -> working minutes of each of its sprints, in order
            (empty: the track has no sprint yet).
        members: Track ID -> usable members (assigned to every sprint of the track).
        anchor_minutes: Working minutes from the project start to the fixed
            ``start``, or ``None`` (no fixed start, or not after the project start).
    """

    series: SprintSeries
    sprint_minutes: Mapping[str, tuple[int, ...]]
    members: Mapping[str, tuple[TrackMember, ...]]
    anchor_minutes: int | None = None


def rewire(dep: Dependency, series_ids: frozenset[str]) -> Dependency:
    """``dep`` with each series endpoint replaced by its start or end milestone."""
    pred, succ = dep.pred_id, dep.succ_id
    if pred in series_ids:
        pred = end_node_id(pred) if dep.type in _FINISH_SIDE_PRED else start_node_id(pred)
    if succ in series_ids:
        succ = start_node_id(succ) if dep.type in _START_TYPES else end_node_id(succ)
    return dataclasses.replace(dep, pred_id=pred, succ_id=succ)


def _series_location(plan: LoadedPlan, dep: Dependency) -> SourceLocation:
    info = plan.dependencies.get(dep.id)
    if info is not None:
        return info.location
    for s in plan.sprint_series:
        if s.id in (dep.succ_id, dep.pred_id):
            return s.location
    return SourceLocation(file="")


def usable_series_dependencies(
    plan: LoadedPlan, series_ids: frozenset[str]
) -> tuple[list[tuple[Dependency, Dependency]], list[Problem]]:
    """Series dependencies that can be rewired: ``[(as written, rewired)]`` and problems.

    Left out (reported): an endpoint that is neither a series nor a task or milestone
    of the project, and a dependency that becomes a self-dependency.
    """
    out: list[tuple[Dependency, Dependency]] = []
    problems: list[Problem] = []
    project = plan.project
    for dep in plan.series_dependencies:
        bad = [
            e
            for e in (dep.pred_id, dep.succ_id)
            if e not in series_ids
            and not (project.has_node(e) and project.node(e).kind is not NodeKind.GROUP)
        ]
        if bad or (dep.pred_id not in series_ids and dep.succ_id not in series_ids):
            continue  # the loader reports unknown or wrong-kind references
        new = rewire(dep, series_ids)
        if new.pred_id == new.succ_id:
            problems.append(
                Problem(
                    file=_series_location(plan, dep).file,
                    line=_series_location(plan, dep).line,
                    item_id=dep.succ_id,
                    field="after",
                    code="DEP_SELF",
                    message=f"{dep.succ_id} depends on itself; the dependency is not used",
                    fallback=Fallback.LEFT_OUT,
                )
            )
            continue
        out.append((dep, new))
    return out, problems


def break_loops(
    plan: LoadedPlan,
    pairs: Sequence[tuple[Dependency, Dependency]],
    series_ids: frozenset[str],
) -> tuple[list[tuple[Dependency, Dependency]], list[Problem]]:
    """Leave out the series dependencies that close a dependency loop through a series.

    Every path into a series' milestones from outside enters through a rewired
    dependency whose successor is the series, so leaving out those that lie on a
    loop (inside one strongly connected component) breaks every loop through a
    series. Loops not touching any series are the loader's to report.
    """
    base = plan.project
    nodes: list[str] = [n.id for n in base.nodes]
    edges: list[tuple[str, str]] = [(d.pred_id, d.succ_id) for d in base.dependencies]
    for sid in series_ids:
        nodes += [start_node_id(sid), end_node_id(sid)]
        edges.append((start_node_id(sid), end_node_id(sid)))
    edges += [(new.pred_id, new.succ_id) for _, new in pairs]
    loops = DirectedGraph(nodes, edges).cycles()
    if not loops:
        return list(pairs), []
    component = {node: n for n, comp in enumerate(loops) for node in comp}
    kept: list[tuple[Dependency, Dependency]] = []
    problems: list[Problem] = []
    for old, new in pairs:
        c_pred, c_succ = component.get(new.pred_id), component.get(new.succ_id)
        if old.succ_id in series_ids and c_pred is not None and c_pred == c_succ:
            members = sorted(x for x in loops[c_pred] if "#" not in x)
            series_in = sorted({x.split("#", 1)[0] for x in loops[c_pred] if "#" in x})
            location = _series_location(plan, old)
            problems.append(
                Problem(
                    file=location.file,
                    line=location.line,
                    item_id=old.succ_id,
                    field="after",
                    code="DEP_CYCLE",
                    message=(
                        f"{old.succ_id} after {old.pred_id} closes a dependency loop through "
                        f"sprint series {', '.join(series_in)}"
                        + (f" (with {', '.join(members)})" if members else "")
                        + "; this dependency is not used"
                    ),
                    expected="dependencies without loops",
                    fallback=Fallback.LEFT_OUT,
                )
            )
            continue
        kept.append((old, new))
    return kept, problems


def expand_project(
    plan: LoadedPlan,
    layouts: Iterable[SeriesLayout],
    rewired: Iterable[Dependency],
) -> tuple[Project, dict[str, GeneratedNode]]:
    """The loaded project plus the series' nodes, assignments and dependencies."""
    base = plan.project
    mpd = base.calendar.minutes_per_day
    nodes: list[WbsNode] = list(base.nodes)
    assignments: list[Assignment] = list(base.assignments)
    deps: list[Dependency] = list(base.dependencies)
    generated: dict[str, GeneratedNode] = {}
    have = {n.id for n in base.nodes}

    def add_node(node: WbsNode, role: GeneratedRole, series_id: str) -> None:
        nodes.append(node)
        have.add(node.id)
        generated[node.id] = GeneratedNode(node.id, role, series_id)

    def link(pred: str, succ: str, lag: TimeQty = _ZERO_LAG) -> None:
        deps.append(Dependency(dependency_id(pred, succ), pred, succ, DependencyType.FS, lag))

    for layout in layouts:
        s = layout.series
        if s.id not in have:
            parent = s.parent_id if s.parent_id is not None and s.parent_id in have else None
            add_node(
                WbsNode(s.id, s.name, NodeKind.GROUP, parent, _ANCHOR_ORDER),
                GeneratedRole.GROUP,
                s.id,
            )
        child_orders = [n.order for n in base.children(s.id)]
        for position, track in enumerate(s.tracks):
            if track.id not in have:
                add_node(
                    WbsNode(track.id, track.name, NodeKind.GROUP, s.id, position),
                    GeneratedRole.GROUP,
                    s.id,
                )
                child_orders.append(position)
        start, end = start_node_id(s.id), end_node_id(s.id)
        add_node(
            WbsNode(
                start,
                f"{s.name}: start",
                NodeKind.MILESTONE,
                s.id,
                min(child_orders, default=0) - 1,
            ),
            GeneratedRole.SERIES_START,
            s.id,
        )
        add_node(
            WbsNode(
                end, f"{s.name}: end", NodeKind.MILESTONE, s.id, max(child_orders, default=0) + 1
            ),
            GeneratedRole.SERIES_END,
            s.id,
        )
        link(start, end)
        if layout.anchor_minutes is not None and layout.anchor_minutes > 0:
            anchor = anchor_node_id(s.id)
            add_node(
                WbsNode(anchor, f"{s.name}: fixed start", NodeKind.MILESTONE, None, _ANCHOR_ORDER),
                GeneratedRole.ANCHOR,
                s.id,
            )
            link(anchor, start, minutes_qty(layout.anchor_minutes, mpd))
        for track in s.tracks:
            previous = start
            members = layout.members.get(track.id, ())
            for index, minutes in enumerate(layout.sprint_minutes.get(track.id, ()), start=1):
                sid = sprint_id(track.id, index)
                add_node(
                    WbsNode(
                        sid,
                        f"Sprint {sid}",
                        NodeKind.TASK,
                        track.id,
                        index - 1,
                        SizingMode.DURATION,
                        minutes_qty(minutes, mpd),
                    ),
                    GeneratedRole.SPRINT,
                    s.id,
                )
                for m in members:
                    assignments.append(Assignment(sid, m.person_id, m.percent))
                link(previous, sid)
                previous = sid
            if previous != start:
                link(previous, end)
    deps.extend(rewired)
    project = dataclasses.replace(
        base, nodes=tuple(nodes), assignments=tuple(assignments), dependencies=tuple(deps)
    )
    return project, generated


def ancestors(project: Project, targets: Iterable[str]) -> set[str]:
    """``targets`` and every node they depend on, directly or not."""
    seen: set[str] = set()
    stack = list(targets)
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(d.pred_id for d in project.dependencies_to(node))
    return seen


def subproject(project: Project, keep: set[str]) -> Project:
    """The tasks and milestones of ``keep`` with what they need to be scheduled.

    Nodes are flattened to the top level (groups are left out); assignments and
    dependencies between kept nodes are kept. A forward schedule of a node depends
    only on its predecessors, so the kept nodes get the same dates as in ``project``.
    """
    nodes = tuple(
        dataclasses.replace(n, parent_id=None)
        for n in project.nodes
        if n.id in keep and n.kind is not NodeKind.GROUP
    )
    ids = {n.id for n in nodes}
    return dataclasses.replace(
        project,
        nodes=nodes,
        assignments=tuple(a for a in project.assignments if a.task_id in ids),
        dependencies=tuple(
            d for d in project.dependencies if d.pred_id in ids and d.succ_id in ids
        ),
    )
