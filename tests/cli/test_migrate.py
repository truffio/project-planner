"""Tests for ``planner migrate`` (R06, TO #200): the old layout becomes format 0.2."""

from __future__ import annotations

import difflib
import os
import shutil
import stat
from pathlib import Path

import pytest
import yaml

from project_planner.cli import main
from project_planner.migrate._text import set_format, strip_links
from project_planner.planfiles import check_folder, load_folder

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "plans"
LEGACY_CODES = {"FORMAT_OLDER", "REQ_LEGACY_LEVEL_FILES", "REQ_TYPE_RENAMED", "LINK_NOT_USED"}
IDS = [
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


@pytest.fixture
def old(tmp_path: Path) -> Path:
    folder = tmp_path / "old"
    shutil.copytree(FIXTURES / "legacy-requirements", folder)
    return folder


def snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def migrate(folder: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(["migrate", str(folder)])
    out, err = capsys.readouterr()
    return code, out, err


def changed_lines(before: bytes, after: bytes) -> tuple[list[str], list[str]]:
    """(removed lines, added lines) between two texts."""
    a = before.decode("utf-8").splitlines()
    b = after.decode("utf-8").splitlines()
    removed: list[str] = []
    added: list[str] = []
    for line in difflib.unified_diff(a, b, lineterm="", n=0):
        if line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
        elif line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
    return removed, added


# ----------------------------------------------------------------------------
# The legacy-requirements fixture
# ----------------------------------------------------------------------------


def test_migrating_gives_a_plan_with_no_legacy_problem(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = {p.code for p in check_folder(old)}
    assert before >= LEGACY_CODES
    code, out, err = migrate(old, capsys)
    assert (code, err) == (0, "")
    assert not LEGACY_CODES & {p.code for p in check_folder(old)}
    assert main(["check", str(old)]) == 0
    assert capsys.readouterr().out.strip() == "No problems found."
    loaded = load_folder(old)
    assert loaded.format_version == "0.2"
    assert [r.id for r in loaded.requirement_records] == IDS
    assert "Run: planner check" in out


def test_ids_order_and_fields_match_the_renovation_fixture(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert migrate(old, capsys)[0] == 0
    mine = load_folder(old).requirement_records
    expected = load_folder(FIXTURES / "renovation").requirement_records
    assert [r.id for r in mine] == [r.id for r in expected] == IDS
    for got, want in zip(mine, expected, strict=True):
        for name in (
            "id",
            "kind",
            "level",
            "requirement_type",
            "statement",
            "rationale",
            "status",
            "provenance",
            "other_fields",
        ):
            assert getattr(got, name) == getattr(want, name), (got.id, name)


def test_fields_are_mapped_as_the_reference_says(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(old, capsys)
    records = {
        r["id"]: r
        for r in yaml.safe_load((old / "requirements.yaml").read_text("utf-8"))["requirements"]
    }
    assert list(records) == IDS
    asm = records["L0-ASM-001"]
    assert asm["kind"] == "assumption" and "requirement_type" not in asm
    assert asm["affects"] == "L0-REN-002"  # an other field, kept under its lower-case name
    assert asm["provenance"] == {"kind": "proposed", "by": "survey-agent"}
    first = records["L0-REN-001"]
    assert first["level"] == "L0" and first["requirement_type"] == "Feature"  # Type renamed
    assert first["provenance"] == {"kind": "source", "ref": "brief.md §2"}
    assert records["L1-ELEC-001"]["level"] == "L1"  # the level comes from the file name
    assert records["L1-BATH-001"]["provenance"] == {
        "kind": "confirmed",
        "by": "owner",
        "ref": "brief.md §2",
    }
    assert "kind" not in first  # a requirement: the default is not written
    for record in records.values():
        assert not {"type", "parents", "Parent(s)", "Type"} & set(record)


def test_requirements_yaml_is_in_canonical_block_style(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(old, capsys)
    lines = (old / "requirements.yaml").read_text(encoding="utf-8").splitlines()
    assert "requirements:" in lines
    start = lines.index("requirements:") + 1
    assert lines[start] == "  - id: L0-REN-001"
    assert lines[start + 1 : start + 7] == [
        "    level: L0",
        "    requirement_type: Feature",
        "    statement: The house shall have safe, modern electrics.",
        "    rationale: The original installation is unsafe and uninsurable.",
        "    status: Approved",
        "    provenance: {kind: source, ref: brief.md §2}",
    ]
    assert lines[start + 7] == ""  # one blank line between records


def test_register_has_one_unindented_row_per_record_in_order(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(old, capsys)
    text = (old / "register.yaml").read_text(encoding="utf-8")
    assert [ln for ln in text.splitlines() if ln.startswith("  - ")] == [
        f"  - {{req: {i}}}" for i in IDS
    ]
    loaded = load_folder(old)
    assert [(r.req_id, r.indent, dict(r.tags)) for r in loaded.register.rows] == [
        (i, 0, {}) for i in IDS
    ]


def test_links_are_dropped_and_listed(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = migrate(old, capsys)
    assert code == 0
    dropped = out.split("Dropped", 1)[1].split("Written:", 1)[0]
    for needle in (
        "requirements/L1.md:12: L1-ELEC-001: Parent(s): L0-REN-001",
        "requirements/L1.md:24: L1-ELEC-002: Parent(s): L0-REN-001",
        "requirements/L1.md:40: L1-BATH-001: Parent(s): L0-REN-002",
        "requirements/L1.md:53: L1-HEAT-001: Parent(s): L0-REN-002",
        "requirements/L1.md:69: L1-FIN-001: Parent(s): L0-REN-003",
        "wbs/20-works.yaml:21: T-REWIRE: requirements: [L1-ELEC-001, L1-ELEC-002]",
        "wbs/20-works.yaml:25: T-REWIRE: provenance.requirements:",
        "wbs/20-works.yaml:33: T-PLUMB: requirements: [L1-BATH-001]",
        "wbs/30-finishing.yaml:11: T-PAINT: requirements: [L1-FIN-001]",
        "wbs/30-finishing.yaml:23: T-INSPECT: requirements: [L1-ELEC-001]",
    ):
        assert needle in dropped, needle
    assert "(10;" in dropped
    # the L0 records said "Parent(s): —": no link, nothing to list
    assert "L0-REN" not in dropped.replace("Parent(s): L0-REN", "")


def test_level_files_and_their_folder_are_removed(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate(old, capsys)
    assert not (old / "requirements").exists()
    assert (old / "brief.md").is_file()  # other files are left alone


def test_the_folder_stays_when_something_else_is_in_it(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (old / "requirements" / "notes.txt").write_text("keep", encoding="utf-8")
    migrate(old, capsys)
    assert sorted(p.name for p in (old / "requirements").iterdir()) == ["notes.txt"]


def test_wbs_and_plan_change_only_on_the_expected_lines(
    old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(old)
    assert migrate(old, capsys)[0] == 0
    after = snapshot(old)
    assert set(after) - set(before) == {"requirements.yaml", "register.yaml"}
    assert set(before) - set(after) == {"requirements/L0.md", "requirements/L1.md"}
    unchanged = {"brief.md", "README.md", "wbs/10-preparation.yaml"}
    assert all(before[n] == after[n] for n in unchanged)
    assert changed_lines(before["plan.yaml"], after["plan.yaml"]) == (
        ['format: "0.1"'],
        ['format: "0.2"'],
    )
    assert changed_lines(before["wbs/20-works.yaml"], after["wbs/20-works.yaml"]) == (
        [
            "    requirements: [L1-ELEC-001, L1-ELEC-002]",
            "      requirements: {kind: proposed, by: planner-agent}",
            "    requirements: [L1-BATH-001]",
        ],
        [],
    )
    assert changed_lines(before["wbs/30-finishing.yaml"], after["wbs/30-finishing.yaml"]) == (
        ["    requirements: [L1-FIN-001]", "    requirements: [L1-ELEC-001]"],
        [],
    )


def test_a_second_run_changes_nothing(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert migrate(old, capsys)[0] == 0
    after_first = snapshot(old)
    code, out, err = migrate(old, capsys)
    assert (code, err) == (0, "")
    assert "nothing to migrate" in out and "format 0.2" in out
    assert snapshot(old) == after_first


def test_a_plan_already_at_0_2_is_left_alone(capsys: pytest.CaptureFixture[str]) -> None:
    folder = FIXTURES / "renovation"
    before = snapshot(folder)
    code, out, _ = migrate(folder, capsys)
    assert code == 0 and "nothing to migrate" in out
    assert snapshot(folder) == before


def test_edits_work_after_migrating(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["edit", str(old), "add-column", "--name", "X"]) == 1  # old layout: refused
    assert "planner migrate" in capsys.readouterr().err
    assert migrate(old, capsys)[0] == 0
    code = main(
        ["edit", str(old), "add-requirement", "--after", "end", "--statement", "Another one"]
    )
    out = capsys.readouterr().out
    assert code == 0 and "created_id: L1-FIN-002" in out
    assert main(["check", str(old)]) == 0


# ----------------------------------------------------------------------------
# Refusals (nothing changes)
# ----------------------------------------------------------------------------


@pytest.mark.parametrize("existing", ["requirements.yaml", "register.yaml"])
def test_refuses_when_the_new_files_already_exist(
    existing: str, old: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (old / existing).write_text("# mine\n", encoding="utf-8")
    before = snapshot(old)
    code, out, err = migrate(old, capsys)
    assert code == 1 and out == ""
    assert existing in err and "Nothing was changed" in err
    assert snapshot(old) == before


def test_refuses_when_a_block_would_be_lost(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = old / "requirements" / "L1.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("ID: L1-FIN-001", "ID: L1-ELEC-001"),
        encoding="utf-8",
    )
    before = snapshot(old)
    code, _, err = migrate(old, capsys)
    assert code == 1 and "DUPLICATE_ID" in err and "lost" in err
    assert snapshot(old) == before


def test_refuses_a_wbs_file_that_is_not_yaml(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (old / "wbs" / "20-works.yaml").write_text("id: [broken\n", encoding="utf-8")
    before = snapshot(old)
    code, _, err = migrate(old, capsys)
    assert code == 1 and "20-works.yaml" in err and "Nothing was changed" in err
    assert snapshot(old) == before


def test_not_a_folder_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["migrate", str(tmp_path / "missing")]) == 2
    assert main(["migrate", str(tmp_path)]) == 1  # a folder without plan.yaml
    assert "no plan.yaml" in capsys.readouterr().err


def test_a_locked_file_is_exit_4(
    old: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno

    def locked(src: object, dst: object) -> None:
        if os.name == "nt":
            raise PermissionError(errno.EACCES, "locked", None, 32)
        raise OSError(errno.EBUSY, "busy")

    monkeypatch.setattr(os, "replace", locked)
    code = main(["migrate", str(old), "--lock-timeout", "0.2"])
    err = capsys.readouterr().err
    assert code == 4 and "locked" in err
    monkeypatch.undo()
    assert (old / "requirements" / "L0.md").is_file()  # nothing removed


def test_read_only_files_are_migrated(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for rel in ("plan.yaml", "wbs/20-works.yaml", "requirements/L0.md"):
        os.chmod(old / rel, stat.S_IREAD)
    code, _, err = migrate(old, capsys)
    assert (code, err) == (0, "")
    assert os.access(old / "plan.yaml", os.W_OK)
    assert not (old / "requirements" / "L0.md").exists()


# ----------------------------------------------------------------------------
# Older plans without level files, and the text surgery
# ----------------------------------------------------------------------------


def test_format_0_1_without_level_files_just_changes_the_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "p"
    shutil.copytree(FIXTURES / "structure-only", folder)
    plan = folder / "plan.yaml"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace('format: "0.2"', "format: 0.1  # old"),
        encoding="utf-8",
    )
    code, out, _ = migrate(folder, capsys)
    assert code == 0
    assert 'format: "0.2"  # old' in plan.read_text(encoding="utf-8")
    assert not (folder / "requirements.yaml").exists()
    assert "Migrated" in out


def test_set_format_changes_only_that_value() -> None:
    text = "﻿# top\r\nformat: '0.1'   # keep\r\nproject:\r\n  id: X"
    assert set_format(text, "0.2") == '﻿# top\r\nformat: "0.2"   # keep\r\nproject:\r\n  id: X'
    assert set_format("project:\n  id: X\n", "0.2") == 'format: "0.2"\nproject:\n  id: X\n'


STRIP_CASES = {
    "block list": (
        "id: G\nitems:\n  - id: T\n    name: n\n    requirements:\n      - A\n      - B\n"
        "    effort: 1d\n",
        "id: G\nitems:\n  - id: T\n    name: n\n    effort: 1d\n",
    ),
    "indentless list and trailing comment": (
        "id: G\nitems:\n  - id: T\n    requirements:\n    - A\n    # about effort\n"
        "    effort: 1d\n",
        "id: G\nitems:\n  - id: T\n    # about effort\n    effort: 1d\n",
    ),
    "first key after the dash": (
        "id: G\nitems:\n  - requirements: [A]\n    id: T\n    effort: 1d\n",
        "id: G\nitems:\n  - id: T\n    effort: 1d\n",
    ),
    "provenance with other keys": (
        "id: G\nitems:\n  - id: T\n    provenance:\n      effort: {kind: proposed, by: a}\n"
        "      requirements: {kind: proposed, by: b}\n",
        "id: G\nitems:\n  - id: T\n    provenance:\n      effort: {kind: proposed, by: a}\n",
    ),
    "provenance with only the link": (
        "id: G\nitems:\n  - id: T\n    provenance:\n      requirements: {kind: proposed, by: b}\n"
        "    effort: 1d\n",
        "id: G\nitems:\n  - id: T\n    effort: 1d\n",
    ),
    "flow provenance": (
        "id: G\nitems:\n  - id: T\n    provenance: {effort: {kind: source, ref: x}, "
        "requirements: {kind: proposed, by: b}}\n",
        "id: G\nitems:\n  - id: T\n    provenance: {effort: {kind: source, ref: x}}\n",
    ),
    "flow item": (
        "id: G\nitems:\n  - {id: T, effort: 1d, requirements: [A, B]}\n",
        "id: G\nitems:\n  - {id: T, effort: 1d}\n",
    ),
    "nested group, no final line break, CRLF": (
        "id: G\r\nitems:\r\n  - id: S\r\n    items:\r\n      - id: T\r\n"
        "        requirements: [A]\r\n        effort: 1d",
        "id: G\r\nitems:\r\n  - id: S\r\n    items:\r\n      - id: T\r\n        effort: 1d",
    ),
    "milestone": (
        "id: G\nitems:\n  - id: M\n    type: milestone\n    requirements: [A]\n",
        "id: G\nitems:\n  - id: M\n    type: milestone\n",
    ),
}


@pytest.mark.parametrize(("before", "after"), STRIP_CASES.values(), ids=STRIP_CASES)
def test_strip_links_removes_only_the_link_lines(before: str, after: str) -> None:
    new, dropped = strip_links("wbs/x.yaml", before)
    assert new == after
    assert dropped
    again, none = strip_links("wbs/x.yaml", new)
    assert again == new and none == []
    assert yaml.safe_load(new) is not None


def test_strip_links_in_plan_yaml_and_bom() -> None:
    before = (
        '﻿format: "0.1"\nwbs:\n  - id: G\n    items:\n      - id: T\n        requirements: [A]\n'
    )
    new, dropped = strip_links("plan.yaml", before, plan_file=True)
    assert new == '﻿format: "0.1"\nwbs:\n  - id: G\n    items:\n      - id: T\n'
    assert [d.item_id for d in dropped] == ["T"]


def test_a_plan_without_links_is_not_touched() -> None:
    text = "id: G\nitems:\n  - id: T\n    effort: 1d\n"
    assert strip_links("wbs/x.yaml", text) == (text, [])
