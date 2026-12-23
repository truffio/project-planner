"""The first WBS item of a blank plan (#345): a plan just made by ``plans`` › ``create`` has no
``wbs:`` key and no ``wbs/`` folder; ``add_item`` puts its first item in a new ``wbs/`` file
instead of failing on the empty list of top-level items."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits import PlanFiles, apply_change
from project_planner.planfiles.loader import plan_file_paths
from project_planner.service.projects import NewPlan, create_plan

DAY = dt.date(2026, 12, 15)


@pytest.fixture
def blank(tmp_path: Path) -> PlanFiles:
    folder = create_plan(NewPlan(tmp_path / "blank", "Blank", "BLANK", DAY, git=False))
    texts = {n: (folder / n).read_text(encoding="utf-8") for n in plan_file_paths(folder)}
    assert list(texts) == ["plan.yaml"]
    return PlanFiles(texts)


def run(files: PlanFiles, request: dict[str, Any]) -> Any:
    result = apply_change(files, request, author="assistant", today=DAY)
    assert result.status == 200, result.answer
    return result


def kinds(files: PlanFiles) -> dict[str, str]:
    plan = files.plan()
    assert not [p for p in plan.problems if p.severity == "error"], plan.problems
    return {i: str(info.kind.value) for i, info in plan.wbs.items()}


@pytest.mark.parametrize("kind", ["group", "task", "milestone"])
def test_first_item_of_a_blank_plan_goes_in_a_new_wbs_file(blank: PlanFiles, kind: str) -> None:
    result = run(
        blank,
        {
            "op": "add_item",
            "kind": kind,
            "name": "First",
            "parent": None,
            "origin": {"kind": "owner"},
        },
    )
    (written,) = result.writes
    assert written[0].startswith("wbs/") and written[0].endswith(".yaml")
    assert result.files.text("plan.yaml") == blank.text("plan.yaml")
    assert list(kinds(result.files).values()) == [kind]


def test_a_batch_with_labels_builds_the_first_groups_and_tasks(blank: PlanFiles) -> None:
    ops: list[dict[str, Any]] = []
    for g in range(2):
        ops.append(
            {
                "op": "add_item",
                "kind": "group",
                "name": f"Group {g}",
                "parent": None,
                "label": f"g{g}",
            }
        )
        ops += [
            {"op": "add_item", "kind": "task", "name": f"Task {g}.{t}", "parent": f"@g{g}"}
            for t in range(3)
        ]
    result = run(blank, {"op": "batch", "ops": ops})
    found = kinds(result.files)
    assert sorted(found.values()) == ["group"] * 2 + ["task"] * 6
    assert len([n for n in result.files.names if n.startswith("wbs/")]) == 2


def test_a_second_top_level_item_follows_the_first(blank: PlanFiles) -> None:
    first = run(blank, {"op": "add_item", "kind": "group", "name": "Alpha", "parent": None})
    second = run(first.files, {"op": "add_item", "kind": "group", "name": "Beta", "parent": None})
    names = [n for n in second.files.names if n.startswith("wbs/")]
    assert len(names) == 2 and names == sorted(names)
    order = [info.location.file for info in second.files.plan().wbs.values()]
    assert order == names
