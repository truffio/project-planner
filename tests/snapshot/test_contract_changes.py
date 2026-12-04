"""Contract changes made in integration (T17, #146): staffing-need percent, provenance note,
warnings about values used as written (fallback ``reported``), sprints without dates."""

from __future__ import annotations

import shutil
from pathlib import Path

from project_planner.snapshot.build import build_snapshot

from .conftest import FIXED_META, PLANS, schema_errors

WORKSHOP = """\
  - id: T-WORKSHOP
    name: Backlog workshop
    duration: 5d
    people: [P-PO]
"""


def _sprints_copy(tmp_path: Path) -> Path:
    folder = tmp_path / "sprints"
    shutil.copytree(PLANS / "sprints", folder)
    return folder


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_need_percent_note_and_reported_warning(tmp_path: Path) -> None:
    folder = _sprints_copy(tmp_path)
    _edit(
        folder / "wbs" / "10-inception.yaml",
        WORKSHOP,
        WORKSHOP
        + "    needs:\n"
        + "      - {role: Facilitator, count: 2, percent: 50,"
        + " provenance: {kind: proposed, note: half days only}}\n",
    )
    snap = build_snapshot(folder, meta_extra=FIXED_META)
    assert schema_errors(snap) == []
    row = next(r for r in snap["rows"] if r["id"] == "T-WORKSHOP")
    need = row["inputs"]["needs"][0]
    assert (need["role"], need["count"], need["percent"]) == ("Facilitator", "2", "50")
    assert need["provenance"]["note"] == "half days only"
    # "proposed" without "by": the value is used, the warning is listed as reported
    reported = [p for p in snap["problems"] if p["fallback"] == "reported"]
    assert [p["code"] for p in reported] == ["PROVENANCE_MISSING_BY"]
    assert reported[0]["fallback_text"] == "used as written"
    assert snap["totals"]["counts"]["not_shown"] == len(snap["problems"]) - 1


def test_need_at_full_time_has_no_percent() -> None:
    snap = build_snapshot(PLANS / "renovation", meta_extra=FIXED_META)
    needs = [n for r in snap["rows"] for n in r.get("inputs", {}).get("needs", [])]
    assert needs and all("percent" not in n for n in needs)
    plasterers = next(n for n in needs if n["role"] == "Plasterer")
    assert plasterers["count"] == "2"


def test_sprints_of_an_undated_series_are_listed_without_dates_or_bars(tmp_path: Path) -> None:
    folder = _sprints_copy(tmp_path)
    # The workshop needs effort but nobody is named: it cannot be scheduled, nor can the series.
    _edit(
        folder / "wbs" / "10-inception.yaml",
        WORKSHOP,
        "  - id: T-WORKSHOP\n    name: Backlog workshop\n    effort: 5d\n",
    )
    snap = build_snapshot(folder, meta_extra=FIXED_META)
    assert schema_errors(snap) == []
    series = snap["sprints"]["series"][0]
    assert series["start"] is None
    assert series["sprints"], "the grid keeps its cells"
    assert all(s["start"] is None and s["finish"] is None for s in series["sprints"])
    sprint_ids = {s["id"] for s in series["sprints"]}
    assert not [b for b in snap["bars"] if b["sprint"] in sprint_ids]
