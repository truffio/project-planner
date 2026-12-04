"""Structures: one tag per structure per item, inherited, counted once.

A structure (technical, contractual, management ...) is an alternative top-level view of the
same work (D38, D42). An item carries at most one tag per structure; an item without a tag in
a structure takes the tag of its nearest ancestor that has one. Tags are labels only: they
never change the schedule, the loading or the cost, and in a total by structure every task
appears under exactly one tag (or under "no tag"), so the total is the project total.

* An unknown structure ID, or a tag not in the structure's ``tags``, is a problem
  (``UNKNOWN_REF`` / ``BAD_VALUE``); that tag is left out, so the item inherits instead.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from project_planner.engine.frozen import ReadOnlyMap
from project_planner.engine.model import NodeKind
from project_planner.engine.results import ScheduleResult
from project_planner.links._report import merge_problems
from project_planner.planfiles.model import (
    Fallback,
    LoadedPlan,
    Problem,
    ProblemCode,
)

__all__ = [
    "StructureLinks",
    "StructureTotal",
    "attach_structures",
]


@dataclass(frozen=True, slots=True)
class StructureTotal:
    """One tag of one structure with the tasks under it.

    Attributes:
        tag: The tag, or ``None`` for tasks with no tag in this structure.
        task_ids: Tasks carrying the tag (own or inherited), in WBS order.
        effort_days: Person-days of those tasks (tasks without a known effort add nothing).
        cost: Cost of those tasks (the known part).
        complete: False when a task has no known effort or cost complete flag is false.
    """

    tag: str | None
    task_ids: tuple[str, ...]
    effort_days: Decimal
    cost: Decimal
    complete: bool


@dataclass(frozen=True, slots=True)
class StructureLinks:
    """Result of :func:`attach_structures`.

    Attributes:
        plan: The plan with the new problems added to ``problems``.
        by_node: WBS node ID -> {structure ID: effective tag} (own tag or inherited from
            the nearest ancestor). Only valid tags; nodes with none are absent.
        problems: The problems added by this step.
    """

    plan: LoadedPlan
    by_node: Mapping[str, Mapping[str, str]] = field(default_factory=ReadOnlyMap)
    problems: tuple[Problem, ...] = ()

    def tags(self, node_id: str) -> Mapping[str, str]:
        """Effective tags of a node: structure ID -> tag (empty when none)."""
        return self.by_node.get(node_id, ReadOnlyMap())

    def tag(self, node_id: str, structure_id: str) -> str | None:
        """Effective tag of a node in one structure, or ``None``."""
        return self.tags(node_id).get(structure_id)

    def task_ids_by_tag(self, structure_id: str) -> Mapping[str | None, tuple[str, ...]]:
        """Tasks grouped by their tag in a structure, each task exactly once.

        Keys: the structure's declared tags in order (also those without tasks), then tags
        found in use but not declared, then ``None`` (no tag) when any task has none.
        """
        known = [s for s in self.plan.structures if s.id == structure_id]
        declared: tuple[str, ...] = (known[0].tags or ()) if known else ()
        groups: dict[str | None, list[str]] = {t: [] for t in declared}
        untagged: list[str] = []
        for node in self.plan.project.wbs_order():
            if node.kind is not NodeKind.TASK:
                continue
            tag = self.tag(node.id, structure_id)
            if tag is None:
                untagged.append(node.id)
            else:
                groups.setdefault(tag, []).append(node.id)
        if untagged:
            groups[None] = untagged
        return ReadOnlyMap({k: tuple(v) for k, v in groups.items()})

    def totals(self, structure_id: str, schedule: ScheduleResult) -> tuple[StructureTotal, ...]:
        """Effort and cost per tag of a structure, from a schedule of the plan's project.

        Each task is counted under one tag only, so the effort and cost of all the entries
        add up to the project's (tags never change a total).
        """
        out: list[StructureTotal] = []
        for tag, ids in self.task_ids_by_tag(structure_id).items():
            effort = Decimal(0)
            cost = Decimal(0)
            complete = True
            for tid in ids:
                row = schedule.nodes.get(tid)
                if row is None or row.effort_days is None:
                    complete = False
                    if row is None:
                        continue
                else:
                    effort += row.effort_days
                cost += row.cost
                complete = complete and row.cost_complete
            out.append(StructureTotal(tag, ids, effort, cost, complete))
        return tuple(out)


def attach_structures(plan: LoadedPlan) -> StructureLinks:
    """Check the structure tags of a plan and compute the effective tag of every WBS node.

    Problems added (file and line of the item, item, field ``structure``): a structure ID that
    no ``structures`` entry defines, and a tag outside the structure's ``tags``. The bad tag is
    left out.
    """
    declared = {s.id: s for s in plan.structures}
    new: list[tuple[Problem, str | None]] = []
    own: dict[str, dict[str, str]] = {}

    for node_id, info in plan.wbs.items():
        for sid, tag in info.structure_tags.items():
            structure = declared.get(sid)
            if structure is None:
                new.append(
                    (
                        Problem(
                            file=info.location.file,
                            line=info.location.line,
                            item_id=node_id,
                            field="structure",
                            code=ProblemCode.UNKNOWN_REF.value,
                            message=f"{node_id} is tagged in structure {sid}, "
                            f"which plan.yaml does not define",
                            expected="a structure ID from plan.yaml structures: "
                            + (", ".join(declared) or "(none defined)"),
                            fallback=Fallback.LEFT_OUT,
                        ),
                        sid,
                    )
                )
            elif structure.tags is not None and tag not in structure.tags:
                new.append(
                    (
                        Problem(
                            file=info.location.file,
                            line=info.location.line,
                            item_id=node_id,
                            field="structure",
                            code=ProblemCode.BAD_VALUE.value,
                            message=f"{node_id} has tag {tag!r} in structure {sid}, "
                            f"which is not one of its tags",
                            expected="one of: " + ", ".join(structure.tags),
                            fallback=Fallback.LEFT_OUT,
                        ),
                        tag,
                    )
                )
            else:
                own.setdefault(node_id, {})[sid] = tag

    effective: dict[str, dict[str, str]] = {}
    for node in plan.project.nodes:
        tags: dict[str, str] = {}
        seen: set[str] = set()
        current: str | None = node.id
        while current is not None and current not in seen:
            seen.add(current)
            for sid, tag in own.get(current, {}).items():
                tags.setdefault(sid, tag)
            current = (
                plan.project.node(current).parent_id if plan.project.has_node(current) else None
            )
        if tags:
            effective[node.id] = tags

    new_plan, added = merge_problems(plan, new)
    return StructureLinks(
        plan=new_plan,
        by_node=ReadOnlyMap({k: ReadOnlyMap(v) for k, v in effective.items()}),
        problems=added,
    )
