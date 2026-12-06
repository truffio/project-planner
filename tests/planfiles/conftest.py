"""Shared helpers for the loader tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

from project_planner.engine.schedule import schedule
from project_planner.planfiles.loader import Loader, plan_found
from project_planner.planfiles.model import LoadedPlan, Problem

REPO = Path(__file__).resolve().parents[2]
PLANS = REPO / "tests" / "fixtures" / "plans"

HEADER = 'format: "0.2"\nproject: {id: P, name: Snippet, start: 2026-10-05}\n'


def write(folder: Path, files: dict[str, str]) -> Path:
    """Write plan files (text dedented) into ``folder``."""
    for rel, text in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return folder


def load(folder: Path) -> LoadedPlan:
    """Load with a fresh loader (no cache shared between tests)."""
    return Loader().load(folder)


def snippet(tmp_path: Path, body: str, files: dict[str, str] | None = None) -> LoadedPlan:
    """Load a plan.yaml made of HEADER (2 lines) + ``body``, plus other files; schedule it.

    Line 1 of ``body`` is line 3 of plan.yaml. The engine must schedule the result.
    """
    write(tmp_path, {"plan.yaml": HEADER + textwrap.dedent(body), **(files or {})})
    plan = load(tmp_path)
    if plan_found(plan):
        schedule(plan.project)
    return plan


def codes(problems: tuple[Problem, ...] | list[Problem]) -> list[str]:
    return [p.code for p in problems]


def only(plan: LoadedPlan, code: str) -> Problem:
    found = [p for p in plan.problems if p.code == code]
    assert len(found) == 1, plan.problems
    return found[0]
