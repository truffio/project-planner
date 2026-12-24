"""``planner mcp``: the stdio bridge to the planner service, with background start (M10, #332).

The service side is a stand-in (``test_bridge_support/standin_service.py``): M02's transport at
``/mcp`` with a token, writing ``.planner/service.json`` as M09's service will. The bridge is
told to start it through ``PLANNER_MCP_SERVICE_COMMAND``. Covered: start when none runs, reuse,
stale ``service.json`` (crashed service, another service at the port, another folder's file,
garbage), the relay round trip with the SDK's own stdio client (both protocol eras), clean exit,
a service that goes away mid-session, start failures, two bridges at once, and that the started
service survives the bridge: on Windows also inside the Job Objects assistants run their
servers in, with no console window.

Every process a test starts (bridges and the services they start) is stopped by PID in the
``procs`` fixture's finalizer, also when the test fails; it checks they are gone.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters

from project_planner.mcp import bridge
from project_planner.mcp.bridge import ServiceInfo, read_service_info

REPO = Path(__file__).resolve().parents[2]
STANDIN = Path(__file__).resolve().parent / "test_bridge_support" / "standin_service.py"
FIXTURE = REPO / "tests" / "fixtures" / "plans" / "renovation"
WINDOWS = sys.platform == "win32"

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def overview_call(request_id: int) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {"name": "plan_overview", "arguments": {}},
    }


# ============================================================================ processes


def pid_alive(pid: int) -> bool:
    if WINDOWS:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return bool(kernel32.WaitForSingleObject(handle, 0) == 0x102)  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A zombie has ended, but only once every thread has: the main thread of a process with
    # threads can be a zombie while the others still exit and its sockets are still open
    # (#369: a request then reached the dying service and was reset).
    with contextlib.suppress(OSError):
        threads = list(Path(f"/proc/{pid}/task").iterdir()) or [Path(f"/proc/{pid}")]
        states = []
        for thread in threads:
            with contextlib.suppress(OSError):
                states.append((thread / "stat").read_text().rsplit(")", 1)[1].split()[0])
        return any(state != "Z" for state in states)
    return True


def kill_pid(pid: int) -> None:
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM if WINDOWS else signal.SIGKILL)  # TerminateProcess on Windows


def wait_for(condition: Callable[[], Any], timeout: float, what: str) -> Any:
    deadline = time.monotonic() + timeout
    while True:
        value = condition()
        if value:
            return value
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.05)


def env_for_bridge(**extra: str) -> dict[str, str]:
    path = os.environ.get("PYTHONPATH", "")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(p for p in (str(REPO / "src"), path) if p),
        bridge.SERVICE_COMMAND_ENV: json.dumps([sys.executable, str(STANDIN)]),
        "PYTHONUNBUFFERED": "1",
    }
    for key in ("STANDIN_FAIL", "STANDIN_DELAY", "STANDIN_NO_FILE"):
        env.pop(key, None)
    env.update(extra)
    return env


def bridge_argv(folder: Path, *extra: str, python: str = sys.executable) -> list[str]:
    return [python, "-m", "project_planner", "mcp", str(folder), "--port", "0", *extra]


class RawBridge:
    """A ``planner mcp`` process driven with raw JSON lines, as an assistant does."""

    def __init__(
        self,
        folder: Path,
        *extra: str,
        env: dict[str, str] | None = None,
        python: str = sys.executable,
        **kw: Any,
    ):
        self.proc = subprocess.Popen(
            bridge_argv(folder, *extra, python=python),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env or env_for_bridge(),
            **kw,
        )
        self.lines: queue.Queue[bytes] = queue.Queue()
        self.stderr: list[str] = []
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def _read_out(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)

    def _read_err(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr.append(line.decode("utf-8", "replace"))

    @property
    def pid(self) -> int:
        return self.proc.pid

    def send(self, message: Any) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def receive(self, timeout: float = 30.0) -> Any:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError(f"no answer; stderr: {''.join(self.stderr)}") from None
        assert line.endswith(b"\n") and b"\n" not in line[:-1]  # one message per line
        return json.loads(line)

    def ask(self, message: dict[str, Any], timeout: float = 30.0) -> Any:
        self.send(message)
        return self.receive(timeout)

    def handshake(self) -> dict[str, Any]:
        answer = self.ask(INITIALIZE)
        self.send(INITIALIZED)
        assert answer["id"] == 1 and answer["result"]["serverInfo"]["name"] == "project-planner"
        return dict(answer)

    def overview(self, request_id: int = 2) -> dict[str, Any]:
        answer = self.ask(overview_call(request_id))
        assert answer["id"] == request_id, answer
        # the whole answer and the bridge's log when it is an error (#369)
        assert "result" in answer, (answer, "".join(self.stderr))
        assert answer["result"]["isError"] is False, answer
        return dict(answer["result"]["structuredContent"])

    def close(self, timeout: float = 15.0) -> int:
        """Close stdin as an assistant does when it ends; the bridge's exit code."""
        assert self.proc.stdin is not None
        with contextlib.suppress(OSError):
            self.proc.stdin.close()
        return self.proc.wait(timeout)

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.proc.wait(10)
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            with contextlib.suppress(OSError):
                if stream is not None:
                    stream.close()


def standin_pid(answer: dict[str, Any]) -> int:
    """The PID of the stand-in that answered plan_overview (its project name carries it)."""
    name = answer["project"]["name"]
    assert name.startswith("Stand-in "), name
    return int(name.split()[1])


def service_pid(folder: Path) -> int:
    info = read_service_info(folder)
    assert info is not None and info.pid is not None
    return info.pid


class Procs:
    """Every process of a test, stopped by PID at the end (also when the test failed)."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.folders: list[Path] = []
        self.bridges: list[RawBridge] = []
        self.popens: list[subprocess.Popen[bytes]] = []

    def folder(self, name: str = "plan", *, plan: bool = False) -> Path:
        folder = self.root / name
        if plan:
            shutil.copytree(FIXTURE, folder)
        else:
            folder.mkdir()
        self.folders.append(folder)
        return folder

    def bridge(self, folder: Path, *extra: str, **kw: Any) -> RawBridge:
        raw = RawBridge(folder, *extra, **kw)
        self.bridges.append(raw)
        return raw

    def standin(self, folder: Path) -> int:
        """Start a stand-in service for ``folder`` directly (as the owner's ``planner view``)."""
        proc = subprocess.Popen(
            [sys.executable, str(STANDIN), str(folder), "--port", "0"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env_for_bridge(),
        )
        self.popens.append(proc)
        before = read_service_info(folder)
        info = wait_for(
            lambda: (i := read_service_info(folder)) is not None and i != before and i,
            30,
            "the stand-in's service.json",
        )
        assert bridge.probe(info)
        assert info.pid is not None
        return info.pid

    def service_pids(self) -> set[int]:
        pids: set[int] = set()
        for folder in self.folders:
            with contextlib.suppress(OSError):
                text = (folder / ".planner" / "standin-pids").read_text(encoding="utf-8")
                pids.update(int(line) for line in text.split())
            info = read_service_info(folder)
            if info is not None and info.pid is not None:
                pids.add(info.pid)
        return pids

    def cleanup(self) -> None:
        for raw in self.bridges:
            raw.stop()
        for proc in self.popens:
            if proc.poll() is None:
                proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(10)
        pids = self.service_pids()
        for pid in pids:
            kill_pid(pid)
        for pid in pids:
            wait_for(lambda pid=pid: not pid_alive(pid), 15, f"process {pid} to end")  # type: ignore[misc]


@pytest.fixture
def procs(tmp_path: Path) -> Iterator[Procs]:
    tracked = Procs(tmp_path)
    try:
        yield tracked
    finally:
        tracked.cleanup()


# ============================================================================ unit tests


def test_server_name_is_the_transports() -> None:
    from project_planner.mcp.transport import SERVER_NAME

    assert bridge.SERVER_NAME == SERVER_NAME


def test_the_bridge_does_not_load_the_mcp_sdk() -> None:
    code = (
        "import sys; import project_planner.cli, project_planner.mcp.bridge; "
        "print(any(m == 'mcp' or m.startswith('mcp.') for m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env_for_bridge()
    )
    assert out.stdout.strip() == "False", out.stderr


@pytest.mark.parametrize(
    ("data", "url"),
    [
        ({"token": "t", "mcp": "http://127.0.0.1:5000/mcp"}, "http://127.0.0.1:5000/mcp"),
        ({"token": "t", "url": "http://127.0.0.1:5000/"}, "http://127.0.0.1:5000/mcp"),
        ({"token": "t", "url": "http://localhost:5000"}, "http://localhost:5000/mcp"),
        ({"token": "t", "port": 5000}, "http://127.0.0.1:5000/mcp"),
        ({"token": "t", "port": 5000, "host": "::1"}, "http://[::1]:5000/mcp"),
        ({"token": "t"}, None),
        ({"port": 5000}, None),
        ({"token": "", "port": 5000}, None),
        ({"token": "t", "port": True}, None),
        ({"token": "t", "port": 70000}, None),
        ({"token": "t", "mcp": "https://example.org/mcp"}, None),
        (["token"], None),
    ],
)
def test_service_json_keys(data: Any, url: str | None) -> None:
    info = ServiceInfo.from_json(data)
    assert (info.mcp_url if info else None) == url


def test_service_json_missing_or_unreadable(tmp_path: Path) -> None:
    assert read_service_info(tmp_path) is None
    (tmp_path / ".planner").mkdir()
    (tmp_path / ".planner" / "service.json").write_text("{not json", encoding="utf-8")
    assert read_service_info(tmp_path) is None
    (tmp_path / ".planner" / "service.json").write_text(
        json.dumps({"token": "t", "port": 5, "pid": 7, "folder": str(tmp_path)}), encoding="utf-8"
    )
    info = read_service_info(tmp_path)
    assert info is not None and info.pid == 7 and info.folder == str(tmp_path)


def test_probe_is_false_when_nothing_listens() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert not bridge.probe(ServiceInfo(f"http://127.0.0.1:{port}/mcp", "t"), timeout=2)


def test_service_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(bridge.SERVICE_COMMAND_ENV, raising=False)
    assert bridge.service_command(tmp_path) == [
        sys.executable,
        "-m",
        "project_planner",
        "view",
        str(tmp_path),
        "--no-browser",
    ]
    assert bridge.service_command(tmp_path, 0)[-2:] == ["--port", "0"]


# ============================================================================ start and reuse


def test_starts_a_service_when_none_runs(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    answer = raw.overview()
    pid = service_pid(folder)
    assert standin_pid(answer) == pid
    assert pid_alive(pid)
    assert answer["project"]["folder"] == str(folder.resolve())
    state = folder / ".planner"
    assert (state / ".gitignore").read_text().splitlines()[-1] == "*"  # the token stays local
    assert "stand-in" in (state / "service.log").read_text(encoding="utf-8")
    if WINDOWS:  # started with CREATE_NO_WINDOW: a console, but no window
        info = read_service_info(folder)
        assert info is not None and info.raw["console_window"] == 0
    assert raw.close() == 0
    assert pid_alive(pid), "the service stopped with the bridge"


def test_reuses_a_running_service(procs: Procs) -> None:
    folder = procs.folder()
    running = procs.standin(folder)
    raw = procs.bridge(folder)
    raw.handshake()
    assert standin_pid(raw.overview()) == running
    assert raw.close() == 0
    assert procs.service_pids() == {running}  # no second service was started
    assert "started the planner service" not in "".join(raw.stderr)


def test_reuses_the_service_it_started_before(procs: Procs) -> None:
    folder = procs.folder()
    first = procs.bridge(folder)
    first.handshake()
    pid = standin_pid(first.overview())
    assert first.close() == 0
    second = procs.bridge(folder)
    second.handshake()
    assert standin_pid(second.overview()) == pid
    assert second.close() == 0
    assert procs.service_pids() == {pid}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.parametrize("stale", ["crashed", "another-token", "another-folder", "garbage"])
def test_stale_service_json_is_replaced(procs: Procs, stale: str) -> None:
    """A service.json that leads to no service of this folder is not used: a new one starts."""
    folder = procs.folder()
    other: int | None = None
    state = folder / ".planner"
    state.mkdir()
    record: dict[str, Any] | str
    if stale == "crashed":  # the service was killed: its file stays, nothing listens
        crashed = procs.standin(folder)
        kill_pid(crashed)
        wait_for(lambda: not pid_alive(crashed), 15, "the crash")
        record = json.loads((state / "service.json").read_text(encoding="utf-8"))
        assert not pid_alive(record["pid"])
    elif stale == "another-token":  # another planner service now has the port
        neighbour = procs.folder("neighbour")
        other = procs.standin(neighbour)
        info = read_service_info(neighbour)
        assert info is not None
        record = {**info.raw, "token": "an-old-token", "folder": str(folder.resolve())}
    elif stale == "another-folder":  # copied with the plan from a folder whose service runs
        neighbour = procs.folder("neighbour")
        other = procs.standin(neighbour)
        record = (neighbour / ".planner" / "service.json").read_text(encoding="utf-8")
    else:
        record = '{"token": "t", "port": '
    if not isinstance(record, str):
        record = json.dumps(record)
    (state / "service.json").write_text(record, encoding="utf-8")

    raw = procs.bridge(folder)
    raw.handshake()
    pid = standin_pid(raw.overview())
    assert pid == service_pid(folder) and pid != other
    info = read_service_info(folder)
    assert info is not None and info.folder == str(folder.resolve())
    assert raw.close() == 0
    if other is not None:
        assert pid_alive(other), "the other folder's service was disturbed"


def test_two_bridges_at_once_start_one_service(procs: Procs) -> None:
    folder = procs.folder()
    env = env_for_bridge(STANDIN_DELAY="1")
    first = procs.bridge(folder, env=env)
    second = procs.bridge(folder, env=env)
    for raw in (first, second):
        raw.handshake()
    assert standin_pid(first.overview()) == standin_pid(second.overview())
    assert len(procs.service_pids()) == 1
    assert first.close() == 0 and second.close() == 0


# ============================================================================ the relay


async def _sdk_round_trip(folder: Path, mode: str, env: dict[str, str]) -> tuple[Any, ...]:
    params = StdioServerParameters(
        command=sys.executable, args=bridge_argv(folder)[1:], env=env, cwd=str(folder)
    )
    async with Client(params, mode=mode) as client:
        tools = await client.list_tools()
        result = await client.call_tool("plan_overview", {})
        info = client.server_info
        return tools.tools, result, info.name if info else None, client.instructions


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_relay_round_trip_with_the_sdk_stdio_client(procs: Procs, mode: str) -> None:
    """``legacy``: the initialize handshake (today's assistants); ``auto``: the SDK's default,
    the 2026-07-28 per-request envelope after a discovery probe. The bridge relays both."""
    from project_planner.mcp.transport import PLAN_OVERVIEW, SERVER_INSTRUCTIONS

    folder = procs.folder()
    tools, result, name, instructions = anyio.run(_sdk_round_trip, folder, mode, env_for_bridge())
    assert [tool.name for tool in tools] == ["plan_overview"]
    assert tools[0].description == PLAN_OVERVIEW["description"]
    assert name == "project-planner" and instructions == SERVER_INSTRUCTIONS
    assert result.is_error is False
    assert standin_pid(result.structured_content) == service_pid(folder)
    if not WINDOWS:  # Windows: the SDK client's job forbids breaking away (see the job tests)
        assert pid_alive(service_pid(folder)), "the service stopped with the bridge"


def test_concurrent_requests_each_get_their_answer(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    for request_id in range(10, 30):
        raw.send(overview_call(request_id))
    answers = [raw.receive() for _ in range(20)]
    assert sorted(a["id"] for a in answers) == list(range(10, 30))
    assert all(a["result"]["isError"] is False for a in answers)
    assert raw.close() == 0


def test_bad_lines_and_unknown_methods_are_answered(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    assert raw.proc.stdin is not None
    raw.proc.stdin.write(b"this is not json\n\n")
    raw.proc.stdin.flush()
    parse_error = raw.receive()
    assert parse_error["id"] is None and parse_error["error"]["code"] == -32700
    answer = raw.ask({"jsonrpc": "2.0", "id": "x", "method": "no/such/method", "params": {}})
    assert answer["id"] == "x" and "error" in answer
    assert raw.overview(3)["ok"] is True  # still relaying
    assert raw.close() == 0


def test_clean_exit_when_the_assistant_closes_stdin(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    raw.overview()
    pid = service_pid(folder)
    began = time.monotonic()
    assert raw.close() == 0
    assert time.monotonic() - began < 5
    assert raw.lines.empty()
    assert "Traceback" not in "".join(raw.stderr)
    assert pid_alive(pid)


def test_a_request_in_flight_is_answered_before_the_bridge_exits(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    raw.send(overview_call(7))
    assert raw.close() == 0  # stdin closed right after the request
    answer = raw.receive(5)
    assert answer["id"] == 7 and answer["result"]["isError"] is False


def test_a_service_that_went_away_is_started_again(procs: Procs) -> None:
    """The service stopped (idle stop or crash) while the assistant was quiet: the next
    request starts a new one and is answered; the assistant does not notice."""
    folder = procs.folder()
    raw = procs.bridge(folder)
    raw.handshake()
    first = standin_pid(raw.overview())
    kill_pid(first)
    wait_for(lambda: not pid_alive(first), 15, "the service to stop")
    second = standin_pid(raw.overview(5))
    assert second != first and second == service_pid(folder)
    assert raw.close() == 0


def test_a_pending_request_gets_an_error_when_no_service_can_be_reached(procs: Procs) -> None:
    folder = procs.folder()
    running = procs.standin(folder)
    raw = procs.bridge(folder, "--no-start")
    raw.handshake()
    kill_pid(running)
    wait_for(lambda: not pid_alive(running), 15, "the service to stop")
    answer = raw.ask(overview_call(9))
    assert answer["id"] == 9
    assert "could not be reached" in answer["error"]["message"]
    assert raw.proc.poll() is None  # the bridge keeps going
    assert raw.close() == 0


# ============================================================================ failures


def test_no_start_without_a_service_fails_at_once(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder, "--no-start")
    assert raw.proc.wait(15) == 1
    wait_for(lambda: raw.stderr, 5, "the message")
    assert "no planner service is running" in "".join(raw.stderr)
    assert procs.service_pids() == set()


def test_a_service_that_cannot_start_is_reported(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder, env=env_for_bridge(STANDIN_FAIL="1"))
    assert raw.proc.wait(30) == 1
    raw.stop()
    message = "".join(raw.stderr)
    assert "stopped at once (exit code 3)" in message
    assert "failing on purpose" in message  # the end of service.log


def test_a_service_that_never_answers_is_stopped_again(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder, "--start-timeout", "3", env=env_for_bridge(STANDIN_NO_FILE="1"))
    assert raw.proc.wait(30) == 1
    raw.stop()
    assert "did not answer within 3 s" in "".join(raw.stderr)
    started = procs.service_pids()
    assert len(started) == 1
    pid = next(iter(started))
    wait_for(lambda: not pid_alive(pid), 15, "the bridge to stop the service it started")


def test_not_a_folder(tmp_path: Path) -> None:
    out = subprocess.run(
        bridge_argv(tmp_path / "missing"), capture_output=True, text=True, env=env_for_bridge()
    )
    assert out.returncode == 2 and "not a folder" in out.stderr


# ============================================================================ detached start


@pytest.mark.skipif(WINDOWS, reason="process groups and sessions are POSIX")
def test_posix_service_survives_the_bridge_and_its_process_group(procs: Procs) -> None:
    folder = procs.folder()
    raw = procs.bridge(folder, start_new_session=True)
    raw.handshake()
    pid = standin_pid(raw.overview())
    assert os.getsid(pid) == pid  # its own session: no terminal, no shared group
    os.killpg(raw.pid, signal.SIGKILL)  # the assistant kills the bridge's whole group
    raw.proc.wait(10)
    assert pid_alive(pid)


_KILL_ON_JOB_CLOSE = 0x2000
_BREAKAWAY_OK = 0x0800
_SILENT_BREAKAWAY_OK = 0x1000


def _bridge_in_job(
    procs: Procs, folder: Path, limit_flags: int, **kw: Any
) -> tuple[RawBridge, Any]:
    """A bridge started inside a new Job Object closed with KILL_ON_JOB_CLOSE, as assistants
    start their MCP servers (Claude Code through libuv: silent breakaway; the Python SDK's
    stdio client: no breakaway). Started suspended so it is in the job before it runs."""
    import ctypes

    import win32api
    import win32con
    import win32job

    job = win32job.CreateJobObject(None, "")
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    info["BasicLimitInformation"]["LimitFlags"] = limit_flags
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    raw = procs.bridge(folder, creationflags=0x4, **kw)  # CREATE_SUSPENDED
    handle = win32api.OpenProcess(
        win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE | win32con.PROCESS_SUSPEND_RESUME,
        False,
        raw.pid,
    )
    try:
        win32job.AssignProcessToJobObject(job, handle)
        assert ctypes.windll.ntdll.NtResumeProcess(int(handle)) == 0  # type: ignore[attr-defined]
    finally:
        win32api.CloseHandle(handle)
    return raw, job


@pytest.mark.skipif(not WINDOWS, reason="Job Objects are Windows")
@pytest.mark.parametrize(
    "limit",
    [_KILL_ON_JOB_CLOSE | _BREAKAWAY_OK, _KILL_ON_JOB_CLOSE | _BREAKAWAY_OK | _SILENT_BREAKAWAY_OK],
    ids=["breakaway-allowed", "silent-breakaway-like-claude-code"],
)
def test_windows_service_survives_the_bridge_and_its_job(procs: Procs, limit: int) -> None:
    import win32api

    folder = procs.folder()
    raw, job = _bridge_in_job(procs, folder, limit)
    try:
        raw.handshake()
        pid = standin_pid(raw.overview())
        assert raw.close() == 0
    finally:
        win32api.CloseHandle(job)  # kills every process still in the job
    time.sleep(0.5)
    assert pid_alive(pid), "the service was killed with the assistant's job"
    info = read_service_info(folder)
    assert info is not None and info.raw["console_window"] == 0  # no console window
    assert "cannot leave" not in "".join(raw.stderr)
    again = procs.bridge(folder)  # and the next session reuses it
    again.handshake()
    assert standin_pid(again.overview()) == pid
    assert again.close() == 0


def _base_python_env() -> tuple[str, dict[str, str]]:
    """The base interpreter, to run the bridge itself in a job that forbids breaking away.

    A virtual environment's ``python.exe`` on Windows is a launcher whose real Python ends up
    outside such a job; the base interpreter stays in it, as an installed Python's
    ``planner.exe`` would. The bridge needs only the standard library and this package; the
    service it starts still runs with this environment's Python (the launcher, in the job)."""
    python = getattr(sys, "_base_executable", sys.executable)
    return python, env_for_bridge()


@pytest.mark.skipif(not WINDOWS, reason="Job Objects are Windows")
def test_windows_job_without_breakaway_still_relays(procs: Procs) -> None:
    """Inside a job that forbids breaking away (the Python SDK's stdio client), the service
    is started in the job anyway: the bridge works and warns that the service stops with it."""
    import win32api

    folder = procs.folder()
    python, env = _base_python_env()
    raw, job = _bridge_in_job(procs, folder, _KILL_ON_JOB_CLOSE, python=python, env=env)
    try:
        raw.handshake()
        pid = standin_pid(raw.overview())
        assert raw.close() == 0
        assert "will stop when this bridge stops" in "".join(raw.stderr)
    finally:
        win32api.CloseHandle(job)
    wait_for(lambda: not pid_alive(pid), 15, "the job to take the service down")


# ============================================================================ the real service


def _service_writes_service_json() -> bool:
    import project_planner.service as service

    return any(
        "service.json" in path.read_text(encoding="utf-8")
        for path in Path(service.__file__).parent.glob("*.py")
    )


@pytest.mark.skipif(
    not _service_writes_service_json(),
    reason="the planner service does not write .planner/service.json yet (M09, #331)",
)
def test_with_the_real_planner_service(procs: Procs) -> None:
    """Once M09 is merged: ``planner view`` started by the bridge, plan_overview answered."""
    folder = procs.folder(plan=True)
    env = env_for_bridge()
    env.pop(bridge.SERVICE_COMMAND_ENV)
    raw = procs.bridge(folder, env=env)
    try:
        raw.handshake()
        deadline = time.monotonic() + 60
        while (answer := raw.overview())["state"] == "recalculating":
            assert time.monotonic() < deadline, "no snapshot"
            time.sleep(0.2)
        assert answer["project"]["id"] == "RENO"
        assert answer["project"]["name"] == "House renovation"
        pid = service_pid(folder)
        assert raw.close() == 0
        assert pid_alive(pid)
    finally:
        for p in procs.service_pids():
            kill_pid(p)


def test_the_background_service_gets_the_idle_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """M16: a service the bridge starts stops by itself when idle (service.idle)."""
    from project_planner.mcp import bridge
    from project_planner.service.idle import DEFAULT_IDLE_STOP, IDLE_STOP_ENV

    assert bridge._IDLE_STOP_ENV == IDLE_STOP_ENV
    assert bridge._IDLE_STOP_S == DEFAULT_IDLE_STOP
    monkeypatch.delenv(IDLE_STOP_ENV, raising=False)
    assert bridge._child_env()[IDLE_STOP_ENV] == "1800"
    monkeypatch.setenv(IDLE_STOP_ENV, "5")
    assert bridge._child_env()[IDLE_STOP_ENV] == "5"
