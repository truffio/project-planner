"""``retired_ids`` of ``plan.yaml`` and the provenance kind ``owner`` (M01, #323).

Deleted plan items keep their IDs out of use: the toolkit lists them in ``plan.yaml``
(reference, New IDs); the loader reads them into ``LoadedPlan.retired_ids``. A value the
owner states has provenance ``kind: owner`` (D67).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest

from project_planner.engine.model import Project
from project_planner.planfiles.loader import Loader
from project_planner.planfiles.model import (
    LoadedPlan,
    ProblemCode,
    Provenance,
    ProvenanceKind,
)

pytestmark = pytest.mark.unit

HEAD = 'format: "0.2"\nproject: {id: P, name: P, start: 2027-03-01}\n'


def _load(tmp_path: Path, body: str) -> LoadedPlan:
    (tmp_path / "plan.yaml").write_text(HEAD + body, encoding="utf-8")
    return Loader().load(tmp_path)


def test_retired_ids_are_read_in_order_without_repeats(tmp_path: Path) -> None:
    plan = _load(tmp_path, "retired_ids: [T-TILES, G-IT, T-TILES, P-OLD]\n")
    assert plan.retired_ids == ("T-TILES", "G-IT", "P-OLD")
    assert plan.problems == ()


def test_a_bad_retired_id_is_reported_and_left_out(tmp_path: Path) -> None:
    plan = _load(tmp_path, "retired_ids: [T-1, -bad]\n")
    assert plan.retired_ids == ("T-1",)
    assert [(p.file, p.line, p.field, p.code) for p in plan.problems] == [
        ("plan.yaml", 3, "retired_ids", ProblemCode.BAD_VALUE)
    ]


def test_retired_ids_are_not_items_and_may_name_nothing(tmp_path: Path) -> None:
    plan = _load(tmp_path, "wbs:\n  - {id: T-2, name: Two, duration: 1d}\nretired_ids: [T-1]\n")
    assert plan.retired_ids == ("T-1",)
    assert list(plan.wbs) == ["T-2"]
    assert plan.problems == ()


def test_a_plan_without_retired_ids(tmp_path: Path) -> None:
    plan = _load(tmp_path, "")
    assert plan.retired_ids == ()


def test_loaded_plan_freezes_and_serialises_retired_ids() -> None:
    plan = LoadedPlan("/x", "0.2", Project("P", "P", dt.date(2027, 1, 4)), retired_ids=["A", "B"])
    assert plan.retired_ids == ("A", "B")
    assert json.loads(json.dumps(plan.to_dict()))["retired_ids"] == ["A", "B"]
    assert [f.name for f in dataclasses.fields(LoadedPlan)][-1] == "retired_ids"
    with pytest.raises(TypeError):
        LoadedPlan("/x", "0.2", Project("P", "P", dt.date(2027, 1, 4)), retired_ids="AB")


def test_owner_is_a_provenance_kind(tmp_path: Path) -> None:
    assert ProvenanceKind("owner") is ProvenanceKind.OWNER
    assert Provenance.from_dict({"kind": "owner", "by": "owner"}).kind is ProvenanceKind.OWNER
    plan = _load(
        tmp_path,
        "wbs:\n"
        "  - id: T-A\n"
        "    name: A\n"
        "    duration: 5d\n"
        "    provenance:\n"
        "      duration: {kind: owner}\n"
        "      item: {kind: owner, by: owner, date: 2026-12-12}\n",
    )
    assert plan.problems == ()  # no `by` needed for owner
    prov = plan.wbs["T-A"].provenance
    assert prov["duration"].kind is ProvenanceKind.OWNER and prov["duration"].by is None
    assert prov["item"].by == "owner"
