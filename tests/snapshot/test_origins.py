"""Origins, the proposed list, fingerprints, in_git and the last change (M08, #330).

The oracle is the ``assistant`` fixture (``tests/fixtures/plans/assistant/README.md``, section
Origins): its seven proposed values and the origin of each value it lists. A plan written here
covers what the fixture does not: every kind of value, a record written for a whole list, a
series and its track, and fingerprints made from the file's own lines.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from project_planner.planfiles.fingerprint import fingerprint, split_lines
from project_planner.snapshot.build import build_snapshot, in_git
from tests.snapshot.conftest import PLANS, build, row, schema_errors

ASSISTANT = PLANS / "assistant"


def snapshot_of(folder: Path, **extra: Any) -> Any:
    return build_snapshot(folder, meta_extra={"in_git": False, **extra})


def copy_assistant(dest: Path) -> Path:
    shutil.copytree(ASSISTANT, dest, ignore=shutil.ignore_patterns("make_large.py", "__pycache__"))
    return dest


def write(folder: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return folder


def proposed_of(snapshot: Any) -> list[tuple[str, str, str]]:
    return [(p["item"], p["item_kind"], p["field"]) for p in snapshot["proposed"]]


def provenance_kinds(snapshot: Any) -> dict[str, str]:
    """``<id>.<field>`` -> origin kind, for every value of the snapshot that gives one."""
    out: dict[str, str] = {}
    for r in snapshot["rows"]:
        for key, p in r.get("provenance", {}).items():
            out[f"{r['id']}.{key}"] = p["kind"]
        inputs = r.get("inputs") or {}
        sizing = inputs.get("sizing")
        if sizing and "provenance" in sizing:
            out[f"{r['id']}.{sizing['mode']}"] = sizing["provenance"]["kind"]
        for a in inputs.get("assignments", []):
            if "provenance" in a:
                out[f"{r['id']}.people:{a['person']}"] = a["provenance"]["kind"]
        for n in inputs.get("needs", []):
            if "provenance" in n:
                out[f"{r['id']}.needs:{n['role']}"] = n["provenance"]["kind"]
    for d in snapshot["dependencies"]:
        if "provenance" in d:
            out[f"{d['succ']}.after:{d['pred']}"] = d["provenance"]["kind"]
    for p in snapshot["people"]:
        if "provenance" in p:
            out[f"{p['id']}.person"] = p["provenance"]["kind"]
    for d in snapshot["deliverables"]:
        if "provenance" in d:
            out[f"{d['id']}.item"] = d["provenance"]["kind"]
    for b in snapshot["sprints"]["backlog"]:
        if "provenance" in b:
            out[f"{b['id']}.estimate"] = b["provenance"]["kind"]
    for rec in snapshot["requirements"]["records"]:
        if "provenance" in rec:
            out[rec["id"]] = rec["provenance"]["kind"]
    return out


# ======================================================================== the fixture (oracle)


@pytest.fixture(scope="module")
def assistant() -> Any:
    return build("assistant", in_git=False)


def test_assistant_snapshot_is_valid(assistant: Any) -> None:
    assert schema_errors(assistant) == []


def test_assistant_origins_by_kind(assistant: Any) -> None:
    kinds = provenance_kinds(assistant)
    # README, Origins: the four kinds, value by value.
    assert kinds["T-REWIRE.effort"] == "proposed"
    assert kinds["T-REWIRE.objective"] == "owner"
    assert kinds["T-REWIRE.people:P-ANA"] == "confirmed"
    assert kinds["T-REWIRE.after:T-DEMO"] == "source"
    assert kinds["T-PLUMB.after:T-DEMO"] == "owner"
    assert kinds["P-BEN.person"] == "owner"
    assert kinds["P-ANA.person"] == "source"
    assert kinds["P-DAN.person"] == "confirmed"
    assert kinds["P-CARA.person"] == "proposed"
    assert kinds["T-PAINT.effort"] == "owner"
    assert kinds["T-TILES.effort"] == "owner"
    assert kinds["T-CABLING.duration"] == "owner"
    assert kinds["T-WIFI.duration"] == "owner"
    assert kinds["T-PERMIT-APP.effort"] == "confirmed"
    assert kinds["T-PLUMB.effort"] == "confirmed"
    assert kinds["T-SURVEY.duration"] == "source"
    assert kinds["S-JOBS.sprint_length"] == "owner"
    assert kinds["F-DOORS.estimate"] == "owner"
    assert kinds["F-SHELVES.estimate"] == "proposed"
    assert kinds["D-ELEC-CERT.item"] == "source"
    assert kinds["REQ-005"] == "owner"
    assert kinds["REQ-001"] == "source"
    assert kinds["REQ-031"] == "confirmed"
    assert kinds["REQ-008"] == "proposed"
    assert kinds["ASM-001"] == "proposed"


def test_assistant_values_without_origin_have_none(assistant: Any) -> None:
    kinds = provenance_kinds(assistant)
    for key in ("P-EVA.person", "T-INSTALL.duration", "T-CLEAN.duration", "F-SKIRTING.estimate"):
        assert key not in kinds
    assert "provenance" not in row(assistant, "G-WORKS")
    plaster = row(assistant, "T-PLASTER")
    assert "provenance" not in plaster["inputs"]["needs"][0]  # README: none: T-PLASTER's need
    sprint_focus = assistant["sprints"]["series"][0]
    assert "focus_factor" not in provenance_kinds(assistant)
    assert sprint_focus["focus_factor"] == "0.8"


def test_origin_fields_are_the_records(assistant: Any) -> None:
    rewire = row(assistant, "T-REWIRE")
    effort = rewire["inputs"]["sizing"]["provenance"]
    assert effort == {
        "kind": "proposed",
        "by": "assistant",
        "on": "2026-12-02",
        "note": "about 1.5 days per room, 8 rooms",
    }
    assert rewire["provenance"]["objective"] == {"kind": "owner", "by": "owner", "on": "2026-12-01"}
    dependency = next(d for d in assistant["dependencies"] if d["id"] == "T-DEMO->T-REWIRE")
    assert dependency["provenance"]["ref"] == "brief.md §5"
    assert dependency["provenance"]["quote"] == "the rewiring starts once the strip-out is done"
    assert (
        row(assistant, "T-REWIRE")["inputs"]["assignments"][0]["provenance"]["kind"] == "confirmed"
    )


def test_assistant_has_four_origins_on_t_rewire(assistant: Any) -> None:
    kinds = {k: v for k, v in provenance_kinds(assistant).items() if k.startswith("T-REWIRE.")}
    assert sorted(set(kinds.values())) == ["confirmed", "owner", "proposed", "source"]


def test_proposed_is_the_seven_values_of_the_fixture(assistant: Any) -> None:
    assert proposed_of(assistant) == [
        ("T-DEMO", "row", "duration"),
        ("T-REWIRE", "row", "effort"),
        ("T-PLASTER", "row", "duration"),
        ("P-CARA", "person", "hourly_rate"),
        ("F-SHELVES", "backlog_item", "estimate"),
        ("REQ-008", "requirement", "item"),
        ("ASM-001", "requirement", "item"),
    ]
    assert [(p["name"], p["value"]) for p in assistant["proposed"]] == [
        ("Strip-out and demolition", "3d"),
        ("Electrical rewiring", "12d"),
        ("Plastering", "4d"),
        ("Cara", "45"),
        ("Build the shelves", "2pd"),
        ("REQ-008", "The rooms shall be pleasant to live in."),
        ("ASM-001", "The load-bearing walls need no reinforcement."),
    ]
    assert assistant["proposed"][1] == {
        "item": "T-REWIRE",
        "item_kind": "row",
        "name": "Electrical rewiring",
        "field": "effort",
        "value": "12d",
        "note": "about 1.5 days per room, 8 rooms",
        "by": "assistant",
        "on": "2026-12-02",
    }


def test_proposed_entries_match_the_origins_in_the_snapshot(assistant: Any) -> None:
    kinds = provenance_kinds(assistant)
    proposed_keys = {k for k, v in kinds.items() if v == "proposed"}
    listed = {
        f"{p['item']}.person"
        if p["item_kind"] == "person"
        else p["item"]
        if p["item_kind"] == "requirement"
        else f"{p['item']}.{p['field']}"
        for p in assistant["proposed"]
    }
    assert listed == proposed_keys


# ============================================================================= a plan of our own

PLAN = """\
format: "0.2"
project: {id: KIT, name: Kitchen, start: 2027-03-01}
people:
  - id: P-A
    name: Ann
    role: Electrician
    hourly_rate: 50
    provenance:
      hourly_rate: {kind: proposed, by: assistant, date: 2026-12-02, note: "going rate"}
  - id: P-B
    name: Bob
    hourly_rate: 40
    provenance:
      item: {kind: proposed, by: planner-agent}
  - id: P-C
    name: Cy
    provenance:
      hourly_rate: {kind: owner, by: owner, date: 2026-12-01}
deliverables:
  - id: D-1
    name: Safety certificate
    produced_by: [T-1]
    provenance:
      item: {kind: proposed, by: planner-agent, note: "needed by the insurer"}
"""

PHASE = """\
id: G-1
name: Phase
description: The one phase.
provenance:
  name: {kind: proposed, by: assistant, date: 2026-12-04, note: "renamed from the brief"}
  description: {kind: source, ref: "brief.md §1"}
  objective: {kind: owner, by: owner}
objective: Done well.
items:
  - id: T-1
    name: First
    effort: 4d
    people:
      - {person: P-A, percent: 100, provenance: {kind: proposed, by: assistant, note: "alone"}}
      - {person: P-B, percent: 50}
    needs:
      - {role: Plasterer, count: 2, percent: 50, provenance: {kind: proposed, by: assistant}}
    provenance:
      effort: {kind: proposed, by: assistant, date: 2026-12-02}
      item: {kind: source, ref: "brief.md §2"}

  # a comment between the tasks

  - id: T-2
    name: Second
    duration: 3d
    after:
      - {item: T-1, type: SS, lag: 2d}
      - {item: T-3, type: FS, lag: -1d}
    provenance:
      duration: {kind: confirmed, by: owner}
      after: {kind: proposed, by: planner-agent, note: "just a guess"}
  - id: T-3
    name: Third
    duration: 1d
    after:
      - {item: T-1, provenance: {kind: owner, by: owner}}
"""


def kitchen(tmp_path: Path) -> Path:
    return write(tmp_path / "plan", {"plan.yaml": PLAN, "wbs/10-phase.yaml": PHASE})


def test_kitchen_is_valid_and_has_origins(tmp_path: Path) -> None:
    snapshot = snapshot_of(kitchen(tmp_path))
    assert schema_errors(snapshot) == []
    kinds = provenance_kinds(snapshot)
    assert kinds["G-1.name"] == "proposed"
    assert kinds["G-1.description"] == "source"
    assert kinds["G-1.objective"] == "owner"
    assert kinds["T-1.item"] == "source"
    assert kinds["T-1.effort"] == "proposed"
    assert kinds["T-1.people:P-A"] == "proposed"
    assert "T-1.people:P-B" not in kinds
    assert kinds["T-1.needs:Plasterer"] == "proposed"
    assert kinds["T-2.duration"] == "confirmed"
    assert kinds["T-2.after:T-1"] == "proposed"  # inherited from the whole list
    assert kinds["T-2.after:T-3"] == "proposed"
    assert kinds["T-3.after:T-1"] == "owner"
    assert kinds["P-A.person"] == "proposed"
    assert kinds["P-B.person"] == "proposed"  # the item as a whole
    assert kinds["P-C.person"] == "owner"
    assert kinds["D-1.item"] == "proposed"
    assert row(snapshot, "G-1")["provenance"].keys() == {"name", "description", "objective"}


def test_proposed_order_and_fields(tmp_path: Path) -> None:
    snapshot = snapshot_of(kitchen(tmp_path))
    assert [(p["item"], p["field"], p["value"]) for p in snapshot["proposed"]] == [
        ("G-1", "name", "Phase"),
        ("T-1", "effort", "4d"),
        ("T-1", "people:P-A", "100%"),
        ("T-1", "needs:Plasterer", "Plasterer × 2 at 50%"),
        ("T-2", "after", "T-1 SS +2d, T-3 FS -1d"),
        ("P-A", "hourly_rate", "50"),
        ("P-B", "item", "Bob"),
        ("D-1", "item", "Safety certificate"),
    ]
    kinds = [p["item_kind"] for p in snapshot["proposed"]]
    assert kinds == ["row"] * 5 + ["person", "person", "deliverable"]


def test_a_record_for_a_whole_list_is_one_entry_with_every_entry_joined(tmp_path: Path) -> None:
    snapshot = snapshot_of(kitchen(tmp_path))
    after = [p for p in snapshot["proposed"] if p["item"] == "T-2"]
    assert len(after) == 1
    assert after[0]["field"] == "after"
    assert after[0]["value"] == "T-1 SS +2d, T-3 FS -1d"
    assert after[0]["note"] == "just a guess"
    assert after[0]["by"] == "planner-agent"
    assert after[0]["on"] is None


def test_an_entry_with_its_own_record_beats_the_list_record(tmp_path: Path) -> None:
    phase = PHASE.replace(
        "      - {item: T-1, type: SS, lag: 2d}\n",
        "      - {item: T-1, type: SS, lag: 2d, provenance: {kind: source, ref: brief.md}}\n",
    )
    snapshot = snapshot_of(write(tmp_path / "p", {"plan.yaml": PLAN, "wbs/10-phase.yaml": phase}))
    after = [p for p in snapshot["proposed"] if p["item"] == "T-2"]
    assert [(p["field"], p["value"]) for p in after] == [("after", "T-3 FS -1d")]
    assert provenance_kinds(snapshot)["T-2.after:T-1"] == "source"


def test_series_track_and_members(tmp_path: Path) -> None:
    sprints = """\
sprint_series:
  - id: S-1
    name: Jobs
    sprint_length: 1w
    focus_factor: 0.8
    tracks:
      - id: TR-A
        name: Team A
        members:
          - {person: P-A, percent: 100, provenance: {kind: proposed, by: assistant}}
          - {person: P-B, percent: 50}
        provenance:
          name: {kind: owner, by: owner}
    provenance:
      sprint_length: {kind: proposed, by: assistant, note: "weekly"}
      focus_factor: {kind: source, ref: "brief.md §3"}
"""
    snapshot = snapshot_of(write(kitchen(tmp_path), {"sprints.yaml": sprints}))
    assert schema_errors(snapshot) == []
    series = row(snapshot, "S-1")
    assert series["provenance"].keys() == {"sprint_length", "focus_factor"}
    assert row(snapshot, "TR-A")["provenance"]["name"]["kind"] == "owner"
    team = snapshot["sprints"]["series"][0]["tracks"][0]["team"]
    assert team[0]["provenance"]["kind"] == "proposed"
    assert "provenance" not in team[1]
    listed = {(p["item"], p["field"], p["value"]) for p in snapshot["proposed"]}
    assert ("S-1", "sprint_length", "1w") in listed
    assert ("TR-A", "members:P-A", "100%") in listed
    assert not [p for p in snapshot["proposed"] if p["field"] == "focus_factor"]


def test_backlog_estimate_and_whole_item_origins(tmp_path: Path) -> None:
    backlog = """\
backlog:
  - id: E-1
    name: Jobs
    items:
      - id: F-1
        name: Doors
        estimate: 3pd
        provenance: {estimate: {kind: proposed, by: assistant}}
      - id: F-2
        name: Windows
        estimate: 16h
        provenance: {estimate: {kind: proposed, by: assistant}}
      - id: F-3
        name: Roof
        estimate: 2d
        provenance: {item: {kind: source, ref: "brief.md"}}
"""
    snapshot = snapshot_of(write(kitchen(tmp_path), {"backlog.yaml": backlog}))
    values = {
        p["item"]: p["value"] for p in snapshot["proposed"] if p["item_kind"] == "backlog_item"
    }
    assert values == {"F-1": "3pd", "F-2": "16h"}
    f3 = next(b for b in snapshot["sprints"]["backlog"] if b["id"] == "F-3")
    assert f3["provenance"]["kind"] == "source"


def test_requirements_are_proposed_in_file_order(tmp_path: Path) -> None:
    requirements = """\
requirements:
  - id: REQ-001
    statement: First, proposed.
    provenance: {kind: proposed, by: agent-one}
  - id: REQ-002
    statement: Second, from a source.
    provenance: {kind: source, ref: "brief.md §2"}
  - id: ASM-001
    kind: assumption
    statement: Third, proposed.
    provenance: {kind: proposed, by: agent-two, note: "assumed"}
"""
    snapshot = snapshot_of(write(kitchen(tmp_path), {"requirements.yaml": requirements}))
    records = [p for p in snapshot["proposed"] if p["item_kind"] == "requirement"]
    assert [(p["item"], p["name"], p["field"], p["value"]) for p in records] == [
        ("REQ-001", "REQ-001", "item", "First, proposed."),
        ("ASM-001", "ASM-001", "item", "Third, proposed."),
    ]
    assert records[1]["note"] == "assumed"
    # records come last
    assert snapshot["proposed"][-2:] == records


def test_no_proposed_values_gives_an_empty_list(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    for name in ("wbs/20-works.yaml", "plan.yaml", "backlog.yaml", "requirements.yaml"):
        path = folder / name
        path.write_text(
            path.read_text(encoding="utf-8").replace("kind: proposed", "kind: owner"),
            encoding="utf-8",
        )
    snapshot = snapshot_of(folder)
    assert snapshot["proposed"] == []
    assert schema_errors(snapshot) == []


def test_empty_folder_has_an_empty_proposed_list(tmp_path: Path) -> None:
    snapshot = snapshot_of(tmp_path)
    assert snapshot["meta"]["state"] == "empty"
    assert snapshot["proposed"] == []
    assert schema_errors(snapshot) == []


def test_a_confirmed_value_leaves_the_proposed_list(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    path = folder / "wbs" / "20-works.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace(
            "duration: {kind: proposed, by: assistant, date: 2026-12-02, note:",
            "duration: {kind: confirmed, by: owner, date: 2026-12-05, note:",
        ),
        encoding="utf-8",
    )
    snapshot = snapshot_of(folder)
    # both phase 2 durations (T-DEMO, T-PLASTER) were confirmed; the effort is still proposed
    assert [p["item"] for p in snapshot["proposed"]][:2] == ["T-REWIRE", "P-CARA"]


# ================================================================================ fingerprints


def lines_fingerprint(path: Path, first: int, last: int) -> str:
    lines = split_lines(path.read_bytes().decode("utf-8"))
    return fingerprint("".join(f"{line}\n" for line in lines[first - 1 : last]))


def test_row_fingerprints_are_the_hash_of_the_items_own_lines() -> None:
    snapshot = build("assistant", in_git=False)
    works = ASSISTANT / "wbs" / "20-works.yaml"
    text = works.read_bytes().decode("utf-8")
    lines = split_lines(text)

    def span(task: str) -> tuple[int, int]:
        start = next(i for i, line in enumerate(lines, 1) if line.strip() == f"- id: {task}")
        end = start
        for i in range(start + 1, len(lines) + 1):
            if lines[i - 1].startswith("  - id:"):
                break
            if lines[i - 1].strip():
                end = i
        return start, end

    for task in ("T-DEMO", "T-REWIRE", "T-PLUMB", "T-PLASTER"):
        first, last = span(task)
        assert row(snapshot, task)["fingerprint"] == lines_fingerprint(works, first, last), task
    # the group's own lines: the file without the tasks (everything from the first to the last)
    first_task = span("T-DEMO")[0]
    last_task = span("T-PLASTER")[1]
    expected = fingerprint(
        "".join(f"{line}\n" for line in lines[: first_task - 1] + lines[last_task:])
    )
    assert row(snapshot, "G-WORKS")["fingerprint"] == expected


def test_a_child_changes_nothing_in_its_parents_fingerprint(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    before = snapshot_of(folder)
    path = folder / "wbs" / "20-works.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("effort: 12d", "effort: 13d"), encoding="utf-8"
    )
    after = snapshot_of(folder)
    for item in ("G-WORKS", "T-DEMO", "T-PLUMB", "T-PLASTER", "S-JOBS"):
        assert row(after, item)["fingerprint"] == row(before, item)["fingerprint"], item
    assert row(after, "T-REWIRE")["fingerprint"] != row(before, "T-REWIRE")["fingerprint"]
    assert after["meta"]["fingerprint"] != before["meta"]["fingerprint"]


def test_adding_a_child_leaves_the_parents_fingerprint(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    before = snapshot_of(folder)
    path = folder / "wbs" / "20-works.yaml"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("\n  - id: T-NEW\n    name: Something new\n    duration: 1d\n")
    after = snapshot_of(folder)
    assert row(after, "T-NEW")["fingerprint"]
    for item in ("G-WORKS", "T-PLASTER", "T-DEMO"):
        assert row(after, item)["fingerprint"] == row(before, item)["fingerprint"], item


def test_fingerprints_do_not_depend_on_line_endings(tmp_path: Path) -> None:
    lf = copy_assistant(tmp_path / "lf")
    crlf = copy_assistant(tmp_path / "crlf")
    for folder, ending in ((lf, b"\n"), (crlf, b"\r\n")):
        for path in folder.rglob("*.yaml"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", ending))
    a, b = snapshot_of(lf), snapshot_of(crlf)
    assert [r["fingerprint"] for r in a["rows"]] == [r["fingerprint"] for r in b["rows"]]
    assert [x["fingerprint"] for x in a["sprints"]["backlog"]] == [
        x["fingerprint"] for x in b["sprints"]["backlog"]
    ]
    assert a["project"]["fingerprint"] == b["project"]["fingerprint"]
    assert a["meta"]["fingerprint"] != b["meta"]["fingerprint"]  # the files' bytes differ


def test_every_row_and_backlog_item_has_a_fingerprint(tmp_path: Path) -> None:
    snapshot = snapshot_of(copy_assistant(tmp_path / "plan"))
    assert all("fingerprint" in r for r in snapshot["rows"])
    assert all("fingerprint" in b for b in snapshot["sprints"]["backlog"])
    assert all(len(r["fingerprint"]) == 12 for r in snapshot["rows"])
    # distinct items have distinct lines, so distinct fingerprints
    prints = [r["fingerprint"] for r in snapshot["rows"]]
    assert len(set(prints)) == len(prints)


def test_series_and_track_fingerprints(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    before = snapshot_of(folder)
    path = folder / "sprints.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "{person: P-CARA, percent: 100}", "{person: P-CARA, percent: 90}"
        ),
        encoding="utf-8",
    )
    after = snapshot_of(folder)
    # a track's members are the track's lines, not the series'
    assert row(after, "S-JOBS")["fingerprint"] == row(before, "S-JOBS")["fingerprint"]
    assert row(after, "C")["fingerprint"] != row(before, "C")["fingerprint"]


def test_project_fingerprint_is_the_project_block(tmp_path: Path) -> None:
    snapshot = snapshot_of(copy_assistant(tmp_path / "plan"))
    lines = split_lines((ASSISTANT / "plan.yaml").read_bytes().decode("utf-8"))
    first = lines.index("project:") + 1
    last = next(i for i, line in enumerate(lines, 1) if line.startswith("calendar:")) - 2
    assert snapshot["project"]["fingerprint"] == fingerprint(
        "".join(f"{line}\n" for line in lines[first - 1 : last])
    )


def test_a_file_that_is_not_yaml_gives_rows_without_fingerprints(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    (folder / "wbs" / "40-it.yaml").write_text("id: G-IT\nname: [unclosed\n", encoding="utf-8")
    snapshot = snapshot_of(folder)
    assert schema_errors(snapshot) == []
    assert "fingerprint" in row(snapshot, "G-WORKS")


# ======================================================================================= in_git


def test_in_git_for_a_plain_folder_and_a_repository(tmp_path: Path) -> None:
    plain = copy_assistant(tmp_path / "plain")
    assert in_git(plain) is False
    assert build_snapshot(plain)["project"]["in_git"] is False

    repo = copy_assistant(tmp_path / "repo")
    (repo / ".git").mkdir()
    assert in_git(repo) is True
    assert build_snapshot(repo)["project"]["in_git"] is True


def test_in_git_for_a_folder_inside_a_repository(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    inside = copy_assistant(tmp_path / "plans" / "house")
    assert build_snapshot(inside)["project"]["in_git"] is True


def test_in_git_for_a_linked_worktree(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "worktree")
    (folder / ".git").write_text("gitdir: ../elsewhere/.git/worktrees/w\n", encoding="utf-8")
    assert build_snapshot(folder)["project"]["in_git"] is True


def test_in_git_can_be_given_by_the_service(tmp_path: Path) -> None:
    plain = copy_assistant(tmp_path / "plain")
    assert build_snapshot(plain, meta_extra={"in_git": True})["project"]["in_git"] is True
    repo = copy_assistant(tmp_path / "repo")
    (repo / ".git").mkdir()
    assert build_snapshot(repo, meta_extra={"in_git": False})["project"]["in_git"] is False


def test_in_git_of_a_missing_folder_is_false(tmp_path: Path) -> None:
    assert in_git(tmp_path / "nowhere") is False


# ================================================================================= last change


def test_last_change_by_and_summary(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    last = {
        "file": "wbs/20-works.yaml",
        "time": "2026-12-12T10:14:58+01:00",
        "author": None,
        "by": "assistant",
        "summary": "1 sizing changed",
    }
    snapshot = snapshot_of(folder, last_change=last)
    assert snapshot["meta"]["last_change"] == last
    assert schema_errors(snapshot) == []


@pytest.mark.parametrize("by", ["assistant", "owner-chat", "owner-viewer", "file"])
def test_every_author_is_passed_on(tmp_path: Path, by: str) -> None:
    folder = copy_assistant(tmp_path / "plan")
    last = {"file": "plan.yaml", "time": "2026-12-12T10:14:58+01:00", "author": "Ann", "by": by}
    snapshot = snapshot_of(folder, last_change=last)
    assert snapshot["meta"]["last_change"] == last


def test_last_change_without_by_and_summary_is_what_git_knows(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    last = {"file": "plan.yaml", "time": "2026-12-12T10:14:58+01:00", "author": "Ann"}
    snapshot = snapshot_of(folder, last_change=last)
    assert snapshot["meta"]["last_change"] == last
    assert "by" not in snapshot["meta"]["last_change"]


def test_an_unknown_author_or_empty_summary_is_left_out(tmp_path: Path) -> None:
    folder = copy_assistant(tmp_path / "plan")
    last = {
        "file": "plan.yaml",
        "time": "2026-12-12T10:14:58+01:00",
        "author": None,
        "by": "somebody",
        "summary": "",
    }
    snapshot = snapshot_of(folder, last_change=last)
    assert snapshot["meta"]["last_change"] == {
        "file": "plan.yaml",
        "time": "2026-12-12T10:14:58+01:00",
        "author": None,
    }
    assert schema_errors(snapshot) == []
