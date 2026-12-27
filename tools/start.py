"""Start the planner from a checkout, preparing what is missing first (``planner.bat``, #396).

1. The Python environment ``.venv``: created, and the planner installed in it, when missing.
2. The viewer: built when there is no build, or when its source is newer than the build (after an
   update), so the page shown is never an old one. Without Node, an existing build is used as it is.
3. ``planner`` with the arguments given; without any it opens the viewer in the browser.

Only the standard library is used: the first run happens before anything is installed.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_viewer  # noqa: E402

NODE_HELP = (
    "Install Node.js (the LTS version) from https://nodejs.org/ and start the planner again."
)


def venv_python(root: Path = ROOT) -> Path:
    windows = root / ".venv" / "Scripts" / "python.exe"
    return windows if sys.platform == "win32" else root / ".venv" / "bin" / "python"


def _newest(paths: Iterable[Path]) -> float:
    return max((p.stat().st_mtime for p in paths if p.is_file()), default=0.0)


def viewer_state(viewer: Path, static: Path) -> str:
    """``missing``, ``old`` (its source changed after the build) or ``ready``."""
    index = static / "index.html"
    if not index.is_file():
        return "missing"
    source = [*(viewer / "src").rglob("*"), *(viewer / "public").rglob("*"), *viewer.glob("*.*")]
    return "old" if _newest(source) > index.stat().st_mtime else "ready"


def packages_changed(viewer: Path) -> bool:
    """Whether the viewer's packages must be installed again (the lock file changed)."""
    installed = viewer / "node_modules" / ".package-lock.json"
    lock = viewer / "package-lock.json"
    return not installed.is_file() or _newest([lock]) > installed.stat().st_mtime


def prepare_python(root: Path = ROOT) -> Path:
    python = venv_python(root)
    if not python.is_file():
        print("First start: preparing Python. This takes a minute or two.", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(root / ".venv")], check=True)
    ready = subprocess.run(
        [str(python), "-c", "import project_planner.service, project_planner.mcp.bridge, mcp"],
        capture_output=True,
        check=False,
    )
    if ready.returncode != 0:
        print("Installing the planner (needs the internet)...", flush=True)
        subprocess.run([str(python), "-m", "pip", "install", "-q", "-e", str(root)], check=True)
    return python


def prepare_viewer(viewer: Path = build_viewer.VIEWER, static: Path = build_viewer.STATIC) -> None:
    state = viewer_state(viewer, static)
    if state == "ready":
        return
    print(
        "Building the viewer for the first time..."
        if state == "missing"
        else "The viewer changed since the last start: updating it...",
        flush=True,
    )
    try:
        build_viewer.build_viewer(clean_install=packages_changed(viewer), quiet=True)
    except (subprocess.CalledProcessError, OSError, SystemExit) as exc:
        if state == "missing":
            raise SystemExit(f"The viewer could not be built: {exc}\n{NODE_HELP}") from exc
        print(
            f"The viewer could not be updated: {exc}\nStarting with the previous one.", flush=True
        )


def main(argv: list[str]) -> int:
    try:
        python = prepare_python()
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"Python could not be prepared: {exc}", file=sys.stderr)
        return 1
    if not argv:
        prepare_viewer()
    try:
        return subprocess.run([str(python), "-m", "project_planner", *argv], check=False).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
