"""The write guard: only the viewer's own page may write, and only through its ``POST`` routes.

Replaces the read-only middleware of D30 (D44, D52; ``contract/events.md``, "Who may write"):

* ``GET`` and ``HEAD`` pass on every path, as before.
* ``POST`` on :data:`POST_PATHS` (``/api/edit`` and the File menu's ``/api/project/open``,
  ``/new`` and ``/pick``) passes only when the ``Origin`` header is the address the service
  serves (:func:`served_origins`); any other origin, or none, gets ``403 FORBIDDEN``. The
  session token in the body is checked by the endpoint (:func:`token_matches`), which has it.
* Any other method on those paths gets ``405`` (``Allow: POST``); any method other than
  ``GET``/``HEAD`` on any other path gets ``405`` (``Allow: GET, HEAD``), whatever the origin.
* :data:`MCP_PATH` (``/mcp``, the assistant's tools, M09) is passed on whatever the method: the
  endpoint checks its own access (no ``Origin`` at all, the token of ``.planner/service.json``
  as ``Authorization: Bearer``, a loopback ``Host``; ``project_planner.mcp.transport``).

The token is made at start-up (:func:`new_token`) and put in the served page as
``<meta name="planner-edit-token" content="...">`` (:func:`inject_token`). A page of another
site cannot read it (the same-origin policy), and cannot send a request with the viewer's
``Origin`` either; a page from before a restart has an old token and gets ``403``.

The server itself listens on a loopback address only (:mod:`.server`).
"""

from __future__ import annotations

import hmac
import html
import ipaddress
import json
import re
import secrets
from typing import Any

from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = [
    "EDIT_PATH",
    "MCP_PATH",
    "POST_PATHS",
    "PROJECT_NEW_PATH",
    "PROJECT_OPEN_PATH",
    "PROJECT_PICK_PATH",
    "STANDARD_EXPORT_PATH",
    "STANDARD_IMPORT_PATH",
    "READ_METHODS",
    "TOKEN_META",
    "WriteGuard",
    "forbidden",
    "inject_token",
    "new_token",
    "served_origins",
    "token_matches",
]

EDIT_PATH = "/api/edit"
PROJECT_OPEN_PATH = "/api/project/open"
PROJECT_NEW_PATH = "/api/project/new"
PROJECT_PICK_PATH = "/api/project/pick"
STANDARD_IMPORT_PATH = "/api/standards/import"
STANDARD_EXPORT_PATH = "/api/standards/export"
#: The only routes that take a POST (from the viewer's own page, with its token).
POST_PATHS = frozenset(
    {
        EDIT_PATH,
        PROJECT_OPEN_PATH,
        PROJECT_NEW_PATH,
        PROJECT_PICK_PATH,
        STANDARD_IMPORT_PATH,
        STANDARD_EXPORT_PATH,
    }
)
#: The assistant's endpoint: guarded by itself, not by the viewer's origin (M02, M09).
MCP_PATH = "/mcp"
READ_METHODS = frozenset({"GET", "HEAD"})
TOKEN_META = "planner-edit-token"

#: Names of this computer: a page opened as http://localhost:PORT is the same service as
#: http://127.0.0.1:PORT (browsers resolve localhost to the loopback address themselves).
_LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")


def new_token() -> str:
    """A fresh random session token (256 bits)."""
    return secrets.token_urlsafe(32)


def token_matches(body: Any, token: str) -> bool:
    """True when ``body`` is a JSON object whose ``token`` is the session token."""
    sent = body.get("token") if isinstance(body, dict) else None
    return isinstance(sent, str) and hmac.compare_digest(
        sent.encode("utf-8"), token.encode("utf-8")
    )


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def served_origins(server: tuple[str, int | None] | None) -> frozenset[str]:
    """The ``Origin`` values of pages served by this service.

    ``server`` is the ASGI ``scope["server"]``: the address and port the service listens on.
    On a loopback address, the other loopback names on the same port are the same service.
    """
    if not server:
        return frozenset()
    host, port = server
    hosts = {host.lower()}
    if _is_loopback(host):
        hosts.update(_LOOPBACK_NAMES)
    out = set()
    for name in hosts:
        shown = f"[{name}]" if ":" in name else name
        out.add(f"http://{shown}" if port in (None, 80) else f"http://{shown}:{port}")
    return frozenset(out)


def _origin(scope: Scope) -> str | None:
    values: list[bytes] = [v for k, v in scope.get("headers", []) if k == b"origin"]
    if len(values) != 1:
        return None
    try:
        return values[0].decode("ascii").strip().lower()
    except UnicodeDecodeError:
        return None


def forbidden(message: str) -> Response:
    """``403`` with an ``EditProblemAnswer`` (code ``FORBIDDEN``)."""
    body = {"problem": {"code": "FORBIDDEN", "message": message}}
    return Response(
        json.dumps(body),
        status_code=403,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


class WriteGuard:
    """ASGI middleware: refuses every write except a ``POST`` route from the viewer's origin."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope["method"]
        response: Response | None = None
        if scope["path"] == MCP_PATH:
            pass  # the endpoint refuses web pages and requests without the token itself
        elif scope["path"] in POST_PATHS:
            if method != "POST":
                response = PlainTextResponse(
                    "Method Not Allowed: send this with POST.",
                    status_code=405,
                    headers={"Allow": "POST"},
                )
            elif _origin(scope) not in served_origins(scope.get("server")):
                response = forbidden(
                    "This request does not come from the planner viewer's own page. "
                    "Reload the viewer and try again."
                )
        elif method not in READ_METHODS:
            response = PlainTextResponse(
                "Method Not Allowed: only the viewer's own page writes, through its POST routes.",
                status_code=405,
                headers={"Allow": "GET, HEAD"},
            )
        if response is not None:
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


#: Where the meta tag goes: after the first of these tags found (else at the very start).
_ANCHORS = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (rb"<head(\s[^>]*)?>", rb"<html(\s[^>]*)?>", rb"<!doctype(\s[^>]*)?>")
)


def inject_token(page: bytes, token: str) -> bytes:
    """``page`` with ``<meta name="planner-edit-token" content="...">`` at the start of its head."""
    meta = f'<meta name="{TOKEN_META}" content="{html.escape(token, quote=True)}">'.encode()
    for anchor in _ANCHORS:
        match = anchor.search(page)
        if match is not None:
            return page[: match.end()] + meta + page[match.end() :]
    return meta + page
