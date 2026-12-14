"""Driving chains: why an item starts or finishes when it does (M06, #328).

This module **explains** a schedule; it never schedules. Given the dates the forward pass
computed (axis minutes, :mod:`engine.calendar`) and the dependencies, it finds for a node the
constraints that set its date: the predecessors whose start or finish plus lag gives exactly that
date, the plan start, or a fixed start date. Following the first driver back, again and again,
gives the *driving chain* from the plan start (or a fixed date) to the node.

The constraints are those of :func:`engine.forward_pass.forward_pass`, read backwards. For a node
of duration ``D`` (``finish - start``) the start is::

    max(0, FS: pf + lag, SS: ps + lag, FF: pf + lag - D, SF: ps + lag - D)

so a dependency *drives* the node when its value equals the start. ``FS`` and ``SS`` set the
successor's start, ``FF`` and ``SF`` its finish; ``FS`` and ``FF`` use the predecessor's finish,
``SS`` and ``SF`` its start. A negative lag (lead) can ask for a start before the plan start: the
plan start then drives, not the dependency.

Sprint series are *elastic*: their start is ``max(0, fixed start, FS/SS constraints)`` and their
finish ``max(end of their own sprints, FF/SF constraints)`` (see :mod:`sprints.expand`, where a
series is a start and an end milestone around its sprints). A :class:`Timing` with
``elastic=True`` describes one; its ``own_finish`` is where its sprints end.

Ties: when several constraints give the same date, all of them drive it. :meth:`Network.drivers`
returns every one, preferred first (dependencies in the order given, then the node's own work,
then a fixed start, then the plan start); :meth:`Network.chain` follows the first and keeps the
others as ``ties`` of the step.

Leveling delays are not explained: a leveled start is later than every constraint, and its step
has no driver (``driver is None``). The snapshot the viewer shows is dependency-only.

Pure: no I/O; runs in O(chain length x in-degree).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from project_planner.engine.model import DependencyType, NodeKind, Project
from project_planner.engine.results import ScheduleResult

__all__ = [
    "DateKind",
    "Driver",
    "DriverKind",
    "Link",
    "Network",
    "Step",
    "Timing",
    "network_from_schedule",
]

DateKind = Literal["start", "finish"]
"""Which date of a node: its start or its finish."""

DriverKind = Literal["dependency", "own_work", "fixed_start", "plan_start"]
"""What sets a date: a dependency, a series' own sprints, a fixed start date, the plan start."""

_SETS_START = (DependencyType.FS, DependencyType.SS)
"""Types whose constraint is on the successor's start (the others on its finish)."""
_USES_FINISH = (DependencyType.FS, DependencyType.FF)
"""Types measured from the predecessor's finish (the others from its start)."""
_RANK: dict[str, int] = {"dependency": 0, "own_work": 1, "fixed_start": 2, "plan_start": 3}


@dataclass(frozen=True, slots=True)
class Link:
    """A dependency in axis minutes: ``succ`` depends on ``pred``.

    Attributes:
        id: The dependency's ID (``"<pred>-><succ>"`` in plan files).
        pred: Predecessor node ID.
        succ: Successor node ID.
        type: FS, SS, FF or SF.
        lag_minutes: The lag in working minutes, as the engine converts it (negative: a lead).
    """

    id: str
    pred: str
    succ: str
    type: DependencyType
    lag_minutes: int = 0

    @property
    def sets(self) -> DateKind:
        """The successor's date this dependency constrains."""
        return "start" if self.type in _SETS_START else "finish"

    @property
    def uses(self) -> DateKind:
        """The predecessor's date it is measured from."""
        return "finish" if self.type in _USES_FINISH else "start"


@dataclass(frozen=True, slots=True)
class Timing:
    """The dates of one scheduled node, in axis minutes (half-open, ``start <= finish``).

    Attributes:
        id: Node ID.
        start: Start minute.
        finish: Finish minute.
        elastic: A sprint series: FS/SS set its start, FF/SF its finish, and its finish is
            otherwise the end of its own sprints (``own_finish``). False: a task or milestone,
            whose finish is always ``start + duration``.
        own_finish: Elastic nodes only: where the node's own work ends (its start when it has
            none). ``None`` is read as ``start``.
        fixed_start: A fixed start date as an axis minute (a series' ``start``), or ``None``.
    """

    id: str
    start: int
    finish: int
    elastic: bool = False
    own_finish: int | None = None
    fixed_start: int | None = None

    def date(self, which: DateKind) -> int:
        """The start or finish minute."""
        return self.start if which == "start" else self.finish


@dataclass(frozen=True, slots=True)
class Driver:
    """One constraint that sets a node's date exactly.

    Attributes:
        kind: ``dependency`` (``link``), ``own_work`` (a series' finish is the end of its own
            sprints, which follow its start), ``fixed_start`` or ``plan_start``.
        sets: The node's date it sets.
        minute: That date, in axis minutes.
        link: The dependency, for ``kind == "dependency"``.
    """

    kind: DriverKind
    sets: DateKind
    minute: int
    link: Link | None = None


@dataclass(frozen=True, slots=True)
class Step:
    """One node of a driving chain and what sets the date the chain needs from it.

    Attributes:
        node: Node ID.
        date: The node's date this step explains (the one its driver sets).
        driver: What sets it (the first of :meth:`Network.drivers`), or ``None`` when no
            constraint gives that date (e.g. a leveling delay).
        ties: The other drivers that set the same date.
    """

    node: str
    date: DateKind
    driver: Driver | None
    ties: tuple[Driver, ...] = ()


class Network:
    """The dated nodes and the dependencies between them, to read driving chains from.

    Args:
        timings: Every scheduled node (unscheduled ones are simply absent).
        links: The dependencies used by the schedule, in a stable order (it decides which of
            tied drivers comes first). Links from or to a node without timing are ignored.
    """

    def __init__(self, timings: Mapping[str, Timing], links: Iterable[Link]) -> None:
        self.timings: Mapping[str, Timing] = timings
        incoming: dict[str, list[Link]] = {}
        for link in links:
            incoming.setdefault(link.succ, []).append(link)
        self._incoming = incoming

    def incoming(self, node: str) -> tuple[Link, ...]:
        """The dependencies whose successor is ``node``, in the order given."""
        return tuple(self._incoming.get(node, ()))

    def drivers(self, node: str, which: DateKind = "start") -> tuple[Driver, ...]:
        """Every constraint that sets the node's ``which`` date exactly, preferred first.

        For a task or milestone the two dates move together (``finish = start + duration``), so
        ``which`` makes no difference: a driver may set either (``Driver.sets``). For a series,
        ``start`` gives the drivers of its start and ``finish`` those of its finish.

        Raises:
            KeyError: if ``node`` has no timing.
        """
        t = self.timings[node]
        if t.elastic:
            return self._elastic_drivers(t, which)
        return self._rigid_drivers(t)

    def _rigid_drivers(self, t: Timing) -> tuple[Driver, ...]:
        duration = t.finish - t.start
        found: list[Driver] = []
        for link in self._incoming.get(t.id, ()):
            value = self._constraint(link)
            if value is None:
                continue
            as_start = value if link.sets == "start" else value - duration
            if as_start == t.start:
                found.append(Driver("dependency", link.sets, value, link))
        if t.fixed_start is not None and t.fixed_start == t.start:
            found.append(Driver("fixed_start", "start", t.start))
        if t.start == 0:
            found.append(Driver("plan_start", "start", 0))
        return tuple(found)

    def _elastic_drivers(self, t: Timing, which: DateKind) -> tuple[Driver, ...]:
        target = t.date(which)
        found: list[Driver] = []
        for link in self._incoming.get(t.id, ()):
            if link.sets != which:
                continue
            value = self._constraint(link)
            if value is not None and value == target:
                found.append(Driver("dependency", which, value, link))
        if which == "finish":
            own = t.start if t.own_finish is None else t.own_finish
            if own == target:
                found.append(Driver("own_work", "finish", own))
        else:
            if t.fixed_start is not None and t.fixed_start == target:
                found.append(Driver("fixed_start", "start", target))
            if target == 0:
                found.append(Driver("plan_start", "start", 0))
        return tuple(sorted(found, key=lambda d: _RANK[d.kind]))

    def _constraint(self, link: Link) -> int | None:
        """The date ``link`` asks for on the successor's side it sets (``None``: no pred dates)."""
        p = self.timings.get(link.pred)
        if p is None:
            return None
        return p.date(link.uses) + link.lag_minutes

    def chain(self, node: str, which: DateKind = "finish") -> tuple[Step, ...]:
        """The driving chain of the node's ``which`` date, from the first driver to the node.

        Each step names a node and the driver of the date the next step (or the caller) needs
        from it; the first step's driver is the plan start, a fixed start, or ``None`` when the
        date cannot be explained. A series reached through its finish whose sprints set that
        finish gives two steps for the same node: its finish (``own_work``), then its start.

        Raises:
            KeyError: if ``node`` has no timing.
        """
        steps: list[Step] = []
        seen: set[tuple[str, DateKind]] = set()
        current, date = node, which
        while (current, date) not in seen:
            seen.add((current, date))
            found = self.drivers(current, date)
            if not found:
                steps.append(Step(current, date, None))
                break
            first = found[0]
            steps.append(Step(current, first.sets, first, found[1:]))
            if first.kind == "dependency":
                assert first.link is not None
                current, date = first.link.pred, first.link.uses
            elif first.kind == "own_work":
                date = "start"
            else:
                break
        steps.reverse()
        return tuple(steps)


def network_from_schedule(project: Project, result: ScheduleResult) -> Network:
    """The network of an engine schedule: every scheduled task and milestone, rigid.

    Sprint series appear as the engine sees them once expanded (start and end milestones and
    sprint tasks, :mod:`sprints.expand`); the snapshot layer (:mod:`queries`) reads series as
    elastic nodes instead.
    """
    timings: dict[str, Timing] = {}
    for n in project.nodes:
        if n.kind is NodeKind.GROUP:
            continue
        r = result.nodes[n.id]
        if r.scheduled and r.start_minutes is not None and r.finish_minutes is not None:
            timings[n.id] = Timing(n.id, r.start_minutes, r.finish_minutes)
    mpd = result.minutes_per_day
    links = [
        Link(d.id, d.pred_id, d.succ_id, d.type, d.lag.to_minutes(mpd))
        for d in project.dependencies
    ]
    return Network(timings, links)
