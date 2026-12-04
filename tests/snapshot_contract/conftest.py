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
EXAMPLES_DIR = CONTRACT / "examples"
EXAMPLE_NAMES = ("renovation", "sprints", "bad-entries", "empty", "large-1k")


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
def examples() -> dict[str, dict[str, Any]]:
    return {name: load_json(EXAMPLES_DIR / f"{name}.json") for name in EXAMPLE_NAMES}
