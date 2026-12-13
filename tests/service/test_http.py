"""HTTP side: only the edit route writes (TO #87, R07), snapshot endpoint (gzip, ETag), viewer page.

Was ``test_readonly.py``: the read-only middleware became the write guard (R07, #216). What
these tests proved still holds for every path but ``POST /api/edit``; the guard itself is
tested in ``test_guard.py`` and the edits in ``test_edit.py``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import threading
import time
import warnings
from pathlib import Path

import jsonschema
import pytest
from starlette.routing import Mount, Route

from project_planner.service import create_app, stub_build_snapshot

with warnings.catch_warnings():  # starlette 1.x suggests httpx2; httpx works the same here
    warnings.simplefilter("ignore")
    from starlette.testclient import TestClient
from project_planner.service.app import _accepts_gzip
from project_planner.service.guard import POST_PATHS

from .conftest import ContentBuilder, git, write

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "contract" / "snapshot.schema.json"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "plans"
WRITE_METHODS = ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
ORIGIN = "http://testserver"  # the TestClient's served address


def wait_first_build(client: TestClient, timeout: float = 15.0) -> None:
    service = client.app.state.service  # type: ignore[attr-defined]
    deadline = time.monotonic() + timeout
    while service.current.build_number == 0:
        assert time.monotonic() < deadline, "first build did not finish"
        time.sleep(0.02)


def folder_hashes(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(folder).parts
    }


@pytest.mark.parametrize("built", [True, False])
def test_only_the_edit_route_writes(plan_repo: Path, tmp_path: Path, built: bool) -> None:
    static = tmp_path / "static"
    if built:
        write(static / "index.html", "<!DOCTYPE html><title>viewer</title>")
    app = create_app(plan_repo, static_dir=static)
    for route in app.routes:
        if isinstance(route, Route) and route.path == "/mcp":
            # The assistant's endpoint (M09): a raw ASGI app that checks its own access
            # (tests/service/test_mcp.py); stateless, it answers POST only.
            assert route.methods is None
        elif isinstance(route, Route):
            assert route.methods is not None
            if route.path in POST_PATHS:  # /api/edit and the File menu's /api/project/*
                assert route.methods == {"POST"}
            else:
                assert route.methods <= {"GET", "HEAD"}, route.path
        else:
            assert isinstance(route, Mount)  # static files: GET/HEAD only
    paths = {getattr(r, "path", None) for r in app.routes}
    assert {"/api/snapshot", "/api/events", "/api/workspace"} | POST_PATHS <= paths


@pytest.mark.parametrize("method", WRITE_METHODS)
@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/index.html",
        "/api/snapshot",
        "/api/events",
        "/api/other",
        "/x.js",
        "/api/edit/",
        "/api/EDIT",
        "/api/edit/x",
    ],
)
def test_writing_methods_get_405(plan_repo: Path, method: str, path: str) -> None:
    with TestClient(create_app(plan_repo)) as client:
        token = client.app.state.edit_token  # type: ignore[attr-defined]
        body = json.dumps({"token": token, "op": "add_row"}).encode()
        response = client.request(method, path, content=body, headers={"Origin": ORIGIN})
        assert response.status_code == 405
        assert response.headers["allow"] == "GET, HEAD"


def test_using_every_endpoint_changes_nothing(plan_repo: Path, tmp_path: Path) -> None:
    static = tmp_path / "static"
    write(static / "index.html", "<!DOCTYPE html><title>viewer</title>")
    before = folder_hashes(plan_repo)
    with TestClient(create_app(plan_repo, ContentBuilder(), static_dir=static)) as client:
        wait_first_build(client)
        token = client.app.state.edit_token  # type: ignore[attr-defined]
        for path in ["/", "/index.html", "/api/snapshot", "/missing", "/api/edit"]:
            client.get(path)
            client.head(path)
            for method in WRITE_METHODS:
                client.request(method, path, content=b"x")
                client.request(method, path, content=b"x", headers={"Origin": ORIGIN})
        edit = {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "Hi"}
        # Edits without the viewer's origin or without its token write nothing.
        assert client.post("/api/edit", json={"token": token, **edit}).status_code == 403
        assert (
            client.post(
                "/api/edit", json={"token": "x" + token, **edit}, headers={"Origin": ORIGIN}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/edit",
                json={"token": token, **edit},
                headers={"Origin": "http://evil.example"},
            ).status_code
            == 403
        )
    assert folder_hashes(plan_repo) == before
    assert git(plan_repo, "status", "--porcelain") == ""


def test_snapshot_is_gzipped_when_accepted(plan_repo: Path) -> None:
    with TestClient(create_app(plan_repo, stub_build_snapshot)) as client:
        wait_first_build(client)
        service = client.app.state.service  # type: ignore[attr-defined]
        zipped = client.get("/api/snapshot", headers={"Accept-Encoding": "gzip"})
        assert zipped.status_code == 200
        assert zipped.headers["content-encoding"] == "gzip"
        assert zipped.headers["content-type"].startswith("application/json")
        assert int(zipped.headers["content-length"]) == len(service.current.body_gzip)
        assert len(service.current.body_gzip) < len(service.current.body) / 3
        assert gzip.decompress(service.current.body_gzip) == service.current.body
        plain = client.get("/api/snapshot", headers={"Accept-Encoding": "identity"})
        assert "content-encoding" not in plain.headers
        assert plain.json() == zipped.json()
        assert plain.headers["cache-control"] == "no-cache"


def test_accept_encoding_parsing() -> None:
    assert _accepts_gzip("gzip, deflate, br")
    assert _accepts_gzip("br;q=1.0, gzip;q=0.8")
    assert _accepts_gzip("*")
    assert not _accepts_gzip("gzip;q=0")
    assert not _accepts_gzip("identity")
    assert not _accepts_gzip("")


def test_etag_and_304(plan_repo: Path) -> None:
    with TestClient(create_app(plan_repo)) as client:
        wait_first_build(client)
        first = client.get("/api/snapshot")
        etag = first.headers["etag"]
        assert etag == f'"{first.json()["meta"]["snapshot_id"]}"'
        again = client.get("/api/snapshot", headers={"If-None-Match": etag})
        assert again.status_code == 304
        assert again.content == b""
        other = client.get("/api/snapshot", headers={"If-None-Match": '"older"'})
        assert other.status_code == 200


def test_stub_snapshot_matches_the_contract(plan_repo: Path) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    with TestClient(create_app(plan_repo, stub_build_snapshot)) as client:
        wait_first_build(client)
        snap = client.get("/api/snapshot").json()
    jsonschema.validate(snap, schema)
    meta = snap["meta"]
    assert meta["state"] == "incomplete"  # the stub serves the renovation example
    assert meta["folder"] == str(plan_repo.resolve())
    assert meta["branch"] == "main"
    assert meta["last_change"]["author"] == "Test Author"


def test_default_builder_is_the_real_one(tmp_path: Path) -> None:
    """The service serves the plan computed from the files (not a contract example)."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    folder = tmp_path / "renovation"
    shutil.copytree(FIXTURES / "renovation", folder)
    with TestClient(create_app(folder)) as client:
        wait_first_build(client)
        snap = client.get("/api/snapshot").json()
    jsonschema.validate(snap, schema)
    assert snap["project"]["name"] == "House renovation"
    assert snap["meta"]["folder"] == str(folder.resolve())
    assert snap["meta"]["branch"] is None  # not a Git repository
    assert len(snap["rows"]) > 10


def test_folder_without_plan_is_empty(tmp_path: Path) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    with TestClient(create_app(tmp_path)) as client:
        wait_first_build(client)
        snap = client.get("/api/snapshot").json()
    jsonschema.validate(snap, schema)
    assert snap["meta"]["state"] == "empty"
    assert snap["project"] is None


def test_placeholder_before_first_build_matches_the_contract(plan_repo: Path) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    builder = ContentBuilder()
    builder.gate = threading.Event()
    with TestClient(create_app(plan_repo, builder)) as client:
        response = client.get("/api/snapshot")
        builder.gate.set()
    snap = response.json()
    jsonschema.validate(snap, schema)
    assert snap["meta"]["state"] == "recalculating"
    assert response.headers["etag"] == '"startup-placeholder"'


def test_viewer_placeholder_page_when_not_built(plan_repo: Path, tmp_path: Path) -> None:
    with TestClient(create_app(plan_repo, static_dir=tmp_path / "nothing")) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert "/api/events" in page.text
        token = client.app.state.edit_token  # type: ignore[attr-defined]
        assert f'<head><meta name="planner-edit-token" content="{token}">' in page.text


def test_built_viewer_is_served(plan_repo: Path, tmp_path: Path) -> None:
    static = tmp_path / "static"
    write(static / "index.html", "<!DOCTYPE html><title>viewer</title>")
    write(static / "assets" / "app.js", "console.log('viewer')")
    with TestClient(create_app(plan_repo, static_dir=static)) as client:
        token = client.app.state.edit_token  # type: ignore[attr-defined]
        meta = f'<meta name="planner-edit-token" content="{token}">'
        for path in ("/", "/index.html"):
            page = client.get(path)
            assert page.text == f"<!DOCTYPE html>{meta}<title>viewer</title>"
            assert page.headers["cache-control"] == "no-store"
            assert "text/html" in page.headers["content-type"]
        assert client.get("/assets/app.js").text == "console.log('viewer')"
        assert client.get("/api/snapshot").status_code == 200  # API wins over static
        assert client.get("/nope.js").status_code == 404


def test_snapshot_marks_a_failed_last_build(plan_repo: Path) -> None:
    with TestClient(create_app(plan_repo, ContentBuilder())) as client:
        wait_first_build(client)
        service = client.app.state.service  # type: ignore[attr-defined]
        good = client.get("/api/snapshot")
        write(plan_repo / "plan.yaml", "project: [unclosed\n")
        deadline = time.monotonic() + 15
        while service.last_error is None:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        bad = client.get("/api/snapshot")
        assert bad.headers["x-planner-build"] == "error"
        assert bad.json() == good.json()  # previous snapshot still served


def test_serve_refuses_a_non_local_host(plan_repo: Path) -> None:
    from project_planner.service.server import bind_socket

    with pytest.raises(ValueError, match="localhost"):
        bind_socket("0.0.0.0", 0)
    with pytest.raises(ValueError):
        bind_socket("example.invalid", 0)
