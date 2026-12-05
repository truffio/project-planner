"""Links layer: deliverables and structures of a loaded plan.

Everything that connects plan items to each other beyond the schedule:

* :mod:`~project_planner.links.deliverables`: deliverables, their producing work and their date.
* :mod:`~project_planner.links.structures`: structure tags, inherited, counted once.

Requirements are no longer linked to anything (D48, D49): their records and the register
are read by the plan loader (:attr:`LoadedPlan.requirement_records`,
:attr:`LoadedPlan.register`), and ReqViewer is no longer used.

The snapshot builder calls :func:`link_plan` once after loading, then
:func:`deliverable_dates` (and :meth:`StructureLinks.totals`) once it has a schedule.
Nothing here changes the engine ``Project``: links and tags never affect dates, loading or cost.
"""

from __future__ import annotations

from dataclasses import dataclass

from project_planner.links._compat import RequirementLinks, attach_requirements
from project_planner.links.deliverables import (
    NO_PRODUCER,
    DeliverableLinks,
    ResolvedDeliverable,
    attach_deliverables,
    deliverable_dates,
)
from project_planner.links.structures import (
    StructureLinks,
    StructureTotal,
    attach_structures,
)
from project_planner.planfiles.model import LoadedPlan, Problem

__all__ = [
    "NO_PRODUCER",
    "DeliverableLinks",
    "PlanLinks",
    "RequirementLinks",
    "ResolvedDeliverable",
    "StructureLinks",
    "StructureTotal",
    "attach_deliverables",
    "attach_requirements",
    "attach_structures",
    "deliverable_dates",
    "link_plan",
]


@dataclass(frozen=True, slots=True)
class PlanLinks:
    """The link results of one plan.

    Attributes:
        plan: The loaded plan with every problem found here added.
        deliverables: Resolved deliverables (dates: :func:`deliverable_dates`).
        structures: Effective structure tags per node.
        problems: All problems added by the links layer.
        requirements: Temporary, always empty (see :mod:`._compat`); removed once the
            snapshot builder no longer reads it.
    """

    plan: LoadedPlan
    deliverables: DeliverableLinks
    structures: StructureLinks
    problems: tuple[Problem, ...]
    requirements: RequirementLinks | None = None


def link_plan(plan: LoadedPlan) -> PlanLinks:
    """Run the deliverables and structures steps in order; each sees the problems before it."""
    dels = attach_deliverables(plan)
    structs = attach_structures(dels.plan)
    return PlanLinks(
        plan=structs.plan,
        deliverables=dels,
        structures=structs,
        problems=(*dels.problems, *structs.problems),
        requirements=RequirementLinks(plan=structs.plan),
    )
