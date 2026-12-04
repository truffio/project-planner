"""Shared helper of the links layer: collect problems without repeating known ones."""

from __future__ import annotations

from dataclasses import replace

from project_planner.planfiles.model import LoadedPlan, Problem

__all__ = ["merge_problems"]


def _same_subject(new: Problem, old: Problem, value: str | None) -> bool:
    """True when ``old`` already reports what ``new`` reports (same place, code and value)."""
    if new == old:
        return True
    if (new.code, new.item_id, new.field) != (old.code, old.item_id, old.field):
        return False
    return value is not None and value in old.message


def merge_problems(
    plan: LoadedPlan,
    new: tuple[tuple[Problem, str | None], ...] | list[tuple[Problem, str | None]],
) -> tuple[LoadedPlan, tuple[Problem, ...]]:
    """Add problems to a plan, skipping any the plan already reports.

    Args:
        plan: The plan whose ``problems`` are extended.
        new: ``(problem, value)`` pairs; ``value`` is the offending text (an unknown ID) or
            ``None``. A problem is a repeat when the plan holds an equal problem, or one with
            the same code, item and field whose message names ``value`` (the loader may
            already have reported it).

    Returns:
        ``(plan with the added problems, the problems that were really added)``.
    """
    existing = list(plan.problems)
    added: list[Problem] = []
    for problem, value in new:
        if any(_same_subject(problem, old, value) for old in existing):
            continue
        existing.append(problem)
        added.append(problem)
    if not added:
        return plan, ()
    return replace(plan, problems=tuple(existing)), tuple(added)
