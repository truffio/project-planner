"""Server-Sent Events over a real uvicorn server on a free localhost port."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import httpx

from project_planner.service import create_app

from .conftest import ContentBuilder, SSEClient, git, write


def test_event_stream_follows_saves_and_branch_switches(plan_repo: Path, live_server) -> None:
    git(plan_repo, "branch", "feature/x")
    live = live_server(create_app(plan_repo, ContentBuilder()))
    sse = SSEClient(live.url + "/api/events")
    try:
        assert sse.status == 200
        assert sse.headers["content-type"].startswith("text/event-stream")
        first = sse.next()
        assert first == {"retry": "2000"}
        status = sse.next()  # on connect: current status
        if status["event"] == "recalculating":
            status = sse.next("ready")
        assert status["event"] == "ready"
        time.sleep(0.5)

        write(plan_repo / "wbs" / "10-design.yaml", "tasks:\n  - id: D1\n    duration: 9d\n")
        changed = sse.next()
        assert changed["event"] == "changed"
        assert changed["data"]["author"] == "file"
        assert changed["data"]["files"] == ["wbs/10-design.yaml"]
        recalc = sse.next()
        assert recalc["event"] == "recalculating"
        assert recalc["data"] == {"reason": "files_changed", "files": ["wbs/10-design.yaml"]}
        ready = sse.next()
        assert ready["event"] == "ready"
        assert int(ready["id"]) > int(recalc["id"]) > int(status["id"])

        with httpx.Client() as client:
            snap = client.get(live.url + "/api/snapshot")
            assert snap.headers["content-encoding"] == "gzip"
            assert snap.headers["etag"] == f'"{ready["data"]["snapshot_id"]}"'
            assert "9d" in snap.json()["meta"]["fingerprint"]

        git(plan_repo, "checkout", "-q", "feature/x")
        branch = sse.next()
        if branch.get("event") == "changed":  # the checkout changed a plan file
            branch = sse.next()
        assert branch == {
            "id": branch["id"],
            "event": "branch",
            "data": {"branch": "feature/x", "previous": "main"},
        }
        recalc = sse.next()
        assert recalc["data"]["reason"] == "branch_changed"
        assert sse.next()["event"] == "ready"
    finally:
        live.stop()
        sse.close()
    assert sse.closed.is_set()


def test_ping_comments_keep_the_stream_alive(plan_repo: Path, live_server) -> None:
    live = live_server(create_app(plan_repo, ContentBuilder(), ping_interval=0.3))
    sse = SSEClient(live.url + "/api/events")
    try:
        assert sse.next("comment", timeout=5) == {"comment": "ping"}
    finally:
        live.stop()
        sse.close()


def test_shutdown_with_open_streams_is_clean(plan_repo: Path, live_server) -> None:
    before = {t.ident for t in threading.enumerate()}
    live = live_server(create_app(plan_repo, ContentBuilder()))
    clients = [SSEClient(live.url + "/api/events") for _ in range(3)]
    for c in clients:
        c.next("ready")
    t0 = time.monotonic()
    live.stop()
    assert time.monotonic() - t0 < 5  # streams are ended, not waited for
    for c in clients:
        assert c.closed.wait(5)
        c.close()
    assert not live.service.threads_alive
    time.sleep(0.2)
    leftover = [t for t in threading.enumerate() if t.ident not in before and t.is_alive()]
    assert leftover == []
