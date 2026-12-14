"""Read-only Git helpers for the live service: branch and last change.

Everything here is best effort: a folder that is not in a Git repository, a missing ``git``
executable or a broken repository gives ``None``, never an exception.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

__all__ = ["GitLocation", "LastChangeInfo", "find_git", "last_commit", "read_branch"]


@dataclass(frozen=True)
class GitLocation:
    """Where the Git metadata of a plan folder lives."""

    #: Per-worktree Git directory (holds ``HEAD``).
    git_dir: Path
    #: Common Git directory (holds ``refs/`` and ``packed-refs``); same as ``git_dir`` except
    #: in linked worktrees.
    common_dir: Path


@dataclass(frozen=True)
class LastChangeInfo:
    file: str
    time: str  # ISO 8601 with offset
    author: str | None
    #: Who made it through the service (``changed`` event author), when known.
    by: str | None = None
    #: The ``changed`` event's summary, when known.
    summary: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {"file": self.file, "time": self.time, "author": self.author}
        if self.by is not None:
            out["by"] = self.by
        if self.summary is not None:
            out["summary"] = self.summary
        return out


def find_git(folder: Path) -> GitLocation | None:
    """Find the Git directory for ``folder`` (the folder itself or an ancestor)."""
    folder = folder.resolve()
    for candidate in (folder, *folder.parents):
        dot_git = candidate / ".git"
        try:
            if dot_git.is_dir():
                git_dir = dot_git
            elif dot_git.is_file():
                text = dot_git.read_text(encoding="utf-8", errors="replace").strip()
                if not text.startswith("gitdir:"):
                    return None
                git_dir = Path(text[len("gitdir:") :].strip())
                if not git_dir.is_absolute():
                    git_dir = (candidate / git_dir).resolve()
            else:
                continue
        except OSError:
            return None
        common_dir = git_dir
        try:
            common_file = git_dir / "commondir"
            if common_file.is_file():
                rel = common_file.read_text(encoding="utf-8", errors="replace").strip()
                common_dir = Path(rel) if Path(rel).is_absolute() else (git_dir / rel).resolve()
        except OSError:
            pass
        return GitLocation(git_dir=git_dir, common_dir=common_dir)
    return None


def read_branch(location: GitLocation | None) -> str | None:
    """Return the checked-out branch name, or ``None`` (no repository or detached HEAD)."""
    if location is None:
        return None
    try:
        head = (location.git_dir / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if head.startswith("ref:"):
        ref = head[len("ref:") :].strip()
        prefix = "refs/heads/"
        return ref[len(prefix) :] if ref.startswith(prefix) else ref
    return None  # detached HEAD (a commit id)


def last_commit(folder: Path, timeout: float = 5.0) -> LastChangeInfo | None:
    """Return the last commit touching ``folder``: first file, author time, author name."""
    try:
        proc = subprocess.run(
            [
                "git",
                "-c",
                "core.quotepath=off",
                "log",
                "-1",
                "--relative",
                "--format=%an%x1f%aI",
                "--name-only",
                "--",
                ".",
            ],
            cwd=folder,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines or "\x1f" not in lines[0]:
        return None
    author, when = lines[0].split("\x1f", 1)
    try:
        when = datetime.fromisoformat(when.strip()).isoformat(timespec="seconds")
    except ValueError:
        return None
    file = lines[1].strip() if len(lines) > 1 else ""
    return LastChangeInfo(file=file, time=when, author=author.strip() or None)
