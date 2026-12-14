"""``planner mcp``: the stdio bridge between an AI assistant and the planner service (D66, M10).

An assistant such as Claude Code starts ``planner mcp`` as a stdio MCP server in a plan folder
(``claude mcp add planner -- planner mcp``). The bridge

1. **finds the folder's service** through ``<folder>/.planner/service.json``, which the service
   writes when it listens (see :class:`ServiceInfo` for the keys read), and checks that it
   answers: an MCP ``initialize`` with the file's token must come back from the planner;
2. **or starts one in the background** (``planner view <folder> --no-browser``), detached so
   that it outlives the bridge, and waits until it has written a ``service.json`` that answers.
   A ``service.json`` left behind by a crashed service (nothing listens, another program or
   another planner service answers, or it names another folder) is treated as absent. One
   bridge at a time starts a service for a folder (a lock file, ``.planner/bridge.lock``);
3. **relays** every MCP message read from stdin to the service's ``/mcp`` endpoint as one
   ``POST`` with ``Authorization: Bearer <token>``, and writes the answers to stdout, one JSON
   message per line (the service answers ``application/json`` in its stateless mode; an
   ``text/event-stream`` answer is relayed event by event);
4. **stops cleanly** when the assistant closes stdin: it lets the requests still in flight
   finish (a change being written is not cut off), then exits with code 0. The service keeps
   running; it stops by itself after an idle time (M09).

If the service goes away while the assistant is connected (it stopped when idle, or crashed),
the next message finds it again or starts a new one and is sent again; this is safe because the
message is resent only when the first attempt never reached a service (the connection was
refused) or was refused for its token before being read. A request that fails in any other way
is answered with a JSON-RPC error naming the cause, never left without an answer.

Detached start:

* **Windows:** ``CREATE_NO_WINDOW`` (a console without a window: no window opens, and the
  programs the service runs, such as ``git``, inherit it instead of opening their own),
  ``CREATE_NEW_PROCESS_GROUP`` (the assistant's Ctrl+C does not reach it) and
  ``CREATE_BREAKAWAY_FROM_JOB`` (an assistant that runs its servers in a Job Object closed with
  ``KILL_ON_JOB_CLOSE`` does not take the service down with the bridge). If the job forbids
  breaking away, the service is started inside it and a warning says it stops with the bridge.
  Node-based assistants (Claude Code) put their servers in a job with silent breakaway, so the
  service is outside it anyway.
* **Linux and macOS:** a new session (``setsid``): no controlling terminal, its own process
  group, so neither a hang-up nor a signal to the bridge's group reaches it.
* stdin is ``/dev/null``, stdout and stderr go to ``.planner/service.log``; no other handle of
  the bridge is inherited (``close_fds``), so the assistant's pipes close when the bridge exits.

The bridge does not import the MCP SDK: it relays bytes, so it starts quickly and works with
every protocol era the service accepts. ``PLANNER_MCP_SERVICE_COMMAND`` (a JSON list) replaces
the start command ``[python, -m, project_planner, view]``; tests use it to start a stand-in.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit

from .. import __version__

__all__ = [
    "LOCK_FILE",
    "LOG_FILE",
    "SERVER_NAME",
    "SERVICE_COMMAND_ENV",
    "SERVICE_FILE",
    "STATE_DIR",
    "BridgeError",
    "Relay",
    "ServiceInfo",
    "ensure_service",
    "find_service",
    "probe",
    "read_service_info",
    "run",
    "service_command",
    "start_service",
]

#: The folder's runtime state (not plan data): ``service.json`` (written by the service), the
#: start lock and the service's log (written by the bridge).
STATE_DIR = ".planner"
SERVICE_FILE = "service.json"
LOCK_FILE = "bridge.lock"
LOG_FILE = "service.log"

#: Tests only: a JSON list that replaces ``[python, -m, project_planner, view]``.
SERVICE_COMMAND_ENV = "PLANNER_MCP_SERVICE_COMMAND"

#: The MCP server's name (``serverInfo.name``); equal to :data:`.transport.SERVER_NAME`, which
#: is not imported because that would load the MCP SDK (checked by the tests).
SERVER_NAME = "project-planner"

DEFAULT_START_TIMEOUT = 30.0
PROBE_TIMEOUT = 5.0
CONNECT_TIMEOUT = 5.0
#: Longest wait for one answer (a large change and its recalculation included).
ANSWER_TIMEOUT = 600.0
#: Longest wait, after stdin closes, for the requests still in flight.
DRAIN_TIMEOUT = 30.0
_LOG_LIMIT = 1 << 20  # service.log is set aside as service.log.1 beyond this size

_PROBE_VERSION = "2025-06-18"  # an initialize-handshake version every SDK 2.x server accepts
_INTERNAL_ERROR = -32603
_PARSE_ERROR = -32700

# Windows process creation flags (subprocess has them only on Windows).
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_CREATE_NO_WINDOW = 0x08000000


class BridgeError(Exception):
    """The service could not be found or started; the message says why, in plain words."""


def _log(message: str) -> None:
    """One line on stderr (assistants show it in their MCP server log)."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stderr.write(f"planner mcp: {message}\n")
        sys.stderr.flush()


# ------------------------------------------------------------------------- service discovery


def _same_folder(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> bool:
    def norm(p: str | os.PathLike[str]) -> str:
        return os.path.normcase(os.path.realpath(os.fspath(p)))

    return norm(a) == norm(b)


@dataclass(frozen=True)
class ServiceInfo:
    """What the bridge reads from ``.planner/service.json``.

    Keys read (any other key is ignored): ``token`` (required, the Bearer token of ``/mcp``);
    the endpoint as ``mcp`` (its full URL) or ``url`` (the viewer's URL; ``mcp`` is added) or
    ``port`` (with ``host``, default ``127.0.0.1``); ``pid`` and ``folder`` (optional: a file
    that names another folder, e.g. one copied with its plan, is not this folder's service).
    """

    mcp_url: str
    token: str
    pid: int | None = None
    folder: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def from_json(cls, data: Any) -> ServiceInfo | None:
        if not isinstance(data, dict):
            return None
        token = data.get("token")
        if not isinstance(token, str) or not token:
            return None
        mcp_url = data.get("mcp")
        if not isinstance(mcp_url, str) or not mcp_url:
            url = data.get("url")
            port = data.get("port")
            if isinstance(url, str) and url:
                mcp_url = url.rstrip("/") + "/mcp"
            elif isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
                given = data.get("host")
                host = given if isinstance(given, str) and given else "127.0.0.1"
                host = f"[{host}]" if ":" in host and not host.startswith("[") else host
                mcp_url = f"http://{host}:{port}/mcp"
            else:
                return None
        parts = urlsplit(mcp_url)
        if parts.scheme != "http" or not parts.hostname:
            return None
        pid = data.get("pid")
        folder = data.get("folder")
        return cls(
            mcp_url=mcp_url,
            token=token,
            pid=pid if isinstance(pid, int) and not isinstance(pid, bool) else None,
            folder=folder if isinstance(folder, str) and folder else None,
            raw=data,
        )


def service_file(folder: Path) -> Path:
    return folder / STATE_DIR / SERVICE_FILE


def read_service_info(folder: Path) -> ServiceInfo | None:
    """The folder's ``service.json``, or ``None`` if it is missing, unreadable or incomplete."""
    try:
        data = json.loads(service_file(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return ServiceInfo.from_json(data)


def _connection(url: str, timeout: float) -> tuple[http.client.HTTPConnection, str]:
    parts = urlsplit(url)
    conn = http.client.HTTPConnection(parts.hostname or "127.0.0.1", parts.port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return conn, path


def _headers(token: str, session_id: str | None = None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    return headers


def _sse_messages(response: http.client.HTTPResponse) -> Iterator[Any]:
    """The JSON messages of a ``text/event-stream`` answer, event by event."""
    data: list[str] = []
    while True:
        raw = response.readline()
        if not raw:
            break
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if line == "":
            if data:
                text = "\n".join(data)
                data = []
                with contextlib.suppress(ValueError):
                    yield json.loads(text)
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        if name == "data":
            data.append(value[1:] if value.startswith(" ") else value)
    if data:
        with contextlib.suppress(ValueError):
            yield json.loads("\n".join(data))


def _answers(response: http.client.HTTPResponse) -> Iterator[Any]:
    """The JSON-RPC messages of an answer to a ``POST``: one JSON body or a stream of events."""
    kind = (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
    if kind == "text/event-stream":
        yield from _sse_messages(response)
        return
    body = response.read()
    if not body.strip():
        return
    try:
        yield json.loads(body)
    except ValueError:
        return


def probe(info: ServiceInfo, timeout: float = PROBE_TIMEOUT) -> bool:
    """Whether a planner service answers at ``info`` with ``info``'s token.

    Sends an MCP ``initialize`` (no session is kept in the service's stateless mode) and checks
    that ``serverInfo.name`` is the planner's. False for no listener, a timeout, another program,
    or a planner service with another token (403).
    """
    body = {
        "jsonrpc": "2.0",
        "id": "planner-mcp-probe",
        "method": "initialize",
        "params": {
            "protocolVersion": _PROBE_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "planner-mcp-bridge", "version": __version__},
        },
    }
    conn, path = _connection(info.mcp_url, timeout)
    try:
        conn.request("POST", path, json.dumps(body).encode("utf-8"), _headers(info.token))
        response = conn.getresponse()
        if response.status != 200:
            response.read()
            return False
        for message in _answers(response):
            if isinstance(message, dict) and message.get("id") == "planner-mcp-probe":
                server = (message.get("result") or {}).get("serverInfo") or {}
                return bool(server.get("name") == SERVER_NAME)
        return False
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return False
    finally:
        conn.close()


def find_service(folder: Path, timeout: float = PROBE_TIMEOUT) -> ServiceInfo | None:
    """The folder's running service, or ``None`` (no file, a stale one, or another folder's)."""
    info = read_service_info(folder)
    if info is None:
        return None
    if info.folder is not None and not _same_folder(info.folder, folder):
        return None
    return info if probe(info, timeout) else None


# ------------------------------------------------------------------------- background start


def _state_dir(folder: Path) -> Path:
    state = folder / STATE_DIR
    state.mkdir(exist_ok=True)
    ignore = state / ".gitignore"
    if not ignore.exists():  # runtime state with a token: never committed with the plan
        with contextlib.suppress(OSError):
            ignore.write_text("# Written by the planner: runtime state, not plan data.\n*\n")
    return state


if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def _start_lock(folder: Path, timeout: float) -> Iterator[None]:
    """Hold ``.planner/bridge.lock``: one bridge at a time looks for or starts the service.

    An OS file lock, released by the OS if the bridge dies; the file itself is never removed.
    """
    path = _state_dir(folder) / LOCK_FILE
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(fd)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise BridgeError(
                        f"another 'planner mcp' kept {path} locked for {timeout:.0f} s"
                    ) from exc
                time.sleep(0.1)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                _unlock(fd)
    finally:
        os.close(fd)


def service_command(folder: Path, port: int | None = None) -> list[str]:
    """The command that starts the folder's service: ``planner view FOLDER --no-browser``."""
    override = os.environ.get(SERVICE_COMMAND_ENV)
    if override:
        prefix = json.loads(override)
        if not isinstance(prefix, list) or not all(isinstance(p, str) for p in prefix):
            raise BridgeError(f"{SERVICE_COMMAND_ENV} must be a JSON list of strings")
    else:
        prefix = [sys.executable, "-m", "project_planner", "view"]
    command = [*prefix, str(folder), "--no-browser"]
    if port is not None:
        command += ["--port", str(port)]
    return command


#: ``service.idle.IDLE_STOP_ENV`` and ``DEFAULT_IDLE_STOP``, kept here so the bridge does not
#: import the service package (slow); tests/mcp/test_bridge.py checks that they agree.
_IDLE_STOP_ENV = "PLANNER_IDLE_STOP_S"
_IDLE_STOP_S = 1800


def _child_env() -> dict[str, str]:
    """The bridge's environment, with this ``project_planner`` first on the path and the idle
    stop of :mod:`project_planner.service.idle` (``PLANNER_IDLE_STOP_S``) set.

    The service is started from another working folder, so a relative ``PYTHONPATH`` (or a
    checkout run with ``PYTHONPATH=src``) would not find the package any more.
    """
    env = dict(os.environ)
    package_root = str(Path(__file__).resolve().parents[2])
    paths = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(
        [package_root, *(str(Path(p).resolve()) for p in paths if p != package_root)]
    )
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env["PYTHONUNBUFFERED"] = "1"
    # A service started in the background stops by itself once no viewer or assistant uses it
    # (M09 idle stop); an environment that already says otherwise is kept.
    env.setdefault(_IDLE_STOP_ENV, str(_IDLE_STOP_S))
    return env


def _open_log(state: Path) -> IO[bytes]:
    log_path = state / LOG_FILE
    with contextlib.suppress(OSError):
        if log_path.stat().st_size > _LOG_LIMIT:
            os.replace(log_path, state / (LOG_FILE + ".1"))
    log = open(log_path, "ab")  # noqa: SIM115 - handed to the child, closed by the caller
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    log.write(f"--- {stamp} started by planner mcp (pid {os.getpid()})\n".encode())
    log.flush()
    return log


def start_service(
    folder: Path, *, port: int | None = None, command: list[str] | None = None
) -> subprocess.Popen[bytes]:
    """Start the folder's service detached from the bridge (see the module notes).

    Returns the started process (on Windows with a virtual environment, the launcher of the
    real Python; the service's own PID is the one in ``service.json``).
    """
    state = _state_dir(folder)
    argv = command if command is not None else service_command(folder, port)
    log = _open_log(state)
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": log,
        "stderr": subprocess.STDOUT,
        "close_fds": True,
        "cwd": str(Path.home()),  # not the plan folder: a working folder cannot be renamed
        "env": _child_env(),
    }
    try:
        if os.name == "nt":
            flags = _CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP
            try:
                return subprocess.Popen(
                    argv, creationflags=flags | _CREATE_BREAKAWAY_FROM_JOB, **kwargs
                )
            except PermissionError:
                # The bridge runs in a Job Object that forbids breaking away.
                _log(
                    "the assistant runs this server in a job the planner service cannot leave; "
                    "the service will stop when this bridge stops"
                )
                return subprocess.Popen(argv, creationflags=flags, **kwargs)
        return subprocess.Popen(argv, start_new_session=True, **kwargs)
    except OSError as exc:
        raise BridgeError(f"cannot start the planner service ({argv[0]}): {exc}") from exc
    finally:
        log.close()  # the child has its own handle


def _log_tail(folder: Path, lines: int = 15) -> str:
    try:
        text = (folder / STATE_DIR / LOG_FILE).read_bytes()[-8000:].decode("utf-8", "replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def _stop(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        proc.wait(10)


def ensure_service(
    folder: Path,
    *,
    start: bool = True,
    port: int | None = None,
    timeout: float = DEFAULT_START_TIMEOUT,
) -> ServiceInfo:
    """The folder's running service, started in the background first if none answers.

    Raises :class:`BridgeError` when there is none and ``start`` is false, when the service
    cannot be started, stops at once, or has not answered within ``timeout`` seconds (then the
    process started is stopped again).
    """
    folder = folder.resolve()
    found = find_service(folder)
    if found is not None:
        return found
    if not start:
        raise BridgeError(f"no planner service is running for {folder}")
    with _start_lock(folder, timeout + 15):
        found = find_service(folder)  # another bridge may have started it meanwhile
        if found is not None:
            return found
        stale = read_service_info(folder)
        proc = start_service(folder, port=port)
        _log(f"started the planner service for {folder} (process {proc.pid})")
        deadline = time.monotonic() + timeout
        while True:
            info = read_service_info(folder)
            if (
                info is not None
                and info != stale
                and (info.folder is None or _same_folder(info.folder, folder))
                and probe(info)
            ):
                return info
            code = proc.poll()
            if code is not None:
                tail = _log_tail(folder)
                raise BridgeError(
                    f"the planner service stopped at once (exit code {code})"
                    + (f"; its log ({STATE_DIR}/{LOG_FILE}) ends with:\n{tail}" if tail else "")
                )
            if time.monotonic() >= deadline:
                _stop(proc)
                raise BridgeError(
                    f"the planner service did not answer within {timeout:.0f} s; stopped it "
                    f"(see {folder / STATE_DIR / LOG_FILE})"
                )
            time.sleep(0.1)


# ------------------------------------------------------------------------------------- relay


def _error(request_id: Any, message: str, code: int = _INTERNAL_ERROR) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _request_ids(message: Any) -> list[Any]:
    """The ids of the requests in ``message`` (one message or a batch) that await an answer."""
    items = message if isinstance(message, list) else [message]
    return [
        item["id"]
        for item in items
        if isinstance(item, dict) and "method" in item and item.get("id") is not None
    ]


class _NotSent(Exception):
    """The message did not reach a service (no connection): safe to send again."""


class _Refused(Exception):
    """The service refused the token before reading the message: safe to send again."""


class Relay:
    """Relays newline-delimited JSON-RPC between ``stdin``/``stdout`` and the service.

    ``locate(failed)`` is called when the service in use (``failed``) does not take a message;
    it returns the service to use now (found again or restarted), or raises
    :class:`BridgeError`.
    """

    def __init__(
        self,
        service: ServiceInfo,
        locate: Callable[[ServiceInfo], ServiceInfo],
        stdin: IO[bytes],
        stdout: IO[bytes],
        *,
        answer_timeout: float = ANSWER_TIMEOUT,
        drain_timeout: float = DRAIN_TIMEOUT,
    ) -> None:
        self.service = service
        self._locate = locate
        self._stdin = stdin
        self._stdout = stdout
        self._answer_timeout = answer_timeout
        self._drain_timeout = drain_timeout
        self._session_id: str | None = None
        self._write_lock = threading.Lock()
        self._locate_lock = threading.Lock()
        self._threads: set[threading.Thread] = set()
        self._threads_lock = threading.Lock()
        self.stdout_closed = False

    # -- output

    def write(self, message: Any) -> None:
        line = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with self._write_lock:
            if self.stdout_closed:
                return
            try:
                self._stdout.write(line + b"\n")
                self._stdout.flush()
            except (OSError, ValueError):
                self.stdout_closed = True  # the assistant has gone; stdin ends soon too

    # -- input

    def run(self) -> None:
        """Relay until stdin closes, then wait (bounded) for the requests in flight."""
        while True:
            line = self._stdin.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError as exc:
                _log(f"ignored a line that is not JSON: {exc}")
                self.write(_error(None, f"Parse error: {exc}", _PARSE_ERROR))
                continue
            thread = threading.Thread(
                target=self._handle, args=(line.strip(), message), daemon=True
            )
            with self._threads_lock:
                self._threads.add(thread)
            thread.start()
        self.drain()

    def drain(self) -> None:
        deadline = time.monotonic() + self._drain_timeout
        while True:
            with self._threads_lock:
                threads = list(self._threads)
            if not threads:
                return
            left = deadline - time.monotonic()
            if left <= 0:
                _log(f"stopped with {len(threads)} request(s) still unanswered")
                return
            threads[0].join(left)

    # -- one message

    def _handle(self, body: bytes, message: Any) -> None:
        try:
            self._send(body, message)
        except Exception as exc:  # noqa: BLE001 - every request gets an answer
            _log(f"relay failure: {exc!r}")
            for request_id in _request_ids(message):
                self.write(_error(request_id, f"The planner bridge failed: {exc}"))
        finally:
            with self._threads_lock:
                self._threads.discard(threading.current_thread())

    def _send(self, body: bytes, message: Any) -> None:
        relocated = False
        while True:
            service = self.service
            try:
                self._post(service, body, message)
                return
            except (_NotSent, _Refused) as exc:
                if relocated:
                    self._fail(message, str(exc))
                    return
                try:
                    self._relocate(service)
                except BridgeError as error:
                    self._fail(message, f"{exc}; {error}")
                    return
                relocated = True

    def _relocate(self, failed: ServiceInfo) -> None:
        with self._locate_lock:
            if self.service is not failed:  # another request found it meanwhile
                return
            self.service = self._locate(failed)
            self._session_id = None
            _log(f"now using the planner service at {self.service.mcp_url}")

    def _fail(self, message: Any, reason: str) -> None:
        ids = _request_ids(message)
        if not ids:
            _log(f"a message could not be delivered: {reason}")
        for request_id in ids:
            self.write(_error(request_id, f"The planner service could not be reached: {reason}"))

    def _post(self, service: ServiceInfo, body: bytes, message: Any) -> None:
        conn, path = _connection(service.mcp_url, CONNECT_TIMEOUT)
        try:
            try:
                conn.connect()
            except OSError as exc:
                raise _NotSent(f"nothing answers at {service.mcp_url} ({exc})") from exc
            assert conn.sock is not None
            conn.sock.settimeout(self._answer_timeout)
            try:
                conn.request("POST", path, body, _headers(service.token, self._session_id))
                response = conn.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                self._fail_after_sending(message, exc)
                return
            if response.status == 403:  # the token or the origin check: nothing was read
                response.read()
                raise _Refused(f"the service at {service.mcp_url} refused the token")
            session = response.getheader("Mcp-Session-Id")
            if session:
                self._session_id = session
            elif response.status == 404 and self._session_id:
                self._session_id = None  # a stateful service lost its session
            self._relay_answer(response, message)
        finally:
            conn.close()

    def _fail_after_sending(self, message: Any, exc: BaseException) -> None:
        for request_id in _request_ids(message):
            self.write(
                _error(
                    request_id,
                    "The planner service stopped answering "
                    f"({exc.__class__.__name__}: {exc}); a change sent may or may not have "
                    "been saved: read the item again before repeating it.",
                )
            )
        if not _request_ids(message):
            _log(f"a message may not have been delivered: {exc!r}")

    def _relay_answer(self, response: http.client.HTTPResponse, message: Any) -> None:
        pending = set(map(_id_key, _request_ids(message)))
        status = response.status
        try:
            for answer in _answers(response):
                items = answer if isinstance(answer, list) else [answer]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    if status >= 400 and item.get("id") is None and len(pending) == 1:
                        # An error before the server read the id: give it the request's id.
                        item = {**item, "id": _request_ids(message)[0]}
                    pending.discard(_id_key(item.get("id")))
                self.write(answer)
        except (OSError, http.client.HTTPException) as exc:
            _log(f"an answer was cut off: {exc!r}")
        for request_id in _request_ids(message):
            if _id_key(request_id) in pending:
                reason = (
                    f"the service answered HTTP {status} {response.reason}"
                    if status >= 400
                    else "the service sent no answer"
                )
                self.write(_error(request_id, f"The planner could not answer: {reason}."))


def _id_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


# ------------------------------------------------------------------------------- the command


def run(
    folder: Path,
    *,
    start: bool = True,
    port: int | None = None,
    start_timeout: float = DEFAULT_START_TIMEOUT,
    stdin: IO[bytes] | None = None,
    stdout: IO[bytes] | None = None,
) -> int:
    """``planner mcp``: find or start the service, relay until stdin closes. Exit code."""
    if not folder.is_dir():
        _log(f"not a folder: {folder}")
        return 2
    folder = folder.resolve()
    if stdin is None or stdout is None:
        if sys.stdin is None or sys.stdout is None:
            _log("needs stdin and stdout (it is started by an AI assistant)")
            return 2
        stdin = stdin or sys.stdin.buffer
        stdout = stdout or sys.stdout.buffer
    try:
        service = ensure_service(folder, start=start, port=port, timeout=start_timeout)
    except BridgeError as exc:
        _log(str(exc))
        return 1
    _log(f"connected to the planner service at {service.mcp_url} for {folder}")

    def locate(failed: ServiceInfo) -> ServiceInfo:
        return ensure_service(folder, start=start, port=port, timeout=start_timeout)

    relay = Relay(service, locate, stdin, stdout)
    try:
        relay.run()
    except KeyboardInterrupt:
        return 0
    return 0
