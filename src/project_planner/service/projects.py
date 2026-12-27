"""Projects for the viewer's File menu: create a new plan folder, remember recent ones, and let
the owner pick a folder with the system's own dialog.

* :func:`create_plan` writes the smallest valid plan (``plan.yaml`` with the project block) and
  the instructions an AI assistant reads in the folder (``AGENTS.md``, and ``CLAUDE.md`` pointing
  to it), and starts a Git repository when asked. It never writes into a folder that holds files.
* :class:`RecentProjects` keeps the last folders opened in a small JSON file of the user's
  settings folder (``PLANNER_CONFIG_DIR`` overrides it; tests set it).
* :func:`mcp_command` is the command an assistant starts on this computer (``planner mcp``, with
  the program's full path when the word alone would not be found, #402).
* :func:`pick_folder` opens the system's folder dialog in a child process (tkinter), so the
  service never runs a window in its own threads. ``None`` when cancelled or not available.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

__all__ = [
    "CONFIG_DIR_ENV",
    "FORMAT_GUIDE_URL",
    "NewPlan",
    "PlanCreationError",
    "RecentProjects",
    "create_plan",
    "git_available",
    "is_plan_folder",
    "mcp_command",
    "pick_folder",
    "picker_available",
    "planner_program",
    "project_id_from_name",
]

#: Folder of the viewer's settings (recent projects); the platform's default when not set.
CONFIG_DIR_ENV = "PLANNER_CONFIG_DIR"

#: The plan format guide, as linked from the viewer's Help menu.
FORMAT_GUIDE_URL = "https://github.com/truffio/project-planner/blob/main/docs/format/guide.md"

_ID_RE = re.compile(r"^[A-Z][A-Z0-9-]{0,19}$")


class PlanCreationError(ValueError):
    """The new plan cannot be created; the message says why, for the owner."""


def is_plan_folder(folder: Path) -> bool:
    """True when ``folder`` holds a plan (a ``plan.yaml``)."""
    return (folder / "plan.yaml").is_file()


def git_available() -> bool:
    """True when the ``git`` command can be run."""
    return shutil.which("git") is not None


def planner_program() -> list[str]:
    """How another program starts this planner from any folder: ``["planner"]`` when the word is
    found, else the full path of the program (or of Python with ``-m project_planner``).

    The program of the virtual environment the service runs in does not count as found: its
    folder is on the PATH only in a window where that environment is active, and the assistant is
    started from another one. ``shutil.which`` is not used, because on Windows it also looks in
    the current folder (which holds ``planner.bat`` in a checkout).
    """
    name = "planner.exe" if os.name == "nt" else "planner"
    scripts = Path(sysconfig.get_path("scripts"))
    in_venv = sys.prefix != sys.base_prefix
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not folder.is_absolute() or (in_venv and _same_path(folder, scripts)):
            continue
        if os.access(folder / name, os.X_OK) and (folder / name).is_file():
            return ["planner"]
    if (scripts / name).is_file():
        return [str(scripts / name)]
    return [sys.executable, "-m", "project_planner"]


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def mcp_command() -> str:
    """The command that connects an assistant, as typed after ``claude mcp add planner --``."""
    program, *rest = planner_program()
    if program != "planner":
        # Double quotes keep spaces and backslashes in cmd, PowerShell and Git Bash alike.
        program = f'"{program}"' if os.name == "nt" else shlex.quote(program)
    return " ".join([program, *rest, "mcp"])


def project_id_from_name(name: str) -> str:
    """A short project ID proposed from the name: the first two words when they are short
    (``Garden shed`` -> ``GARDEN-SHED``), else shortened (``House renovation`` -> ``HOUSE-RENO``).
    """
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name.upper()) if w]
    if not words:
        return "PLAN"
    out = "-".join(words[:2])
    if len(out) > 12:
        out = words[0][:10] if len(words) == 1 else f"{words[0][:5]}-{words[1][:4]}"
    if not out[0].isalpha():
        out = "P" + out
    return out[:20]


@dataclass(frozen=True)
class NewPlan:
    """What the owner gives for a new plan."""

    folder: Path
    name: str
    project_id: str
    start: date
    git: bool = True


def _yaml_string(text: str) -> str:
    """``text`` as a YAML double-quoted scalar (JSON strings are valid YAML)."""
    return json.dumps(text, ensure_ascii=False)


def _plan_yaml(plan: NewPlan) -> str:
    return (
        'format: "0.2"\n'
        "\n"
        "project:\n"
        f"  id: {plan.project_id}\n"
        f"  name: {_yaml_string(plan.name)}\n"
        f"  start: {plan.start.isoformat()}\n"
    )


def _agents_md(plan: NewPlan) -> str:
    command = mcp_command()
    elsewhere = (
        ""
        if command == "planner mcp"
        else """
   The word `planner` alone is not found on the computer where this plan was created: use the
   program in the line above for other commands too. On another computer, the viewer's Work with
   AI page shows the line to use."""
    )
    return f"""# Instructions for AI assistants working on this plan

This folder is the project plan "{plan.name}". The files are the plan: `plan.yaml`, the WBS
(under `wbs:` in `plan.yaml` or in `wbs/*.yaml`), `requirements.yaml` and `register.yaml`. The
owner watches it in the planner viewer, which recalculates on every saved file.

## Before you start

1. Read the plan format guide: {FORMAT_GUIDE_URL}
2. Connect to the planner: run this in this folder: `claude mcp add planner -- {command}`
   (other assistants: see the planner's `docs/assistant.md`). Then call `plan_overview`.{elsewhere}
3. Read what you will touch with `find`, `get_item`, `get_register`, `results`,
   `explain_date` and `list_proposed`. Answer questions about dates, costs and loading from
   `results` and `explain_date`; do not work them out yourself.

## Changing the plan

- **Use the planner's change tools** (`change_wbs`, `set_sizing`, `set_dependencies`,
  `set_staffing`, `change_requirements`, `arrange_register`, `change_people`, `change_sprints`,
  `change_calendar`, `change_settings`). They check each change and save it at once. Do not
  edit the files by hand, unless the owner asks for it or no planner tools are connected.
- **Never invent a value.** An estimate, rate, person, date or dependency that nobody gave you
  is left out (the planner shows a gap, which is correct) or proposed with your reasoning.
- **Say where each value comes from:** origin `owner` for what the owner told you in this
  conversation; `source` with `ref` and `quote` for what a document states; `proposed` with a
  `note` for what you worked out. Never turn `proposed` into `source` or `owner`.
- **Confirming:** only when the owner accepts values in the conversation, with
  `confirm_values` for exactly those values.
- **Removing:** when the planner answers `NEEDS_CONFIRMATION`, tell the owner what depends on
  it and ask; repeat with `confirmed: true` only if they agree.
- **Three outlines:** requirements and assumptions; the customer's statement of work (kind `sow`);
  requirements of industry standards (kind `standard`). `get_register` and `arrange_register`
  take `register: "sow"` or `"standards"` for the last two.
- **There is no undo.** A change is reversed only by the opposite change.
- **"What if" questions are not available yet.** Say so; do not work out dates or costs yourself.
  Offer to make the change for real instead.
- **IDs are permanent.** Never rename, reuse or renumber an ID. **Units always:** `5d`, `40h`.
- Change only what you were asked to change.

## Before you finish

Call `plan_overview` or `results` and look at the problems listed; `planner check .` must print
`No problems found.` Then tell the owner what you changed (by ID), which values you proposed and
why, which gaps remain, and what you need from them. Do not commit unless the owner asks.
"""


_CLAUDE_MD = "@AGENTS.md\n"


def _run_git_init(folder: Path) -> None:
    try:
        subprocess.run(
            ["git", "init", "--quiet"],
            cwd=folder,
            check=True,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PlanCreationError(f"The plan was created, but `git init` failed: {exc}") from exc


def create_plan(plan: NewPlan) -> Path:
    """Create the plan folder described by ``plan``; returns the folder.

    The folder may exist only if it is empty; its parent must exist. Raises
    :class:`PlanCreationError` with a message for the owner when the plan cannot be created.
    """
    name = plan.name.strip()
    if not name:
        raise PlanCreationError("Give the project a name.")
    if "\n" in name or "\r" in name:
        raise PlanCreationError("The project name must fit on one line.")
    if not _ID_RE.match(plan.project_id):
        raise PlanCreationError(
            "The project ID must start with a capital letter and use only capital letters, "
            "digits and hyphens (at most 20), for example RENO or HOUSE-RENO."
        )
    folder = expand_user(plan.folder)
    if not folder.is_absolute():
        raise PlanCreationError("Give the full path of the new project's folder.")
    if folder.exists():
        if not folder.is_dir():
            raise PlanCreationError(f"{folder} is a file, not a folder.")
        if any(folder.iterdir()):
            raise PlanCreationError(
                f"{folder} is not empty. Choose a new folder name, or use Open project."
            )
    elif not folder.parent.is_dir():
        raise PlanCreationError(f"The folder {folder.parent} does not exist.")
    if plan.git and not git_available():
        raise PlanCreationError("Git is not installed on this computer; untick “Git”.")
    try:
        folder.mkdir(exist_ok=True)
        clean = NewPlan(folder, name, plan.project_id, plan.start, plan.git)
        (folder / "plan.yaml").write_text(_plan_yaml(clean), encoding="utf-8", newline="\n")
        (folder / "AGENTS.md").write_text(_agents_md(clean), encoding="utf-8", newline="\n")
        (folder / "CLAUDE.md").write_text(_CLAUDE_MD, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise PlanCreationError(f"The plan could not be written in {folder}: {exc}") from exc
    if plan.git:
        _run_git_init(folder)
    return folder.resolve()


def home_folder() -> Path | None:
    """The user's home folder, or None when the environment does not say (a service started
    with a bare environment must still run)."""
    try:
        return Path.home()
    except RuntimeError:
        return None


def expand_user(path: Path) -> Path:
    """``path`` with a leading ``~`` expanded; unchanged when there is no home folder."""
    try:
        return path.expanduser()
    except RuntimeError:
        return path


def _default_config_dir() -> Path | None:
    override = os.environ.get(CONFIG_DIR_ENV, "").strip()
    if override:
        return Path(override)
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "project-planner"
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if base:
        return Path(base) / "project-planner"
    home = home_folder()
    return home / ".config" / "project-planner" if home else None


class RecentProjects:
    """The folders opened last, newest first, in ``recent.json`` of the settings folder.
    Without a settings folder (no home folder) the list stays empty."""

    LIMIT = 10

    def __init__(self, config_dir: Path | None = None) -> None:
        base = config_dir or _default_config_dir()
        self.path = base / "recent.json" if base else None
        self._lock = threading.Lock()

    def _read(self) -> list[dict[str, str]]:
        if self.path is None:
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = data.get("recent") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []
        return [
            {"folder": i["folder"], "name": str(i.get("name") or "")}
            for i in items
            if isinstance(i, dict) and isinstance(i.get("folder"), str)
        ]

    def list(self) -> list[dict[str, str]]:
        """The recent projects whose folder still holds a plan."""
        with self._lock:
            return [i for i in self._read() if is_plan_folder(Path(i["folder"]))]

    def add(self, folder: Path, name: str | None) -> None:
        """Put ``folder`` first. A settings folder that cannot be written is ignored."""
        if self.path is None:
            return
        key = str(folder)
        with self._lock:
            items = [
                i for i in self._read() if os.path.normcase(i["folder"]) != os.path.normcase(key)
            ]
            items.insert(0, {"folder": key, "name": name or folder.name})
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps({"recent": items[: self.LIMIT]}, indent=1), encoding="utf-8"
                )
                os.replace(tmp, self.path)
            except OSError:
                pass


_PICKER = r"""
import sys, tkinter
from tkinter import filedialog
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
path = filedialog.askdirectory(parent=root, initialdir=sys.argv[1] or None, mustexist=True,
                               title=sys.argv[2])
root.destroy()
sys.stdout.write(path or "")
"""

_picker_lock = threading.Lock()


def picker_available() -> bool:
    """True when the system folder dialog can be shown (tkinter and a display)."""
    if os.environ.get("PLANNER_NO_PICKER"):
        return False
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        return False
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return False
    return True


def pick_folder(initial: str | None = None, title: str = "Choose a folder") -> str | None:
    """Show the system's folder dialog; the folder chosen, or ``None`` (cancelled, unavailable).

    One dialog at a time: a second call while one is open returns ``None`` at once.
    """
    if not picker_available() or not _picker_lock.acquire(blocking=False):
        return None
    try:
        done = subprocess.run(
            [sys.executable, "-c", _PICKER, initial or "", title],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=3600,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        _picker_lock.release()
    path = done.stdout.strip()
    return str(Path(path).resolve()) if path else None


def describe(folder: Path) -> dict[str, Any]:
    """``{folder, name}`` of a plan folder for the recent list (name from ``plan.yaml``)."""
    name = folder.name
    try:
        import yaml

        data = yaml.safe_load((folder / "plan.yaml").read_text(encoding="utf-8"))
        project = data.get("project") if isinstance(data, dict) else None
        if isinstance(project, dict) and isinstance(project.get("name"), str):
            name = project["name"]
    except Exception:  # noqa: BLE001 - a broken plan.yaml still opens; the viewer lists its problems
        pass
    return {"folder": str(folder), "name": name}
