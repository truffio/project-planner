"""Reading and writing plan files safely while other programs use them (D51, D53).

* :func:`read_bytes` reads a file, waiting while another program holds it locked.
* :func:`write_atomically` writes a file whole or not at all: the bytes go to a temporary
  file next to it (``.<name>.<random>.tmp``, which the watcher and the loader ignore), then
  :func:`os.replace` puts it in place. A read-only flag on the file is cleared first, so a
  read-only file is saved and stays writable afterwards (D51). If another program holds the
  file locked, the replace is retried with backoff until ``deadline``; then
  :class:`FileLocked` is raised and the file is unchanged (D53).

A crash between the temporary write and the replace leaves the original file intact (at
worst a stray ``.tmp`` file remains, which nothing reads).

"Locked" means :class:`PermissionError`: on Windows that is a sharing or lock violation
(another program has the file open without sharing it) or access denied while a file is
being replaced; the read-only flag, the other cause of access denied, is cleared before
each try.
"""

from __future__ import annotations

import os
import secrets
import stat
import time
from collections.abc import Callable
from pathlib import Path

__all__ = ["FileLocked", "read_bytes", "write_atomically"]

#: First wait between two tries on a locked file, in seconds; doubled up to ``MAX_BACKOFF``.
FIRST_BACKOFF = 0.05
MAX_BACKOFF = 1.0

Sleep = Callable[[float], None]


class FileLocked(Exception):
    """The file was still locked by another program at the deadline."""

    def __init__(self, path: Path) -> None:
        super().__init__(f"{path} is locked by another program")
        self.path = path


def _pause(deadline: float, attempt: int, sleep: Sleep) -> bool:
    """Wait before the next try; False when the deadline has passed."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return False
    sleep(min(FIRST_BACKOFF * 2**attempt, MAX_BACKOFF, remaining))
    return True


def read_bytes(path: Path, deadline: float, *, sleep: Sleep = time.sleep) -> bytes | None:
    """The file's bytes, or ``None`` when it does not exist.

    Raises:
        FileLocked: the file was locked by another program until ``deadline``.
        OSError: any other reason the file cannot be read.
    """
    attempt = 0
    while True:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError:
            if path.is_dir():  # Windows says "access denied" for a folder
                raise
            if not _pause(deadline, attempt, sleep):
                raise FileLocked(path) from None
            attempt += 1


def _make_writable(path: Path) -> int | None:
    """Clear the read-only flag of ``path`` (D51); its mode, or ``None`` when it does not exist."""
    try:
        mode = os.stat(path).st_mode
    except FileNotFoundError:
        return None
    if not mode & stat.S_IWRITE:
        os.chmod(path, stat.S_IMODE(mode) | stat.S_IWRITE)
    return mode


def _temporary(path: Path, data: bytes) -> Path:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(100):
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        try:
            fd = os.open(tmp, flags, 0o666)  # the umask applies, as for any new file
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        except BaseException:
            _remove(tmp)
            raise
        return tmp
    raise FileExistsError(f"no free temporary name next to {path}")  # pragma: no cover


def _remove(path: Path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def write_atomically(
    path: Path, data: bytes, deadline: float, *, sleep: Sleep = time.sleep
) -> None:
    """Replace ``path`` with ``data`` (exactly these bytes), whole or not at all.

    Raises:
        FileLocked: the file was locked by another program until ``deadline``; it is
            unchanged and the temporary file removed.
        OSError: any other failure; the file is unchanged and the temporary file removed.
    """
    tmp = _temporary(path, data)
    try:
        attempt = 0
        while True:
            try:
                mode = _make_writable(path)
                if mode is not None and os.name != "nt":
                    os.chmod(tmp, stat.S_IMODE(mode) | stat.S_IWUSR)  # keep the file's mode
                os.replace(tmp, path)
                return
            except PermissionError:
                if not _pause(deadline, attempt, sleep):
                    raise FileLocked(path) from None
                attempt += 1
    except BaseException:
        _remove(tmp)
        raise
