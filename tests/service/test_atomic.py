"""Atomic writes as the service uses them (R07): ``project_planner.edits._io`` (shared with R06).

What the service relies on: the exact bytes, a read-only file saved and left writable, and a
crash between the temporary write and the replace leaving the original intact.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits import _io
from project_planner.edits._io import FileLocked, read_bytes, write_atomically


def temp_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def test_writes_exactly_the_bytes(tmp_path: Path) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"old\n")
    data = b"\xef\xbb\xbfrows:\r\n  - {title: A}\r\n  - {note: B}"  # BOM, CRLF, no final newline
    write_atomically(path, data)
    assert path.read_bytes() == data
    assert temp_files(tmp_path) == []


def test_read_only_file_is_written_and_stays_writable(tmp_path: Path) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"old\n")
    os.chmod(path, stat.S_IREAD)
    try:
        write_atomically(path, b"new\n")
        assert path.read_bytes() == b"new\n"
        assert os.access(path, os.W_OK)
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def test_crash_before_the_replace_leaves_the_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "requirements.yaml"
    path.write_bytes(b"original\n")
    staged: list[bytes] = []

    def crash(src: Any, dst: Any) -> None:
        staged.append(Path(src).read_bytes())
        raise OSError(errno.EIO, "simulated crash")

    monkeypatch.setattr(_io.os, "replace", crash)
    with pytest.raises(OSError, match="simulated crash"):
        write_atomically(path, b"new content\n")
    assert staged == [b"new content\n"]  # the new bytes were complete in the temporary file
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []


def test_crash_while_writing_the_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "requirements.yaml"
    path.write_bytes(b"original\n")

    def crash(fd: int) -> None:
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(_io.os, "fsync", crash)
    with pytest.raises(OSError, match="disk full"):
        write_atomically(path, b"new\n")
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []


def test_lock_past_the_retry_time_raises_file_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"original\n")

    def locked(src: Any, dst: Any) -> None:
        if os.name == "nt":
            raise PermissionError(errno.EACCES, "locked")
        raise OSError(errno.EBUSY, "locked")

    monkeypatch.setattr(_io.os, "replace", locked)
    with pytest.raises(FileLocked) as info:
        write_atomically(path, b"new\n", retry_for=0.3)
    assert info.value.path == path
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []


def test_read_bytes_of_a_missing_file(tmp_path: Path) -> None:
    assert read_bytes(tmp_path / "register.yaml") is None
