"""Editing the register through ``planner edit`` (R12, #220): TO #179, #181, #189, #190.

Each test works on a temporary copy of the ``register`` fixture and drives the command line as
an agent does. The parts of these procedures that need the viewer (the dialog, the toolbar, the
reload) are Playwright's (R14). Property tests of random edit sequences are R05's
(``tests/edits``).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .helpers import build, check, copy_fixture, edit_text, planner, read_yaml

REQ = "requirements.yaml"
REG = "register.yaml"


def sha(folder: Path, name: str) -> str:
    return hashlib.sha256((folder / name).read_bytes()).hexdigest()


def edit(folder: Path, *args: str | Path, expect: int = 0) -> dict[str, Any]:
    """``planner edit FOLDER ARGS --json``: the answer, after checking the exit code."""
    done = planner("edit", folder, *args, "--json")
    assert done.returncode == expect, f"{args}: exit {done.returncode}\n{done.stdout}{done.stderr}"
    return json.loads(done.stdout) if done.stdout.strip() else {}


def row_of(folder: Path, **match: Any) -> dict[str, Any]:
    """The register row (from the snapshot) matching ``match`` (``id=…`` or ``text=…``)."""
    for r in build(folder)["register"]["rows"]:
        if all(r.get(k) == v for k, v in match.items()):
            return r
    raise KeyError(match)


def ids_in_register(folder: Path) -> list[str]:
    rows = read_yaml(folder / REG)["rows"]
    return [r["req"] for r in rows if "req" in r]


# ------------------------------------------------------------------------------ TO #179


def test_titles_and_notes_are_never_mistaken_for_requirements(tmp_path: Path) -> None:
    """TO #179: rows an agent appends to register.yaml are a title and a note with no ID and are
    not counted as requirements; adding, renaming and deleting a title through `planner edit`
    leaves requirements.yaml byte-identical."""
    folder = copy_fixture("register", tmp_path)
    reference = build(folder)
    assert reference["register"]["counts"] == {
        "requirements": 41,
        "assumptions": 2,
        "titles": 5,
        "notes": 1,
    }
    req_before = sha(folder, REQ)

    # Step 1: as an agent, append the two rows to register.yaml.
    last = "  - {req: ASM-002, indent: 1, tags: {category: Technical}}\n"
    edit_text(folder, REG, last, last + "  - {title: Agent title}\n  - {note: Agent note}\n")

    # Step 2: build the snapshot and run planner check.
    snap = build(folder)
    rows = snap["register"]["rows"]
    [title] = [r for r in rows if r.get("text") == "Agent title"]
    [note] = [r for r in rows if r.get("text") == "Agent note"]
    assert (title["kind"], note["kind"]) == ("title", "note")
    assert "id" not in title and "id" not in note
    assert title["arranged"] and note["arranged"]
    counts = snap["register"]["counts"]
    assert counts["requirements"] == reference["register"]["counts"]["requirements"] == 41
    assert counts["assumptions"] == 2
    assert (counts["titles"], counts["notes"]) == (6, 2)
    assert len(snap["requirements"]["records"]) == 43
    assert check(folder) == []
    assert planner("check", folder).stdout.strip() == "No problems found."
    assert sha(folder, REQ) == req_before

    # Step 3: add, rename and delete a title through planner edit.
    added = edit(
        folder, "add-row", "--after", str(note["index"]), "--kind", "title", "--text", "Fresh title"
    )
    [new] = added["rows"]
    assert row_of(folder, text="Fresh title")["kind"] == "title"
    assert sha(folder, REQ) == req_before
    edit(folder, "set-row-text", "--row", str(new["index"]), "--text", "Renamed title")
    assert row_of(folder, text="Renamed title")["kind"] == "title"
    assert sha(folder, REQ) == req_before
    edit(folder, "delete-rows", "--rows", str(new["index"]))
    after = build(folder)
    assert "Renamed title" not in [r.get("text") for r in after["register"]["rows"]]
    assert after["register"]["counts"] == counts
    assert sha(folder, REQ) == req_before  # requirements.yaml: byte-identical
    assert check(folder) == []


# ------------------------------------------------------------------------------ TO #181


def test_the_outline_stays_well_formed(tmp_path: Path) -> None:
    """TO #181: indenting a row already one level deeper than the row above changes nothing and
    says why; moving PRJ-004 to the end leaves it once, at the end, in both the snapshot and
    register.yaml."""
    folder = copy_fixture("register", tmp_path)
    prj4 = row_of(folder, id="PRJ-004")
    above = build(folder)["register"]["rows"][prj4["index"] - 1]
    assert (above["kind"], above["text"], above["indent"], prj4["indent"]) == (
        "title",
        "Schedule",
        1,
        2,
    )  # PRJ-004 is already one level deeper than the row above it
    before = {name: sha(folder, name) for name in (REQ, REG)}

    # Step 1: indent-rows on that row.
    done = planner("edit", folder, "indent-rows", "--rows", str(prj4["index"]), "--delta", "1")
    assert done.returncode == 1  # refused
    assert "INDENT_NOT_ALLOWED" in done.stderr
    assert "one level deeper than the row above" in done.stderr  # it reports why
    assert {name: sha(folder, name) for name in (REQ, REG)} == before  # no change

    # Step 2: move-rows with PRJ-004 to the end.
    edit(folder, "move-rows", "--rows", "PRJ-004", "--after", "end")
    snap = build(folder)
    ids = [r["id"] for r in snap["register"]["rows"] if r["kind"] == "req"]
    assert ids.count("PRJ-004") == 1
    assert ids[-1] == "PRJ-004"  # at the end
    assert snap["register"]["rows"][-1]["arranged"] is True
    assert ids_in_register(folder).count("PRJ-004") == 1  # register.yaml contains it once
    assert (folder / REG).read_text(encoding="utf-8").count("{req: PRJ-004") == 1
    assert sorted(ids) == sorted(r["id"] for r in snap["requirements"]["records"])
    assert sha(folder, REQ) == before[REQ]
    assert check(folder) == []


# ------------------------------------------------------------------------------ TO #189


def _statement_of(folder: Path, rid: str) -> str:
    return str(
        next(r for r in read_yaml(folder / REQ)["requirements"] if r["id"] == rid)["statement"]
    )


def test_a_new_requirement_is_written_where_it_belongs(tmp_path: Path) -> None:
    """TO #189 (files and snapshot): a requirement added below TEC-013 is TEC-033, at TEC-013's
    indent, in both files, with TEC-031 and TEC-032 left as they were."""
    folder = copy_fixture("register", tmp_path)
    tec13 = row_of(folder, id="TEC-013")
    answer = edit(
        folder,
        "add-requirement",
        "--after",
        "TEC-013",
        "--statement",
        "Every study desk shall have a reading lamp.",
    )
    assert answer["created_id"] == "TEC-033"
    snap = build(folder)
    rows = snap["register"]["rows"]
    at = next(i for i, r in enumerate(rows) if r.get("id") == "TEC-033")
    assert rows[at - 1].get("id") == "TEC-013"  # directly below TEC-013
    assert rows[at]["indent"] == tec13["indent"] == 1  # at the same indent
    assert rows[at]["arranged"] is True
    assert rows[at + 1]["id"] == "TEC-014"
    assert [r["id"] for r in rows[-2:]] == ["TEC-031", "TEC-032"]
    assert _statement_of(folder, "TEC-033") == "Every study desk shall have a reading lamp."
    assert "TEC-033" in ids_in_register(folder)
    record = next(r for r in read_yaml(folder / REQ)["requirements"] if r["id"] == "TEC-033")
    assert record.get("kind", "requirement") == "requirement"
    assert check(folder) == []


def test_the_new_id_rule(tmp_path: Path) -> None:
    """TO #189 (the ID rule): prefix REQ when no requirement is above; a retired TEC-040 makes
    the next TEC ID TEC-041; an assumption is ASM-003, stored with `kind: assumption`."""
    folder = copy_fixture("register", tmp_path)

    # With prefix REQ and no requirement above: REQ-001 (below the Commercial title).
    answer = edit(folder, "add-requirement", "--after", "0", "--statement", "A first requirement.")
    assert answer["created_id"] == "REQ-001"
    assert row_of(folder, id="REQ-001")["indent"] == 0

    # A retired TEC-040 (an agent keeps retired_ids by hand) makes the next ID TEC-041.
    edit_text(
        folder,
        REG,
        "retired_ids: [PRJ-006, PRJ-007, PRJ-008, PRJ-009]",
        "retired_ids: [PRJ-006, PRJ-007, PRJ-008, PRJ-009, TEC-040]",
    )
    assert check(folder) == []
    answer = edit(folder, "add-requirement", "--after", "TEC-013", "--statement", "Another one.")
    assert answer["created_id"] == "TEC-041"

    # Choosing Assumption gives ASM-003, after ASM-001 and ASM-002.
    answer = edit(
        folder,
        "add-requirement",
        "--after",
        "TEC-013",
        "--kind",
        "assumption",
        "--statement",
        "The shelving supplier delivers on time.",
    )
    assert answer["created_id"] == "ASM-003"
    stored = next(r for r in read_yaml(folder / REQ)["requirements"] if r["id"] == "ASM-003")
    assert stored["kind"] == "assumption"
    shown = next(r for r in build(folder)["requirements"]["records"] if r["id"] == "ASM-003")
    assert shown["kind"] == "assumption"
    assert build(folder)["register"]["counts"]["assumptions"] == 3
    assert check(folder) == []


# ------------------------------------------------------------------------------ TO #190


def test_deleting_a_requirement_retires_its_id(tmp_path: Path) -> None:
    """TO #190 (files): deleting PRJ-010 removes it from both files and lists it in retired_ids;
    a new requirement under PRJ-005 is PRJ-011, not PRJ-010. The confirmation dialog is
    Playwright's."""
    folder = copy_fixture("register", tmp_path)
    assert "PRJ-010" in ids_in_register(folder)
    answer = edit(folder, "delete-requirement", "--id", "PRJ-010")
    assert answer["ok"] is True

    assert "PRJ-010" not in [r["id"] for r in read_yaml(folder / REQ)["requirements"]]
    assert "PRJ-010" not in ids_in_register(folder)
    assert "PRJ-010" in read_yaml(folder / REG)["retired_ids"]
    snap = build(folder)
    assert "PRJ-010" not in [r["id"] for r in snap["register"]["rows"] if r["kind"] == "req"]
    assert snap["register"]["counts"]["requirements"] == 40
    assert check(folder) == []

    answer = edit(
        folder,
        "add-requirement",
        "--after",
        "PRJ-005",
        "--statement",
        "The handover shall be documented.",
    )
    assert answer["created_id"] == "PRJ-011"
    new = row_of(folder, id="PRJ-011")
    assert new["indent"] == row_of(folder, id="PRJ-005")["indent"]
    assert "PRJ-010" not in [r["id"] for r in read_yaml(folder / REQ)["requirements"]]
    assert check(folder) == []
