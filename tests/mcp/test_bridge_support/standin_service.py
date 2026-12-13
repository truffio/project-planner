"""Stand-in for the planner service, for the ``planner mcp`` bridge tests (M10).

It does what the bridge needs of ``planner view FOLDER --no-browser`` once M09 has built the
MCP endpoint into it: serve M02's transport (``create_mcp_endpoint``) at ``/mcp`` with a token,
and write ``FOLDER/.planner/service.json`` once it listens (removed again on a clean stop if it
is still its own). No viewer and no plan is loaded, so it starts in well under a second; its
``plan_overview`` answers with a fixed snapshot whose project name carries the process ID, so a
test can tell which service answered.

    python standin_service.py FOLDER [--no-browser] [--port N]

Test switches (environment): ``STANDIN_FAIL=1`` exits at once with code 3;
``STANDIN_DELAY=<s>`` waits before listening; ``STANDIN_NO_FILE=1`` never writes
``service.json``. Every PID it runs as is appended to ``FOLDER/.planner/standin-pids`` first,
so a test can stop it even when it never wrote ``service.json``.

Not a test module (no tests here), and not imported by the tests: run as a script.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette

from project_planner.mcp.transport import create_mcp_endpoint
from project_planner.service.server import bind_socket


def _console_window() -> int:
    if os.name != "nt":
        return 0
    import ctypes

    return int(ctypes.windll.kernel32.GetConsoleWindow() or 0)  # type: ignore[attr-defined]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)
    folder: Path = args.folder.resolve()
    state = folder / ".planner"
    state.mkdir(exist_ok=True)
    with open(state / "standin-pids", "a", encoding="utf-8") as fh:
        fh.write(f"{os.getpid()}\n")
    print(f"stand-in {os.getpid()} for {folder}", flush=True)
    if os.environ.get("STANDIN_FAIL"):
        print("stand-in: failing on purpose", file=sys.stderr, flush=True)
        return 3
    time.sleep(float(os.environ.get("STANDIN_DELAY", "0")))

    token = secrets.token_urlsafe(24)
    snapshot: dict[str, Any] = {
        "meta": {"folder": str(folder), "state": "ready"},
        "project": {"id": "STANDIN", "name": f"Stand-in {os.getpid()}", "settings": {}},
    }
    endpoint = create_mcp_endpoint(lambda: snapshot, token=token)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> Any:
        async with endpoint.run():
            yield

    app = Starlette(routes=[endpoint.route()], lifespan=lifespan)
    sock = bind_socket("127.0.0.1", args.port if args.port else 0)
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=1)
    )
    service_file = state / "service.json"
    record = {
        "pid": os.getpid(),
        "host": "127.0.0.1",
        "port": port,
        "url": f"http://127.0.0.1:{port}/",
        "mcp": f"http://127.0.0.1:{port}/mcp",
        "token": token,
        "folder": str(folder),
        "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "console_window": _console_window(),
    }

    def announce() -> None:
        while not server.started and not server.should_exit:
            time.sleep(0.02)
        if server.started and not os.environ.get("STANDIN_NO_FILE"):
            tmp = service_file.with_name(f"service.json.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(record), encoding="utf-8")
            os.replace(tmp, service_file)
            print(f"MCP {record['mcp']}", flush=True)

    threading.Thread(target=announce, daemon=True).start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
        with contextlib.suppress(OSError, ValueError):
            if json.loads(service_file.read_text(encoding="utf-8")).get("token") == token:
                service_file.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
