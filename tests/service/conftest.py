"""Fixtures for the live-service tests: real Git repositories, running services, SSE clients."""

from __future__ import annotations

import copy
import json
import queue
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from project_planner.service.core import Event, PlanService, SyncSubscriber
from project_planner.service.placeholder import placeholder_snapshot
from project_planner.service.server import PlannerServer, bind_socket, make_server

EVENT_TIMEOUT = 15.0


def git(folder: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=folder, capture_output=True, text=True, check=True, timeout=30
    )
    return proc.stdout


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


@pytest.fixture
def plan_repo(tmp_path: Path) -> Path:
    """A small plan folder in a fresh Git repository on branch ``main`` (one commit)."""
    folder = tmp_path / "plan"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "Test Author")
    git(folder, "config", "user.email", "author@example.invalid")
    git(folder, "config", "core.autocrlf", "false")
    write(folder / "plan.yaml", "project:\n  name: Library renovation\n")
    write(folder / "wbs" / "10-design.yaml", "tasks:\n  - id: D1\n    duration: 3d\n")
    write(folder / "wbs" / "20-construction.yaml", "tasks:\n  - id: C1\n    duration: 5d\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "initial plan")
    return folder


def read_plan_files(folder: Path) -> dict[str, str]:
    """Every ``*.yaml`` file in the folder (no ``.git``), by relative path."""
    out: dict[str, str] = {}
    for path in sorted(folder.rglob("*.yaml")):
        rel = path.relative_to(folder).as_posix()
        if rel.startswith(".git/"):
            continue
        out[rel] = path.read_text(encoding="utf-8")
    return out


def content_snapshot(files: dict[str, Any], folder: Path, state: str = "ready") -> dict[str, Any]:
    """A schema-shaped snapshot whose fingerprint records the file contents it was built from."""
    snap = copy.deepcopy(placeholder_snapshot(str(folder)))
    snap["meta"]["state"] = state
    snap["meta"]["fingerprint"] = json.dumps(files, sort_keys=True)
    return snap


class ContentBuilder:
    """Test builder: parses every YAML file (raises on bad YAML), records concurrency."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls = 0
        self.gate: threading.Event | None = None  # when set, builds wait for it

    def __call__(self, folder: Path) -> dict[str, Any]:
        with self.lock:
            self.active += 1
            self.calls += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.gate is not None:
                self.gate.wait(30)
            files = read_plan_files(folder)
            for text in files.values():
                yaml.safe_load(text)  # a half-written file raises here
            if self.delay:
                time.sleep(self.delay)
            return content_snapshot(files, folder)
        finally:
            with self.lock:
                self.active -= 1


def files_of(snapshot: dict[str, Any]) -> dict[str, str]:
    data: dict[str, str] = json.loads(snapshot["meta"]["fingerprint"])
    return data


def next_event(sub: SyncSubscriber, timeout: float = EVENT_TIMEOUT) -> Event:
    event = sub.get(timeout=timeout)
    assert event is not None, "event stream closed"
    return event


def wait_for(
    sub: SyncSubscriber, name: str, timeout: float = EVENT_TIMEOUT
) -> tuple[Event, list[Event]]:
    """Read events until one named ``name``; return it and every event read (in order)."""
    seen: list[Event] = []
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f"no {name!r} event within {timeout}s; got {seen!r}")
        try:
            event = next_event(sub, remaining)
        except queue.Empty:
            raise AssertionError(f"no {name!r} event within {timeout}s; got {seen!r}") from None
        seen.append(event)
        if event.name == name:
            return event, seen


def drain(sub: SyncSubscriber, quiet: float) -> list[Event]:
    """Collect events until none arrives for ``quiet`` seconds."""
    out: list[Event] = []
    while True:
        try:
            event = sub.get(timeout=quiet)
        except queue.Empty:
            return out
        assert event is not None
        out.append(event)


@pytest.fixture
def start_service() -> Iterator[Callable[..., tuple[PlanService, SyncSubscriber]]]:
    """Factory: start a :class:`PlanService`, wait for the startup build, give a subscriber.

    The subscriber's startup events are consumed. Every service is stopped at teardown.
    """
    services: list[PlanService] = []

    def factory(folder: Path, builder: Any, **kwargs: Any) -> tuple[PlanService, SyncSubscriber]:
        service = PlanService(folder, builder, **kwargs)
        services.append(service)
        sub = service.subscribe()
        service.start()
        assert service.wait_watching(10)
        wait_for(sub, "ready")
        time.sleep(0.3)  # let the watcher settle (Windows reports late events for setup)
        drain(sub, 0.5)
        return service, sub

    yield factory
    for service in services:
        service.stop()
        assert not service.threads_alive


class LiveServer:
    def __init__(self, server: PlannerServer, thread: threading.Thread, url: str) -> None:
        self.server = server
        self.thread = thread
        self.url = url

    @property
    def service(self) -> PlanService:
        project = self.server.workspace.project
        assert project is not None, "no project is open"
        return project.service

    def stop(self, timeout: float = 15.0) -> None:
        self.server.should_exit = True
        self.thread.join(timeout)
        assert not self.thread.is_alive(), "uvicorn did not stop"


@pytest.fixture
def live_server() -> Iterator[Callable[[Any], LiveServer]]:
    """Factory: run an app with uvicorn on a free localhost port in a thread."""
    running: list[LiveServer] = []

    def factory(app: Any) -> LiveServer:
        sock = bind_socket("127.0.0.1", 0)
        port = sock.getsockname()[1]
        server = make_server(app, log_level="warning", graceful_timeout=3)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, name="test-uvicorn", daemon=True
        )
        thread.start()
        deadline = time.monotonic() + 15
        while not server.started:
            assert time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.02)
        live = LiveServer(server, thread, f"http://127.0.0.1:{port}")
        live.sock = sock  # type: ignore[attr-defined]
        running.append(live)
        return live

    yield factory
    for live in running:
        if live.thread.is_alive():
            live.stop()
        live.sock.close()  # type: ignore[attr-defined]
        assert not live.service.threads_alive


class SSEClient:
    """Reads ``/api/events`` in a background thread; parsed messages land in ``events``."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.raw_lines: list[str] = []
        self.closed = threading.Event()
        self.connected = threading.Event()
        self._client = httpx.Client(timeout=httpx.Timeout(30.0, read=None))
        self._thread = threading.Thread(target=self._run, name="test-sse", daemon=True)
        self._thread.start()
        assert self.connected.wait(10), "SSE connection not established"

    def _run(self) -> None:
        current: dict[str, Any] = {}
        try:
            with self._client.stream("GET", self.url) as response:
                self.status = response.status_code
                self.headers = response.headers
                self.connected.set()
                for line in response.iter_lines():
                    self.raw_lines.append(line)
                    if line == "":
                        if current:
                            self.events.put(current)
                        current = {}
                    elif line.startswith(":"):
                        self.events.put({"comment": line[1:].strip()})
                    else:
                        key, _, value = line.partition(":")
                        value = value[1:] if value.startswith(" ") else value
                        current[key] = json.loads(value) if key == "data" else value
        except (httpx.HTTPError, RuntimeError):
            pass
        finally:
            self.connected.set()
            self.closed.set()

    def next(self, name: str | None = None, timeout: float = EVENT_TIMEOUT) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f"no SSE message {name!r} within {timeout}s")
            try:
                msg = self.events.get(timeout=remaining)
            except queue.Empty:
                continue
            if name is None or msg.get("event") == name or (name == "comment" and "comment" in msg):
                return msg

    def close(self) -> None:
        self._client.close()
        self._thread.join(5)
