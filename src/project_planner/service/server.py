"""Run the viewer service with uvicorn on localhost (used by ``planner view``, T10)."""

from __future__ import annotations

import errno
import ipaddress
import os
import socket
import threading
import webbrowser

import uvicorn
from starlette.applications import Starlette

from .app import create_app
from .builder import default_build_snapshot
from .core import BuildSnapshot
from .idle import idle_stop_from_env
from .servicefile import ServiceAddress
from .workspace import Workspace

__all__ = ["DEFAULT_PORT", "PlannerServer", "bind_socket", "serve"]

DEFAULT_PORT = 8765


class PlannerServer(uvicorn.Server):
    """uvicorn server that ends the event streams before waiting for connections to close.

    Without this, open ``/api/events`` streams would keep a graceful shutdown waiting forever.
    """

    def __init__(self, config: uvicorn.Config, workspace: Workspace) -> None:
        super().__init__(config)
        self.workspace = workspace

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self.workspace.close_streams()
        await super().shutdown(sockets)


def _check_local(host: str) -> None:
    if host == "localhost":
        return
    try:
        if ipaddress.ip_address(host).is_loopback:
            return
    except ValueError:
        pass
    raise ValueError(f"the viewer only listens on this computer (localhost), not {host!r}")


def bind_socket(host: str, port: int) -> socket.socket:
    """Bind a listening socket on a loopback address (``port=0`` picks a free port)."""
    _check_local(host)
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined,unused-ignore]
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(128)
    except BaseException:
        sock.close()
        raise
    sock.set_inheritable(True)
    return sock


def make_server(
    app: Starlette, *, log_level: str = "warning", graceful_timeout: float = 3.0
) -> PlannerServer:
    workspace: Workspace = app.state.workspace
    config = uvicorn.Config(
        app,
        log_level=log_level,
        lifespan="on",
        timeout_graceful_shutdown=int(max(1, graceful_timeout)),
    )
    return PlannerServer(config, workspace)


def serve(
    folder: str | os.PathLike[str] | None,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    open_browser: bool = True,
    *,
    build_snapshot: BuildSnapshot = default_build_snapshot,
    log_level: str = "warning",
    idle_stop: float | None = None,
) -> None:
    """Serve the viewer for ``folder`` until Ctrl+C (``None``: the start screen, no project).

    Listens on ``host`` (loopback only). If the default port is busy, a free port is used
    (``port=0``: a free port at once). Opens the browser on the page once the server is up when
    ``open_browser`` is true. While it runs, ``.planner/service.json`` of the open project names
    it (port, token for ``/mcp``).

    ``idle_stop``: seconds without a viewer page or an ``/mcp`` request after which the service
    stops by itself (the background service started by ``planner mcp``); default
    ``PLANNER_IDLE_STOP_S``, else never.
    """
    try:
        sock = bind_socket(host, port)
    except OSError as exc:
        if port != DEFAULT_PORT or exc.errno not in (errno.EADDRINUSE, errno.EACCES, 10048, 10013):
            raise
        sock = bind_socket(host, 0)
    actual_port = sock.getsockname()[1]
    url_host = f"[{host}]" if ":" in host else host
    url = f"http://{url_host}:{actual_port}/"
    idle = idle_stop if idle_stop is not None else idle_stop_from_env()
    if idle is not None and idle <= 0:
        idle = None
    server: PlannerServer | None = None

    def stop_when_idle() -> None:
        if server is not None:
            print("Project planner viewer: stopping, no viewer or assistant in use.", flush=True)
            server.should_exit = True

    app = create_app(
        folder,
        build_snapshot,
        address=ServiceAddress(host, actual_port),
        idle_stop=idle,
        on_idle=stop_when_idle,
    )
    server = make_server(app, log_level=log_level)

    def announce() -> None:
        assert server is not None
        while not server.started and not server.should_exit:
            threading.Event().wait(0.05)
        if server.started:
            print(f"Project planner viewer: {url}  (Ctrl+C to stop)", flush=True)
            if open_browser:
                webbrowser.open(url)

    announcer = threading.Thread(target=announce, name="planner-announce", daemon=True)
    announcer.start()
    try:
        server.run(sockets=[sock])
    finally:
        server.should_exit = True
        sock.close()
        app.state.workspace.stop()
        if app.state.service_file is not None:
            app.state.service_file.withdraw()  # also when the lifespan did not end normally
        announcer.join(1.0)
