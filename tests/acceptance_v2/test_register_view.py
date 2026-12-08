"""The requirements register as the snapshot shows it (R12, #220).

TO #175, #176, #177, #199 (``docs/test-procedures-register.md``), plus TO #56 and #58 of the
old requirements suite, whose behaviour is still valid in the new layout (records with an ID,
a statement and provenance; a cited source; no judgement of wording). The register rows of the
viewer itself are TO #174 (Playwright).

Every test works on a temporary copy of a fixture, never on the fixture.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .helpers import (
    build,
    check,
    copy_fixture,
    edit_text,
    fixture,
    planner,
    read_yaml,
)

#: Keys a register row may have (contract/README.md, "Register"): nothing else, in particular
#: no counter, marker or "new" flag.
ROW_KEYS = {"index", "kind", "indent", "tags", "fingerprint", "arranged", "id", "text"}


def _record_ids(folder: Path) -> list[str]:
    return [r["id"] for r in read_yaml(folder / "requirements.yaml")["requirements"]]


def _row_ids(snap: dict[str, Any]) -> list[str]:
    return [r["id"] for r in snap["register"]["rows"] if r["kind"] == "req"]


def _walk_keys(data: Any) -> set[str]:
    """Every mapping key anywhere in ``data``."""
    if isinstance(data, dict):
        return set(data) | {k for v in data.values() for k in _walk_keys(v)}
    if isinstance(data, list):
        return {k for v in data for k in _walk_keys(v)}
    return set()


# ------------------------------------------------------------------------------ TO #175


def test_new_requirements_appear_at_the_bottom_each_exactly_once(tmp_path: Path) -> None:
    """TO #175: with no rows every requirement is shown unindented in file order; a requirement
    appended by an agent comes last, unindented and not arranged; every ID appears once."""
    # (a) the register fixture with `rows` emptied
    folder = copy_fixture("register", tmp_path, "a")
    text = (folder / "register.yaml").read_text(encoding="utf-8")
    head = text.split("\nrows:")[0]
    (folder / "register.yaml").write_text(head + "\nrows: []\n", encoding="utf-8")
    assert check(folder) == []

    snap = build(folder)  # step 1
    rows = snap["register"]["rows"]
    ids = _record_ids(folder)
    assert len(ids) == 43
    assert [r["id"] for r in rows] == ids  # file order, every requirement and assumption
    assert all(r["kind"] == "req" and r["indent"] == 0 for r in rows)  # unindented
    assert all(r["arranged"] is False and r["index"] is None for r in rows)
    assert snap["register"]["counts"] == {
        "requirements": 41,
        "assumptions": 2,
        "titles": 0,
        "notes": 0,
    }

    # (b) the register fixture as is, REQ-900 appended to requirements.yaml (step 2)
    folder = copy_fixture("register", tmp_path, "b")
    before = build(folder)
    assert [r["id"] for r in before["register"]["rows"][-2:]] == ["TEC-031", "TEC-032"]
    with (folder / "requirements.yaml").open("a", encoding="utf-8", newline="") as fh:
        fh.write(
            "\n  - id: REQ-900\n    level: L1\n    statement: The agent added this requirement.\n"
        )
    assert check(folder) == []
    snap = build(folder)
    rows = snap["register"]["rows"]
    last = rows[-1]
    assert (last["id"], last["indent"], last["arranged"]) == ("REQ-900", 0, False)
    assert last["index"] is None and last["fingerprint"] is None
    assert [r["id"] for r in rows[-3:]] == ["TEC-031", "TEC-032", "REQ-900"]
    # The arranged rows are exactly as before, and nothing marks the new one except `arranged`.
    assert rows[:-1] == before["register"]["rows"]
    assert all(set(r) <= ROW_KEYS for r in rows)
    assert set(snap["register"]) == {"columns", "rows", "counts"}
    assert set(snap["register"]["counts"]) == {"requirements", "assumptions", "titles", "notes"}
    # Every ID appears exactly once in register.rows.
    shown = _row_ids(snap)
    assert sorted(shown) == sorted(_record_ids(folder))
    assert len(shown) == len(set(shown)) == 44


# ------------------------------------------------------------------------------ TO #176


def test_a_register_entry_for_a_missing_requirement_is_left_out_and_reported(
    tmp_path: Path,
) -> None:
    """TO #176: `{req: GONE-001}` in register.yaml is reported by `planner check` (file, line,
    ID), has no row in the snapshot, and is listed as not shown; all other rows are present."""
    folder = copy_fixture("register", tmp_path)
    reference = build(folder)
    edit_text(folder, "register.yaml", "rows:\n", "rows:\n  - {req: GONE-001}\n")
    line = (folder / "register.yaml").read_text(encoding="utf-8").splitlines().index(
        "  - {req: GONE-001}"
    ) + 1

    # Step 1: planner check.
    problems = check(folder)
    assert [(p.code, p.file, p.line, p.item_id) for p in problems] == [
        ("REGISTER_UNKNOWN_ID", "register.yaml", line, "GONE-001")
    ]
    done = planner("check", folder)
    assert done.returncode == 1  # an error: `check` exits 1 when a problem is an error
    assert f"register.yaml:{line}" in done.stdout
    assert "REGISTER_UNKNOWN_ID" in done.stdout and "GONE-001" in done.stdout

    # Step 1: the snapshot.
    snap = build(folder)
    assert "GONE-001" not in _row_ids(snap)
    assert [
        (p["code"], p["file"], p["line"], p["item"], p["fallback"]) for p in snap["problems"]
    ] == [("REGISTER_UNKNOWN_ID", "register.yaml", line, "GONE-001", "left_out")]
    assert snap["totals"]["counts"]["not_shown"] == 1  # listed among the items not shown
    # All other rows are present, with the same content (the indexes skip the left-out row).
    others = [
        {**r, "index": None if r["index"] is None else r["index"] - 1}
        for r in snap["register"]["rows"]
    ]
    assert len(snap["register"]["rows"]) == len(reference["register"]["rows"])
    assert _row_ids(snap) == _row_ids(reference)
    assert [r["id"] if "id" in r else r["text"] for r in others] == [
        r["id"] if "id" in r else r["text"] for r in reference["register"]["rows"]
    ]
    assert snap["register"]["counts"] == reference["register"]["counts"]


# ------------------------------------------------------------------------------ TO #177


def test_the_register_shows_no_tasks_or_coverage() -> None:
    """TO #177 (the snapshot part): no uncovered or coverage field anywhere, no requirements on
    a task row, no tasks on a record, and counts of requirements, titles and notes only. The
    viewer's text (no "no task", no status bar coverage) is checked by Playwright."""
    for name in ("renovation", "sprints", "register"):
        snap = build(name)
        keys = _walk_keys(snap)
        assert not {k for k in keys if re.search("uncovered|coverage|without_requirement", k)}, name
        assert all("requirements" not in r for r in snap["rows"]), name
        for rec in snap["requirements"]["records"]:
            assert not {"tasks", "parents", "children", "uncovered", "type", "source"} & set(rec)
        assert set(snap["requirements"]) == {"layout", "files", "records"}, name
        assert set(snap["register"]["counts"]) == {
            "requirements",
            "assumptions",
            "titles",
            "notes",
        }, name
        for text in (
            f["text"] + f.get("label", "") for r in snap["rows"] for f in r.get("flags", [])
        ):
            assert not re.search("no task|without task|coverage|without requirement", text, re.I)
    # The converted renovation plan has tasks, and they carry no requirements.
    snap = build("renovation")
    assert snap["totals"]["counts"]["tasks"] == 10
    assert snap["register"]["counts"]["requirements"] == 8


# ------------------------------------------------------------------------------ TO #199


def test_all_requirements_live_in_one_file_each_with_its_level(tmp_path: Path) -> None:
    """TO #199: every record is read from requirements.yaml with its level; a record without a
    level shows an empty level and no problem."""
    folder = copy_fixture("register", tmp_path)
    edit_text(folder, "requirements.yaml", "  - id: PRJ-004\n    level: L0\n", "  - id: PRJ-004\n")
    assert "level" not in next(
        r for r in read_yaml(folder / "requirements.yaml")["requirements"] if r["id"] == "PRJ-004"
    )

    snap = build(folder)
    assert check(folder) == []  # no problem for the missing level
    assert planner("check", folder).stdout.strip() == "No problems found."
    assert snap["problems"] == []
    reqs = snap["requirements"]
    assert (reqs["layout"], reqs["files"]) == ("yaml", ["requirements.yaml"])
    records = reqs["records"]
    assert [r["id"] for r in records] == _record_ids(folder)  # all of them, in file order
    assert len(records) == 43
    assert {r["file"] for r in records} == {"requirements.yaml"}
    by_id = {r["id"]: r for r in records}
    assert by_id["PRJ-004"]["level"] is None  # empty level
    assert by_id["PRJ-004"]["statement"].startswith("Phase A shall be complete")
    for rid, rec in by_id.items():
        if rid != "PRJ-004":
            assert rec["level"] in ("L0", "L1"), rid
    assert by_id["TEC-013"]["level"] == "L1" and by_id["COM-001"]["level"] == "L0"
    # The record without a level is still in the register, in its place.
    assert "PRJ-004" in _row_ids(snap)


# ------------------------------------------------------------------------------ old TO #56


def test_records_show_id_statement_and_provenance() -> None:
    """TO #56 (what is still valid): requirements and assumptions are read from the plan's own
    files with an ID, a statement and provenance, in file order, with no format findings."""
    snap = build("renovation")
    records = {r["id"]: r for r in snap["requirements"]["records"]}
    assert list(records) == [
        "L0-REN-001",
        "L0-REN-002",
        "L0-REN-003",
        "L0-ASM-001",
        "L1-ELEC-001",
        "L1-ELEC-002",
        "L1-BATH-001",
        "L1-HEAT-001",
        "L1-FIN-001",
    ]
    assert {r["level"] for r in records.values()} == {"L0", "L1"}
    for rec in records.values():
        assert rec["id"] and rec["statement"].strip()
        assert rec["provenance"]["kind"] in ("source", "proposed", "confirmed")
    assert records["L1-ELEC-001"]["statement"].startswith("All the wiring shall be replaced")
    assert records["L1-ELEC-001"]["provenance"] == {"kind": "source", "ref": "brief.md §2"}
    assert records["L1-ELEC-002"]["provenance"] == {"kind": "proposed", "by": "requirements-agent"}
    assert records["L1-BATH-001"]["provenance"] == {
        "kind": "confirmed",
        "by": "owner",
        "ref": "brief.md §2",
    }
    assert records["L0-ASM-001"]["kind"] == "assumption"
    assert [k for k, r in records.items() if r["requirement_type"] == "Feature"] == [
        "L0-REN-001",
        "L0-REN-002",
        "L0-REN-003",
    ]
    assert check("renovation") == [] and snap["problems"] == []


# ------------------------------------------------------------------------------ old TO #58


def test_source_document_and_no_quality_judgement() -> None:
    """TO #58: a requirement citing a section of a Markdown brief shows that reference; a vague
    requirement is accepted as written, with no quality warning."""
    snap = build("renovation")
    records = {r["id"]: r for r in snap["requirements"]["records"]}
    cited = records["L1-ELEC-001"]
    assert cited["provenance"]["ref"] == "brief.md §2"
    brief = (fixture("renovation") / "brief.md").read_text(encoding="utf-8")
    assert "## 2. Scope" in brief  # the cited document and section exist in the project folder
    vague = records["L1-FIN-001"]
    assert vague["statement"] == "The rooms shall look nice and bright."
    # No problem, no flag anywhere mentions the wording.
    assert check("renovation") == []
    assert snap["problems"] == []
    every_flag_text = " ".join(
        f["text"] + f["label"] for r in snap["rows"] for f in r.get("flags", [])
    )
    assert "L1-FIN-001" not in every_flag_text
    for word in ("vague", "ambiguous", "unclear", "wording", "quality"):
        assert word not in every_flag_text.lower()
