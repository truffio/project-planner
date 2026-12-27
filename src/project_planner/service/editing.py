"""``POST /api/edit``: one edit of ``requirements.yaml`` or ``register.yaml`` at a time (D52).

Edits of the calendar and the people (``PlanEditOp``: the Working calendar and Resources views)
go through the same lock, reading, writing and retries, with
:func:`project_planner.edits.plan_settings.apply_plan_edit` in place of step 2 on ``plan.yaml``
and the other plan files that hold a ``people`` list.

:class:`PlanEditor` does the work of one request, under its lock:

1. Re-read ``requirements.yaml`` and ``register.yaml`` (``legacy`` when ``requirements/L*.md``
   files exist). ``other_ids`` are the IDs of the rest of the plan
   (:func:`~project_planner.edits._io.other_ids_of`), from the plan as last loaded: they are
   loaded again only when a plan file other than those two has changed.
2. :func:`project_planner.edits.apply` checks the request against ``contract/edit.schema.json``
   (in code; ``jsonschema`` is a dev dependency only), locates the items and gives the new texts.
3. Write ``result.writes`` atomically, in the order given, with the shared helpers of
   :mod:`project_planner.edits._io` (temporary file + ``os.replace``, read-only flag cleared
   first, D51). A file locked by another program is retried until ``lock_timeout`` seconds
   (30) after the edit started; then the answer is ``503 {retry, file}`` and nothing is
   written: files already replaced for this edit are put back as they were. The viewer
   resends the request (D53).
4. The file watcher sees the change and rebuilds the snapshot as for any other change.

:class:`EditQueue` is the HTTP side: it applies the requests in arrival order, one at a time
(an :class:`asyncio.Lock` wakes its waiters first come, first served), running each in a
worker thread so the event loop keeps serving snapshots and events meanwhile.

**One lock for every writer** (M09, D66): ``POST /api/edit`` (author ``owner-viewer``) and the
``/mcp`` tools (author ``assistant`` or ``owner-chat``) submit to the same queue of the open
project, so their writes never interleave: each re-reads the files under the lock, and a change
made from an older snapshot meets the item's new fingerprint (409). After a write, still under
the lock, the queue's ``announce`` callback sends the ``changed`` event with the author, so the
events come in the order of the writes. Before each file is written, the editor's ``on_write``
hook tells the service what it writes (:meth:`~.core.PlanService.expect_write`).

**Every other change, and batches** (M07): ``batch``, ``delete_person`` (two-step, D65) and
every operation that is neither an ``EditOp`` nor a ``PlanEditOp`` (staffing, settings,
``confirm_values``, and the WBS, backlog and sprint operations as they are registered) go
through :func:`project_planner.edits.apply_change` with the text of every plan file, under the
same lock, with the author of the request (it gives the ``by`` of the origins written). Its
writes are made in the order given; a ``None`` text removes the file (a WBS file deleted with
its last item). ``written`` lists every file written or removed.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool

from project_planner import edits
from project_planner.edits._io import (
    FileLocked,
    other_ids_of,
    read_bytes,
    remove_file,
    write_atomically,
)
from project_planner.edits._ops import OPERATIONS
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits.plan_settings import PLAN_OPS, apply_plan_edit
from project_planner.planfiles.legacy_requirements import level_file_paths
from project_planner.planfiles.loader import load_folder, plan_file_paths
from project_planner.planfiles.model import PLAN_FILE, REGISTER_FILE, REQUIREMENTS_FILE

from .changes import AUTHOR_VIEWER, AUTHORS

__all__ = [
    "Announce",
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

#: A top-level ``people:`` key (files other than plan.yaml that hold people).
_PEOPLE_KEY = re.compile(rb"^people[ 	]*:", re.MULTILINE)

Sleep = Callable[[float], None]

#: Called with ``(relative path, bytes)`` just before the editor writes a file.
OnWrite = Callable[[str, bytes], None]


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
    #: The number of the write (:meth:`~.core.PlanService.announce_write`), None when unknown.
    edit_seq: int | None = None

    def http_answer(self) -> dict[str, Any]:
        """The body for the viewer: the answer, with the number of the write (#400)."""
        if self.edit_seq is None:
            return self.answer
        return {**self.answer, "edit_seq": self.edit_seq}


def _problem(status: int, code: str, message: str) -> EditOutcome:
    return EditOutcome(status, {"problem": {"code": code, "message": message}})


def _retry(path: Path) -> EditOutcome:
    return EditOutcome(
        503,
        {"retry": RETRY_AFTER, "file": path.name},
        {"Retry-After": str(RETRY_AFTER)},
    )


class _Unreadable(Exception):
    pass


class PlanEditor:
    """Applies edits to one plan folder, one at a time (thread-safe)."""

    def __init__(
        self,
        folder: str | os.PathLike[str],
        *,
        lock_timeout: float = LOCK_TIMEOUT,
        sleep: Sleep = time.sleep,
        on_write: OnWrite | None = None,
    ) -> None:
        self.folder = Path(folder).resolve()
        self.lock_timeout = lock_timeout
        self._sleep = sleep
        #: Told each file's new content before it is written (the service's own writes).
        self.on_write = on_write
        self._lock = threading.Lock()
        self._ids: frozenset[str] = frozenset()
        self._ids_stamp: tuple[tuple[str, int, int], ...] | None = None
        self._author = AUTHOR_VIEWER
        # statistics (tests)
        self.applied = 0
        self.plan_loads = 0
        self._active = 0
        self.max_concurrent = 0

    def apply(self, request: Mapping[str, Any], author: str = AUTHOR_VIEWER) -> EditOutcome:
        """Apply one request (the guard has checked origin and token) and give the answer.

        ``author`` (``owner-viewer``, ``assistant`` or ``owner-chat``) is written as the ``by``
        of the origins of a change that goes through :func:`edits.apply_change`.

        Raises only on a bug or an unexpected I/O failure; nothing is written then (a file
        already replaced for this edit is put back).
        """
        with self._lock:
            self._active += 1
            self.max_concurrent = max(self.max_concurrent, self._active)
            try:
                self._author = author  # read by _apply_change, under the lock
                return self._apply(request)
            finally:
                self._active -= 1
                self.applied += 1

    def other_ids(self) -> frozenset[str]:
        """The plan's IDs other than requirement records, loaded again only when needed.

        The plan is loaded (with the loader's file cache) when a plan file other than
        ``requirements.yaml`` and ``register.yaml`` was added, removed or saved since the
        last load, so a run of register edits costs no load at all.
        """
        stamp = []
        for rel in plan_file_paths(self.folder):
            if rel in _FILES:
                continue
            try:
                st = (self.folder / rel).stat()
            except OSError:
                continue
            stamp.append((rel, st.st_mtime_ns, st.st_size))
        key = tuple(stamp)
        if key != self._ids_stamp:
            self._ids = other_ids_of(load_folder(self.folder))
            self._ids_stamp = key
            self.plan_loads += 1
        return self._ids

    # ------------------------------------------------------------------ steps

    def _remaining(self, deadline: float) -> float:
        return max(0.0, deadline - time.monotonic())

    def _apply(self, request: Mapping[str, Any]) -> EditOutcome:
        deadline = time.monotonic() + self.lock_timeout
        op = request.get("op") if isinstance(request, Mapping) else None
        if isinstance(op, str) and _whole_plan(op):
            return self._apply_change(request, self._author, deadline)
        if op in PLAN_OPS:
            return self._apply_plan(request, deadline)
        try:
            raw = self._read(deadline)
        except FileLocked as exc:
            return _retry(exc.path)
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
            other_ids=self.other_ids(),
        )
        result = edits.apply(files, request)
        if not result.writes:
            return EditOutcome(result.status, result.answer)
        try:
            self._write(result.writes, raw, deadline)
        except FileLocked as exc:
            return _retry(exc.path)
        written = tuple(name for name, _ in result.writes)
        return EditOutcome(result.status, result.answer, written=written)

    def _apply_plan(self, request: Mapping[str, Any], deadline: float) -> EditOutcome:
        """A calendar or people edit: plan.yaml and the other files holding people."""
        try:
            validate_request(request)
        except InvalidRequest as exc:
            return _problem(400, "INVALID_REQUEST", str(exc))
        names = [PLAN_FILE]
        if request["op"] != "set_calendar" and request["op"] != "set_calendar_days":
            for rel in plan_file_paths(self.folder):
                if rel in names or rel in _FILES or not rel.endswith((".yaml", ".yml")):
                    continue
                try:
                    head = (self.folder / rel).read_bytes()
                except OSError:
                    continue
                if _PEOPLE_KEY.search(head):
                    names.append(rel)
        try:
            raw = self._read(deadline, names)
        except FileLocked as exc:
            return _retry(exc.path)
        except _Unreadable as exc:
            return _problem(400, "FILE_NOT_READABLE", f"{exc}. Fix the file first.")
        texts: dict[str, str | None] = {}
        for name, data in raw.items():
            try:
                texts[name] = None if data is None else edits.decode(data)
            except UnicodeDecodeError:
                return _problem(
                    400, "FILE_NOT_READABLE", f"{name} is not UTF-8 text. Fix the file first."
                )
        used: frozenset[str] = frozenset()
        references: dict[str, list[str]] = {}
        if request["op"] in ("add_person", "delete_person"):
            plan = load_folder(self.folder)
            self.plan_loads += 1
            used = other_ids_of(plan) | {r.id for r in plan.requirement_records}
            for key in plan.assignments:
                task, _, person = key.rpartition("/")
                references.setdefault(person, []).append(task)
            for series in plan.sprint_series:
                for track in series.tracks:
                    for member in track.members:
                        references.setdefault(member.person_id, []).append(
                            f"track {track.id} of {series.id}"
                        )
        result = apply_plan_edit(texts, request, used_ids=used, references=references)
        if not result.writes:
            return EditOutcome(result.status, result.answer)
        try:
            self._write(result.writes, raw, deadline)
        except FileLocked as exc:
            return _retry(exc.path)
        return EditOutcome(result.status, result.answer, written=tuple(n for n, _ in result.writes))

    def _apply_change(
        self, request: Mapping[str, Any], author: str, deadline: float
    ) -> EditOutcome:
        """A batch or a change of the whole plan: every plan file, :func:`edits.apply_change`."""
        names = list(plan_file_paths(self.folder))
        names += [n for n in (PLAN_FILE, REQUIREMENTS_FILE, REGISTER_FILE) if n not in names]
        try:
            raw = self._read(deadline, names)
        except FileLocked as exc:
            return _retry(exc.path)
        except _Unreadable as exc:
            return _problem(400, "FILE_NOT_READABLE", f"{exc}. Fix the file first.")
        texts: dict[str, str | None] = {}
        for name, data in raw.items():
            try:
                texts[name] = None if data is None else edits.decode(data)
            except UnicodeDecodeError:
                message = f"{name} is not UTF-8 text. Fix the file first."
                return _problem(400, "FILE_NOT_READABLE", message)
        files = edits.PlanFiles(texts, legacy=bool(level_file_paths(self.folder)))
        result = edits.apply_change(files, request, author=author)
        if not result.writes:
            return EditOutcome(result.status, result.answer)
        try:
            self._write(result.writes, raw, deadline)
        except FileLocked as exc:
            return _retry(exc.path)
        written = tuple(name for name, _ in result.writes)
        return EditOutcome(result.status, result.answer, written=written)

    def _read(
        self, deadline: float, names: tuple[str, ...] | list[str] = _FILES
    ) -> dict[str, bytes | None]:
        out: dict[str, bytes | None] = {}
        for name in names:
            path = self.folder / name
            try:
                out[name] = read_bytes(path, retry_for=self._remaining(deadline), sleep=self._sleep)
            except FileLocked:
                raise
            except OSError as exc:
                raise _Unreadable(f"{name} cannot be read ({exc.strerror or exc})") from exc
        return out

    def _write(
        self,
        writes: tuple[tuple[str, str | None], ...],
        originals: Mapping[str, bytes | None],
        deadline: float,
    ) -> None:
        done: list[tuple[str, bytes | None]] = []
        for name, text in writes:
            data = None if text is None else edits.encode(text)
            try:
                if data is None:  # the file goes (its last item was deleted)
                    if originals.get(name) is None:
                        continue
                    remove_file(
                        self.folder / name, retry_for=self._remaining(deadline), sleep=self._sleep
                    )
                else:
                    self._expect(name, data)
                    write_atomically(
                        self.folder / name,
                        data,
                        retry_for=self._remaining(deadline),
                        sleep=self._sleep,
                    )
            except BaseException:
                self._put_back(done, originals)
                raise
            done.append((name, data))

    def _expect(self, name: str, data: bytes) -> None:
        if self.on_write is not None:
            try:
                self.on_write(name, data)
            except Exception:  # pragma: no cover - never let the hook stop a write
                log.exception("on_write hook failed for %s", name)

    def _put_back(
        self, done: list[tuple[str, bytes | None]], originals: Mapping[str, bytes | None]
    ) -> None:
        """Undo the files already written (or removed) for an edit that could not be finished."""
        for name, written in reversed(done):
            path = self.folder / name
            try:
                now = path.read_bytes() if path.exists() else None
                if now != written:
                    log.warning("not putting %s back: it changed again meanwhile", name)
                    continue
                original = originals.get(name)
                if original is not None:
                    self._expect(name, original)
                if original is None:
                    remove_file(path, retry_for=self.lock_timeout, sleep=self._sleep)
                else:
                    write_atomically(path, original, retry_for=self.lock_timeout, sleep=self._sleep)
            except OSError:
                log.error("could not put %s back after a failed edit", name, exc_info=True)
                raise


def _whole_plan(op: str) -> bool:
    """Whether ``op`` goes through :func:`edits.apply_change` with every plan file (M07)."""
    if op == "batch" or op == "delete_person":
        return True
    return op not in OPERATIONS and op not in PLAN_OPS


#: Called after a successful write, under the queue's lock: ``(author, request, outcome)``.
#: Gives the number of the write.
Announce = Callable[[str, Mapping[str, Any], EditOutcome], int]


class EditQueue:
    """Runs edits in arrival order, one at a time, each in a worker thread.

    The one queue of a project: ``POST /api/edit`` and ``/mcp`` both :meth:`submit` here.
    """

    def __init__(self, editor: PlanEditor, announce: Announce | None = None) -> None:
        self.editor = editor
        self.announce = announce
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        #: Requests received and not yet answered (tests watch it to order their requests).
        self.waiting = 0

    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:  # a new event loop (tests)
            self._lock, self._loop = asyncio.Lock(), loop
        return self._lock

    async def submit(self, request: Mapping[str, Any], author: str = AUTHOR_VIEWER) -> EditOutcome:
        """Apply ``request`` after the ones before it; ``author`` goes on its ``changed`` event."""
        if author not in AUTHORS:
            raise ValueError(f"unknown author {author!r}")
        lock = self._lock_for_loop()
        self.waiting += 1
        try:
            async with lock:
                return await run_in_threadpool(self._apply, request, author)
        finally:
            self.waiting -= 1

    def _apply(self, request: Mapping[str, Any], author: str) -> EditOutcome:
        outcome = self.editor.apply(request, author)
        if outcome.status == 200 and outcome.written and self.announce is not None:
            try:
                return replace(outcome, edit_seq=self.announce(author, request, outcome))
            except Exception:  # the write is done; a failed announcement must not hide it
                log.exception("could not announce the change")
        return outcome
