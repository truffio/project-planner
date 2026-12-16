"""Throwaway spike server (M02): the viewer service of a plan folder with the MCP endpoint at
``/mcp``, as M09 will build it into ``planner view``. For the hands-on check with Claude Code
before M09 and M10 are merged; see ``contract/mcp-tools.md``, "Connecting Claude Code".

    python tests/mcp/spike_server.py PLAN_FOLDER [--port 8799] [--token TOKEN] [--stateful]

Prints one line ``MCP <url> <token>`` once it listens, serves until Ctrl+C (or until the
process is terminated) and stops cleanly. Listens on 127.0.0.1 only.
"""

from __future__ import annotations

import argparse
import secrets
import sys
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.routing import Mount

from project_planner.mcp.transport import create_mcp_endpoint
from project_planner.service.app import create_app
from project_planner.service.server import bind_socket, make_server


def build(folder: Path, token: str, stateless: bool) -> Starlette:
    viewer = create_app(folder)
    workspace = viewer.state.workspace

    def snapshot() -> dict[str, Any] | None:
        project = workspace.project
        return project.service.current.json() if project is not None else None

    endpoint = create_mcp_endpoint(snapshot, token=token, stateless=stateless)

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with viewer.router.lifespan_context(viewer), endpoint.run():
            yield

    app = Starlette(routes=[endpoint.route(), Mount("/", app=viewer)], lifespan=lifespan)
    app.state.workspace = workspace
    return app


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=0, help="default: a free port")
    parser.add_argument("--token", default=None, help="default: a new random token")
    parser.add_argument("--stateful", action="store_true", help="SDK sessions instead of stateless")
    args = parser.parse_args(argv)
    token = args.token or secrets.token_urlsafe(24)
    sock = bind_socket("127.0.0.1", args.port)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
    app = build(args.folder.resolve(), token, stateless=not args.stateful)
    server = make_server(app, log_level="warning")

    def announce() -> None:
        while not server.started and not server.should_exit:
            threading.Event().wait(0.05)
        if server.started:
            print(f"MCP {url} {token}", flush=True)

    threading.Thread(target=announce, daemon=True).start()
    try:
        server.run(sockets=[sock])
    except KeyboardInterrupt:  # the test stops it with Ctrl-C (SIGINT on Linux): a clean stop
        pass
    finally:
        sock.close()
        app.state.workspace.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
