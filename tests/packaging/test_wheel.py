"""Smoke test of the package as people install it (T17, #146).

Builds the wheel (with the viewer built into it), installs it into a fresh virtual environment,
starts ``planner view`` there with a PATH that holds only that environment and the system folder
(so no Node and no source checkout), and fetches the page and a real snapshot.

Slow (about a minute) and needs the network (build isolation, the dependencies, ReqViewer from
GitHub): skipped when the network or the tools are missing. The viewer is built first with
``tools/build_viewer.py`` when the source tree has no built viewer and npm is available.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import zipfile
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "project_planner" / "service" / "static"
FIXTURE = ROOT / "tests" / "fixtures" / "plans" / "renovation"
SCHEMA = ROOT / "contract" / "snapshot.schema.json"

NETWORK_HINTS = re.compile(
    r"connection|network|resolve|getaddrinfo|timed out|could not fetch|"
    r"no matching distribution|unable to access|could not read from remote",
    re.IGNORECASE,
)

pytestmark = pytest.mark.slow


def _run(cmd: list[str], *, cwd: Path, what: str, env: dict[str, str] | None = None) -> None:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    if proc.returncode == 0:
        return
    out = (proc.stdout + proc.stderr)[-3000:]
    if NETWORK_HINTS.search(out):
        pytest.skip(f"{what}: network unavailable\n{out}")
    pytest.fail(f"{what} failed ({proc.returncode}):\n{out}")


def _ensure_viewer_built() -> None:
    if (STATIC / "index.html").is_file():
        return
    if shutil.which("npm") is None:
        pytest.skip("the viewer is not built and npm is not available to build it")
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        from build_viewer import build_viewer  # type: ignore[import-not-found]
    finally:
        sys.path.pop(0)
    build_viewer()


def _build_wheel(tmp: Path) -> Path:
    """Build the wheel from a copy of the sources (keeps build/ and egg-info out of the tree)."""
    src = tmp / "src-copy"
    src.mkdir()
    for name in ("pyproject.toml", "README.md"):
        shutil.copy2(ROOT / name, src / name)
    shutil.copytree(
        ROOT / "src", src / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info")
    )
    out = tmp / "dist"
    try:
        import build  # noqa: F401

        cmd = [sys.executable, "-m", "build", "--wheel", "--outdir", str(out), str(src)]
    except ImportError:
        cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(out), str(src)]
    _run(cmd, cwd=tmp, what="building the wheel")
    wheels = list(out.glob("project_planner-*.whl"))
    assert len(wheels) == 1, wheels
    return wheels[0]


def _scripts(env_dir: Path) -> Path:
    return env_dir / ("Scripts" if os.name == "nt" else "bin")


def _clean_env(env_dir: Path) -> dict[str, str]:
    """Only the new environment and the system folder on PATH: no Node, no source tree."""
    if os.name == "nt":
        system = [os.environ.get("SYSTEMROOT", r"C:\Windows") + r"\System32"]
    else:
        system = ["/usr/bin", "/bin"]
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "TEMP", "TMP"}}
    env["PATH"] = os.pathsep.join([str(_scripts(env_dir)), *system])
    env["PYTHONUTF8"] = "1"
    return env


def _get(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=20) as response:
        return response.status, response.read()


def test_wheel_runs_planner_view_with_python_only(tmp_path: Path) -> None:
    _ensure_viewer_built()
    wheel = _build_wheel(tmp_path)
    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
    assert "project_planner/service/static/index.html" in names
    assert any(n.startswith("project_planner/service/static/assets/") for n in names)

    env_dir = tmp_path / "venv"
    venv.create(env_dir, with_pip=True)
    py = _scripts(env_dir) / ("python.exe" if os.name == "nt" else "python")
    _run(
        [str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", str(wheel)],
        cwd=tmp_path,
        what="installing the wheel",
    )
    env = _clean_env(env_dir)
    planner = _scripts(env_dir) / ("planner.exe" if os.name == "nt" else "planner")
    version = subprocess.run(
        [str(planner), "--version"], env=env, capture_output=True, text=True, timeout=60
    )
    assert version.returncode == 0 and "planner" in version.stdout

    folder = tmp_path / "plan"
    shutil.copytree(FIXTURE, folder)
    proc = subprocess.Popen(
        [str(py), "-m", "project_planner", "view", str(folder), "--no-browser", "--port", "0"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines: list[str] = []
    found = threading.Event()

    def read() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            if "http://" in line:
                found.set()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        assert found.wait(60), "planner view did not start:\n" + "".join(lines)
        url = re.search(r"http://[^\s]+/", "".join(lines))
        assert url is not None, lines
        base = url.group(0)

        status, page = _get(base)
        assert status == 200
        assert b'<div id="app">' in page and b"assets/" in page, page[:300]

        deadline = time.monotonic() + 60
        while True:
            status, body = _get(base + "api/snapshot")
            snap = json.loads(body)
            if snap["meta"]["state"] != "recalculating":
                break
            assert time.monotonic() < deadline, "the first build did not finish"
            time.sleep(0.3)
        jsonschema.validate(snap, json.loads(SCHEMA.read_text(encoding="utf-8")))
        assert snap["project"]["name"] == "House renovation"  # the real builder, not an example
        assert Path(snap["meta"]["folder"]) == folder.resolve()
        assert len(snap["rows"]) > 10
    finally:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(20)
        reader.join(5)
