"""The live plan service core: watch -> recalculate (one worker thread) -> push events.

Threading model
---------------

* **Watcher thread** (:class:`~.watch.FolderWatcher`): watchfiles groups bursts of file-system
  events (quiet window ``quiet_ms``, about 200 ms) and hands each group to :meth:`notify`.
* **Worker thread** (this module): the only place where ``build_snapshot`` runs, so two builds
  never overlap. :meth:`notify` only adds the changes to a *pending* set and wakes the worker.
  The worker takes the whole pending set atomically, builds, publishes, and loops. Changes
  that arrive during a build stay pending and cause exactly one more build afterwards, however
  many there were (coalescing); the last state of the folder is therefore always built.
* **HTTP side** (asyncio, uvicorn): reads :attr:`PlanService.current`, an immutable
  :class:`ServedSnapshot` replaced atomically by the worker, and receives events through
  subscriber queues (``loop.call_soon_threadsafe``).

Changes and their authors (M09, ``contract/events.md``)
-------------------------------------------------------

* A write of the service (``POST /api/edit`` or ``/mcp``) is announced by
  :meth:`PlanService.announce_write`: one ``changed`` event with its author, items and summary,
  then a build of the files written (without waiting for the watcher).
* Before writing a file, the editor tells the service what it will write
  (:meth:`PlanService.expect_write`). When the watcher then reports that file with exactly that
  content, it is the service's own write: it is neither announced again nor built again.
* Any other change of a plan file seen by the watcher is announced as ``changed`` with author
  ``file`` (no items) before its ``recalculating``.
* The last ``changed`` event becomes the snapshot's ``meta.last_change`` (``by``, ``summary``)
  unless a commit is newer.

State changes and event publication happen under one lock, so a client connecting at any
moment gets a status message consistent with the events that follow it.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import itertools
import json
import logging
import os
import queue
import threading
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .builder import default_build_snapshot
from .changes import AUTHOR_FILE, AUTHORS, describe_files, is_plan_file
from .gitinfo import GitLocation, LastChangeInfo, find_git, last_commit, read_branch
from .placeholder import placeholder_snapshot
from .watch import ChangeBatch, FolderWatcher

__all__ = [
    "BUILD_DELAY_ENV",
    "BuildSnapshot",
    "Event",
    "PlanService",
    "ServedSnapshot",
    "SyncSubscriber",
]

log = logging.getLogger(__name__)

BuildSnapshot = Callable[[Path], dict[str, Any]]

#: Test hook (procedure for TO #76): extra delay in milliseconds before every build.
BUILD_DELAY_ENV = "PLANNER_TEST_BUILD_DELAY_MS"

#: At most this many changed paths are listed in a ``recalculating`` event.
MAX_EVENT_FILES = 50


@dataclass(frozen=True)
class Event:
    id: int
    name: str
    data: dict[str, Any]

    def to_sse(self) -> str:
        payload = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
        return f"id: {self.id}\nevent: {self.name}\ndata: {payload}\n\n"


@dataclass(frozen=True)
class ServedSnapshot:
    """A finished snapshot, serialised once for every client.

    :attr:`data` is the snapshot as a dict, kept beside the bytes so that readers in the service
    (the ``/mcp`` tools) never parse the body again (about 6.5 MB at 10,000 tasks). It is shared:
    **never change it**; :meth:`json` gives a fresh copy to change.
    """

    snapshot_id: str
    state: str
    body: bytes  # JSON, UTF-8
    body_gzip: bytes
    build_number: int  # 0 = startup placeholder
    _data: dict[str, Any] | None = field(default=None, repr=False, compare=False)

    @classmethod
    def from_dict(cls, snapshot: dict[str, Any], build_number: int) -> ServedSnapshot:
        body = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return cls(
            snapshot_id=str(snapshot["meta"]["snapshot_id"]),
            state=str(snapshot["meta"]["state"]),
            body=body,
            body_gzip=gzip.compress(body, compresslevel=6, mtime=0),
            build_number=build_number,
            _data=snapshot,
        )

    @property
    def data(self) -> dict[str, Any]:
        """The snapshot as a dict, shared and read-only (parsed once if it was not kept)."""
        if self._data is None:
            object.__setattr__(self, "_data", json.loads(self.body))
        assert self._data is not None
        return self._data

    def json(self) -> dict[str, Any]:
        """A fresh copy of the snapshot, parsed from the body (the caller may change it)."""
        data: dict[str, Any] = json.loads(self.body)
        return data


class _Subscriber:
    def deliver(self, event: Event | None) -> None:  # None = end of stream
        raise NotImplementedError


class SyncSubscriber(_Subscriber):
    """Thread-side subscriber (tests, tools): events arrive in a :class:`queue.Queue`."""

    def __init__(self) -> None:
        self.queue: queue.Queue[Event | None] = queue.Queue()

    def deliver(self, event: Event | None) -> None:
        self.queue.put_nowait(event)

    def get(self, timeout: float) -> Event | None:
        return self.queue.get(timeout=timeout)


class AsyncSubscriber(_Subscriber):
    """Event-loop-side subscriber (one per SSE connection)."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.queue: asyncio.Queue[Event | None] = asyncio.Queue()

    def deliver(self, event: Event | None) -> None:
        with contextlib.suppress(RuntimeError):  # loop closed: the connection is gone
            self.loop.call_soon_threadsafe(self.queue.put_nowait, event)


class PlanService:
    """Watches one plan folder and keeps an up-to-date snapshot of it."""

    def __init__(
        self,
        folder: str | os.PathLike[str],
        build_snapshot: BuildSnapshot = default_build_snapshot,
        *,
        quiet_ms: int = 200,
        max_group_ms: int = 1600,
        force_polling: bool | None = None,
        watch: bool = True,
    ) -> None:
        self.folder = Path(folder).resolve()
        if not self.folder.is_dir():
            raise NotADirectoryError(f"not a folder: {self.folder}")
        self._build_fn = build_snapshot
        self._git: GitLocation | None = find_git(self.folder)
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._started = False
        self._streams_closed = False

        # pending work (guarded by _lock)
        self._pending_files: set[str] = set()
        self._pending_git = False
        self._pending_startup = True

        # published state (guarded by _lock)
        self._event_ids = itertools.count(1)
        self._subscribers: list[_Subscriber] = []
        self._branch: str | None = read_branch(self._git)
        self._building = True  # the startup build is due
        self._building_event: dict[str, Any] = {"reason": "startup", "files": []}
        self._last_error: dict[str, Any] | None = None
        self._current = ServedSnapshot.from_dict(
            placeholder_snapshot(str(self.folder), self._branch), build_number=0
        )
        self._last_saved: tuple[str, float] | None = None
        #: The number of the service's last write (``EditOk.edit_seq``). It starts at the clock's
        #: milliseconds, so numbers keep growing over a restart; one write takes longer than that.
        self._edit_seq = time.time_ns() // 1_000_000
        #: The last ``changed`` event: ``(time, file, author, summary)``.
        self._last_announced: tuple[datetime, str, str, str] | None = None
        #: The last commit seen and when the service first saw it: a commit's time has whole
        #: seconds only, so this tells a commit made just after a change in the same second (#369).
        self._commit_seen: tuple[LastChangeInfo, datetime] | None = None
        #: What the service is writing or has written to each file (digests of the contents),
        #: so the watcher can tell the service's own writes from other changes.
        self._expected: dict[str, set[str]] = {}

        # statistics (tests, diagnostics)
        self.builds_started = 0
        self.builds_failed = 0
        self._active_builds = 0
        self.max_concurrent_builds = 0
        self._id_counter = itertools.count(1)

        self._watcher: FolderWatcher | None = None
        if watch:
            self._watcher = FolderWatcher(
                self.folder,
                self._git,
                self.notify,
                quiet_ms=quiet_ms,
                max_group_ms=max_group_ms,
                force_polling=force_polling,
            )
        self._worker = threading.Thread(target=self._run, name="planner-worker", daemon=True)

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        """Start the watcher and the worker (the worker runs the startup build)."""
        with self._lock:
            if self._started:
                return
            self._started = True
        if self._watcher is not None:
            self._watcher.start()
        self._worker.start()

    def wait_watching(self, timeout: float = 10.0) -> bool:
        """Block until the file watcher is running (for tests and tools)."""
        return self._watcher is None or self._watcher.ready.wait(timeout)

    def stop(self, timeout: float = 10.0) -> None:
        """Stop watcher and worker and end every event stream. Safe to call twice."""
        self._stop.set()
        with self._wake:
            self._wake.notify_all()
        self.close_streams()
        if self._watcher is not None:
            self._watcher.stop(timeout)
        if self._worker.is_alive():
            self._worker.join(timeout)

    def close_streams(self) -> None:
        """End every event stream (and refuse new ones); used at shutdown."""
        with self._lock:
            self._streams_closed = True
            subs, self._subscribers = self._subscribers, []
        for sub in subs:
            sub.deliver(None)

    @property
    def threads_alive(self) -> bool:
        watcher = self._watcher is not None and self._watcher.alive
        return watcher or self._worker.is_alive()

    # ------------------------------------------------------------------ reading state

    @property
    def current(self) -> ServedSnapshot:
        return self._current  # replaced atomically; never mutated

    @property
    def building(self) -> bool:
        with self._lock:
            return self._building

    @property
    def last_error(self) -> dict[str, Any] | None:
        with self._lock:
            return self._last_error

    @property
    def branch(self) -> str | None:
        with self._lock:
            return self._branch

    # ------------------------------------------------------------------ events

    def _publish(self, name: str, data: dict[str, Any]) -> None:
        """Deliver an event to every subscriber. Caller holds ``_lock``."""
        event = Event(next(self._event_ids), name, data)
        for sub in self._subscribers:
            sub.deliver(event)

    def _status_events(self) -> list[Event]:
        """What a newly connected client is told. Caller holds ``_lock``."""
        out: list[Event] = []
        if self._building:
            out.append(Event(next(self._event_ids), "recalculating", dict(self._building_event)))
        else:
            cur = self._current
            out.append(
                Event(
                    next(self._event_ids),
                    "ready",
                    {"snapshot_id": cur.snapshot_id, "state": cur.state},
                )
            )
            if self._last_error is not None:
                out.append(Event(next(self._event_ids), "error", dict(self._last_error)))
        return out

    def _subscribe(self, sub: _Subscriber) -> None:
        with self._lock:
            if self._streams_closed:
                sub.deliver(None)
                return
            for event in self._status_events():
                sub.deliver(event)
            self._subscribers.append(sub)

    def subscribe(self) -> SyncSubscriber:
        sub = SyncSubscriber()
        self._subscribe(sub)
        return sub

    def subscribe_async(self, loop: asyncio.AbstractEventLoop) -> AsyncSubscriber:
        sub = AsyncSubscriber(loop)
        self._subscribe(sub)
        return sub

    def unsubscribe(self, sub: _Subscriber) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    # ------------------------------------------------------------------ changes

    def notify(self, batch: ChangeBatch) -> None:
        """Record a grouped change seen in the folder; the worker builds as soon as it is free.

        Files whose content is what the service itself wrote are left out (they were announced
        and built by :meth:`announce_write`); a change of a plan file by anyone else is announced
        as ``changed`` with author ``file`` first.
        """
        if not batch:
            return
        foreign = {rel for rel in batch.files if not self._is_own_write(rel)}
        if not foreign and not batch.git:
            return
        newest: tuple[str, float] | None = None
        for rel in foreign:
            try:
                mtime = (self.folder / rel).stat().st_mtime
            except OSError:
                continue  # deleted
            if newest is None or mtime > newest[1]:
                newest = (rel, mtime)
        changed = sorted(rel for rel in foreign if is_plan_file(rel))
        with self._wake:
            if changed:
                summary = describe_files(changed)
                self._publish_changed(AUTHOR_FILE, [], summary, changed)
            self._pending_files |= foreign
            self._pending_git = self._pending_git or batch.git
            last = self._last_saved
            if newest is not None and (last is None or newest[1] >= last[1]):
                self._last_saved = newest
            self._wake.notify_all()

    # ------------------------------------------------------------------ the service's writes

    @staticmethod
    def _digest(data: bytes) -> str:
        return hashlib.sha1(data, usedforsecurity=False).hexdigest()

    def expect_write(self, rel: str, data: bytes) -> None:
        """The service is about to write ``data`` to ``rel`` (relative to the folder).

        Called by the editor before each file it writes (and puts back), so that the watcher,
        whenever it reports the file, knows the content as the service's own.
        """
        key = rel.replace("\\", "/")
        with self._lock:
            self._expected.setdefault(key, set()).add(self._digest(data))

    def _is_own_write(self, rel: str) -> bool:
        """Whether ``rel`` now holds what the service wrote (else forget what it wrote)."""
        with self._lock:
            digests = self._expected.get(rel)
        if not digests:
            return False
        try:
            data = (self.folder / rel).read_bytes()
        except OSError:
            data = None
        if data is not None and self._digest(data) in digests:
            return True
        with self._lock:
            self._expected.pop(rel, None)  # changed by someone else since
        return False

    def announce_write(
        self,
        author: str,
        items: Sequence[Mapping[str, Any]],
        summary: str,
        files: Sequence[str],
    ) -> int:
        """Announce a write of the service (``changed`` with its author) and build it.

        The build starts at once; the watcher's later report of the same files is recognised as
        the service's own write and causes no second build.

        Gives the number of the write. The files are written before this is called, so a build
        that starts reading afterwards holds it: ``meta.edit_seq`` of its snapshot is at least
        this number (#400).
        """
        if author not in AUTHORS:
            raise ValueError(f"unknown author {author!r}")
        written = [f.replace("\\", "/") for f in files]
        with self._wake:
            self._publish_changed(author, [dict(i) for i in items], summary, written)
            self._pending_files |= set(written)
            self._edit_seq += 1
            seq = self._edit_seq
            self._wake.notify_all()
        return seq

    def _publish_changed(
        self, author: str, items: list[dict[str, Any]], summary: str, files: list[str]
    ) -> None:
        """Send ``changed`` and remember it for ``meta.last_change``. Caller holds ``_lock``."""
        data = {"author": author, "items": items, "summary": summary, "files": files}
        self._publish("changed", data)
        self._last_announced = (
            datetime.now().astimezone(),
            files[0] if files else "",
            author,
            summary,
        )

    def wait_built(self, timeout: float = 30.0) -> bool:
        """Block until every change seen or written so far is built (or the service stops).

        True when the current snapshot includes them; False on timeout or stop.
        """
        deadline = time.monotonic() + timeout

        def done() -> bool:
            return self._stop.is_set() or not (
                self._building or self._pending_startup or self._pending_files or self._pending_git
            )

        with self._wake:
            while not done():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._wake.wait(remaining)
            return not self._stop.is_set()

    def request_rebuild(self) -> None:
        """Ask for a build without any file change (tools and tests)."""
        self.notify(ChangeBatch(git=True))

    # ------------------------------------------------------------------ worker

    def _run(self) -> None:
        while True:
            with self._wake:
                while not self._stop.is_set() and not (
                    self._pending_startup or self._pending_files or self._pending_git
                ):
                    self._wake.wait()
                if self._stop.is_set():
                    return
                startup = self._pending_startup
                files = sorted(self._pending_files)
                self._pending_startup = False
                self._pending_files = set()
                self._pending_git = False
                # Building from now on: between taking the pending changes and the build itself,
                # wait_built must not see "nothing pending, nothing building" and return early.
                self._building = True
            try:
                self._one_build(startup, files)
            except Exception:  # pragma: no cover - defensive: the worker never dies
                log.exception("unexpected failure in the build worker")
                with self._wake:
                    self._building = False
                    self._wake.notify_all()

    def _one_build(self, startup: bool, files: list[str]) -> None:
        if self._git is None:
            self._git = find_git(self.folder)  # `git init` after start-up
        branch = read_branch(self._git)
        listed = files[:MAX_EVENT_FILES]
        with self._lock:
            if startup:
                reason = "startup"
            elif branch != self._branch:
                self._publish("branch", {"branch": branch, "previous": self._branch})
                reason = "branch_changed"
            else:
                reason = "files_changed"
            self._branch = branch
            self._building = True
            self._building_event = {"reason": reason, "files": listed}
            self._publish("recalculating", dict(self._building_event))

        delay_ms = _build_delay_ms()
        if delay_ms > 0 and self._stop.wait(delay_ms / 1000):
            return

        with self._lock:
            edit_seq = self._edit_seq  # before the files are read: what the build surely holds
        self.builds_started += 1
        self._active_builds += 1
        self.max_concurrent_builds = max(self.max_concurrent_builds, self._active_builds)
        try:
            snapshot = self._build_fn(self.folder)
            served = self._finish(snapshot, branch, edit_seq)
        except Exception as exc:
            self.builds_failed += 1
            detail = traceback.format_exc()
            error = {
                "message": f"The last change could not be calculated: {type(exc).__name__}: {exc}",
                "detail": detail[-4000:],
            }
            log.warning("build failed: %s", error["message"])
            with self._wake:
                self._building = False
                self._last_error = error
                self._publish("error", dict(error))
                self._wake.notify_all()
            return
        finally:
            self._active_builds -= 1

        with self._wake:
            self._current = served
            self._building = False
            self._last_error = None
            self._publish("ready", {"snapshot_id": served.snapshot_id, "state": served.state})
            self._wake.notify_all()

    def _finish(
        self, snapshot: dict[str, Any], branch: str | None, edit_seq: int
    ) -> ServedSnapshot:
        """Fill the service-owned ``meta`` fields and serialise."""
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("meta"), dict):
            raise TypeError("build_snapshot must return a snapshot dict with a 'meta' object")
        meta = snapshot["meta"]
        now = datetime.now().astimezone()
        build_no = next(self._id_counter)
        fp = hashlib.sha256(str(meta.get("fingerprint")).encode("utf-8")).hexdigest()[:6]
        meta["snapshot_id"] = f"{now:%Y%m%dT%H%M%S}-{build_no}-{fp}"
        meta.setdefault("generated_at", now.isoformat(timespec="seconds"))
        meta["folder"] = str(self.folder)
        meta["branch"] = branch
        meta["edit_seq"] = edit_seq
        if meta.get("last_change") is None:
            change = self._last_change()
            meta["last_change"] = change.as_dict() if change else None
        meta.setdefault("state", "incomplete")
        return ServedSnapshot.from_dict(snapshot, build_number=build_no)

    def _last_change(self) -> LastChangeInfo | None:
        """The latest of: the last commit touching the folder, the last save seen, and the last
        change announced (which carries ``by`` and ``summary``)."""
        commit = last_commit(self.folder) if self._git is not None else None
        with self._lock:
            saved = self._last_saved
            announced = self._last_announced
        candidates: list[tuple[datetime, int, LastChangeInfo]] = []
        announced_at = announced[0] if announced is not None else None
        if commit is not None:
            with self._lock:
                if self._commit_seen is None or self._commit_seen[0] != commit:
                    self._commit_seen = (commit, datetime.now().astimezone())
                first_seen = self._commit_seen[1]
            # Seen only after the last announced change: it was made after it, even when both
            # fall in the same second.
            after = announced_at is not None and first_seen > announced_at
            candidates.append((datetime.fromisoformat(commit.time), 3 if after else 1, commit))
        if saved is not None:
            when = datetime.fromtimestamp(saved[1]).astimezone()
            info = LastChangeInfo(saved[0], when.isoformat(timespec="seconds"), None)
            candidates.append((when, 0, info))
        if announced is not None:
            when, file, by, summary = announced
            info = LastChangeInfo(file, when.isoformat(timespec="seconds"), None, by, summary)
            candidates.append((when, 2, info))
        if not candidates:
            return None
        # The newest wins; at the same second a commit first seen after the announced change,
        # then the announced change (it says the most), then the commit (as before M09).
        return max(candidates, key=lambda c: (c[0].replace(microsecond=0), c[1]))[2]


def _build_delay_ms() -> int:
    raw = os.environ.get(BUILD_DELAY_ENV, "").strip()
    try:
        return max(0, int(raw)) if raw else 0
    except ValueError:
        return 0
