"""Requirement tags reach the snapshot (#157, Organizer view)."""

from __future__ import annotations

import shutil
from pathlib import Path

from project_planner.snapshot import build_snapshot

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "renovation"


def test_tags_are_read_trimmed_and_deduplicated(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    l1 = folder / "requirements" / "L1.md"
    text = l1.read_text(encoding="utf-8")
    text = text.replace("ID: L1-ELEC-001\n", "ID: L1-ELEC-001\nTags: RFT,  Technical , ,RFT\n", 1)
    l1.write_text(text, encoding="utf-8")
    records = {r["id"]: r for r in build_snapshot(folder)["requirements"]["records"]}
    assert records["L1-ELEC-001"]["tags"] == ["RFT", "Technical"]
    assert records["L1-ELEC-002"]["tags"] == []
