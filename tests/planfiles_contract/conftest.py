"""Shared paths and helpers for the plan-file contract tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from project_planner.planfiles.schema import FileKind, kind_of, load_yaml_as_json, schema_for

jsonschema = pytest.importorskip("jsonschema")

REPO = Path(__file__).resolve().parents[2]
PLANS = REPO / "tests" / "fixtures" / "plans"

BROKEN = {"four-problems", "bad-entries", "calc/A27", "legacy-requirements"}
"""Fixtures seeded with shape errors on purpose: they must fail the schema.

``legacy-requirements`` is a plan in the old requirements layout (format 0.1): its tasks
name requirements, which format 0.2 no longer has (D49).
"""


def fixture_folders() -> list[str]:
    """Every fixture plan folder (relative to PLANS, '/' separators), sorted."""
    folders = sorted(p.parent.relative_to(PLANS).as_posix() for p in PLANS.rglob("plan.yaml"))
    return folders


def plan_files(folder: Path) -> Iterator[tuple[str, FileKind]]:
    """YAML plan files of a folder with their kind, in reading order."""
    for path in sorted(folder.rglob("*.yaml")):
        rel = path.relative_to(folder).as_posix()
        kind = kind_of(rel)
        if kind is not None:
            yield rel, kind


_VALIDATORS: dict[FileKind, Any] = {}


def validator(kind: FileKind) -> Any:
    if kind not in _VALIDATORS:
        _VALIDATORS[kind] = jsonschema.Draft202012Validator(schema_for(kind))
    return _VALIDATORS[kind]


def schema_errors(data: Any, kind: FileKind = FileKind.PLAN) -> list[str]:
    """Readable schema errors for already-loaded data ('path: message')."""
    return [
        f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}"
        for e in sorted(validator(kind).iter_errors(data), key=lambda e: list(e.absolute_path))
    ]


def folder_errors(folder: Path) -> dict[str, list[str]]:
    """Schema errors per plan file of a folder (files without errors omitted)."""
    out: dict[str, list[str]] = {}
    for rel, kind in plan_files(folder):
        data = load_yaml_as_json((folder / rel).read_text(encoding="utf-8"))
        errors = schema_errors(data, kind)
        if errors:
            out[rel] = errors
    return out
