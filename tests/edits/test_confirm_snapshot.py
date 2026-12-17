"""M04 operations against the snapshot (M08): its fingerprints and its proposed list are accepted.

The fingerprints the viewer and the assistant send back come from ``build_snapshot``; every one
of them must be the one the edit layer checks, or every edit would answer 409.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.confirm import apply_confirm_values, item_fingerprints
from project_planner.edits.settings import apply_setting_edit
from project_planner.edits.staffing import apply_staffing_edit
from project_planner.snapshot import build_snapshot

from .conftest import ANSWER_SCHEMA
from .test_staffing import FIXTURE, PLAN_FILES, TODAY

pytestmark = pytest.mark.unit


def _copy(tmp_path: Path) -> Path:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    return folder


def _texts(folder: Path) -> dict[str, str | None]:
    return {name: (folder / name).read_bytes().decode("utf-8") for name in PLAN_FILES}


def _prints(snapshot: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in snapshot["rows"]:
        if row.get("fingerprint"):
            out[row["id"]] = row["fingerprint"]
    for item in snapshot["sprints"]["backlog"]:
        if item.get("fingerprint"):
            out[item["id"]] = item["fingerprint"]
    for person in snapshot["people"]:
        out[person["id"]] = person["fingerprint"]
    for record in snapshot["requirements"]["records"]:
        out[record["id"]] = record["fingerprint"]
    return out


def test_every_snapshot_fingerprint_is_the_edit_layer_s(tmp_path: Path) -> None:
    folder = _copy(tmp_path)
    snapshot = build_snapshot(folder)
    mine = item_fingerprints(_texts(folder))
    theirs = _prints(snapshot)
    assert theirs
    assert {k: mine.get(k) for k in theirs} == theirs


def test_snapshot_fingerprints_are_accepted_by_staffing_and_settings(tmp_path: Path) -> None:
    folder = _copy(tmp_path)
    snapshot = build_snapshot(folder)
    texts = _texts(folder)
    prints = _prints(snapshot)
    for request in (
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 50},
        {"op": "remove_assignment", "task": "T-PAINT", "person": "P-EVA"},
        {"op": "set_need", "task": "T-INSTALL", "role": "Electrician", "count": 2},
        {"op": "remove_need", "task": "T-PLASTER", "role": "Plasterer"},
    ):
        task = str(request["task"])
        result = apply_staffing_edit(
            texts, {**request, "fingerprint": prints[task]}, author="assistant", today=TODAY
        )
        assert result.status == 200, result.answer
        ANSWER_SCHEMA.validate(result.answer)
    result = apply_setting_edit(
        texts,
        {
            "op": "set_setting",
            "key": "currency",
            "value": "GBP",
            "fingerprint": snapshot["project"]["fingerprint"],
        },
    )
    assert result.status == 200, result.answer


def test_the_snapshot_s_proposed_list_is_confirmed_with_its_fingerprints(tmp_path: Path) -> None:
    folder = _copy(tmp_path)
    snapshot = build_snapshot(folder)
    prints = _prints(snapshot)
    values = [
        {"item": p["item"], "field": p["field"], "fingerprint": prints[p["item"]]}
        for p in snapshot["proposed"]
    ]
    assert len(values) == 7
    result = apply_confirm_values(
        _texts(folder), {"op": "confirm_values", "values": values}, today=TODAY
    )
    assert result.status == 200, result.answer
    ANSWER_SCHEMA.validate(result.answer)
    for name, text in result.writes:
        (folder / name).write_bytes(text.encode("utf-8"))
    after = build_snapshot(folder)
    assert after.get("proposed", []) == []
    assert _prints(after) == {
        **prints,
        **{item["id"]: item["fingerprint"] for item in result.answer["items"]},
    }


def test_list_records_of_the_snapshot_are_confirmed(tmp_path: Path) -> None:
    """``people`` (a record for the whole list) and ``<list>:<entry>``, as the snapshot says."""
    folder = _copy(tmp_path)
    works = folder / "wbs" / "30-finishing.yaml"
    text = works.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert "      people: {kind: proposed" not in text
    text = text.replace(
        "      effort: {kind: owner, by: owner, date: 2026-12-04}\n",
        "      effort: {kind: owner, by: owner, date: 2026-12-04}\n"
        "      people: {kind: proposed, by: assistant, date: 2026-12-12, note: whole list}\n",
        1,
    ).replace(
        "    after: [T-PLUMB]",
        "    after:\n      - {item: T-PLUMB, provenance: {kind: proposed, by: assistant, "
        "date: 2026-12-12, note: one entry}}",
        1,
    )
    assert text.count("kind: proposed") == 2
    works.write_bytes(text.encode("utf-8"))
    snapshot = build_snapshot(folder)
    named = {(p["item"], p["field"]) for p in snapshot["proposed"]}
    assert {("T-PAINT", "people"), ("T-TILES", "after:T-PLUMB")} <= named
    prints = _prints(snapshot)
    values = [
        {"item": item, "field": field, "fingerprint": prints[item]}
        for item, field in (("T-PAINT", "people"), ("T-TILES", "after:T-PLUMB"))
    ]
    result = apply_confirm_values(
        _texts(folder), {"op": "confirm_values", "values": values}, today=TODAY
    )
    assert result.status == 200, result.answer
    for name, new in result.writes:
        (folder / name).write_bytes(new.encode("utf-8"))
    left = {(p["item"], p["field"]) for p in build_snapshot(folder).get("proposed", [])}
    assert not left & {("T-PAINT", "people"), ("T-TILES", "after:T-PLUMB")}
