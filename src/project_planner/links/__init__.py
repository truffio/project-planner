"""Links layer: requirements, deliverables and structures of a loaded plan.

Everything that connects plan items to each other beyond the schedule:

* :mod:`~project_planner.links.requirements`: requirement records read with ReqViewer,
  task -> requirement links, coverage (B08).
* :mod:`~project_planner.links.deliverables`: deliverables, their producing work and their date.
* :mod:`~project_planner.links.structures`: structure tags, inherited, counted once.

The snapshot builder calls :func:`link_plan` once after loading, then
:func:`deliverable_dates` (and :meth:`StructureLinks.totals`) once it has a schedule.
Nothing here changes the engine ``Project``: links and tags never affect dates, loading or cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from project_planner.links.deliverables import (
    NO_PRODUCER,
    DeliverableLinks,
    ResolvedDeliverable,
    attach_deliverables,
    deliverable_dates,
)
from project_planner.links.requirements import (
    REQUIREMENTS_FORMAT,
    REQUIREMENTS_SELF_PARENT,
    RequirementLinks,
    RequirementNode,
    attach_requirements,
    read_requirements,
    reqviewer_findings,
)
from project_planner.links.structures import (
    StructureLinks,
    StructureTotal,
    attach_structures,
)
from project_planner.planfiles.model import LoadedPlan, Problem

__all__ = [
    "NO_PRODUCER",
    "REQUIREMENTS_FORMAT",
    "REQUIREMENTS_SELF_PARENT",
    "DeliverableLinks",
    "PlanLinks",
    "RequirementLinks",
    "RequirementNode",
    "ResolvedDeliverable",
    "StructureLinks",
    "StructureTotal",
    "attach_deliverables",
    "attach_requirements",
    "attach_structures",
    "deliverable_dates",
    "link_plan",
    "read_requirements",
    "reqviewer_findings",
]


@dataclass(frozen=True, slots=True)
class PlanLinks:
    """The three link results of one plan.

    Attributes:
        plan: The loaded plan with ``requirements`` set and every problem found here added.
        requirements: Records in tree order, task links and coverage.
        deliverables: Resolved deliverables (dates: :func:`deliverable_dates`).
        structures: Effective structure tags per node.
        problems: All problems added by the links layer.
    """

    plan: LoadedPlan
    requirements: RequirementLinks
    deliverables: DeliverableLinks
    structures: StructureLinks
    problems: tuple[Problem, ...]


def link_plan(plan: LoadedPlan, folder: str | Path | None = None) -> PlanLinks:
    """Run the three steps in order; each sees the problems of the one before.

    Args:
        plan: The loaded plan.
        folder: Folder holding ``requirements/`` (default ``plan.folder``).
    """
    reqs = attach_requirements(plan, folder)
    dels = attach_deliverables(reqs.plan)
    structs = attach_structures(dels.plan)
    return PlanLinks(
        plan=structs.plan,
        requirements=reqs,
        deliverables=dels,
        structures=structs,
        problems=(*reqs.problems, *dels.problems, *structs.problems),
    )
