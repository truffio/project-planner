"""Starlette application: the viewer page, ``GET /api/snapshot``, ``GET /api/events``,
``POST /api/edit``, the File menu's ``GET /api/workspace`` and ``POST /api/project/*``, and the
assistant's ``/mcp`` endpoint.

Writes go only through the ``POST`` routes, from the viewer's own page with its session token
(:mod:`.guard`), and through ``/mcp`` with the token of ``.planner/service.json``
(:mod:`.assistant`); every other method gets ``405`` before routing. The edits of both are
applied one at a time, under one lock per project, by :mod:`.editing`, and announced with their
author (:mod:`.changes`); the project shown can change (:mod:`.workspace`). A service started in
the background stops itself when idle (:mod:`.idle`). See ``contract/events.md`` for the exact
behaviour.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles

from project_planner.planfiles.loader import load_folder
from project_planner.planfiles.model import REQUIREMENTS_FILE
from project_planner.standards import (
    StandardFileError,
    export_standard,
    file_name_for,
    import_batch,
)

from .assistant import McpRoute, McpServerFactory, PlanAccess, ProjectAnswer, default_mcp_server
from .builder import default_build_snapshot
from .changes import AUTHOR_ASSISTANT, AUTHOR_VIEWER, describe_write
from .core import BuildSnapshot, PlanService
from .editing import EditOutcome, EditQueue, PlanEditor, lock_timeout_from_env
from .guard import (
    EDIT_PATH,
    PROJECT_NEW_PATH,
    PROJECT_OPEN_PATH,
    PROJECT_PICK_PATH,
    STANDARD_EXPORT_PATH,
    STANDARD_IMPORT_PATH,
    WriteGuard,
    forbidden,
    inject_token,
    new_token,
    token_matches,
)
from .idle import Activity, ActivityMiddleware, watch_idle
from .projects import (
    NewPlan,
    PlanCreationError,
    RecentProjects,
    create_plan,
    describe,
    expand_user,
    git_available,
    home_folder,
    is_plan_folder,
    mcp_command,
    pick_folder,
    picker_available,
    project_id_from_name,
)
from .servicefile import ServiceAddress, ServiceFile
from .workspace import Project, Workspace

__all__ = ["MAX_EDIT_BYTES", "STATIC_DIR", "create_app"]

log = logging.getLogger(__name__)

#: The built viewer (populated by the build scripts; may be missing during development).
STATIC_DIR = Path(__file__).resolve().parent / "static"

#: Largest ``POST /api/edit`` body accepted (an edit is a few hundred bytes).
MAX_EDIT_BYTES = 1 << 20

#: Largest ``POST /api/standards/import`` body accepted: the text of a standard file (#363).
MAX_STANDARD_BYTES = 8 << 20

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


def _invalid(message: str, code: str = "INVALID_REQUEST") -> Response:
    body = {"problem": {"code": code, "message": message}}
    return JSONResponse(body, status_code=400, headers={"Cache-Control": "no-store"})


def _no_store(body: dict[str, Any], status: int = 200) -> Response:
    return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def _suggested_parent(current: Path | None) -> Path:
    """Where a new project's folder goes by default: beside the open one, else Documents."""
    if current is not None:
        return current.parent
    home = home_folder()
    if home is None:
        return Path.cwd()
    documents = home / "Documents"
    return documents if documents.is_dir() else home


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
    folder: str | os.PathLike[str] | None,
    build_snapshot: BuildSnapshot = default_build_snapshot,
    *,
    static_dir: str | os.PathLike[str] | None = None,
    ping_interval: float = 15.0,
    quiet_ms: int = 200,
    max_group_ms: int = 1600,
    force_polling: bool | None = None,
    edit_token: str | None = None,
    lock_timeout: float | None = None,
    recent: RecentProjects | None = None,
    picker: Callable[[str | None, str], str | None] = pick_folder,
    mcp_token: str | None = None,
    mcp_server: McpServerFactory | None = None,
    address: ServiceAddress | None = None,
    idle_stop: float | None = None,
    on_idle: Callable[[], None] | None = None,
) -> Starlette:
    """Build the viewer app for ``folder`` (``None``: no project yet, the start screen).

    ``build_snapshot(folder) -> dict`` computes a snapshot (default: the real builder,
    :func:`project_planner.snapshot.build_snapshot`). The workspace is ``app.state.workspace``;
    the current project's :class:`PlanService` is ``app.state.service`` (its editor
    ``app.state.editor``, its queue of edits ``app.state.edits``; all ``None`` without a project,
    and replaced when another project is opened). The service starts with the app's lifespan and
    stops (watcher, worker, event streams) when the app shuts down.

    ``edit_token`` is the session token of the ``POST`` routes (default: a new random one),
    ``app.state.edit_token``; the served page carries it. ``lock_timeout`` is how long a
    locked file is retried before the answer is 503 (default 30 s, or the test hook
    ``PLANNER_TEST_LOCK_TIMEOUT_S``). ``recent`` keeps the recent projects (default: the user's
    settings folder) and ``picker(initial, title)`` shows the system's folder dialog.

    The assistant (M09): ``/mcp`` takes ``Authorization: Bearer <mcp_token>`` (default: a new
    random one, ``app.state.mcp_token``); its MCP server is built by ``mcp_server(access)``
    (default :func:`~.assistant.default_mcp_server`) with ``app.state.access``, a
    :class:`~.assistant.PlanAccess`; the route is ``app.state.mcp``. With ``address`` (where
    the service listens), ``.planner/service.json`` of the open project names the service while
    it runs (``app.state.service_file``). With ``idle_stop`` (seconds), ``on_idle()`` is called
    once no request has been in flight for that long (no viewer page open, no ``/mcp`` call);
    ``app.state.idle_stopped`` is set then.
    """
    static_path = Path(static_dir) if static_dir is not None else STATIC_DIR
    token = edit_token if edit_token is not None else new_token()
    timeout = lock_timeout if lock_timeout is not None else lock_timeout_from_env()
    recent_projects = recent if recent is not None else RecentProjects()
    assistant_token = mcp_token if mcp_token is not None else new_token()
    service_file = ServiceFile(address, assistant_token, idle_stop) if address is not None else None
    activity = Activity()
    idle_stopped = threading.Event()

    def make_project(path: Path) -> Project:
        service = PlanService(
            path,
            build_snapshot,
            quiet_ms=quiet_ms,
            max_group_ms=max_group_ms,
            force_polling=force_polling,
        )
        editor = PlanEditor(service.folder, lock_timeout=timeout, on_write=service.expect_write)

        def announce(author: str, request: Mapping[str, Any], outcome: EditOutcome) -> int:
            items, summary = describe_write(request, outcome.answer, service.current.data)
            return service.announce_write(author, items, summary, outcome.written)

        return Project(service, editor, EditQueue(editor, announce))

    workspace = Workspace(make_project, Path(folder) if folder is not None else None)

    def publish(project: Project | None) -> None:
        app.state.service = project.service if project else None
        app.state.editor = project.editor if project else None
        app.state.edits = project.queue if project else None

    def remember(project: Project) -> None:
        if is_plan_folder(project.folder):
            info = describe(project.folder)
            recent_projects.add(project.folder, info["name"])

    async def snapshot(request: Request) -> Response:
        project = workspace.project
        if project is None:
            body = {"problem": {"code": "NO_PROJECT", "message": "No project is open."}}
            return _no_store(body, 404)
        service = project.service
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

    # Who opened the project shown (the File menu, or the assistant's plans tool): `by` of the
    # project event, so the pages can say "opened by the assistant" after their reload.
    opened_by: dict[str, str] = {}

    def project_event() -> str:
        project = workspace.project
        data: dict[str, Any] = {"folder": str(project.folder) if project else None}
        if "by" in opened_by:
            data["by"] = opened_by["by"]
        return f"event: project\ndata: {json.dumps(data)}\n\n"

    async def events(request: Request) -> Response:
        loop = asyncio.get_running_loop()
        generation = workspace.generation
        project = workspace.project

        async def idle() -> AsyncIterator[str]:
            # No project: wait until one is opened (from this page or another one).
            waited = 0.0
            while workspace.generation == generation:
                await asyncio.sleep(0.25)
                waited += 0.25
                if waited >= ping_interval:
                    waited = 0.0
                    yield ": ping\n\n"
            yield project_event()

        async def stream() -> AsyncIterator[str]:
            yield "retry: 2000\n\n"
            if project is None:
                async for chunk in idle():
                    yield chunk
                return
            sub = project.service.subscribe_async(loop)
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(sub.queue.get(), ping_interval)
                    except TimeoutError:
                        yield ": ping\n\n"
                        continue
                    if event is None:
                        if workspace.generation != generation:
                            yield project_event()  # another project was opened
                        return
                    yield event.to_sse()
            finally:
                project.service.unsubscribe(sub)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def read_post(request: Request, limit: int) -> dict[str, Any] | Response:
        """The JSON object of a guarded POST, or the answer refusing it."""
        raw = await _read_body(request, limit)
        if raw is None:
            return _invalid(f"The request is larger than {limit} bytes.")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            body = None
        if not token_matches(body, token):
            return forbidden(
                "This request does not carry the viewer's current session token "
                "(the page is older than the service). Reload the viewer."
            )
        assert isinstance(body, dict)  # token_matches checked it
        return body

    async def edit(request: Request) -> Response:
        # The guard has checked the method and the origin; the token is in the body.
        body = await read_post(request, MAX_EDIT_BYTES)
        if isinstance(body, Response):
            return body
        project = workspace.project
        if project is None:
            return _invalid("No project is open.", "NO_PROJECT")
        try:
            outcome = await project.queue.submit(body, AUTHOR_VIEWER)
        except Exception:
            log.exception("POST /api/edit failed")
            return PlainTextResponse(
                "The edit failed unexpectedly; nothing was written.", status_code=500
            )
        headers = {"Cache-Control": "no-store", **outcome.headers}
        return JSONResponse(outcome.http_answer(), status_code=outcome.status, headers=headers)

    async def import_standard(request: Request) -> Response:
        """View > Industry standards > Import standard (#363): ``{token, name, text}``, the
        standard's name (its file's) and the file's text. The standard is added as one batch
        through the edit queue, as an edit of the viewer: all of it, or nothing."""
        body = await read_post(request, MAX_STANDARD_BYTES)
        if isinstance(body, Response):
            return body
        project = workspace.project
        if project is None:
            return _invalid("No project is open.", "NO_PROJECT")
        name, text = body.get("name"), body.get("text")
        if not isinstance(name, str) or not isinstance(text, str):
            return _invalid("Give the standard's name and the text of its file.")
        try:
            plan = await asyncio.to_thread(load_folder, project.folder)
            batch = import_batch(plan, name, text)
        except StandardFileError as exc:
            return _invalid(str(exc), "INVALID_VALUE")
        try:
            outcome = await project.queue.submit(batch, AUTHOR_VIEWER)
        except Exception:
            log.exception("POST /api/standards/import failed")
            return PlainTextResponse(
                "The import failed unexpectedly; nothing was written.", status_code=500
            )
        headers = {"Cache-Control": "no-store", **outcome.headers}
        return JSONResponse(outcome.http_answer(), status_code=outcome.status, headers=headers)

    async def export_standard_file(request: Request) -> Response:
        """View > Industry standards > Save standard (#363): ``{token, name}`` gives
        ``{ok, name, file_name, text}``, the standard file of that standard; nothing is
        written (the page saves the file where the owner chooses)."""
        body = await read_post(request, 64 * 1024)
        if isinstance(body, Response):
            return body
        project = workspace.project
        if project is None:
            return _invalid("No project is open.", "NO_PROJECT")
        name = body.get("name")
        if not isinstance(name, str) or not name.strip():
            return _invalid("Give the name of the standard to save.")

        def build() -> str:
            plan = load_folder(project.folder)
            path = Path(project.folder) / REQUIREMENTS_FILE
            text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
            return export_standard(plan, name, text)

        try:
            text = await asyncio.to_thread(build)
        except StandardFileError as exc:
            return _invalid(str(exc), "NOT_FOUND")
        return _no_store({"ok": True, "name": name, "file_name": file_name_for(name), "text": text})

    async def workspace_info(request: Request) -> Response:
        project = workspace.project
        current = project.folder if project else None
        recent = await recent_list()
        return _no_store(
            {
                "folder": str(current) if current else None,
                "recent": recent,
                "git": git_available(),
                "picker": picker_available(),
                "suggested_parent": str(_suggested_parent(current)),
                "separator": os.sep,
                "mcp_command": mcp_command(),
            }
        )

    async def switch_to(path: Path, by: str) -> ProjectAnswer:
        opened_by["by"] = by  # before the streams are told
        project = await asyncio.to_thread(workspace.open, path)
        publish(project)
        await asyncio.to_thread(remember, project)
        if service_file is not None:
            await asyncio.to_thread(service_file.publish, project.folder)
        return 200, {"ok": True, "folder": str(project.folder)}

    def refused(message: str, code: str) -> ProjectAnswer:
        return 400, {"problem": {"code": code, "message": message}}

    def folder_field(value: Any) -> Path | ProjectAnswer:
        if not isinstance(value, str) or not value.strip():
            return refused("Give the folder's full path.", "NOT_A_FOLDER")
        path = expand_user(Path(value.strip().strip('"')))
        if not path.is_absolute():
            return refused(
                "Give the folder's full path, for example C:\\Plans\\House.", "NOT_A_FOLDER"
            )
        return path

    async def open_folder(folder: Any, by: str = AUTHOR_VIEWER) -> ProjectAnswer:
        """Show the plan in ``folder`` (File › Open project, and the ``plans`` tool)."""
        path = folder_field(folder)
        if not isinstance(path, Path):
            return path
        if not path.is_dir():
            return refused(f"There is no folder {path}.", "NOT_A_FOLDER")
        if not is_plan_folder(path):
            return refused(
                f"{path} holds no plan (no plan.yaml). Choose another folder, "
                "or create a project there with New project.",
                "NO_PLAN",
            )
        return await switch_to(path.resolve(), by)

    async def create_project(body: Mapping[str, Any], by: str = AUTHOR_VIEWER) -> ProjectAnswer:
        """Create a plan folder and show it (File › New project, and the ``plans`` tool)."""
        path = folder_field(body.get("folder"))
        if not isinstance(path, Path):
            return path
        name = body.get("name")
        project_id = body.get("id")
        start = body.get("start")
        if not isinstance(name, str):
            return refused("Give the project a name.", "CANNOT_CREATE")
        if not isinstance(project_id, str) or not project_id.strip():
            project_id = project_id_from_name(name)
        try:
            start_date = date.fromisoformat(start) if isinstance(start, str) else None
        except ValueError:
            start_date = None
        if start_date is None:
            return refused("Give the start date (YYYY-MM-DD).", "CANNOT_CREATE")
        plan = NewPlan(path, name, project_id.strip(), start_date, bool(body.get("git", True)))
        try:
            created = await asyncio.to_thread(create_plan, plan)
        except PlanCreationError as exc:
            return refused(str(exc), "CANNOT_CREATE")
        return await switch_to(created, by)

    async def recent_list() -> list[dict[str, str]]:
        return await asyncio.to_thread(recent_projects.list)

    def answer(result: ProjectAnswer) -> Response:
        status, body = result
        return _no_store(body, status)

    async def open_project(request: Request) -> Response:
        body = await read_post(request, 64 * 1024)
        if isinstance(body, Response):
            return body
        return answer(await open_folder(body.get("folder")))

    async def new_project(request: Request) -> Response:
        body = await read_post(request, 64 * 1024)
        if isinstance(body, Response):
            return body
        return answer(await create_project(body))

    async def pick(request: Request) -> Response:
        body = await read_post(request, 64 * 1024)
        if isinstance(body, Response):
            return body
        initial = body.get("initial")
        title = body.get("title")
        chosen = await asyncio.to_thread(
            picker,
            initial if isinstance(initial, str) and initial else None,
            title if isinstance(title, str) and title else "Choose a folder",
        )
        return _no_store({"folder": chosen})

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

    async def assistant_opens(folder: str) -> ProjectAnswer:
        return await open_folder(folder, AUTHOR_ASSISTANT)

    async def assistant_creates(body: Mapping[str, Any]) -> ProjectAnswer:
        return await create_project(body, AUTHOR_ASSISTANT)

    access = PlanAccess(
        workspace, open_project=assistant_opens, new_project=assistant_creates, recent=recent_list
    )
    mcp = McpRoute(mcp_server or default_mcp_server, access, assistant_token)

    routes: list[BaseRoute] = [
        mcp.route(),  # before the catch-all static Mount("/")
        Route("/api/snapshot", snapshot, methods=["GET"]),
        Route("/api/events", events, methods=["GET"]),
        Route("/api/workspace", workspace_info, methods=["GET"]),
        Route(EDIT_PATH, edit, methods=["POST"]),
        Route(PROJECT_OPEN_PATH, open_project, methods=["POST"]),
        Route(PROJECT_NEW_PATH, new_project, methods=["POST"]),
        Route(PROJECT_PICK_PATH, pick, methods=["POST"]),
        Route(STANDARD_IMPORT_PATH, import_standard, methods=["POST"]),
        Route(STANDARD_EXPORT_PATH, export_standard_file, methods=["POST"]),
    ]
    if (static_path / "index.html").is_file():
        routes.append(Route("/", viewer_page, methods=["GET"]))
        routes.append(Route("/index.html", viewer_page, methods=["GET"]))
        routes.append(Mount("/", app=StaticFiles(directory=static_path, html=True)))
    else:
        routes.append(Route("/", placeholder_page, methods=["GET"]))

    def reached_idle() -> None:
        idle_stopped.set()
        if on_idle is not None:
            on_idle()

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            workspace.start()
            stack.push_async_callback(asyncio.to_thread, workspace.stop)
            stack.callback(workspace.close_streams)
            if workspace.project is not None:
                await asyncio.to_thread(remember, workspace.project)
            await stack.enter_async_context(mcp.run())
            if service_file is not None:
                project = workspace.project
                await asyncio.to_thread(service_file.publish, project.folder if project else None)
                stack.push_async_callback(asyncio.to_thread, service_file.withdraw)
            if idle_stop is not None and idle_stop > 0:
                activity.last_seen = activity.clock()
                watcher = asyncio.create_task(watch_idle(activity, idle_stop, reached_idle))
                stack.callback(watcher.cancel)
            yield

    app = Starlette(routes=routes, lifespan=lifespan)
    app.add_middleware(WriteGuard)
    app.add_middleware(ActivityMiddleware, activity=activity)  # outermost: sees every request
    app.state.workspace = workspace
    app.state.edit_token = token
    app.state.recent = recent_projects
    app.state.mcp_token = assistant_token
    app.state.mcp = mcp
    app.state.access = access
    app.state.activity = activity
    app.state.service_file = service_file
    app.state.idle_stopped = idle_stopped
    publish(workspace.project)
    return app
