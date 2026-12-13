"""Helpers of the read-layer tests: small plan folders written in place, and their snapshots."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from project_planner.snapshot import build_snapshot

ROOT = Path(__file__).resolve().parents[2]
ASSISTANT = ROOT / "tests" / "fixtures" / "plans" / "assistant"

CALENDAR = """\
calendar:
  hours_per_day: 8
  working_days_per_year: 220
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:00"
"""


@pytest.fixture
def plan(tmp_path: Path) -> Callable[..., dict[str, Any]]:
    """Write a plan folder from file texts and return its snapshot (no problems allowed)."""

    def make(files: Mapping[str, str], *, problems_ok: bool = False) -> dict[str, Any]:
        for name, text in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        snap = dict(build_snapshot(tmp_path))
        if not problems_ok:
            assert snap["problems"] == [], snap["problems"]
        return snap

    return make


@pytest.fixture(scope="module")
def assistant_snapshot() -> dict[str, Any]:
    """The snapshot of the assistant fixture, as the viewer receives it."""
    return dict(build_snapshot(ASSISTANT))


@pytest.fixture
def assistant_copy(tmp_path: Path) -> Path:
    """A copy of the assistant fixture to change."""
    folder = tmp_path / "assistant"
    shutil.copytree(ASSISTANT, folder)
    return folder
