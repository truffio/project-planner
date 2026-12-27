"""Starting the planner with one word or one file (#396): ``planner`` alone and ``planner.bat``."""

from __future__ import annotations

import http.server
import importlib.util
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from unittest import mock

import pytest

from project_planner import cli

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def start() -> Iterator[ModuleType]:
    """``tools/start.py`` as a module."""
    spec = importlib.util.spec_from_file_location("start_tool", ROOT / "tools" / "start.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    before = list(sys.path)
    spec.loader.exec_module(module)
    yield module
    sys.path[:] = before


# --- planner alone ---


def test_planner_alone_opens_the_plan_here_or_the_start_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    with (
        mock.patch.object(cli, "_running_viewer", return_value=None),
        mock.patch("project_planner.service.serve") as serve,
    ):
        assert cli.main([]) == 0
        serve.assert_called_once_with(None, port=8765, open_browser=True)
        (tmp_path / "plan.yaml").write_text('format: "0.2"\n', encoding="utf-8")
        assert cli.main([]) == 0
        serve.assert_called_with(tmp_path, port=8765, open_browser=True)
    assert "close this window" in capsys.readouterr().out


def test_planner_alone_reuses_the_running_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    with (
        mock.patch.object(cli, "_running_viewer", return_value="http://127.0.0.1:8765/"),
        mock.patch("project_planner.service.serve") as serve,
        mock.patch("webbrowser.open") as browser,
    ):
        assert cli.main([]) == 0
    serve.assert_not_called()
    browser.assert_called_once_with("http://127.0.0.1:8765/")
    assert "already running" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("answer", "found"),
    [
        ({"folder": None, "recent": [], "suggested_parent": "C:\\"}, True),
        ({"hello": "another program"}, False),
        (["not", "a", "planner"], False),
    ],
)
def test_only_a_planner_counts_as_running(
    answer: object, found: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    monkeypatch.setattr("project_planner.service.DEFAULT_PORT", port)
    try:
        assert cli._running_viewer(None) == (f"http://127.0.0.1:{port}/" if found else None)
    finally:
        server.shutdown()
        server.server_close()
    assert cli._running_viewer(None) is None  # nothing listens any more


def test_no_running_viewer_for_a_plan_without_a_service(tmp_path: Path) -> None:
    assert cli._running_viewer(tmp_path) is None


# --- tools/start.py ---


def _viewer(tmp_path: Path) -> tuple[Path, Path]:
    viewer, static = tmp_path / "viewer", tmp_path / "static"
    (viewer / "src").mkdir(parents=True)
    static.mkdir()
    (viewer / "src" / "App.vue").write_text("x", encoding="utf-8")
    os.utime(viewer / "src" / "App.vue", (1000, 1000))
    return viewer, static


def test_viewer_state(start: ModuleType, tmp_path: Path) -> None:
    viewer, static = _viewer(tmp_path)
    assert start.viewer_state(viewer, static) == "missing"
    (static / "index.html").write_text("x", encoding="utf-8")
    os.utime(static / "index.html", (2000, 2000))
    assert start.viewer_state(viewer, static) == "ready"
    os.utime(viewer / "src" / "App.vue", (3000, 3000))
    assert start.viewer_state(viewer, static) == "old"


def test_an_old_viewer_is_used_when_it_cannot_be_updated(
    start: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    viewer, static = _viewer(tmp_path)
    no_node = mock.patch.object(
        start.build_viewer, "build_viewer", side_effect=SystemExit("no npm")
    )
    with no_node, pytest.raises(SystemExit, match="nodejs.org"):
        start.prepare_viewer(viewer, static)
    (static / "index.html").write_text("x", encoding="utf-8")
    os.utime(static / "index.html", (500, 500))
    with no_node:
        start.prepare_viewer(viewer, static)
    assert "previous one" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows batch file")
def test_the_batch_file_passes_a_command_on() -> None:
    if not (ROOT / ".venv" / "Scripts" / "python.exe").is_file():
        pytest.skip("no .venv here: the batch file would prepare one")
    done = subprocess.run(
        ["cmd", "/c", str(ROOT / "planner.bat"), "check", str(ROOT / "nowhere")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 2
    assert "not a folder" in done.stderr


def test_the_batch_file_has_windows_line_endings() -> None:
    data = (ROOT / "planner.bat").read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0
