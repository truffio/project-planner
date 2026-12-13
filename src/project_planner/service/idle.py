"""Idle stop: a service started in the background stops itself when no one uses it (M09).

``planner mcp`` (M10) starts ``planner view --no-browser`` in the background when no service
answers for the folder. Such a service stops after :data:`DEFAULT_IDLE_STOP` seconds (or what
``idle_stop`` / :data:`IDLE_STOP_ENV` says) during which:

* no viewer is connected (an open page keeps its ``/api/events`` stream open), and
* no request was being served or ended, ``/mcp`` included (the endpoint is stateless: an
  assistant that is "connected" sends one request per message, so its silence is idleness).

:class:`Activity` counts the requests in flight (an event stream is one until it closes) and
the moment the last one ended; :func:`watch_idle` calls ``on_idle`` once the service has been
idle long enough. A service started by the owner (``planner view``) never stops by itself.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable

from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = [
    "DEFAULT_IDLE_STOP",
    "IDLE_STOP_ENV",
    "Activity",
    "ActivityMiddleware",
    "idle_stop_from_env",
    "watch_idle",
]

log = logging.getLogger(__name__)

#: Seconds without a viewer or an assistant before a background service stops (30 minutes).
DEFAULT_IDLE_STOP = 30 * 60.0

#: Seconds of idleness before the service stops by itself; set by the bridge on the background
#: service it starts (``0`` or unset: never). ``planner view`` may also take it as an option.
IDLE_STOP_ENV = "PLANNER_IDLE_STOP_S"


def idle_stop_from_env() -> float | None:
    """:data:`IDLE_STOP_ENV` as seconds (> 0), else ``None`` (no idle stop)."""
    raw = os.environ.get(IDLE_STOP_ENV, "").strip()
    try:
        value = float(raw) if raw else 0.0
    except ValueError:
        return None
    return value if value > 0 else None


class Activity:
    """Requests in flight and when the last one ended (event-loop side only)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.in_flight = 0
        self.last_seen = clock()

    def idle_for(self) -> float:
        """Seconds since the service was last in use; 0 while a request is in flight."""
        if self.in_flight:
            return 0.0
        return max(0.0, self.clock() - self.last_seen)


class ActivityMiddleware:
    """ASGI middleware recording every HTTP request in :class:`Activity` (outermost)."""

    def __init__(self, app: ASGIApp, activity: Activity) -> None:
        self.app = app
        self.activity = activity

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        activity = self.activity
        activity.in_flight += 1
        activity.last_seen = activity.clock()
        try:
            await self.app(scope, receive, send)
        finally:
            activity.in_flight -= 1
            activity.last_seen = activity.clock()


async def watch_idle(
    activity: Activity, idle_stop: float, on_idle: Callable[[], None]
) -> None:
    """Call ``on_idle`` once the service has been idle for ``idle_stop`` seconds, then end."""
    step = min(1.0, max(0.05, idle_stop / 4))
    while True:
        await asyncio.sleep(step)
        if activity.idle_for() >= idle_stop:
            log.info("no viewer and no assistant for %.0f s: stopping", idle_stop)
            on_idle()
            return
