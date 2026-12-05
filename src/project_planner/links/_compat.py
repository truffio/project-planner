"""TEMPORARY shim: keeps the old snapshot builder importing until R04 replaces it.

The requirement links (task -> requirement, parent links, coverage) are gone (D48, D49)
and ReqViewer is no longer used. ``project_planner.snapshot.build`` (owned by R04) still
imports :func:`attach_requirements` and reads ``PlanLinks.requirements``; this module
gives it an always-empty result so the package keeps importing. Delete this module, the
``requirements`` field of ``PlanLinks`` and the two exports once the snapshot builder no
longer uses them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from project_planner.engine.frozen import ReadOnlyMap
from project_planner.links._report import merge_problems
from project_planner.planfiles.model import LoadedPlan, Problem

__all__ = ["RequirementLinks", "attach_requirements"]


@dataclass(frozen=True, slots=True)
class RequirementLinks:
    """Always empty: requirements link nothing any more (D48, D49)."""

    plan: LoadedPlan
    nodes: tuple[object, ...] = ()
    task_requirements: Mapping[str, tuple[str, ...]] = field(default_factory=ReadOnlyMap)
    tasks_without_requirement: tuple[str, ...] = ()
    uncovered: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()


def attach_requirements(
    plan: LoadedPlan,
    folder: str | Path | None = None,
    *,
    records: Iterable[object] | None = None,
    read_problems: Iterable[Problem] = (),
) -> RequirementLinks:
    """An empty :class:`RequirementLinks`; ``read_problems`` are added to the plan."""
    del folder, records
    new_plan, added = merge_problems(plan, [(p, None) for p in read_problems])
    return RequirementLinks(plan=new_plan, problems=added)
