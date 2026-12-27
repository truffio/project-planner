"""Build the viewer into the Python package, then (optionally) the wheel.

The viewer (Vue, ``viewer/``) is built with Node into ``src/project_planner/service/static/``
(git-ignored); setuptools ships that folder as package data (``pyproject.toml``,
``service/static/**/*``). Node is needed only here, to build: an installed wheel runs with
Python alone.

Usage (from anywhere; Node >= 20.19 and npm on PATH)::

    python tools/build_viewer.py            # npm ci (if needed) + npm run build
    python tools/build_viewer.py --wheel    # ... then python -m build --wheel (into dist/)

``--wheel`` needs the ``build`` package (``pip install build``). Building a wheel without
running this first gives a package whose page is the placeholder ("the viewer has not been
built into this installation yet"); the API still works.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "viewer"
STATIC = ROOT / "src" / "project_planner" / "service" / "static"


def _npm() -> str:
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("build_viewer: npm not found; install Node.js >= 20.19 to build the viewer")
    return npm


def _run(cmd: list[str], cwd: Path, *, quiet: bool = False) -> None:
    if not quiet:
        print("$", " ".join(cmd), flush=True)
        subprocess.run(cmd, cwd=cwd, check=True)
        return
    done = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode != 0:  # what went wrong is shown after all
        print(done.stdout.encode("ascii", "replace").decode(), flush=True)
        raise subprocess.CalledProcessError(done.returncode, cmd)


def build_viewer(*, clean_install: bool = False, quiet: bool = False) -> Path:
    """Build the viewer into the package; returns the static folder. ``quiet``: the output of npm
    is shown only when it fails."""
    npm = _npm()
    if clean_install or not (VIEWER / "node_modules").is_dir():
        _run([npm, "ci", "--no-audit", "--no-fund"], VIEWER, quiet=quiet)
    _run([npm, "run", "build"], VIEWER, quiet=quiet)
    index = STATIC / "index.html"
    if not index.is_file():
        sys.exit(f"build_viewer: {index} was not produced")
    return STATIC


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ci", action="store_true", help="always run npm ci first")
    parser.add_argument("--wheel", action="store_true", help="then build the wheel into dist/")
    args = parser.parse_args(argv)
    static = build_viewer(clean_install=args.ci)
    files = sum(1 for p in static.rglob("*") if p.is_file())
    print(f"viewer built: {static.relative_to(ROOT)} ({files} files)")
    if args.wheel:
        _run([sys.executable, "-m", "build", "--wheel", "--outdir", str(ROOT / "dist")], ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
