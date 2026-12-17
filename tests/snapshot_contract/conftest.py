"""Shared helpers for the snapshot contract tests."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contract"
SCHEMA_PATH = CONTRACT / "snapshot.schema.json"
EDIT_SCHEMA_PATH = CONTRACT / "edit.schema.json"
EXAMPLES_DIR = CONTRACT / "examples"
EXAMPLE_NAMES = ("renovation", "sprints", "bad-entries", "empty", "large-1k", "assistant")
"""Example snapshots (``<name>.json``)."""
EDIT_EXAMPLE_NAMES = (
    "edit-requests",
    "edit-answers",
    "plan-edit-requests",
    "change-requests",
    "change-answers",
)
"""Edit-API examples: one request per operation, and one answer per kind with its status."""
EVENT_EXAMPLE_NAMES = ("changed-events",)
"""Event examples: one ``changed`` event per author (contract/events.md)."""


def load_script(path: Path, name: str) -> ModuleType:
    """Import a script from ``contract/`` (not a package) by path."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schema() -> dict[str, Any]:
    data: dict[str, Any] = load_json(SCHEMA_PATH)
    return data


@pytest.fixture(scope="session")
def edit_schema() -> dict[str, Any]:
    data: dict[str, Any] = load_json(EDIT_SCHEMA_PATH)
    return data


@pytest.fixture(scope="session")
def examples() -> dict[str, dict[str, Any]]:
    return {name: load_json(EXAMPLES_DIR / f"{name}.json") for name in EXAMPLE_NAMES}


@pytest.fixture(scope="session")
def edit_requests() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = load_json(EXAMPLES_DIR / "edit-requests.json")
    return data


@pytest.fixture(scope="session")
def edit_answers() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = load_json(EXAMPLES_DIR / "edit-answers.json")
    return data


@pytest.fixture(scope="session")
def change_requests() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = load_json(EXAMPLES_DIR / "change-requests.json")
    return data


@pytest.fixture(scope="session")
def change_answers() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = load_json(EXAMPLES_DIR / "change-answers.json")
    return data
