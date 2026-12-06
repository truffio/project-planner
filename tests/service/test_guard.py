"""The write guard (R07, #216): origin, token, method and path, in every combination.

Only ``POST /api/edit`` from the served origin with the session token reaches the edit layer.
A request that passes is shown by a ``400 INVALID_REQUEST`` answer to a body the edit layer
refuses (so nothing can be written); one that is stopped gets ``403 FORBIDDEN`` or ``405``.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import warnings
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from project_planner.service import create_app
from project_planner.service.app import MAX_EDIT_BYTES
from project_planner.service.guard import inject_token, served_origins, token_matches

from .conftest import ContentBuilder, git

with warnings.catch_warnings():  # starlette 1.x suggests httpx2; httpx works the same here
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
EDIT_SCHEMA = json.loads((ROOT / "contract" / "edit.schema.json").read_text(encoding="utf-8"))
PROBLEM = jsonschema.Draft202012Validator(
    {"$ref": "#/$defs/EditProblemAnswer", "$defs": EDIT_SCHEMA["$defs"]}
)
TOKEN = "session-token-for-tests"
SERVED = "http://testserver"  # the TestClient's served address
#: Passes the schema's token rule but is refused by the edit layer (unknown operation).
PROBE = {"op": "not_an_operation"}

ORIGINS: dict[str, tuple[str | None, bool]] = {
    "served": (SERVED, True),
    "served, upper case": ("HTTP://TESTSERVER", True),
    "another site": ("http://evil.example", False),
    "a sub-domain": ("http://testserver.evil.example", False),
    "https": ("https://testserver", False),
    "another port": ("http://testserver:8080", False),
    "null (sandboxed page, file://)": ("null", False),
    "none": (None, False),
}
TOKENS: dict[str, tuple[Any, bool]] = {
    "the session token": (TOKEN, True),
    "a wrong token": ("not-the-token", False),
    "an older session's token": (TOKEN[:-1], False),
    "an empty token": ("", False),
    "a number": (12345, False),
    "no token": (None, False),
}


def folder_hash(folder: Path) -> str:
    digest = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file() and ".git" not in p.relative_to(folder).parts:
            digest.update(p.relative_to(folder).as_posix().encode() + p.read_bytes())
    return digest.hexdigest()


@pytest.fixture(scope="module")
def guarded(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("guard") / "plan"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    (folder / "plan.yaml").write_text("project:\n  name: Guarded\n", encoding="utf-8")
    with TestClient(create_app(folder, ContentBuilder(), edit_token=TOKEN)) as client:
        yield client, folder


def body_with(token: Any) -> dict[str, Any]:
    return dict(PROBE) if token is None else {"token": token, **PROBE}


@pytest.mark.parametrize(("origin_case", "token_case"), list(itertools.product(ORIGINS, TOKENS)))
def test_post_edit_origin_and_token(guarded: Any, origin_case: str, token_case: str) -> None:
    client, folder = guarded
    origin, origin_ok = ORIGINS[origin_case]
    token, token_ok = TOKENS[token_case]
    before = folder_hash(folder)
    headers = {"Origin": origin} if origin is not None else {}
    response = client.post("/api/edit", json=body_with(token), headers=headers)
    body = response.json()
    PROBLEM.validate(body)
    if origin_ok and token_ok:
        assert response.status_code == 400, body
        assert body["problem"]["code"] == "INVALID_REQUEST"
    else:
        assert response.status_code == 403, body
        assert body["problem"]["code"] == "FORBIDDEN"
    assert folder_hash(folder) == before


@pytest.mark.parametrize("method", ["GET", "HEAD", "PUT", "PATCH", "DELETE", "OPTIONS"])
@pytest.mark.parametrize("origin_case", ["served", "another site", "none"])
@pytest.mark.parametrize("token_case", ["the session token", "no token"])
def test_other_methods_on_the_edit_route_get_405(
    guarded: Any, method: str, origin_case: str, token_case: str
) -> None:
    client, folder = guarded
    origin = ORIGINS[origin_case][0]
    headers = {"Origin": origin} if origin is not None else {}
    content = json.dumps(body_with(TOKENS[token_case][0])).encode()
    response = client.request(method, "/api/edit", content=content, headers=headers)
    assert response.status_code == 405
    assert response.headers["allow"] == "POST"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@pytest.mark.parametrize("path", ["/", "/api/snapshot", "/api/events", "/api/edits", "/edit"])
@pytest.mark.parametrize("origin_case", ["served", "another site", "none"])
def test_writes_on_other_paths_get_405_whatever_the_origin_and_token(
    guarded: Any, method: str, path: str, origin_case: str
) -> None:
    client, folder = guarded
    origin = ORIGINS[origin_case][0]
    headers = {"Origin": origin} if origin is not None else {}
    content = json.dumps(body_with(TOKEN)).encode()
    response = client.request(method, path, content=content, headers=headers)
    assert response.status_code == 405
    assert response.headers["allow"] == "GET, HEAD"


@pytest.mark.parametrize("origin_case", ["served", "another site", "none"])
def test_reads_pass_whatever_the_origin(guarded: Any, origin_case: str) -> None:
    client, _ = guarded
    origin = ORIGINS[origin_case][0]
    headers = {"Origin": origin} if origin is not None else {}
    assert client.get("/api/snapshot", headers=headers).status_code == 200
    assert client.head("/", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "content",
    [b"", b"not json", b"[1, 2]", b'"token"', b"\xff\xfe", json.dumps({"token": [TOKEN]}).encode()],
)
def test_a_body_without_a_token_is_forbidden(guarded: Any, content: bytes) -> None:
    client, _ = guarded
    response = client.post("/api/edit", content=content, headers={"Origin": SERVED})
    assert response.status_code == 403
    assert response.json()["problem"]["code"] == "FORBIDDEN"


def test_two_origin_headers_are_forbidden(guarded: Any) -> None:
    client, _ = guarded
    response = client.post(
        "/api/edit",
        json=body_with(TOKEN),
        headers=[("Origin", SERVED), ("Origin", SERVED)],
    )
    assert response.status_code == 403


def test_an_oversized_body_is_refused(guarded: Any) -> None:
    client, _ = guarded
    body = {"token": TOKEN, "op": "add_row", "text": "x" * MAX_EDIT_BYTES}
    response = client.post("/api/edit", json=body, headers={"Origin": SERVED})
    assert response.status_code == 400
    assert response.json()["problem"]["code"] == "INVALID_REQUEST"


def test_every_service_start_has_its_own_token(plan_repo: Path) -> None:
    first = create_app(plan_repo).state.edit_token
    second = create_app(plan_repo).state.edit_token
    assert first != second
    assert len(first) >= 40


def test_live_server_accepts_its_own_origin_only(plan_repo: Path, live_server: Any) -> None:
    """With uvicorn on 127.0.0.1: the served origin and its loopback names pass, others not."""
    live = live_server(create_app(plan_repo, ContentBuilder()))
    port = live.url.rsplit(":", 1)[1]
    page = httpx.get(live.url + "/", timeout=10).text
    token = page.split('name="planner-edit-token" content="', 1)[1].split('"', 1)[0]
    assert token == live.server.config.app.state.edit_token
    cases = {
        f"http://127.0.0.1:{port}": 400,
        f"http://localhost:{port}": 400,
        f"http://[::1]:{port}": 400,
        f"http://127.0.0.1:{int(port) + 1}": 403,
        "http://127.0.0.1": 403,
        f"http://evil.example:{port}": 403,
    }
    for origin, status in cases.items():
        response = httpx.post(
            live.url + "/api/edit", json=body_with(token), headers={"Origin": origin}, timeout=10
        )
        assert response.status_code == status, origin
    live.stop()


# ---------------------------------------------------------------------------- units


def test_served_origins() -> None:
    assert served_origins(("127.0.0.1", 8765)) == {
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "http://[::1]:8765",
    }
    assert served_origins(("::1", 9000)) == {
        "http://127.0.0.1:9000",
        "http://localhost:9000",
        "http://[::1]:9000",
    }
    assert served_origins(("testserver", 80)) == {"http://testserver"}
    assert served_origins(None) == frozenset()


def test_token_matches() -> None:
    assert token_matches({"token": "abc"}, "abc")
    assert not token_matches({"token": "abd"}, "abc")
    assert not token_matches({"token": None}, "abc")
    assert not token_matches(["abc"], "abc")
    assert not token_matches(None, "abc")


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        (
            b'<!doctype html>\n<html lang="en">\n  <head>\n    <meta charset="UTF-8" />',
            b'<!doctype html>\n<html lang="en">\n  <head>META\n    <meta charset="UTF-8" />',
        ),
        (b"<HTML><HEAD class=x><TITLE>v</TITLE>", b"<HTML><HEAD class=x>META<TITLE>v</TITLE>"),
        (b"<html><header>h</header>", b"<html>META<header>h</header>"),
        (b"<!DOCTYPE html><title>v</title>", b"<!DOCTYPE html>META<title>v</title>"),
        (b"<p>bare</p>", b"META<p>bare</p>"),
    ],
)
def test_inject_token(page: bytes, expected: bytes) -> None:
    meta = b'<meta name="planner-edit-token" content="t&quot;&lt;">'
    assert inject_token(page, 't"<') == expected.replace(b"META", meta)
