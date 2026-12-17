"""The fingerprints the WBS operations check are those the snapshot sends (M03, M08)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from project_planner.edits.wbs import item_fingerprints
from project_planner.snapshot.build import build_snapshot

from .helpers import ASSISTANT, Plan, folder_texts

pytestmark = pytest.mark.unit


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    target = tmp_path / "plan"
    shutil.copytree(ASSISTANT, target)
    return target


def snapshot_prints(folder: Path) -> dict[str, str]:
    snap = build_snapshot(folder)
    out = {r["id"]: r["fingerprint"] for r in snap["rows"] if "fingerprint" in r}
    for item in snap["sprints"]["backlog"]:
        if "fingerprint" in item:
            out[item["id"]] = item["fingerprint"]
    return out


def test_every_fingerprint_of_the_snapshot_is_the_one_checked(folder: Path) -> None:
    sent = snapshot_prints(folder)
    ours = {k[1]: v for k, v in item_fingerprints(folder_texts(folder)).items()}
    assert sent, "the snapshot sends fingerprints"
    assert {k: ours.get(k) for k in sent} == sent


def test_a_fingerprint_from_the_snapshot_is_accepted_and_the_answer_gives_the_next(
    folder: Path,
) -> None:
    sent = snapshot_prints(folder)
    plan = Plan(folder_texts(folder))
    result = plan.edit(
        {
            "op": "set_sizing",
            "id": "T-PAINT",
            "fingerprint": sent["T-PAINT"],
            "effort": "7d",
            "origin": {"kind": "owner"},
        }
    )
    for name, text in result.writes:
        assert text is not None
        (folder / name).write_bytes(text.encode("utf-8"))
    after = snapshot_prints(folder)
    [item] = result.answer["items"]
    assert item["fingerprint"] == after["T-PAINT"] != sent["T-PAINT"]
    # the old one is stale now
    stale = plan.conflict(
        {
            "op": "set_sizing",
            "id": "T-PAINT",
            "fingerprint": sent["T-PAINT"],
            "effort": "8d",
            "origin": {"kind": "owner"},
        }
    )
    assert stale == {"item": {"kind": "task", "id": "T-PAINT"}, "yours": "8d", "theirs": "7d"}
    # a dependency names its successor's fingerprint
    plan.edit(
        {
            "op": "add_dependency",
            "predecessor": "T-TILES",
            "successor": "S-JOBS",
            "fingerprint": after["S-JOBS"],
        }
    )
