"""The example projects of ``examples/plans`` load without a problem and show what they promise."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from project_planner.planfiles.loader import load_folder
from project_planner.snapshot import build_snapshot
from project_planner.standards import import_batch

PLANS = Path(__file__).resolve().parents[2] / "examples" / "plans"
FOLDERS = sorted(p.parent for p in PLANS.glob("*/plan.yaml"))
WITH_GAPS = "08-museum"  # its missing values are there on purpose


def test_there_are_ten_and_at_least_half_use_sprints() -> None:
    assert len(FOLDERS) == 10
    assert sum((folder / "sprints.yaml").is_file() for folder in FOLDERS) >= 5


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda p: p.name)
def test_an_example_is_complete(folder: Path) -> None:
    snapshot: dict[str, Any] = build_snapshot(folder)
    assert snapshot["problems"] == []
    assert snapshot["sow_register"]["counts"]["requirements"] >= 5
    assert snapshot["register"]["counts"]["requirements"] >= 5
    assert snapshot["deliverables"]
    assert snapshot["totals"]["counts"]["tasks"] >= 10
    has_gaps = folder.name == WITH_GAPS
    assert bool(snapshot["gaps"]) == has_gaps
    assert snapshot["totals"]["finish_complete"] is not has_gaps
    assert (folder / "statement-of-work.md").is_file()


def test_the_example_standard_can_be_imported() -> None:
    file = next((PLANS / "standards-to-import").glob("*.yaml"))
    batch = import_batch(load_folder(FOLDERS[0]), file.stem, file.read_text(encoding="utf-8"))
    assert file.stem in str(batch) and "never locked" in str(batch)
