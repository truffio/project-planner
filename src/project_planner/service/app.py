"""Starlette application: the viewer page, ``GET /api/snapshot`` and ``GET /api/events``.

Read-only (D30): only ``GET``/``HEAD`` exist; any other method gets ``405`` before routing.
See ``contract/events.md`` for the exact behaviour.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from .builder import default_build_snapshot
from .core import BuildSnapshot, PlanService

__all__ = ["STATIC_DIR", "ReadOnlyMiddleware", "create_app"]

#: The built viewer (populated by the build scripts; may be missing during development).
STATIC_DIR = Path(__file__).resolve().parent / "static"

READ_METHODS = frozenset({"GET", "HEAD"})

PLACEHOLDER_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Project planner</title></head>
<body style="font-family: sans-serif; margin: 2rem">
<h1>Project planner</h1>
<p>The viewer has not been built into this installation yet.</p>
<p>Data: <a href="/api/snapshot">/api/snapshot</a> &middot;
events: <a href="/api/events">/api/events</a></p>
<p id="status">Waiting for events&hellip;</p>
<script>
const s = document.getElementById("status");
const es = new EventSource("/api/events");
for (const name of ["recalculating", "ready", "branch", "error"]) {
  es.addEventListener(name, (e) => { s.textContent = name + ": " + e.data; });
}
</script>
</body></html>
"""


class ReadOnlyMiddleware:
    """Answer every non-``GET``/``HEAD`` HTTP request with ``405``, whatever the path."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in READ_METHODS:
            response = PlainTextResponse(
                "Method Not Allowed: the planner viewer is read-only.",
                status_code=405,
                headers={"Allow": "GET, HEAD"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _accepts_gzip(header: str) -> bool:
    for part in header.split(","):
        token, _, params = part.strip().partition(";")
        if token.strip().lower() not in ("gzip", "*"):
            continue
        q = 1.0
        for param in params.split(";"):
            key, _, value = param.strip().partition("=")
            if key.strip().lower() == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        if q > 0:
            return True
    return False


def create_app(
    folder: str | os.PathLike[str],
    build_snapshot: BuildSnapshot = default_build_snapshot,
    *,
    static_dir: str | os.PathLike[str] | None = None,
    ping_interval: float = 15.0,
    quiet_ms: int = 200,
    max_group_ms: int = 1600,
    force_polling: bool | None = None,
) -> Starlette:
    """Build the read-only viewer app for ``folder``.

    ``build_snapshot(folder) -> dict`` computes a snapshot (default: the real builder,
    :func:`project_planner.snapshot.build_snapshot`). The :class:`PlanService` is
    ``app.state.service``; it starts with the app's lifespan and stops (watcher, worker,
    event streams) when the app shuts down.
    """
    service = PlanService(
        folder,
        build_snapshot,
        quiet_ms=quiet_ms,
        max_group_ms=max_group_ms,
        force_polling=force_polling,
    )
    static_path = Path(static_dir) if static_dir is not None else STATIC_DIR

    async def snapshot(request: Request) -> Response:
        current = service.current
        etag = f'"{current.snapshot_id}"'
        headers = {"ETag": etag, "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
        if service.last_error is not None:
            headers["X-Planner-Build"] = "error"  # the snapshot is the last good one
        if_none_match = request.headers.get("if-none-match", "")
        tags = {tag.strip().removeprefix("W/") for tag in if_none_match.split(",")}
        if etag in tags or "*" in tags:
            return Response(status_code=304, headers=headers)
        if _accepts_gzip(request.headers.get("accept-encoding", "")):
            headers["Content-Encoding"] = "gzip"
            return Response(current.body_gzip, media_type="application/json", headers=headers)
        return Response(current.body, media_type="application/json", headers=headers)

    async def events(request: Request) -> Response:
        loop = asyncio.get_running_loop()
        sub = service.subscribe_async(loop)

        async def stream() -> AsyncIterator[str]:
            try:
                yield "retry: 2000\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(sub.queue.get(), ping_interval)
                    except TimeoutError:
                        yield ": ping\n\n"
                        continue
                    if event is None:
                        return
                    yield event.to_sse()
            finally:
                service.unsubscribe(sub)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def placeholder_page(request: Request) -> Response:
        return HTMLResponse(PLACEHOLDER_PAGE)

    routes: list[BaseRoute] = [
        Route("/api/snapshot", snapshot, methods=["GET"]),
        Route("/api/events", events, methods=["GET"]),
    ]
    if (static_path / "index.html").is_file():
        routes.append(Mount("/", app=StaticFiles(directory=static_path, html=True)))
    else:
        routes.append(Route("/", placeholder_page, methods=["GET"]))

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        service.start()
        try:
            yield
        finally:
            service.close_streams()
            await asyncio.to_thread(service.stop)

    app = Starlette(routes=routes, lifespan=lifespan)
    app.add_middleware(ReadOnlyMiddleware)
    app.state.service = service
    return app
