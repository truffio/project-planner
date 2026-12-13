"""Folder watcher: turns file-system events into grouped change notifications.

One thread runs :func:`watchfiles.watch` over the plan folder (and the Git directory when it
lies outside the folder). watchfiles groups a burst of events and yields it once nothing has
changed for ``quiet_ms`` (at most ``max_group_ms`` after the first event). The watcher
classifies each path:

* plan files (anything in the folder that is not ignored) -> reported relative to the folder;
* ``HEAD``, ``refs/heads/**`` and ``packed-refs`` in the Git directory -> "git changed";
* every other ``.git`` internal, editor temp files, caches -> ignored.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path

import watchfiles

from .gitinfo import GitLocation

__all__ = ["ChangeBatch", "FolderWatcher", "PathClassifier"]

log = logging.getLogger(__name__)

#: Directories never watched for plan changes (``.git`` is handled separately).
IGNORED_DIRS = frozenset(
    {
        "__pycache__",
        ".hg",
        ".svn",
        ".tox",
        ".venv",
        "venv",
        ".idea",
        ".vscode",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".hypothesis",
        ".planner",  # the service's own files (service.json), never plan files
    }
)

#: File names of editor backups, swap files, lock files and partial downloads.
IGNORED_NAME_PATTERNS = tuple(
    re.compile(p)
    for p in (
        r"\.py[cod]$",
        r"\.sw.$",  # vim swap files
        r"~$",  # backups (foo~)
        r"^\.#",  # emacs lock files
        r"^#.*#$",  # emacs auto-save
        r"^4913$",  # vim write test file
        r"\.tmp$",
        r"\.temp$",
        r"\.bak$",
        r"\.orig$",
        r"\.part$",
        r"\.crdownload$",
        r"^~\$",  # MS Office owner files
        r"^\.~lock\.",  # LibreOffice locks
        r"\.___jb_...___$",  # JetBrains safe-write
        r"^\.DS_Store$",
        r"^Thumbs\.db$",
        r"^flycheck_",
    )
)


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


class ChangeBatch:
    """One grouped set of changes."""

    __slots__ = ("files", "git")

    def __init__(self, files: set[str] | None = None, git: bool = False) -> None:
        self.files: set[str] = files if files is not None else set()
        self.git = git

    def __bool__(self) -> bool:
        return bool(self.files) or self.git

    def __repr__(self) -> str:
        return f"ChangeBatch(files={sorted(self.files)!r}, git={self.git})"


class PathClassifier:
    """Decides what a changed path means for the plan."""

    def __init__(self, folder: Path, git: GitLocation | None) -> None:
        self.folder = folder
        self._folder_n = _norm(folder)
        self._git_dirs: list[str] = []
        self._git_wanted: list[str] = []  # exact files
        self._git_wanted_prefixes: list[str] = []  # directories (refs/heads)
        if git is not None:
            for d in {_norm(git.git_dir), _norm(git.common_dir)}:
                self._git_dirs.append(d)
            self._git_wanted = [
                _norm(git.git_dir / "HEAD"),
                _norm(git.common_dir / "packed-refs"),
            ]
            self._git_wanted_prefixes = [_norm(git.common_dir / "refs" / "heads") + os.sep]

    @staticmethod
    def _under(path_n: str, root_n: str) -> bool:
        return path_n == root_n or path_n.startswith(root_n.rstrip(os.sep) + os.sep)

    def classify(self, path: str) -> tuple[str, str | None]:
        """Return ``("plan", relpath)``, ``("git", None)`` or ``("ignore", None)``."""
        path_n = _norm(path)
        for git_dir in self._git_dirs:
            if self._under(path_n, git_dir):
                if path_n in self._git_wanted or any(
                    path_n.startswith(p) for p in self._git_wanted_prefixes
                ):
                    name = os.path.basename(path_n)
                    if name.endswith(".lock"):
                        return ("ignore", None)
                    return ("git", None)
                return ("ignore", None)
        if not self._under(path_n, self._folder_n) or path_n == self._folder_n:
            return ("ignore", None)
        rel = os.path.relpath(os.path.normpath(path), os.path.normpath(str(self.folder)))
        parts = rel.replace("\\", "/").split("/")
        if any(part == ".git" or part in IGNORED_DIRS for part in parts[:-1]):
            return ("ignore", None)
        name = parts[-1]
        if name == ".git" or name in IGNORED_DIRS:
            return ("ignore", None)
        if any(p.search(name) for p in IGNORED_NAME_PATTERNS):
            return ("ignore", None)
        return ("plan", "/".join(parts))

    def batch(self, changes: set[tuple[watchfiles.Change, str]]) -> ChangeBatch:
        out = ChangeBatch()
        for _change, path in changes:
            kind, rel = self.classify(path)
            if kind == "plan" and rel is not None:
                if os.path.isdir(path):
                    continue  # a directory "modified" because a file inside it changed
                out.files.add(rel)
            elif kind == "git":
                out.git = True
        return out

    def watch_filter(self, _change: watchfiles.Change, path: str) -> bool:
        return self.classify(path)[0] != "ignore"


class FolderWatcher:
    """Background thread that calls ``on_change(batch)`` for every grouped change."""

    def __init__(
        self,
        folder: Path,
        git: GitLocation | None,
        on_change: Callable[[ChangeBatch], None],
        *,
        quiet_ms: int = 200,
        max_group_ms: int = 1600,
        force_polling: bool | None = None,
    ) -> None:
        self.classifier = PathClassifier(folder, git)
        self._paths: list[str] = [str(folder)]
        if git is not None:
            for d in (git.git_dir, git.common_dir):
                if not PathClassifier._under(_norm(d), _norm(folder)) and str(d) not in self._paths:
                    self._paths.append(str(d))
        self._on_change = on_change
        self._quiet_ms = quiet_ms
        self._max_group_ms = max_group_ms
        self._force_polling = force_polling
        self._stop = threading.Event()
        self.ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="planner-watcher", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def _run(self) -> None:
        try:
            for changes in watchfiles.watch(
                *self._paths,
                watch_filter=self.classifier.watch_filter,
                debounce=self._max_group_ms,
                step=self._quiet_ms,
                stop_event=self._stop,
                rust_timeout=300,
                yield_on_timeout=True,
                raise_interrupt=False,
                force_polling=self._force_polling,
                recursive=True,
                ignore_permission_denied=True,
            ):
                # The first yield (a timeout or a change) proves the watcher is running.
                self.ready.set()
                if self._stop.is_set():
                    break
                if not changes:
                    continue
                batch = self.classifier.batch(changes)
                if batch:
                    self._on_change(batch)
        except Exception:  # pragma: no cover - the watcher must never kill the service
            log.exception("file watcher stopped unexpectedly")
        finally:
            self.ready.set()
