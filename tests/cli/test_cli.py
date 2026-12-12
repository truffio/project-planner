"""Tests for ``planner check`` and ``planner view`` (T10)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from project_planner.cli import main

PLANS = Path(__file__).resolve().parents[1] / "fixtures" / "plans"
LINE = re.compile(r"^\S+:(\d+:)? (error|warning|info) [A-Z_]+ (\S+: )?.+$")
SRC = Path(__file__).resolve().parents[2] / "src"
KEYS = {"file", "line", "severity", "code", "item", "field", "message", "expected", "fallback"}


def test_clean_plan(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(PLANS / "renovation")]) == 0
    assert capsys.readouterr().out.strip() == "No problems found."


def test_default_folder_is_cwd(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(PLANS / "renovation")
    assert main(["check"]) == 0
    assert "No problems found." in capsys.readouterr().out


@pytest.mark.parametrize("name", ["four-problems", "bad-entries"])
def test_problem_fixtures(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["check", str(PLANS / name)])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    body, summary = out[:-1], out[-1]
    assert body
    assert all(LINE.match(line) for line in body), body
    assert re.match(r"^\d+ errors?, \d+ other problems?\.$", summary)


def test_four_problems_json_matches_text(capsys: pytest.CaptureFixture[str]) -> None:
    main(["check", str(PLANS / "four-problems")])
    text_lines = capsys.readouterr().out.splitlines()[:-1]
    assert main(["check", str(PLANS / "four-problems"), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert len(data) == len(text_lines)
    for entry in data:
        assert set(entry) == KEYS
        assert isinstance(entry["file"], str) and isinstance(entry["code"], str)
        assert entry["line"] is None or isinstance(entry["line"], int)
        assert entry["severity"] in {"error", "warning", "info"}
        assert isinstance(entry["message"], str)
        for k in ("item", "field", "expected", "fallback"):
            assert entry[k] is None or isinstance(entry[k], str)


def test_json_clean_is_empty_array(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "--json", str(PLANS / "renovation")]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_empty_folder(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["check", str(PLANS / "empty")])
    assert code in (0, 1)
    assert capsys.readouterr().out.strip()


def test_unsupported_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(PLANS / "renovation", folder)
    plan = folder / "plan.yaml"
    text = plan.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^format:.*$", 'format: "9.9"', text)
    assert new != text
    plan.write_text(new, encoding="utf-8")
    assert main(["check", str(folder)]) == 1
    out = capsys.readouterr().out
    assert "FORMAT_UNSUPPORTED" in out and "9.9" in out


def test_non_ascii_does_not_crash(tmp_path: Path) -> None:
    (tmp_path / "plan.yaml").write_text("format: '0.1'\nfooé中: 1\n", encoding="utf-8")
    assert main(["check", str(tmp_path)]) in (0, 1)


def test_missing_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(tmp_path / "nope")]) == 2
    assert "not a folder" in capsys.readouterr().err


def test_version_and_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert "planner" in capsys.readouterr().out
    for cmd in ("check", "view"):
        with pytest.raises(SystemExit) as e:
            main([cmd, "--help"])
        assert e.value.code == 0
        assert "usage:" in capsys.readouterr().out


def test_view_calls_serve() -> None:
    with mock.patch("project_planner.service.serve") as serve:
        assert main(["view", str(PLANS / "renovation"), "--port", "9000", "--no-browser"]) == 0
    serve.assert_called_once_with(PLANS / "renovation", port=9000, open_browser=False)


def test_view_without_a_folder_opens_the_plan_here_or_the_start_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with mock.patch("project_planner.service.serve") as serve:
        assert main(["view", "--no-browser"]) == 0
    serve.assert_called_once_with(None, port=8765, open_browser=False)  # the start screen
    (tmp_path / "plan.yaml").write_text('format: "0.2"\n', encoding="utf-8")
    with mock.patch("project_planner.service.serve") as serve:
        assert main(["view", "--no-browser"]) == 0
    serve.assert_called_once_with(tmp_path, port=8765, open_browser=False)


def test_view_ctrl_c_is_clean() -> None:
    with mock.patch("project_planner.service.serve", side_effect=KeyboardInterrupt):
        assert main(["view", str(PLANS / "renovation")]) == 0


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(SRC), env.get("PYTHONPATH", "")])
    return env


def test_subprocess_module_run() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "project_planner", "check", str(PLANS / "four-problems")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env=_env(),
    )
    assert proc.returncode == 1
    assert "error" in proc.stdout
    clean = subprocess.run(
        [sys.executable, "-m", "project_planner", "check", str(PLANS / "renovation")],
        capture_output=True,
        text=True,
        timeout=60,
        env=_env(),
    )
    assert clean.returncode == 0
