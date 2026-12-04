"""The public package exposes the engine API and nothing from the retired workspace (D39)."""

from __future__ import annotations

import importlib
from decimal import Decimal

import pytest

import project_planner as pp

pytestmark = pytest.mark.unit

ENGINE_API = [
    "Assignment",
    "AssignmentResult",
    "CalendarException",
    "CalendarSettings",
    "Config",
    "Dependency",
    "DependencyResult",
    "DependencyType",
    "ExceptionKind",
    "Holiday",
    "Issue",
    "LevelingResult",
    "NodeKind",
    "NodeResult",
    "PlannerError",
    "Project",
    "Resource",
    "ScheduleResult",
    "Severity",
    "SizingMode",
    "TimeQty",
    "TimeUnit",
    "ValidationFailed",
    "WbsNode",
    "Weekday",
    "WorkUnit",
    "days",
    "hours",
    "level",
    "schedule",
    "validate",
]

REMOVED_NAMES = [
    "open_workspace",
    "Workspace",
    "WorkspaceState",
    "CalendarApi",
    "ProjectInfo",
    "ImportSummary",
    "Job",
    "InlineExecutor",
    "GanttRow",
    "WbsRow",
    "WbsPage",
    "LoadingView",
    "CostReportView",
    "TaskDetails",
    "ProjectSummary",
    "DeletePreview",
    "Link",
]

REMOVED_MODULES = [
    "project_planner.persistence",
    "project_planner.services",
    "project_planner.notebook",
    "project_planner.engine.csv_io",
]


@pytest.mark.parametrize("name", ENGINE_API)
def test_engine_api_is_exposed(name: str) -> None:
    assert hasattr(pp, name)
    assert name in pp.__all__


@pytest.mark.parametrize("name", REMOVED_NAMES)
def test_removed_names_are_gone(name: str) -> None:
    assert not hasattr(pp, name)
    assert name not in pp.__all__


@pytest.mark.parametrize("module", REMOVED_MODULES)
def test_removed_modules_are_not_importable(module: str) -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)


def test_all_names_resolve() -> None:
    assert all(hasattr(pp, n) for n in pp.__all__)


def test_unit_helpers() -> None:
    assert pp.hours(40).value == Decimal(40)
    assert str(pp.days(-0.5)) == "-0.5d"
