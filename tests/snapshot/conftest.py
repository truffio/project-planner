"""Shared helpers for the snapshot builder tests (T09)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import jsonschema

from project_planner.snapshot.build import build_snapshot
from project_planner.snapshot.types import Snapshot

ROOT = Path(__file__).resolve().parents[2]
PLANS = ROOT / "tests" / "fixtures" / "plans"
SCHEMA_PATH = ROOT / "contract" / "snapshot.schema.json"
GOLDEN = Path(__file__).resolve().parent / "golden"

FIXED_META = {
    "generated_at": "2026-12-04T10:00:00+01:00",
    "snapshot_id": "test",
    "branch": "main",
    "in_git": False,
}
"""``meta_extra`` used by the tests, so snapshots compare byte for byte."""


def fixture_names() -> list[str]:
    """Every fixture plan folder, relative to ``PLANS`` with ``/`` (``calc/A01``)."""
    return sorted(
        p.parent.relative_to(PLANS).as_posix()
        for p in PLANS.rglob("README.md")
        if p.parent != PLANS
    )


@cache
def validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def schema_errors(snapshot: Any) -> list[str]:
    """Schema violations as ``path: message`` lines (empty when valid)."""
    return [
        f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message[:300]}"
        for e in validator().iter_errors(snapshot)
    ]


def build(folder: str | Path, **extra: Any) -> Snapshot:
    """Build a fixture (name relative to ``PLANS``) or a folder, with fixed meta."""
    path = folder if isinstance(folder, Path) else PLANS / folder
    meta = {**FIXED_META, "folder": str(folder) if isinstance(folder, str) else "<tmp>", **extra}
    return build_snapshot(path, meta_extra=meta)


def build_with(plan_of: Any, folder: str | Path, **extra: Any) -> Snapshot:
    """Build a folder whose loaded plan is ``plan_of(path)``: a plan made by hand or by the
    stand-in of ``tests/snapshot/standin.py``, whatever the real loader does.

    The builder reads the plan with ``project_planner.snapshot.build.load_folder``; it is
    replaced for the call only.
    """
    from unittest import mock

    with mock.patch("project_planner.snapshot.build.load_folder", plan_of):
        return build(folder, **extra)


def normalised(snapshot: Snapshot) -> dict[str, Any]:
    """The snapshot as JSON data with the machine-dependent fingerprint blanked."""
    data: dict[str, Any] = json.loads(json.dumps(snapshot))
    data["meta"]["fingerprint"] = "<fingerprint>"
    return data


def row(snapshot: Snapshot, row_id: str) -> Any:
    for r in snapshot["rows"]:
        if r["id"] == row_id:
            return r
    raise KeyError(row_id)


def codes(flags: list[Any] | None) -> list[str]:
    return [f["code"] for f in flags or []]


def daily(snapshot: Snapshot, series: list[Any], day: str) -> Any:
    """Value of a daily series on an ISO date of the snapshot's axis."""
    import datetime as dt

    start = dt.date.fromisoformat(snapshot["calendar"]["start"] or "")
    return series[(dt.date.fromisoformat(day) - start).days]


def person_loading(snapshot: Snapshot, person: str) -> Any:
    for p in snapshot["loading"]["people"]:
        if p["person"] == person:
            return p
    raise KeyError(person)
