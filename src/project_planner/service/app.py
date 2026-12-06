"""Starlette application: the viewer page, ``GET /api/snapshot``, ``GET /api/events`` and
``POST /api/edit``.

Writes go only through ``POST /api/edit``, from the viewer's own page with its session token
(:mod:`.guard`); every other method gets ``405`` before routing. The edits are applied one at a
time by :mod:`.editing`. See ``contract/events.md`` for the exact behaviour.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles

from .builder import default_build_snapshot
from .core import BuildSnapshot, PlanService
from .editing import EditQueue, PlanEditor, lock_timeout_from_env
from .guard import EDIT_PATH, WriteGuard, forbidden, inject_token, new_token, token_matches

__all__ = ["MAX_EDIT_BYTES", "STATIC_DIR", "create_app"]

log = logging.getLogger(__name__)

#: The built viewer (populated by the build scripts; may be missing during development).
STATIC_DIR = Path(__file__).resolve().parent / "static"

#: Largest ``POST /api/edit`` body accepted (an edit is a few hundred bytes).
MAX_EDIT_BYTES = 1 << 20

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


def _invalid(message: str) -> Response:
    body = {"problem": {"code": "INVALID_REQUEST", "message": message}}
    return JSONResponse(body, status_code=400, headers={"Cache-Control": "no-store"})


async def _read_body(request: Request, limit: int) -> bytes | None:
    """The request body, or ``None`` when it is longer than ``limit`` bytes."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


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
    edit_token: str | None = None,
    lock_timeout: float | None = None,
) -> Starlette:
    """Build the viewer app for ``folder``.

    ``build_snapshot(folder) -> dict`` computes a snapshot (default: the real builder,
    :func:`project_planner.snapshot.build_snapshot`). The :class:`PlanService` is
    ``app.state.service``; it starts with the app's lifespan and stops (watcher, worker,
    event streams) when the app shuts down.

    ``edit_token`` is the session token of ``POST /api/edit`` (default: a new random one),
    ``app.state.edit_token``; the served page carries it. ``lock_timeout`` is how long a
    locked file is retried before the answer is 503 (default 30 s, or the test hook
    ``PLANNER_TEST_LOCK_TIMEOUT_S``). The editor is ``app.state.editor`` and the queue of
    edits ``app.state.edits``.
    """
    service = PlanService(
        folder,
        build_snapshot,
        quiet_ms=quiet_ms,
        max_group_ms=max_group_ms,
        force_polling=force_polling,
    )
    static_path = Path(static_dir) if static_dir is not None else STATIC_DIR
    token = edit_token if edit_token is not None else new_token()
    editor = PlanEditor(
        service.folder,
        lambda: service.current.plan_ids,
        lock_timeout=lock_timeout if lock_timeout is not None else lock_timeout_from_env(),
    )
    queue = EditQueue(editor)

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

    async def edit(request: Request) -> Response:
        # The guard has checked the method and the origin; the token is in the body.
        raw = await _read_body(request, MAX_EDIT_BYTES)
        if raw is None:
            return _invalid(f"The request is larger than {MAX_EDIT_BYTES} bytes.")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            body = None
        if not token_matches(body, token):
            return forbidden(
                "This edit does not carry the viewer's current session token "
                "(the page is older than the service). Reload the viewer."
            )
        try:
            outcome = await queue.submit(body)
        except Exception:
            log.exception("POST /api/edit failed")
            return PlainTextResponse(
                "The edit failed unexpectedly; nothing was written.", status_code=500
            )
        headers = {"Cache-Control": "no-store", **outcome.headers}
        return JSONResponse(outcome.answer, status_code=outcome.status, headers=headers)

    def page(html: bytes) -> Response:
        return Response(
            inject_token(html, token),
            media_type="text/html",
            headers={"Cache-Control": "no-store"},  # the token changes with every start
        )

    async def viewer_page(request: Request) -> Response:
        try:
            html = await asyncio.to_thread((static_path / "index.html").read_bytes)
        except OSError:
            html = PLACEHOLDER_PAGE.encode("utf-8")
        return page(html)

    async def placeholder_page(request: Request) -> Response:
        return page(PLACEHOLDER_PAGE.encode("utf-8"))

    routes: list[BaseRoute] = [
        Route("/api/snapshot", snapshot, methods=["GET"]),
        Route("/api/events", events, methods=["GET"]),
        Route(EDIT_PATH, edit, methods=["POST"]),
    ]
    if (static_path / "index.html").is_file():
        routes.append(Route("/", viewer_page, methods=["GET"]))
        routes.append(Route("/index.html", viewer_page, methods=["GET"]))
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
    app.add_middleware(WriteGuard)
    app.state.service = service
    app.state.edit_token = token
    app.state.editor = editor
    app.state.edits = queue
    return app
