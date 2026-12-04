"""Capture features and project requirements with stable IDs (feature #6): TO #56, #57, #58."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .helpers import build, check, copy_fixture, edit_text, fixture, row

REQS = fixture("renovation") / "requirements"


def _records(snap: dict) -> dict[str, dict]:
    return {r["id"]: r for r in snap["requirements"]["records"]}


def test_reqviewer_format() -> None:
    """TO #56: a requirements folder in ReqViewer's format (L0, L1) is read by the toolkit and
    produces a ReqViewer page with no format findings; each requirement shows ID, statement and
    provenance, and features group their requirements."""
    snap = build("renovation")
    reqs = snap["requirements"]
    assert {r["file"] for r in reqs["records"]} == {"requirements/L0.md", "requirements/L1.md"}
    records = _records(snap)
    assert list(records) == [
        "L0-REN-001",
        "L1-ELEC-001",
        "L1-ELEC-002",
        "L0-REN-002",
        "L1-BATH-001",
        "L1-HEAT-001",
        "L0-REN-003",
        "L1-FIN-001",
        "L0-ASM-001",
    ]
    assert {r["level"] for r in records.values()} == {"L0", "L1"}
    for rec in records.values():  # ID, statement and provenance on every record
        assert rec["id"] and rec["statement"].strip()
        assert rec["provenance"]["kind"] in ("source", "proposed", "confirmed")
    assert records["L1-ELEC-001"]["statement"].startswith("All the wiring shall be replaced")
    assert records["L1-ELEC-001"]["provenance"] == {"kind": "source", "ref": "brief.md §2"}
    assert records["L1-ELEC-002"]["provenance"] == {"kind": "proposed", "by": "requirements-agent"}
    assert records["L1-BATH-001"]["provenance"]["kind"] == "confirmed"
    assert records["L1-BATH-001"]["provenance"]["by"] == "owner"
    # Features (L0, type Feature) group their requirements.
    features = {i: r for i, r in records.items() if r["type"] == "Feature"}
    assert set(features) == {"L0-REN-001", "L0-REN-002", "L0-REN-003"}
    assert features["L0-REN-001"]["children"] == ["L1-ELEC-001", "L1-ELEC-002"]
    assert features["L0-REN-002"]["children"] == ["L1-BATH-001", "L1-HEAT-001"]
    assert features["L0-REN-003"]["children"] == ["L1-FIN-001"]
    assert records["L1-ELEC-001"]["parents"] == ["L0-REN-001"]
    # Every plan problem list is empty too: the toolkit found nothing wrong in the files.
    assert check("renovation") == [] and snap["problems"] == []


def test_reqviewer_page_has_no_format_findings(tmp_path: Path) -> None:
    """TO #56: ReqViewer itself, run on the same folder, builds its page and finds no problem."""
    out = tmp_path / "viewer.html"
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "reqviewer",
            "--root",
            str(fixture("renovation")),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr.strip() == ""
    assert out.is_file() and "<html" in out.read_text(encoding="utf-8").lower()

    from reqviewer import graph
    from reqviewer.config import Config

    data = graph.build(fixture("renovation"), Config())
    assert data["findings"] == {} and data["problems"] == []
    shown = [n["id"] for n in data["nodes"] if n["kind"] in ("req", "asm")]
    assert sorted(shown) == sorted(
        _records(build("renovation"))
    )  # the records ReqViewer shows are ours


def test_task_links_and_unknown_reference(tmp_path: Path) -> None:
    """TO #57: a task naming two existing requirements shows both in its details and in the
    requirements tree; an unknown requirement ID is reported by validation."""
    snap = build("renovation")
    rewire = row(snap, "T-REWIRE")
    assert rewire["requirements"] == ["L1-ELEC-001", "L1-ELEC-002"]
    records = _records(snap)
    for req_id in rewire["requirements"]:
        assert "T-REWIRE" in records[req_id]["tasks"]
    assert records["L1-ELEC-001"]["tasks"] == ["T-REWIRE", "T-INSPECT"]
    # Tree data: a record's tasks are the rows that name it, and only those.
    for rec in records.values():
        named_by = [r["id"] for r in snap["rows"] if rec["id"] in r.get("requirements", [])]
        assert sorted(rec["tasks"]) == sorted(named_by)
    assert check("renovation") == []

    folder = copy_fixture("renovation", tmp_path)
    edit_text(
        folder,
        "wbs/20-works.yaml",
        "requirements: [L1-ELEC-001, L1-ELEC-002]",
        "requirements: [L1-ELEC-001, L1-NOPE-999]",
    )
    after = build(folder)
    # The link that cannot be used is left out and listed; the valid one stays.
    assert row(after, "T-REWIRE")["requirements"] == ["L1-ELEC-001"]
    assert [(x["code"], x["item"], x["field"]) for x in after["problems"]] == [
        ("UNKNOWN_REF", "T-REWIRE", "requirements")
    ]
    assert "T-REWIRE" not in _records(after)["L1-ELEC-002"]["tasks"]
    # Validation (check_folder, as planner check runs it) reports the unknown ID.
    problems = [p for p in check(folder) if p.code == "UNKNOWN_REF"]
    assert len(problems) == 1
    p = problems[0]
    assert (p.item_id, p.field, p.file) == ("T-REWIRE", "requirements", "wbs/20-works.yaml")
    assert "L1-NOPE-999" in p.message


def test_source_document_and_no_quality_judgement() -> None:
    """TO #58: a requirement citing a section of a Markdown brief shows that reference; a vague
    requirement is accepted as written, with no quality warning."""
    snap = build("renovation")
    records = _records(snap)
    cited = records["L1-ELEC-001"]
    assert cited["source"] == "brief.md §2"
    assert cited["provenance"]["ref"] == "brief.md §2"
    brief = (fixture("renovation") / "brief.md").read_text(encoding="utf-8")
    assert "## 2. Scope" in brief  # the cited document and section exist in the project folder
    vague = records["L1-FIN-001"]
    assert vague["statement"] == "The rooms shall look nice and bright."
    assert vague["uncovered"] is False and "T-PAINT" in vague["tasks"]
    # No problem, no flag anywhere mentions the wording.
    assert check("renovation") == []
    assert snap["problems"] == []
    every_flag_text = " ".join(
        f["text"] + f["label"] for r in snap["rows"] for f in r.get("flags", [])
    )
    assert "L1-FIN-001" not in every_flag_text
    for word in ("vague", "ambiguous", "unclear", "wording", "quality"):
        assert word not in every_flag_text.lower()
    # Missing coverage is a gap of the tree, not a judgement of wording.
    assert records["L1-HEAT-001"]["uncovered"] is True
