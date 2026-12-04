"""Contract: plan-folder requirements go through ReqViewer itself without format findings (TO 56).

The renovation folder is built by ReqViewer (command line and library) and by our reader; none of
them may report a finding. A broken folder must be reported by all, so the checks are not blind.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from project_planner.links import read_requirements, reqviewer_findings

from .conftest import PLANS, RENOVATION

pytestmark = pytest.mark.unit

FOLDERS_WITH_REQUIREMENTS = sorted(
    p.parent.parent.relative_to(PLANS).as_posix() for p in PLANS.rglob("requirements/L0.md")
)


def run_reqviewer(root: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "reqviewer", "--root", str(root), "--out", str(out)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def test_fixture_folders_with_requirements_exist() -> None:
    assert "renovation" in FOLDERS_WITH_REQUIREMENTS


@pytest.mark.parametrize("folder", FOLDERS_WITH_REQUIREMENTS)
def test_reqviewer_command_line_builds_the_page(folder: str, tmp_path: Path) -> None:
    out = tmp_path / "viewer.html"
    done = run_reqviewer(PLANS / folder, out)
    assert done.returncode == 0, done.stderr
    assert out.is_file() and "<html" in out.read_text(encoding="utf-8").lower()
    assert done.stderr == ""


@pytest.mark.parametrize("folder", FOLDERS_WITH_REQUIREMENTS)
def test_reqviewer_reports_no_finding(folder: str) -> None:
    assert reqviewer_findings(PLANS / folder) == {}


@pytest.mark.parametrize("folder", FOLDERS_WITH_REQUIREMENTS)
def test_our_reader_reports_no_problem(folder: str) -> None:
    records, problems = read_requirements(PLANS / folder)
    assert records and problems == ()


def test_renovation_has_nine_records_in_the_page_data() -> None:
    """The records the toolkit reads are the records ReqViewer shows."""
    from reqviewer import graph
    from reqviewer.config import Config

    data = graph.build(RENOVATION, Config())
    shown = [n["id"] for n in data["nodes"] if n["kind"] in ("req", "asm")]
    assert shown == [r.id for r in read_requirements(RENOVATION)[0]]
    assert data["findings"] == {} and data["problems"] == []


def test_a_broken_folder_is_reported_by_reqviewer_and_by_us(tmp_path: Path) -> None:
    (tmp_path / "requirements").mkdir()
    (tmp_path / "requirements" / "L0.md").write_text(
        "```req\nID: L0-A-001\nStatement: Fine.\nParent(s): L0-GONE-001\n```\n\n"
        "```req\nID: L0-B-001\n",
        encoding="utf-8",
    )
    findings = reqviewer_findings(tmp_path)
    assert {f["code"] for fs in findings.values() for f in fs} >= {"FORMAT", "UNKNOWN_PARENT"}
    _, problems = read_requirements(tmp_path)
    assert {p.code for p in problems} >= {"REQUIREMENTS_FORMAT", "UNKNOWN_REF"}
    assert all(p.file == "requirements/L0.md" and p.line for p in problems)
