"""Deliverables: link them to the work that produces them and give them a date.

A deliverable (``plan.yaml`` ``deliverables``) lists the tasks or milestones that produce it
(``produced_by``) and may name the milestone that marks its delivery (``milestone``).

* An unknown ID in ``produced_by`` or ``milestone`` is a problem (``UNKNOWN_REF``) and the
  link is left out; an ID of the wrong kind (a group, a sprint series, a person; a task as the
  ``milestone``) is ``WRONG_REF_KIND``, also left out.
* A deliverable with no usable producing task is **flagged** (``no_producer``, a gap).
* Its **date** is the finish of its milestone; without a milestone, the latest finish of the
  producing work; ``None`` when a needed finish is unknown (never a partial guess). Dates need
  a schedule result, so they are computed by :func:`deliverable_dates` once it exists.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import NodeKind
from project_planner.engine.results import ScheduleResult
from project_planner.links._report import merge_problems
from project_planner.planfiles.model import (
    Deliverable,
    Fallback,
    LoadedPlan,
    Problem,
    ProblemCode,
)

__all__ = [
    "NO_PRODUCER",
    "DeliverableLinks",
    "ResolvedDeliverable",
    "attach_deliverables",
    "deliverable_dates",
]

NO_PRODUCER = "no_producer"
"""Flag code (snapshot ``FlagCode``) of a deliverable without a producing task."""


@dataclass(frozen=True, slots=True)
class ResolvedDeliverable:
    """A deliverable with the links that could be used.

    Attributes:
        deliverable: The deliverable as written.
        task_ids: Producing tasks or milestones that exist, in written order.
        milestone_id: The marking milestone if it exists and is a milestone, else ``None``.
        no_producer: True when ``task_ids`` is empty (flag ``no_producer``).
    """

    deliverable: Deliverable
    task_ids: tuple[str, ...]
    milestone_id: str | None

    @property
    def id(self) -> str:
        """The deliverable ID."""
        return self.deliverable.id

    @property
    def no_producer(self) -> bool:
        """True for a deliverable with no usable producing task."""
        return not self.task_ids


@dataclass(frozen=True, slots=True)
class DeliverableLinks:
    """Result of :func:`attach_deliverables`.

    Attributes:
        plan: The plan with the new problems added to ``problems``.
        items: Resolved deliverables, in file order.
        by_task: Task or milestone ID -> IDs of the deliverables it produces (file order).
        no_producer: IDs of the flagged deliverables.
        problems: The problems added by this step.
    """

    plan: LoadedPlan
    items: tuple[ResolvedDeliverable, ...]
    by_task: Mapping[str, tuple[str, ...]] = field(default_factory=ReadOnlyMap)
    no_producer: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()

    def item(self, deliverable_id: str) -> ResolvedDeliverable | None:
        """The resolved deliverable with this ID, or ``None``."""
        for i in self.items:
            if i.id == deliverable_id:
                return i
        return None


def _problem(d: Deliverable, key: str, code: ProblemCode, message: str, expected: str) -> Problem:
    return Problem(
        file=d.location.file,
        line=d.location.line,
        item_id=d.id,
        field=key,
        code=code.value,
        message=message,
        expected=expected,
        fallback=Fallback.LEFT_OUT,
    )


def attach_deliverables(plan: LoadedPlan) -> DeliverableLinks:
    """Resolve the links of every deliverable of a plan.

    Problems added (each names file, line, deliverable and field): unknown or wrong-kind
    IDs in ``produced_by``; unknown or wrong-kind ``milestone``. The deliverable stays and
    the bad link is left out.
    """
    project = plan.project
    items: list[ResolvedDeliverable] = []
    new: list[tuple[Problem, str | None]] = []
    by_task: dict[str, list[str]] = {}

    for d in plan.deliverables:
        usable: list[str] = []
        for tid in dict.fromkeys(d.produced_by):
            if not project.has_node(tid):
                new.append(
                    (
                        _problem(
                            d,
                            "produced_by",
                            ProblemCode.UNKNOWN_REF,
                            f"deliverable {d.id} is produced by {tid}, which is not in the plan",
                            "the ID of a task or milestone",
                        ),
                        tid,
                    )
                )
            elif project.node(tid).kind is NodeKind.GROUP:
                new.append(
                    (
                        _problem(
                            d,
                            "produced_by",
                            ProblemCode.WRONG_REF_KIND,
                            f"deliverable {d.id} is produced by {tid}, which is a group "
                            f"(or a sprint series), not a task or milestone",
                            "the ID of a task or milestone",
                        ),
                        tid,
                    )
                )
            else:
                usable.append(tid)
                by_task.setdefault(tid, []).append(d.id)

        milestone: str | None = None
        mid = d.milestone_id
        if mid is not None:
            if not project.has_node(mid):
                new.append(
                    (
                        _problem(
                            d,
                            "milestone",
                            ProblemCode.UNKNOWN_REF,
                            f"deliverable {d.id} names milestone {mid}, which is not in the plan",
                            "the ID of a milestone",
                        ),
                        mid,
                    )
                )
            elif project.node(mid).kind is not NodeKind.MILESTONE:
                new.append(
                    (
                        _problem(
                            d,
                            "milestone",
                            ProblemCode.WRONG_REF_KIND,
                            f"deliverable {d.id} names {mid} as its milestone, "
                            f"but it is a {project.node(mid).kind.value}",
                            "the ID of a milestone",
                        ),
                        mid,
                    )
                )
            else:
                milestone = mid
        items.append(ResolvedDeliverable(d, tuple(usable), milestone))

    new_plan, added = merge_problems(plan, new)
    return DeliverableLinks(
        plan=new_plan,
        items=tuple(items),
        by_task=ReadOnlyMap({k: tuple(v) for k, v in by_task.items()}),
        no_producer=tuple(i.id for i in items if i.no_producer),
        problems=added,
    )


def _finish(schedule: ScheduleResult, node_id: str) -> datetime | None:
    row = schedule.nodes.get(node_id)
    return row.finish if row is not None else None


def deliverable_dates(
    plan: LoadedPlan | DeliverableLinks, schedule: ScheduleResult
) -> Mapping[str, datetime | None]:
    """Date of every deliverable: its milestone's date, else the latest finish of its work.

    Args:
        plan: The loaded plan, or the result of :func:`attach_deliverables` (not resolved
            twice).
        schedule: The schedule of ``plan.project``.

    Returns:
        Deliverable ID -> date (in file order), ``None`` when unknown: the milestone has no
        date, or a producing task has none (a latest finish over part of the work would look
        complete), or there is neither milestone nor producing task.
    """
    links = plan if isinstance(plan, DeliverableLinks) else attach_deliverables(plan)
    out: dict[str, datetime | None] = {}
    for item in links.items:
        if item.milestone_id is not None:
            out[item.id] = _finish(schedule, item.milestone_id)
            continue
        finishes = [_finish(schedule, t) for t in item.task_ids]
        known = [f for f in finishes if f is not None]
        out[item.id] = max(known) if known and len(known) == len(finishes) else None
    return ReadOnlyMap(out)
