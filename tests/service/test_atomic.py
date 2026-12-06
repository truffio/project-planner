"""Atomic writes of plan files (R07): temporary file + ``os.replace``, read-only, locks."""

from __future__ import annotations

import os
import stat
import time
from pathlib import Path
from typing import Any

import pytest

from project_planner.service import atomic
from project_planner.service.atomic import FileLocked, read_bytes, write_atomically

FAR = 3600.0  # a deadline that is never reached


def deadline(seconds: float = FAR) -> float:
    return time.monotonic() + seconds


def temp_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def test_writes_exactly_the_bytes(tmp_path: Path) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"old\n")
    data = b"\xef\xbb\xbfrows:\r\n  - {title: A}\r\n  - {note: B}"  # BOM, CRLF, no final newline
    write_atomically(path, data, deadline())
    assert path.read_bytes() == data
    assert temp_files(tmp_path) == []


def test_creates_a_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "requirements.yaml"
    write_atomically(path, b"requirements:\n", deadline())
    assert path.read_bytes() == b"requirements:\n"
    assert os.access(path, os.W_OK)


def test_read_only_file_is_written_and_stays_writable(tmp_path: Path) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"old\n")
    os.chmod(path, stat.S_IREAD)
    try:
        write_atomically(path, b"new\n", deadline())
        assert path.read_bytes() == b"new\n"
        assert os.access(path, os.W_OK)
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_keeps_the_file_mode(tmp_path: Path) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"old\n")
    os.chmod(path, 0o640)
    write_atomically(path, b"new\n", deadline())
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o640


def test_crash_before_the_replace_leaves_the_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "requirements.yaml"
    path.write_bytes(b"original\n")
    staged: list[bytes] = []

    def crash(src: Any, dst: Any) -> None:
        staged.append(Path(src).read_bytes())
        raise OSError(5, "simulated crash")

    monkeypatch.setattr(atomic.os, "replace", crash)
    with pytest.raises(OSError, match="simulated crash"):
        write_atomically(path, b"new content\n", deadline())
    assert staged == [b"new content\n"]  # the new bytes were complete in the temporary file
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []


def test_crash_while_writing_the_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "requirements.yaml"
    path.write_bytes(b"original\n")

    def crash(fd: int) -> None:
        raise OSError(28, "disk full")

    monkeypatch.setattr(atomic.os, "fsync", crash)
    with pytest.raises(OSError, match="disk full"):
        write_atomically(path, b"new\n", deadline())
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []


def test_lock_until_the_deadline_raises_file_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "register.yaml"
    path.write_bytes(b"original\n")
    waits: list[float] = []

    def locked(src: Any, dst: Any) -> None:
        raise PermissionError(13, "locked")

    monkeypatch.setattr(atomic.os, "replace", locked)
    with pytest.raises(FileLocked) as info:
        write_atomically(
            path, b"new\n", deadline(0.3), sleep=lambda s: (waits.append(s), time.sleep(s))
        )
    assert info.value.path == path
    assert path.read_bytes() == b"original\n"
    assert temp_files(tmp_path) == []
    # backoff: each wait at least as long as the one before, until the deadline cuts it
    assert waits[0] == atomic.FIRST_BACKOFF
    assert all(b >= a for a, b in zip(waits[:-2], waits[1:-1], strict=True))
    assert sum(waits) == pytest.approx(0.3, abs=0.1)


def test_read_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "register.yaml"
    assert read_bytes(path, deadline()) is None
    path.write_bytes(b"x")
    assert read_bytes(path, deadline()) == b"x"
    calls = {"n": 0}
    real = Path.read_bytes

    def flaky(self: Path) -> bytes:
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError(13, "locked")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", flaky)
    assert read_bytes(path, deadline(), sleep=lambda s: None) == b"x"
    calls["n"] = -1000
    with pytest.raises(FileLocked):
        read_bytes(path, deadline(0.05), sleep=time.sleep)
