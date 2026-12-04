"""Plans built directly in code (the loader is a separate module) for the links tests."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from project_planner.engine.model import (
    Assignment,
    Dependency,
    NodeKind,
    Project,
    Resource,
    SizingMode,
    WbsNode,
    days,
)
from project_planner.planfiles.model import (
    Deliverable,
    LoadedPlan,
    SourceLocation,
    Structure,
    WbsItemInfo,
    WbsItemKind,
    dependency_id,
)

REPO = Path(__file__).resolve().parents[2]
PLANS = REPO / "tests" / "fixtures" / "plans"
RENOVATION = PLANS / "renovation"


@dataclass
class Item:
    """One WBS item to put in a plan: ``Item("T-X", "task", parent="G", days=3)``."""

    id: str
    kind: str = "task"
    parent: str | None = None
    days: int | None = None
    after: Sequence[str] = ()
    requirements: Sequence[str] = ()
    structure: Mapping[str, str] | None = None
    person: str | None = None
    line: int = 5


def make_plan(
    items: Sequence[Item],
    *,
    deliverables: Sequence[Deliverable] = (),
    structures: Sequence[Structure] = (),
    people: Sequence[str] = (),
) -> LoadedPlan:
    """A LoadedPlan with the given items (in order, siblings keep the given order)."""
    nodes: list[WbsNode] = []
    infos: dict[str, WbsItemInfo] = {}
    deps: list[Dependency] = []
    assignments: list[Assignment] = []
    order: dict[str | None, int] = {}
    for it in items:
        order[it.parent] = order.get(it.parent, -1) + 1
        kind = NodeKind(it.kind)
        sized = kind is NodeKind.TASK and it.days is not None
        nodes.append(
            WbsNode(
                it.id,
                it.id,
                kind,
                parent_id=it.parent,
                order=order[it.parent],
                sizing_mode=SizingMode.DURATION if sized else SizingMode.NONE,
                sizing=days(it.days) if sized and it.days is not None else None,
            )
        )
        infos[it.id] = WbsItemInfo(
            it.id,
            WbsItemKind(it.kind),
            SourceLocation(f"wbs/{it.id}.yaml", it.line),
            requirement_ids=tuple(it.requirements),
            structure_tags=dict(it.structure or {}),
        )
        deps += [Dependency(dependency_id(p, it.id), p, it.id) for p in it.after]
        if it.person:
            assignments.append(Assignment(it.id, it.person, Decimal(100)))
    project = Project(
        "P",
        "Test plan",
        dt.date(2027, 3, 1),
        nodes=tuple(nodes),
        resources=tuple(Resource(p, p, Decimal(40)) for p in people),
        assignments=tuple(assignments),
        dependencies=tuple(deps),
    )
    return LoadedPlan(
        folder="",
        format_version="0.1",
        project=project,
        wbs=infos,
        deliverables=tuple(deliverables),
        structures=tuple(structures),
    )
