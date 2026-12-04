"""Write a plan as files (feature #3): TO #44-#48.

Fixture ``renovation`` is the format guide's complete example.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from .helpers import (
    ROOT,
    build,
    build_in_fresh_process,
    calculated,
    check,
    copy_fixture,
    dates,
    dependency,
    edit_text,
    edit_yaml,
    find_item,
    fixture,
    git,
    init_repo,
    read_yaml,
    rewrite_yaml,
    row,
    row_ids,
)


def _all_yaml_ids(folder: Path) -> set[str]:
    """Every ``id`` the author wrote in the plan's YAML files (items, people, deliverables...)."""
    ids: set[str] = set()

    def walk(data: object) -> None:
        if isinstance(data, dict):
            if isinstance(data.get("id"), str):
                ids.add(data["id"])
            for v in data.values():
                walk(v)
        elif isinstance(data, list):
            for v in data:
                walk(v)

    for path in [folder / "plan.yaml", *sorted((folder / "wbs").glob("*.yaml"))]:
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    return ids


def test_guide_example_is_clean() -> None:
    """TO #44 (automated part): the guide's complete example is accepted with no problem.

    Also: every item shown carries the ID its author wrote.
    """
    assert check("renovation") == []
    snap = build("renovation")
    assert snap["problems"] == []
    assert snap["meta"]["state"] == "ready"
    written = _all_yaml_ids(fixture("renovation"))
    shown = set(row_ids(snap)) | {p["id"] for p in snap["people"]}
    shown |= {d["id"] for d in snap["deliverables"]}
    # Every WBS item, person and deliverable the author wrote is shown under its own ID.
    wbs_and_people = {
        i for i in written if not i.startswith(("RENO", "technical", "contractual", "management"))
    }
    assert wbs_and_people <= shown, sorted(wbs_and_people - shown)
    # The guide example is exactly the fixture: its folder layout is the one the guide shows.
    guide = (ROOT / "docs" / "format" / "guide.md").read_text(encoding="utf-8")
    for item_id in ("T-REWIRE", "T-PLUMB", "M-HANDOVER", "L1-ELEC-001"):
        assert item_id in guide


# ------------------------------------------------------------------------------ TO #45

STYLES = ["block-sorted", "flow-quoted", "folded"]


@pytest.mark.parametrize("style", STYLES)
def test_authorship_makes_no_difference(style: str, tmp_path: Path) -> None:
    """TO #45: other key order, quoting, spacing (and file layout) give identical results."""
    original = copy_fixture("renovation", tmp_path, "original")
    rewritten = copy_fixture("renovation", tmp_path, "rewritten")
    rewrite_yaml(rewritten, style)
    # The rewrite is a real change of the text, and the files are still accepted.
    assert (rewritten / "plan.yaml").read_bytes() != (original / "plan.yaml").read_bytes()
    assert check(rewritten) == []

    a, b = build(original), build(rewritten)
    ignore_files = style == "folded"  # the folded layout names other files
    assert calculated(a, ignore_files=ignore_files) == calculated(b, ignore_files=ignore_files)
    # Dates, loading and costs spelled out: the named parts of the TO.
    assert a["totals"] == b["totals"] or ignore_files
    assert [r["results"] for r in a["rows"]] == [r["results"] for r in b["rows"]]
    assert a["loading"] == b["loading"] and a["team"] == b["team"]
    assert a["gaps"] == b["gaps"] == []
    # Only meta may differ, and only by where the folder is, when it was built, and who changed it.
    assert a["meta"]["plan_format"] == b["meta"]["plan_format"] == "0.1"
    assert a["meta"]["state"] == b["meta"]["state"] == "ready"


# ------------------------------------------------------------------------------ TO #46


def test_fresh_clone_reproduces(tmp_path: Path) -> None:
    """TO #46: a fresh clone in another place gives the same dates, loading, costs and gaps."""
    home = tmp_path / "empty-home"
    home.mkdir()
    repo = copy_fixture("renovation", tmp_path, "repo")
    init_repo(repo, home)

    first = build_in_fresh_process(repo, home, tmp_path / "cwd1")
    # The toolkit leaves nothing behind in the project folder (no cache to carry along).
    assert git(repo, home, "status", "--porcelain").stdout.strip() == ""

    clone = tmp_path / "elsewhere" / "clone"
    clone.parent.mkdir()
    git(tmp_path, home, "clone", "-q", str(repo), str(clone))
    for cache in (".planner", ".cache", "__pycache__", ".planner-cache"):
        for path in clone.rglob(cache):
            raise AssertionError(f"unexpected toolkit cache {path}")
    second = build_in_fresh_process(clone, tmp_path / "other-home", tmp_path / "cwd2")

    assert calculated(first) == calculated(second)
    assert first["meta"]["fingerprint"] == second["meta"]["fingerprint"]
    assert first["totals"]["finish"] == "2027-04-28T16:00"
    assert first["totals"]["cost"] == "12800" and first["gaps"] == []
    assert first["meta"]["folder"] != second["meta"]["folder"]


def test_no_result_setting_outside_the_project_files() -> None:
    """TO #46: nothing outside the project files (environment, home folder) is read by the
    calculation, loading or snapshot code."""
    src = ROOT / "src" / "project_planner"
    offenders = []
    for package in ("engine", "planfiles", "links", "sprints", "snapshot", "analysis"):
        for path in sorted((src / package).rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if re.search(r"os\.environ|getenv|expanduser|Path\.home|\.planner(rc)?\b", text):
                offenders.append(path.relative_to(src).as_posix())
    assert offenders == []


# ------------------------------------------------------------------------------ TO #47


def test_rename_and_move_keep_identity(tmp_path: Path) -> None:
    """TO #47: renaming a task and moving it under another group keeps its ID, dependencies
    and links; only the displayed WBS number changes."""
    folder = copy_fixture("renovation", tmp_path)
    before = build(folder)
    old = row(before, "T-REWIRE")
    assert old["wbs"] == "2.2"
    deps_before = {
        (d["pred"], d["succ"], d["type"], d.get("lag", {}).get("value")): d["id"]
        for d in before["dependencies"]
        if "T-REWIRE" in (d["pred"], d["succ"])
    }
    assert len(deps_before) == 3  # T-DEMO -> T-REWIRE, T-REWIRE -> T-PLASTER, T-REWIRE -> T-INSPECT

    # In the YAML: rename the task and move it, as the first item, from G-WORKS to G-FINISH.
    moved: dict[str, object] = {}

    def take(data: dict) -> None:  # wbs/20-works.yaml
        item = find_item(data["items"], "T-REWIRE")
        data["items"].remove(item)
        item["name"] = "Rewire all circuits"
        moved["item"] = item

    edit_yaml(folder, "wbs/20-works.yaml", take)
    edit_yaml(folder, "wbs/30-finishing.yaml", lambda data: data["items"].insert(0, moved["item"]))

    after = build(folder)
    assert check(folder) == []
    new = row(after, "T-REWIRE")
    # Identity: ID, name as renamed, requirement links, structure tags, deliverable links.
    assert new["id"] == "T-REWIRE" and new["name"] == "Rewire all circuits"
    assert new["requirements"] == old["requirements"] == ["L1-ELEC-001", "L1-ELEC-002"]
    assert new["deliverables"] == old["deliverables"] == ["D-ELEC-CERT"]
    assert new["inputs"] == old["inputs"]
    # Dependencies are the same entries, both directions.
    deps_after = {
        (d["pred"], d["succ"], d["type"], d.get("lag", {}).get("value")): d["id"]
        for d in after["dependencies"]
        if "T-REWIRE" in (d["pred"], d["succ"])
    }
    assert deps_after == deps_before
    assert dependency(after, "T-REWIRE", "T-INSPECT")["lag"] == {"value": "2", "unit": "d"}
    # The requirements tree still points at the same task.
    for rec in after["requirements"]["records"]:
        if rec["id"] in ("L1-ELEC-001", "L1-ELEC-002"):
            assert "T-REWIRE" in rec["tasks"]
    # Only the displayed WBS number (and the placement it follows from) changed.
    assert new["wbs"] == "3.1" and new["parent"] == "G-FINISH" and old["parent"] == "G-WORKS"
    assert new["wbs"] != old["wbs"]
    assert dates(after, "T-REWIRE") == dates(before, "T-REWIRE")
    assert new["results"] == old["results"]


# ------------------------------------------------------------------------------ TO #48


def test_git_merge_and_diff(tmp_path: Path) -> None:
    """TO #48: two branches changing different tasks merge without conflict; the diff of an
    estimate change is just that change. (Readability in an editor: manual.)"""
    home = tmp_path / "home"
    repo = copy_fixture("renovation", tmp_path, "repo")
    init_repo(repo, home)
    base = git(repo, home, "rev-parse", "HEAD").stdout.strip()

    git(repo, home, "checkout", "-q", "-b", "a")
    edit_text(
        repo,
        "wbs/20-works.yaml",
        "name: Strip-out and demolition\n    duration: 3d",
        "name: Strip-out and demolition\n    duration: 4d",
    )
    git(repo, home, "commit", "-q", "-am", "longer demolition")
    git(repo, home, "checkout", "-q", "-b", "b", base)
    edit_text(repo, "wbs/20-works.yaml", "    effort: 12d\n", "    effort: 14d\n")
    git(repo, home, "commit", "-q", "-am", "bigger rewiring estimate")

    # The estimate change as Git shows it: one removed line, one added line, readable.
    diff = git(repo, home, "diff", base, "b", "-U0").stdout
    removed = [ln for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    added = [ln for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    assert [ln.strip() for ln in removed] == ["-    effort: 12d".strip()]
    assert [ln.strip() for ln in added] == ["+    effort: 14d".strip()]
    assert diff.count("diff --git") == 1

    git(repo, home, "checkout", "-q", "a")
    merged = git(repo, home, "merge", "--no-edit", "b", check=False)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    assert "CONFLICT" not in merged.stdout
    assert git(repo, home, "status", "--porcelain").stdout.strip() == ""
    assert check(repo) == []

    snap = build(repo)
    assert row(snap, "T-DEMO")["inputs"]["sizing"]["qty"] == {"value": "4", "unit": "d"}
    assert row(snap, "T-REWIRE")["inputs"]["sizing"]["qty"] == {"value": "14", "unit": "d"}
    assert snap["problems"] == []

    # Plain text a person can read: UTF-8, real lines, no tabs, nothing binary.
    for path in [repo / "plan.yaml", *sorted((repo / "wbs").glob("*.yaml"))]:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        assert b"\x00" not in raw and "\t" not in text
        assert len(text.splitlines()) >= 5 and max(len(ln) for ln in text.splitlines()) < 200
    assert read_yaml(repo / "plan.yaml")["format"] == "0.1"
