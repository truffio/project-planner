"""Service core: save -> recalculating -> ready, bursts, branch switches, bad files, shutdown."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from project_planner.service.core import BUILD_DELAY_ENV, PlanService

from .conftest import (
    ContentBuilder,
    drain,
    files_of,
    git,
    next_event,
    wait_for,
    write,
)


def test_startup_placeholder_then_first_snapshot(plan_repo: Path) -> None:
    builder = ContentBuilder()
    builder.gate = threading.Event()
    service = PlanService(plan_repo, builder)
    try:
        sub = service.subscribe()
        first = next_event(sub)
        assert first.name == "recalculating"
        assert first.data == {"reason": "startup", "files": []}
        service.start()
        time.sleep(0.2)
        # Before the first build finishes: the placeholder.
        placeholder = service.current.json()
        assert placeholder["meta"]["state"] == "recalculating"
        assert placeholder["project"] is None
        assert placeholder["rows"] == []
        assert placeholder["calendar"]["start"] is None
        assert service.building
        builder.gate.set()
        ready, seen = wait_for(sub, "ready")
        assert [e.name for e in seen] == ["recalculating", "ready"]  # status replayed + build
        snap = service.current.json()
        assert ready.data == {"snapshot_id": snap["meta"]["snapshot_id"], "state": "ready"}
        assert snap["meta"]["branch"] == "main"
        assert files_of(snap)["wbs/10-design.yaml"].startswith("tasks:")
    finally:
        service.stop()
    assert not service.threads_alive


def test_save_pushes_recalculating_then_ready_with_new_snapshot(
    plan_repo: Path, start_service
) -> None:
    service, sub = start_service(plan_repo, ContentBuilder())
    before = service.current.snapshot_id
    write(plan_repo / "wbs" / "20-construction.yaml", "tasks:\n  - id: C1\n    duration: 8d\n")
    changed = next_event(sub)  # M09: a change seen in the files, announced first
    assert changed.name == "changed"
    assert changed.data == {
        "author": "file",
        "items": [],
        "summary": "wbs/20-construction.yaml changed",
        "files": ["wbs/20-construction.yaml"],
    }
    recalc = next_event(sub)
    assert recalc.name == "recalculating"
    assert recalc.id > changed.id
    assert recalc.data == {"reason": "files_changed", "files": ["wbs/20-construction.yaml"]}
    ready = next_event(sub)
    assert ready.name == "ready"
    assert ready.id > recalc.id
    snap = service.current.json()
    assert ready.data["snapshot_id"] == snap["meta"]["snapshot_id"] != before
    assert "8d" in files_of(snap)["wbs/20-construction.yaml"]
    # last change: the uncommitted save (author unknown until committed)
    assert snap["meta"]["last_change"]["file"] == "wbs/20-construction.yaml"
    assert snap["meta"]["last_change"]["author"] is None
    assert snap["meta"]["last_change"]["by"] == "file"
    assert snap["meta"]["last_change"]["summary"] == "wbs/20-construction.yaml changed"
    assert drain(sub, 0.8) == []  # exactly one build for one save


def test_last_change_comes_from_git_log(plan_repo: Path, start_service) -> None:
    service, sub = start_service(plan_repo, ContentBuilder())
    last = service.current.json()["meta"]["last_change"]
    assert last["author"] == "Test Author"
    assert last["file"] in {"plan.yaml", "wbs/10-design.yaml", "wbs/20-construction.yaml"}
    assert last["time"][4] == "-" and last["time"][10] == "T"


def test_burst_of_ten_saves_gives_one_or_two_builds(plan_repo: Path, start_service) -> None:
    builder = ContentBuilder(delay=0.2)
    service, sub = start_service(plan_repo, builder)
    calls_before = builder.calls
    for i in range(10):
        write(plan_repo / "wbs" / f"3{i}-extra.yaml", f"tasks:\n  - id: X{i}\n    duration: 1d\n")
        time.sleep(0.05)
    events = drain(sub, 2.0)
    announced = [e for e in events if e.name == "changed"]
    assert all(e.data["author"] == "file" for e in announced)
    assert {f for e in announced for f in e.data["files"]} == {
        f"wbs/3{i}-extra.yaml" for i in range(10)
    }
    events = [e for e in events if e.name != "changed"]
    names = [e.name for e in events]
    builds = builder.calls - calls_before
    assert 1 <= builds <= 2, names
    assert names == ["recalculating", "ready"] * builds
    assert builder.max_active == 1
    assert service.max_concurrent_builds == 1
    listed = {f for e in events if e.name == "recalculating" for f in e.data["files"]}
    assert listed == {f"wbs/3{i}-extra.yaml" for i in range(10)}
    assert len(files_of(service.current.json())) == 13  # the last state is built


def test_changes_during_a_build_cause_exactly_one_more_build(
    plan_repo: Path, start_service
) -> None:
    builder = ContentBuilder()
    service, sub = start_service(plan_repo, builder)
    builder.gate = threading.Event()
    write(plan_repo / "plan.yaml", "project:\n  name: Renovation v2\n")
    wait_for(sub, "recalculating")
    time.sleep(0.2)  # the build is now blocked on the gate
    for i in range(5):  # several groups of changes while it runs
        write(plan_repo / "wbs" / "10-design.yaml", f"tasks:\n  - id: D1\n    duration: {i}d\n")
        time.sleep(0.35)
    time.sleep(0.8)  # let the watcher report the last write before the build is released
    builder.gate.set()
    events = [e for e in drain(sub, 2.0) if e.name != "changed"]
    assert [e.name for e in events] == ["ready", "recalculating", "ready"], events
    assert builder.max_active == 1
    assert "duration: 4d" in files_of(service.current.json())["wbs/10-design.yaml"]


def test_branch_switch_pushes_branch_event(plan_repo: Path, start_service) -> None:
    git(plan_repo, "checkout", "-q", "-b", "feature/x")
    write(plan_repo / "wbs" / "20-construction.yaml", "tasks:\n  - id: C9\n    duration: 2d\n")
    git(plan_repo, "commit", "-q", "-am", "feature change")
    git(plan_repo, "checkout", "-q", "main")
    service, sub = start_service(plan_repo, ContentBuilder())
    assert service.current.json()["meta"]["branch"] == "main"

    git(plan_repo, "checkout", "-q", "feature/x")
    branch, seen = wait_for(sub, "branch")
    assert [e.name for e in seen if e.name != "changed"] == ["branch"]  # files changed too
    assert branch.data == {"branch": "feature/x", "previous": "main"}
    recalc = next_event(sub)
    assert recalc.name == "recalculating"
    assert recalc.data["reason"] == "branch_changed"
    wait_for(sub, "ready")
    drain(sub, 1.0)  # any trailing build from late file events
    snap = service.current.json()
    assert snap["meta"]["branch"] == "feature/x"
    assert "C9" in files_of(snap)["wbs/20-construction.yaml"]

    # detached HEAD: branch becomes null
    git(plan_repo, "checkout", "-q", "--detach", "main")
    branch, _ = wait_for(sub, "branch")
    assert branch.data == {"branch": None, "previous": "feature/x"}
    wait_for(sub, "ready")
    drain(sub, 1.0)
    snap = service.current.json()
    assert snap["meta"]["branch"] is None
    assert "C1" in files_of(snap)["wbs/20-construction.yaml"]


def test_half_written_file_gives_error_and_keeps_previous_snapshot(
    plan_repo: Path, start_service
) -> None:
    service, sub = start_service(plan_repo, ContentBuilder())
    good = service.current
    write(plan_repo / "wbs" / "20-construction.yaml", "tasks:\n  - id: C1\n    duration: [5d\n")
    error, seen = wait_for(sub, "error")
    assert [e.name for e in seen] == ["changed", "recalculating", "error"]
    assert "could not be calculated" in error.data["message"]
    assert "Traceback" in error.data["detail"]
    assert service.current is good  # previous snapshot still served
    assert service.last_error is not None
    assert drain(sub, 0.8) == []

    # a client connecting now hears: current snapshot, then the error
    late = service.subscribe()
    assert [next_event(late).name, next_event(late).name] == ["ready", "error"]

    write(plan_repo / "wbs" / "20-construction.yaml", "tasks:\n  - id: C1\n    duration: 6d\n")
    ready, seen = wait_for(sub, "ready")
    assert [e.name for e in seen] == ["changed", "recalculating", "ready"]
    assert service.last_error is None
    assert "6d" in files_of(service.current.json())["wbs/20-construction.yaml"]
    assert service.threads_alive


def test_unreadable_return_value_is_an_error_not_a_crash(plan_repo: Path, start_service) -> None:
    results: list[object] = []

    def builder(folder: Path) -> dict[str, object]:
        if results:
            return {"meta": {"state": "ready"}, "bad": {1, 2}}  # not JSON-serialisable
        results.append(1)
        return ContentBuilder()(folder)

    service, sub = start_service(plan_repo, builder)
    write(plan_repo / "plan.yaml", "project:\n  name: x\n")
    error, _ = wait_for(sub, "error")
    assert "TypeError" in error.data["message"]
    assert service.threads_alive


def test_git_internals_and_editor_temp_files_are_ignored(plan_repo: Path, start_service) -> None:
    builder = ContentBuilder()
    service, sub = start_service(plan_repo, builder)
    calls = builder.calls
    write(plan_repo / ".git" / "info" / "scratch", "x")
    write(plan_repo / ".git" / "objects" / "ab" / "cdef", "x")
    write(plan_repo / "wbs" / ".10-design.yaml.swp", "x")
    write(plan_repo / "wbs" / "10-design.yaml~", "x")
    write(plan_repo / ".#plan.yaml", "x")
    write(plan_repo / "notes.tmp", "x")
    write(plan_repo / "node_modules" / "pkg" / "a.yaml", "x")
    assert drain(sub, 1.5) == []
    assert builder.calls == calls


def test_commit_is_seen_through_the_branch_ref(plan_repo: Path, start_service) -> None:
    service, sub = start_service(plan_repo, ContentBuilder())
    write(plan_repo / "plan.yaml", "project:\n  name: Renovation, committed\n")
    wait_for(sub, "ready")
    drain(sub, 0.8)
    git(plan_repo, "commit", "-q", "-am", "rename project")
    wait_for(sub, "ready")
    drain(sub, 0.8)
    last = service.current.json()["meta"]["last_change"]
    assert last == {"file": "plan.yaml", "time": last["time"], "author": "Test Author"}


def test_folder_without_git(tmp_path: Path, start_service) -> None:
    folder = tmp_path / "loose"
    folder.mkdir()
    write(folder / "plan.yaml", "project:\n  name: Loose\n")
    service, sub = start_service(folder, ContentBuilder())
    snap = service.current.json()
    assert snap["meta"]["branch"] is None
    assert snap["meta"]["last_change"] is None
    write(folder / "plan.yaml", "project:\n  name: Loose 2\n")
    wait_for(sub, "ready")
    assert service.current.json()["meta"]["last_change"]["file"] == "plan.yaml"


def test_build_delay_hook_keeps_recalculating_visible(
    plan_repo: Path, start_service, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, sub = start_service(plan_repo, ContentBuilder())
    previous = service.current
    monkeypatch.setenv(BUILD_DELAY_ENV, "700")
    write(plan_repo / "plan.yaml", "project:\n  name: Delayed\n")
    recalc, _ = wait_for(sub, "recalculating")
    t0 = time.monotonic()
    time.sleep(0.3)
    assert service.building
    assert service.current is previous  # previous results stay served meanwhile
    late = service.subscribe()  # a client connecting now is told "recalculating"
    assert next_event(late).name == "recalculating"
    wait_for(sub, "ready")
    assert time.monotonic() - t0 >= 0.35


def test_stop_ends_threads_and_streams(plan_repo: Path) -> None:
    before = {t.name for t in threading.enumerate()}
    service = PlanService(plan_repo, ContentBuilder(delay=0.5))
    sub = service.subscribe()
    service.start()
    assert service.wait_watching(10)
    wait_for(sub, "recalculating")
    service.stop()  # in the middle of the startup build
    assert not service.threads_alive
    events = []
    while True:
        event = sub.get(timeout=5)
        if event is None:
            break
        events.append(event)
    assert {t.name for t in threading.enumerate()} - before <= set()
    service.stop()  # twice is fine
    closed = service.subscribe()
    assert closed.get(timeout=1) is None
