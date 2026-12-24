"""Tests for ``planner edit`` (R06): every operation, exit codes, messages, exact writes.

Each test works on a copy of the ``register`` fixture in ``tmp_path`` (rows: 0 title Commercial,
1-2 COM-001/002, 3 a note, 4 COM-003, 5 title Project, 6-8 PRJ-001..003, 9 title Schedule,
10-11 PRJ-004/005, 12 PRJ-010, 13 ASM-001, 14 title Technical, 15-... TEC-001...; TEC-031 and
TEC-032 have no row).
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from project_planner.cli import main
from project_planner.edits._io import FileLocked, write_atomically
from project_planner.planfiles import check_folder, load_folder

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "plans"
SCHEMA = Path(__file__).resolve().parents[2] / "contract" / "edit.schema.json"

Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def plan(tmp_path: Path) -> Path:
    folder = tmp_path / "plan"
    shutil.copytree(FIXTURES / "register", folder)
    return folder


@pytest.fixture
def run(plan: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    def go(*args: str) -> tuple[int, str, str]:
        code = main(["edit", str(plan), *args])
        out, err = capsys.readouterr()
        return code, out, err

    return go


def problems(folder: Path) -> list[str]:
    return [f"{p.code} {p.message}" for p in check_folder(folder)]


def register_lines(folder: Path) -> list[str]:
    return (folder / "register.yaml").read_text(encoding="utf-8").splitlines()


# ----------------------------------------------------------------------------
# --help lists every operation of the contract
# ----------------------------------------------------------------------------


def test_help_lists_every_operation(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["edit", "--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    operations = schema["$defs"]["EditOp"]["enum"]
    assert len(operations) == 14
    for op in operations:
        assert op.replace("_", "-") in out, op
    assert "exit codes" in out


def test_top_level_help_lists_edit_and_migrate(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "edit" in out and "migrate" in out


# ----------------------------------------------------------------------------
# One successful run per operation
# ----------------------------------------------------------------------------

OK_CASES: list[tuple[str, list[str], str]] = [
    ("add_row", ["add-row", "--after", "3", "--kind", "note", "--text", "Ask again"], "Done"),
    ("set_row_text", ["set-row-text", "--row", "3", "--text", "New note text"], "Done"),
    ("delete_rows", ["delete-rows", "--rows", "3,9"], "Done"),
    ("move_rows", ["move-rows", "--rows", "7,8", "--after", "3"], "Done"),
    ("indent_rows", ["indent-rows", "--rows", "8", "--delta", "-1"], "Done"),
    (
        "add_requirement",
        ["add-requirement", "--after", "13", "--statement", "A new one"],
        "created_id:",
    ),
    (
        "set_field",
        ["set-field", "--id", "PRJ-004", "--field", "status", "--value", "Closed"],
        "Done",
    ),
    ("delete_requirement", ["delete-requirement", "--id", "PRJ-010"], "Done"),
    ("change_kind", ["change-kind", "--row", "3", "--kind", "title"], "Done"),
    ("set_tag", ["set-tag", "--row", "1", "--column", "origin", "--value", "Design"], "Done"),
    ("add_column", ["add-column", "--name", "Due date"], "created_id: due_date"),
    ("rename_column", ["rename-column", "--id", "origin", "--name", "Source"], "Done"),
    ("move_column", ["move-column", "--id", "category", "--to", "0"], "Done"),
    ("remove_column", ["remove-column", "--id", "origin"], "Done"),
]


def test_every_operation_has_a_case() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert {c[0] for c in OK_CASES} == set(schema["$defs"]["EditOp"]["enum"])


@pytest.mark.parametrize(("op", "argv", "expected"), OK_CASES, ids=[c[0] for c in OK_CASES])
def test_operation_succeeds_and_leaves_a_clean_plan(
    op: str, argv: list[str], expected: str, plan: Path, run: Run
) -> None:
    before = {n: (plan / n).read_bytes() for n in ("requirements.yaml", "register.yaml")}
    code, out, err = run(*argv)
    assert (code, err) == (0, ""), out
    assert expected in out
    after = {n: (plan / n).read_bytes() for n in ("requirements.yaml", "register.yaml")}
    assert after != before
    assert problems(plan) == []
    assert not list(plan.glob(".*.tmp"))


def test_add_requirement_prints_id_and_fingerprints(plan: Path, run: Run) -> None:
    code, out, _ = run("add-requirement", "--after", "13", "--statement", "A new one")
    assert code == 0
    loaded = load_folder(plan)
    record = loaded.requirement_record("PRJ-011")
    assert record is not None and record.statement == "A new one"
    assert "created_id: PRJ-011" in out
    row = next(r for r in loaded.register.rows if r.req_id == "PRJ-011")
    assert f"requirements.yaml: PRJ-011 fingerprint {record.fingerprint}" in out
    assert f"register.yaml: row {row.index} (PRJ-011) fingerprint {row.fingerprint}" in out
    # the new row takes the indent of the row above (ASM-001: 1)
    assert row.indent == 1


def test_json_answer(run: Run) -> None:
    code, out, _ = run(
        "add-requirement", "--after", "top", "--kind", "assumption", "--statement", "S", "--json"
    )
    assert code == 0
    answer = json.loads(out)
    assert answer["ok"] is True and answer["created_id"] == "ASM-003"
    assert re.fullmatch(r"[0-9a-f]{12}", answer["requirements"][0]["fingerprint"])


def test_after_top_and_end(plan: Path, run: Run) -> None:
    assert run("add-row", "--after", "top", "--kind", "title", "--text", "First")[0] == 0
    assert run("add-row", "--after", "end", "--kind", "title", "--text", "Last")[0] == 0
    rows = load_folder(plan).register_rows()
    assert rows[0].text == "First"
    # "end" is the last row shown: after the unarranged TEC-032
    assert rows[-1].text == "Last"
    assert [r.req_id for r in rows[-3:-1]] == ["TEC-031", "TEC-032"]


def test_row_with_its_fingerprint_and_unarranged_requirement(plan: Path, run: Run) -> None:
    fp = load_folder(plan).register.rows[3].fingerprint
    assert run("set-row-text", "--row", "3", "--text", "T", "--fingerprint", str(fp))[0] == 0
    code, _, _ = run("move-rows", "--rows", "TEC-031", "--after", "top")
    assert code == 0
    assert load_folder(plan).register_rows()[0].req_id == "TEC-031"
    code, _, _ = run("set-tag", "--row", "id:TEC-032", "--column", "origin", "--value", "X")
    assert code == 0


def test_delete_requirement_retires_the_id(plan: Path, run: Run) -> None:
    assert run("delete-requirement", "--id", "PRJ-010")[0] == 0
    loaded = load_folder(plan)
    assert loaded.requirement_record("PRJ-010") is None
    assert "PRJ-010" in loaded.register.retired_ids
    code, out, _ = run("add-requirement", "--after", "12", "--statement", "next")
    assert code == 0 and "created_id: PRJ-011" in out


def test_already_done_is_exit_0_and_writes_nothing(plan: Path, run: Run) -> None:
    assert run("delete-requirement", "--id", "PRJ-010")[0] == 0
    before = (plan / "register.yaml").read_bytes()
    code, out, _ = run("delete-requirement", "--id", "PRJ-010")
    assert code == 0 and "already done" in out
    assert (plan / "register.yaml").read_bytes() == before
    assert run("remove-column", "--id", "gone")[0] == 0


def test_set_field_clear_and_provenance(plan: Path, run: Run) -> None:
    assert run("set-field", "--id", "PRJ-002", "--field", "rationale", "--clear")[0] == 0
    assert load_folder(plan).requirement_record("PRJ-002").rationale is None  # type: ignore[union-attr]
    assert (
        run("set-field", "--id", "PRJ-003", "--field", "provenance.ref", "--value", "X §1")[0] == 0
    )
    prov = load_folder(plan).requirement_record("PRJ-003").provenance  # type: ignore[union-attr]
    assert prov is not None and prov.ref == "X §1"


def test_untouched_lines_stay_byte_identical(plan: Path, run: Run) -> None:
    before = (plan / "requirements.yaml").read_bytes().splitlines(keepends=True)
    assert run("set-field", "--id", "PRJ-004", "--field", "status", "--value", "Closed")[0] == 0
    after = (plan / "requirements.yaml").read_bytes().splitlines(keepends=True)
    changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert len(before) == len(after) and len(changed) == 1
    assert changed[0][1].strip() == b"status: Closed"


def test_a_folded_statement_stays_folded(plan: Path, run: Run) -> None:
    """#230: a value with line breaks keeps a folded statement folded, with those lines."""
    lines = "Heating and lighting shall be controlled\nfrom one building management system."
    assert run("set-field", "--id", "TEC-004", "--field", "statement", "--value", lines)[0] == 0
    text = (plan / "requirements.yaml").read_text(encoding="utf-8")
    assert (
        "    statement: >-\n"
        "      Heating and lighting shall be controlled\n"
        "      from one building management system.\n"
    ) in text.replace("\r\n", "\n")
    record = load_folder(plan).requirement_record("TEC-004")
    assert record is not None
    assert record.statement == lines.replace("\n", " ")
    assert record.layout == {"statement": lines}


def test_crlf_and_bom_are_kept(plan: Path, run: Run) -> None:
    for name in ("requirements.yaml", "register.yaml"):
        text = (plan / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (plan / name).write_bytes(b"\xef\xbb\xbf" + text)
    assert run("add-requirement", "--after", "13", "--statement", "New")[0] == 0
    assert run("set-tag", "--row", "1", "--column", "origin", "--value", "Z")[0] == 0
    for name in ("requirements.yaml", "register.yaml"):
        data = (plan / name).read_bytes()
        assert data.startswith(b"\xef\xbb\xbf")
        assert b"\r\n" in data
        assert re.search(rb"(?<!\r)\n", data) is None, name
    assert problems(plan) == []


# ----------------------------------------------------------------------------
# Exit codes
# ----------------------------------------------------------------------------


def test_refused_is_exit_1_with_the_message_and_writes_nothing(plan: Path, run: Run) -> None:
    before = {p.name: p.read_bytes() for p in plan.iterdir() if p.is_file()}
    cases = [
        (
            ["add-row", "--after", "3", "--kind", "note", "--text", "x", "--indent", "9"],
            "INDENT_NOT_ALLOWED",
        ),
        (["set-field", "--id", "PRJ-004", "--field", "id", "--value", "X"], "FIELD_LOCKED"),
        (["set-field", "--id", "PRJ-004", "--field", "kind", "--value", "other"], "INVALID_VALUE"),
        (["delete-rows", "--rows", "1"], "NOT_ALLOWED"),
        (["set-row-text", "--row", "1", "--text", "x"], "NOT_ALLOWED"),
        (["move-rows", "--rows", "7,8", "--after", "7"], "NOT_ALLOWED"),
        (["add-column", "--name", "origin"], "COLUMN_NAME_TAKEN"),
        (["indent-rows", "--rows", "0", "--delta=-1"], "INDENT_NOT_ALLOWED"),
    ]
    for argv, code_name in cases:
        code, out, err = run(*argv)
        assert code == 1, (argv, err)
        assert out == ""
        assert err.startswith(f"planner: refused ({code_name}):"), (argv, err)
    after = {p.name: p.read_bytes() for p in plan.iterdir() if p.is_file()}
    assert after == before


def test_refused_json_goes_to_stdout(run: Run) -> None:
    code, out, err = run("set-field", "--id", "PRJ-004", "--field", "id", "--value", "X", "--json")
    assert code == 1 and err == ""
    assert json.loads(out)["problem"]["code"] == "FIELD_LOCKED"


def test_unreadable_register_is_refused(plan: Path, run: Run) -> None:
    (plan / "register.yaml").write_text("rows: [unclosed\n", encoding="utf-8")
    code, _, err = run("add-column", "--name", "X")
    assert code == 1 and "FILE_NOT_READABLE" in err
    code, _, err = run("set-tag", "--row", "1", "--column", "origin", "--value", "X")
    assert code == 1 and "FILE_NOT_READABLE" in err


def test_old_layout_is_refused_with_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "old"
    shutil.copytree(FIXTURES / "legacy-requirements", folder)
    code = main(["edit", str(folder), "add-column", "--name", "X"])
    err = capsys.readouterr().err
    assert code == 1 and "LEGACY_LAYOUT" in err and "planner migrate" in err


def test_usage_errors_are_exit_2(plan: Path, run: Run, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run("delete-rows", "--rows", "999")
    assert code == 2 and "no row at index 999" in err and "0 to 46" in err
    code, _, err = run("set-row-text", "--row", "TEC-031", "--text", "x")
    assert code == 2 and "row index" in err
    code, _, err = run("move-rows", "--rows", " , ", "--after", "top")
    assert code == 2
    for argv in (
        ["edit", str(plan)],  # no operation
        ["edit", str(plan), "set-field", "--id", "X"],  # missing --field
        ["edit", str(plan), "add-row", "--after", "3", "--kind", "page", "--text", "x"],
        ["edit", str(plan), "indent-rows", "--rows", "1", "--delta", "2"],
        ["edit", str(plan), "set-tag", "--row", "1", "--column", "c"],  # no --value or --clear
        ["edit", str(plan), "no-such-operation"],
    ):
        with pytest.raises(SystemExit) as stop:
            main(argv)
        assert stop.value.code == 2, argv
        capsys.readouterr()
    assert main(["edit", str(plan.parent / "nowhere"), "add-column", "--name", "X"]) == 2
    assert "not a plan folder" in capsys.readouterr().err


def test_conflict_is_exit_3_with_yours_and_theirs(plan: Path, run: Run) -> None:
    loaded = load_folder(plan)
    old_fp = str(loaded.requirement_record("PRJ-004").fingerprint)  # type: ignore[union-attr]
    assert run("set-field", "--id", "PRJ-004", "--field", "status", "--value", "Closed")[0] == 0
    before = (plan / "requirements.yaml").read_bytes()
    code, out, err = run(
        "set-field",
        "--id",
        "PRJ-004",
        "--field",
        "status",
        "--value",
        "Mine",
        "--fingerprint",
        old_fp,
    )
    assert code == 3 and out == ""
    assert 'yours:  "Mine"' in err and 'theirs: "Closed"' in err and "PRJ-004" in err
    assert (plan / "requirements.yaml").read_bytes() == before


def test_row_conflict_with_a_stale_fingerprint(plan: Path, run: Run) -> None:
    code, _, err = run("set-row-text", "--row", "3", "--text", "Mine", "--fingerprint", "0" * 12)
    assert code == 3
    assert "row 3" in err and '"Mine"' in err and "Clarify the retention" in err
    code, _, err = run("move-rows", "--rows", f"7@{'1' * 12}", "--after", "top")
    assert code == 3 and "row 7" in err


def test_set_field_on_a_missing_record_is_a_conflict(run: Run) -> None:
    code, _, err = run("set-field", "--id", "NOPE-1", "--field", "status", "--value", "x")
    assert code == 3 and "NOPE-1" in err and "(gone" in err


# ----------------------------------------------------------------------------
# Writing: locks and read-only files
# ----------------------------------------------------------------------------


def lock_error() -> OSError:
    if os.name == "nt":
        return PermissionError(errno.EACCES, "The process cannot access the file", None, 32)
    return OSError(errno.EBUSY, "Device or resource busy")


def test_a_locked_file_is_exit_4_and_nothing_changes(
    plan: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = {p.name: p.read_bytes() for p in plan.iterdir() if p.is_file()}

    def locked(src: Any, dst: Any) -> None:
        raise lock_error()

    monkeypatch.setattr(os, "replace", locked)
    code, out, err = run("add-column", "--name", "X", "--lock-timeout", "0.3")
    assert code == 4 and out == ""
    assert "register.yaml" in err and "locked" in err
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in plan.iterdir() if p.is_file()} == before


def test_a_lock_that_clears_is_waited_out(
    plan: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.replace
    attempts = {"n": 0}

    def flaky(src: Any, dst: Any) -> None:
        attempts["n"] += 1
        if attempts["n"] <= 3:
            raise lock_error()
        real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    code, out, err = run("add-column", "--name", "Waited")
    assert (code, err) == (0, "") and attempts["n"] == 4
    assert "Waited" in (plan / "register.yaml").read_text(encoding="utf-8")


def test_a_read_only_file_is_edited_and_writable_afterwards(plan: Path, run: Run) -> None:
    for name in ("requirements.yaml", "register.yaml"):
        os.chmod(plan / name, stat.S_IREAD)
        assert not os.access(plan / name, os.W_OK)
    code, _, err = run("add-requirement", "--after", "13", "--statement", "Read-only world")
    assert (code, err) == (0, "")
    for name in ("requirements.yaml", "register.yaml"):
        assert os.access(plan / name, os.W_OK), name
    assert "Read-only world" in (plan / "requirements.yaml").read_text(encoding="utf-8")


def test_a_missing_file_is_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "bare"
    shutil.copytree(FIXTURES / "structure-only", folder)
    assert not (folder / "register.yaml").exists()
    code = main(["edit", str(folder), "add-requirement", "--after", "top", "--statement", "First"])
    out = capsys.readouterr().out
    assert code == 0 and "created_id: REQ-001" in out
    assert (folder / "requirements.yaml").is_file() and (folder / "register.yaml").is_file()
    assert problems(folder) == []


# ----------------------------------------------------------------------------
# edits/_io.py, the shared writer
# ----------------------------------------------------------------------------


def test_write_atomically_replaces_and_leaves_no_temp_file(tmp_path: Path) -> None:
    target = tmp_path / "a.yaml"
    write_atomically(target, b"one\r\n")
    write_atomically(target, b"two\r\n\xef\xbb\xbf")
    assert target.read_bytes() == b"two\r\n\xef\xbb\xbf"
    assert [p.name for p in tmp_path.iterdir()] == ["a.yaml"]


def test_write_atomically_gives_up_with_file_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "a.yaml"
    target.write_bytes(b"keep")
    monkeypatch.setattr(os, "replace", lambda s, d: (_ for _ in ()).throw(lock_error()))
    clock = {"t": 0.0}
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock["t"] += seconds

    with pytest.raises(FileLocked) as caught:
        write_atomically(target, b"new", retry_for=30.0, sleep=sleep, clock=lambda: clock["t"])
    assert caught.value.path == target
    assert 29.0 <= sum(slept) <= 31.0  # waited the 30 seconds, not less
    monkeypatch.undo()
    assert target.read_bytes() == b"keep"
    assert [p.name for p in tmp_path.iterdir()] == ["a.yaml"]


def test_other_errors_are_not_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def broken(src: Any, dst: Any) -> None:
        calls.append(1)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="No space"):
        write_atomically(tmp_path / "a.yaml", b"x", sleep=lambda s: None)
    assert calls == [1]
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []
