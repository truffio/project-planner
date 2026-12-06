"""Live viewer service: watches a plan folder, rebuilds the snapshot and pushes events, and
writes the viewer's register edits (``POST /api/edit``, behind the write guard).

``create_app(folder, build_snapshot=...)`` gives the Starlette app; ``serve(folder, ...)`` runs
it with uvicorn on localhost (``planner view``). See ``contract/events.md``.
"""

from .app import create_app
from .builder import default_build_snapshot
from .core import BUILD_DELAY_ENV, PlanService, ServedSnapshot
from .server import DEFAULT_PORT, serve
from .stub import stub_build_snapshot

__all__ = [
    "BUILD_DELAY_ENV",
    "DEFAULT_PORT",
    "PlanService",
    "ServedSnapshot",
    "create_app",
    "default_build_snapshot",
    "serve",
    "stub_build_snapshot",
]
