"""Reading and writing plan files for the edit layer's callers (``planner edit``, the service).

The edit layer itself does no I/O (see :mod:`project_planner.edits`). Whoever applies an
edit reads the two files, calls :func:`~project_planner.edits.apply`, and writes
:attr:`~project_planner.edits.EditResult.writes` with :func:`write_all`, in the order given.
This module holds what both callers need to do that the same way:

* :func:`write_atomically` writes a temporary file in the same folder and renames it over the
  target with :func:`os.replace`, so a reader never sees half a file. The bytes are written
  as given: encoding, BOM and line endings are those the edit layer returned.
* A **read-only** target has its read-only attribute cleared first (D51).
* A target **locked** by another program (on Windows: open without sharing) is retried for up
  to ``retry_for`` seconds (30 by default, D53); then :class:`FileLocked` is raised and nothing
  has changed.
* :func:`read_bytes` reads a file with the same retry, ``None`` when it does not exist.
* :func:`other_ids_of` gives the edit layer's ``PlanTexts.other_ids`` from a loaded plan.
"""

from __future__ import annotations

import contextlib
import errno
import itertools
import os
import stat
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from project_planner.planfiles.model import LoadedPlan

__all__ = [
    "LOCK_RETRY_SECONDS",
    "FileLocked",
    "other_ids_of",
    "read_bytes",
    "remove_file",
    "write_all",
    "write_atomically",
]

LOCK_RETRY_SECONDS = 30.0
"""How long a locked file is retried before giving up (D53)."""

_INTERVAL = 0.1
_MAX_INTERVAL = 1.0  # retries back off from 0.1 s to 1 s
_T = TypeVar("_T")
_counter = itertools.count()


class FileLocked(OSError):
    """A file stayed locked by another program for the whole retry time.

    Attributes:
        path: The file that could not be read, replaced or removed.
    """

    def __init__(self, path: Path | str, detail: str = "") -> None:
        self.path = Path(path)
        message = f"{self.path} is locked by another program"
        super().__init__(f"{message}: {detail}" if detail else message)


def _is_lock_error(exc: OSError) -> bool:
    """True when ``exc`` means "another program has the file open" (worth retrying)."""
    if os.name == "nt":
        # 5 access denied (also a lock), 32 sharing violation, 33 lock violation
        return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)
    return exc.errno in (errno.EBUSY, errno.ETXTBSY, errno.EAGAIN)


def _retry(
    action: Callable[[], _T],
    path: Path,
    retry_for: float,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> _T:
    deadline = clock() + retry_for
    interval = _INTERVAL
    while True:
        try:
            return action()
        except OSError as exc:
            if not _is_lock_error(exc):
                raise
            now = clock()
            if now >= deadline:
                raise FileLocked(path, str(exc)) from exc
            sleep(min(interval, max(deadline - now, 0.0)))
            interval = min(interval * 1.5, _MAX_INTERVAL)


def _keep_mode(path: Path, tmp: Path) -> None:
    """Give ``tmp`` the permissions of ``path`` (POSIX), kept writable for the owner."""
    if os.name == "nt":
        return
    with contextlib.suppress(OSError):
        os.chmod(tmp, stat.S_IMODE(path.stat().st_mode) | stat.S_IWUSR)


def clear_read_only(path: Path) -> None:
    """Make ``path`` writable when it exists and is read-only (the Windows attribute, D51)."""
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return
    if not mode & stat.S_IWRITE:
        path.chmod(mode | stat.S_IWRITE | stat.S_IREAD)


def read_bytes(
    path: Path,
    *,
    retry_for: float = LOCK_RETRY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bytes | None:
    """The bytes of ``path``, or ``None`` when it does not exist (a locked file is retried)."""

    def read() -> bytes | None:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None

    return _retry(read, path, retry_for, sleep, clock)


def write_atomically(
    path: Path,
    data: bytes,
    *,
    retry_for: float = LOCK_RETRY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Replace ``path`` (or create it) with ``data``, atomically.

    The bytes go to a temporary file in the same folder, which is then renamed over
    ``path`` with :func:`os.replace`. A read-only ``path`` is made writable first. A
    ``path`` locked by another program is retried for ``retry_for`` seconds. A missing
    folder is created first (the first ``wbs/`` file of a blank plan, #345).

    Raises:
        FileLocked: the file stayed locked; nothing was changed.
        OSError: any other failure (no permission...); nothing was changed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{next(_counter)}.tmp")
    try:
        with open(tmp, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())

        _keep_mode(path, tmp)

        def replace() -> None:
            clear_read_only(path)
            os.replace(tmp, path)

        _retry(replace, path, retry_for, sleep, clock)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def remove_file(
    path: Path,
    *,
    retry_for: float = LOCK_RETRY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Delete ``path`` (read-only attribute cleared first; a locked file is retried)."""

    def remove() -> None:
        clear_read_only(path)
        path.unlink()

    _retry(remove, path, retry_for, sleep, clock)


def write_all(
    folder: Path,
    writes: Iterable[tuple[str, bytes]],
    *,
    retry_for: float = LOCK_RETRY_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> list[str]:
    """Write ``(relative name, bytes)`` pairs one by one, in the order given.

    Returns:
        The names written. If a write fails, the exception propagates; the files before it
        in the list are already written (the edit layer orders them so that the plan stays
        readable: a new record before its row, a row removed before its record).
    """
    done: list[str] = []
    for name, data in writes:
        write_atomically(folder / name, data, retry_for=retry_for, sleep=sleep, clock=clock)
        done.append(name)
    return done


def other_ids_of(plan: LoadedPlan) -> frozenset[str]:
    """IDs of the plan folder other than requirement records, for ``PlanTexts.other_ids``.

    A new record never takes one of them (IDs are unique across the folder).
    """
    ids: set[str] = set(plan.wbs) | set(plan.people)
    ids.update(d.id for d in plan.deliverables)
    ids.update(s.id for s in plan.structures)
    for series in plan.sprint_series:
        ids.add(series.id)
        ids.update(t.id for t in series.tracks)
    ids.update(b.id for b in plan.backlog)
    ids.update(r.id for r in plan.requirements)
    return frozenset(ids)
