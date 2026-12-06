"""``POST /api/edit``: one edit of ``requirements.yaml`` or ``register.yaml`` at a time (D52).

:class:`PlanEditor` does the work of one request, under its lock:

1. Re-read ``requirements.yaml`` and ``register.yaml`` (``legacy`` when ``requirements/L*.md``
   files exist; ``other_ids`` from the last snapshot built).
2. :func:`project_planner.edits.apply` checks the request against ``contract/edit.schema.json``
   (in code; ``jsonschema`` is a dev dependency only), locates the items and gives the new texts.
3. Write ``result.writes`` atomically, in the order given (:mod:`.atomic`). A file locked by
   another program is retried with backoff for ``lock_timeout`` seconds (30), then the answer
   is ``503 {retry, file}`` and nothing is written: files already replaced for this edit are
   put back as they were. The viewer resends the request (D53).
4. The file watcher sees the change and rebuilds the snapshot as for any other change.

:class:`EditQueue` is the HTTP side: it applies the requests in arrival order, one at a time
(an :class:`asyncio.Lock` wakes its waiters first come, first served), running each in a
worker thread so the event loop keeps serving snapshots and events meanwhile.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool

from project_planner import edits
from project_planner.planfiles.legacy_requirements import level_file_paths
from project_planner.planfiles.model import REGISTER_FILE, REQUIREMENTS_FILE

from .atomic import FileLocked, Sleep, read_bytes, write_atomically

__all__ = [
    "LOCK_TIMEOUT",
    "LOCK_TIMEOUT_ENV",
    "RETRY_AFTER",
    "EditOutcome",
    "EditQueue",
    "PlanEditor",
    "lock_timeout_from_env",
]

log = logging.getLogger(__name__)

#: Seconds a locked file is retried before the answer is 503 (D53).
LOCK_TIMEOUT = 30.0

#: Test hook: a shorter lock timeout in seconds (``planner view`` started by end-to-end tests).
LOCK_TIMEOUT_ENV = "PLANNER_TEST_LOCK_TIMEOUT_S"

#: Seconds the viewer waits before resending after a 503 (``retry`` and ``Retry-After``).
RETRY_AFTER = 2

_FILES = (REQUIREMENTS_FILE, REGISTER_FILE)


def lock_timeout_from_env(default: float = LOCK_TIMEOUT) -> float:
    """``LOCK_TIMEOUT_ENV`` when set to a number >= 0, else ``default``."""
    raw = os.environ.get(LOCK_TIMEOUT_ENV, "").strip()
    try:
        return max(0.0, float(raw)) if raw else default
    except ValueError:
        return default


@dataclass(frozen=True)
class EditOutcome:
    """The HTTP answer to one edit: status, ``EditAnswer`` body and extra headers."""

    status: int
    answer: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)
    #: Files written, relative to the plan folder, in order (empty unless 200).
    written: tuple[str, ...] = ()


def _problem(status: int, code: str, message: str) -> EditOutcome:
    return EditOutcome(status, {"problem": {"code": code, "message": message}})


def _retry(name: str) -> EditOutcome:
    return EditOutcome(
        503,
        {"retry": RETRY_AFTER, "file": name},
        {"Retry-After": str(RETRY_AFTER)},
    )


class _Unreadable(Exception):
    pass


class PlanEditor:
    """Applies edits to one plan folder, one at a time (thread-safe)."""

    def __init__(
        self,
        folder: str | os.PathLike[str],
        other_ids: Callable[[], frozenset[str]] = frozenset,
        *,
        lock_timeout: float = LOCK_TIMEOUT,
        sleep: Sleep = time.sleep,
    ) -> None:
        self.folder = Path(folder).resolve()
        self.lock_timeout = lock_timeout
        self._other_ids = other_ids
        self._sleep = sleep
        self._lock = threading.Lock()
        # statistics (tests)
        self.applied = 0
        self._active = 0
        self.max_concurrent = 0

    def apply(self, request: Mapping[str, Any]) -> EditOutcome:
        """Apply one request (the guard has checked origin and token) and give the answer.

        Raises only on a bug or an unexpected I/O failure; nothing is written then (a file
        already replaced for this edit is put back).
        """
        with self._lock:
            self._active += 1
            self.max_concurrent = max(self.max_concurrent, self._active)
            try:
                return self._apply(request)
            finally:
                self._active -= 1
                self.applied += 1

    # ------------------------------------------------------------------ steps

    def _apply(self, request: Mapping[str, Any]) -> EditOutcome:
        deadline = time.monotonic() + self.lock_timeout
        try:
            raw = self._read(deadline)
        except FileLocked as exc:
            return _retry(exc.path.name)
        except _Unreadable as exc:
            return _problem(400, "FILE_NOT_READABLE", f"{exc}. Fix the file first.")
        texts: dict[str, str | None] = {}
        for name, data in raw.items():
            try:
                texts[name] = None if data is None else edits.decode(data)
            except UnicodeDecodeError:
                message = f"{name} is not UTF-8 text. Fix the file first."
                return _problem(400, "FILE_NOT_READABLE", message)
        files = edits.PlanTexts(
            requirements=texts[REQUIREMENTS_FILE],
            register=texts[REGISTER_FILE],
            legacy=bool(level_file_paths(self.folder)),
            other_ids=self._other_ids(),
        )
        result = edits.apply(files, request)
        if not result.writes:
            return EditOutcome(result.status, result.answer)
        try:
            self._write(result.writes, raw, deadline)
        except FileLocked as exc:
            return _retry(exc.path.name)
        return EditOutcome(result.status, result.answer, written=tuple(n for n, _ in result.writes))

    def _read(self, deadline: float) -> dict[str, bytes | None]:
        out: dict[str, bytes | None] = {}
        for name in _FILES:
            try:
                out[name] = read_bytes(self.folder / name, deadline, sleep=self._sleep)
            except OSError as exc:  # FileLocked is not an OSError: it goes up as it is
                raise _Unreadable(f"{name} cannot be read ({exc.strerror or exc})") from exc
        return out

    def _write(
        self,
        writes: tuple[tuple[str, str], ...],
        originals: Mapping[str, bytes | None],
        deadline: float,
    ) -> None:
        done: list[tuple[str, bytes]] = []
        for name, text in writes:
            data = edits.encode(text)
            try:
                write_atomically(self.folder / name, data, deadline, sleep=self._sleep)
            except BaseException:
                self._put_back(done, originals)
                raise
            done.append((name, data))

    def _put_back(
        self, done: list[tuple[str, bytes]], originals: Mapping[str, bytes | None]
    ) -> None:
        """Undo the files already written for an edit that could not be finished."""
        for name, written in reversed(done):
            path = self.folder / name
            try:
                if path.read_bytes() != written:
                    log.warning("not putting %s back: it changed again meanwhile", name)
                    continue
                original = originals.get(name)
                if original is None:
                    os.remove(path)
                else:
                    deadline = time.monotonic() + self.lock_timeout
                    write_atomically(path, original, deadline, sleep=self._sleep)
            except (OSError, FileLocked):
                log.error("could not put %s back after a failed edit", name, exc_info=True)
                raise


class EditQueue:
    """Runs edits in arrival order, one at a time, each in a worker thread."""

    def __init__(self, editor: PlanEditor) -> None:
        self.editor = editor
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        #: Requests received and not yet answered (tests watch it to order their requests).
        self.waiting = 0

    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:  # a new event loop (tests)
            self._lock, self._loop = asyncio.Lock(), loop
        return self._lock

    async def submit(self, request: Mapping[str, Any]) -> EditOutcome:
        lock = self._lock_for_loop()
        self.waiting += 1
        try:
            async with lock:
                return await run_in_threadpool(self.editor.apply, request)
        finally:
            self.waiting -= 1
