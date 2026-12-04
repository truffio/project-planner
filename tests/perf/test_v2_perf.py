"""Performance of the file-based toolkit (T16). Run: ``pytest -m perf tests/perf/test_v2_perf.py -s``.

Plan folders of 1k, 10k and 50k tasks come from ``tools/plan_to_yaml.py``. Timed per size:
``load_folder`` (cold: parse cache cleared; cached: second call), the engine schedule,
``build_snapshot`` (cold and warm file cache), the snapshot JSON size (raw and gzip).
On 10k, the save -> ``ready`` -> snapshot-fetched path runs through the real service (uvicorn on a
free port, SSE client). Asserted: 10k load + schedule < 2 s (test objective 62) and
10k save -> snapshot fetched < 5 s (test objective 75). Best of 3 for 1k and 10k, one run for 50k.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
from generate_large_project import generate  # noqa: E402
from plan_to_yaml import write_plan  # noqa: E402
from service.conftest import SSEClient  # noqa: E402

from project_planner.engine import schedule as engine_schedule  # noqa: E402
from project_planner.planfiles import loader as loader_mod  # noqa: E402
from project_planner.planfiles.loader import load_folder  # noqa: E402
from project_planner.service.app import create_app  # noqa: E402
from project_planner.service.server import bind_socket, make_server  # noqa: E402
from project_planner.snapshot import build_snapshot  # noqa: E402

pytestmark = pytest.mark.perf

SIZES = (1_000, 10_000, 50_000)
SEED = 0
LOAD_SCHEDULE_TARGET_10K = 2.0
SAVE_TO_SNAPSHOT_TARGET_10K = 5.0

RESULTS: dict[int, dict[str, float]] = {}
OPS = (
    "load cold",
    "load cached",
    "schedule",
    "load+schedule (cold)",
    "build_snapshot cold",
    "build_snapshot warm",
    "snapshot raw MB",
    "snapshot gzip MB",
    "save -> ready",
    "save -> fetched+parsed",
)


def _best(fn: Callable[[], object], repeats: int) -> float:
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best


def _cold() -> None:
    loader_mod._DEFAULT_LOADER.clear()


def _print_table() -> None:
    sizes = sorted(RESULTS)
    lines = ["", "File-based toolkit benchmarks (seconds, best of N)"]
    lines.append(f"{'operation':<26}" + "".join(f"{n:>12,}" for n in sizes))
    for op in OPS:
        cells = "".join(
            f"{RESULTS[n][op]:>12.4f}" if op in RESULTS[n] else f"{'-':>12}" for n in sizes
        )
        lines.append(f"{op:<26}{cells}")
    print("\n".join(lines))


@pytest.fixture(scope="session")
def plan_folders(tmp_path_factory: pytest.TempPathFactory) -> dict[int, Path]:
    folders: dict[int, Path] = {}
    for n in SIZES:
        out = tmp_path_factory.mktemp(f"plan{n}")
        write_plan(generate(n, SEED), out)
        folders[n] = out
    return folders


@pytest.mark.parametrize("n", SIZES)
def test_pipeline(n: int, plan_folders: dict[int, Path]) -> None:
    folder = plan_folders[n]
    repeats = 1 if n >= 50_000 else 3
    res: dict[str, float] = RESULTS.setdefault(n, {})

    def cold_load() -> None:
        _cold()
        load_folder(folder)

    res["load cold"] = _best(cold_load, repeats)
    load_folder(folder)
    res["load cached"] = _best(lambda: load_folder(folder), repeats)

    plan = load_folder(folder)
    assert not [p for p in plan.problems if p.fallback is not None and p.code.endswith("ERROR")]
    sched = engine_schedule.schedule(plan.project)
    assert sched.complete
    res["schedule"] = _best(lambda: engine_schedule.schedule(plan.project), repeats)

    def cold_load_schedule() -> None:
        _cold()
        engine_schedule.schedule(load_folder(folder).project)

    res["load+schedule (cold)"] = _best(cold_load_schedule, repeats)

    def cold_build() -> None:
        _cold()
        build_snapshot(folder)

    res["build_snapshot cold"] = _best(cold_build, repeats)
    res["build_snapshot warm"] = _best(lambda: build_snapshot(folder), repeats)

    snap = build_snapshot(folder)
    raw = json.dumps(snap, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    res["snapshot raw MB"] = len(raw) / 1e6
    res["snapshot gzip MB"] = len(gzip.compress(raw, 6)) / 1e6

    _print_table()
    if n == 10_000:
        got = res["load+schedule (cold)"]
        assert got < LOAD_SCHEDULE_TARGET_10K, f"10k load+schedule took {got:.2f}s"


# ------------------------------------------------------------------ save -> snapshot via service

DURATION = re.compile(r"duration: (\d+)d")


def _toggle_first_duration(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    def flip(m: re.Match[str]) -> str:
        return f"duration: {8 if m.group(1) == '7' else 7}d"

    new, count = DURATION.subn(flip, text, count=1)
    assert count == 1
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)


def _wait_event(sse: SSEClient, name: str, timeout: float = 60.0) -> dict[str, Any]:
    return sse.next(name, timeout)


@pytest.fixture
def served(plan_folders: dict[int, Path]) -> Iterator[tuple[str, Path]]:
    folder = plan_folders[10_000]
    app = create_app(folder, build_snapshot=build_snapshot)
    sock = bind_socket("127.0.0.1", 0)
    port = sock.getsockname()[1]
    server = make_server(app, log_level="warning", graceful_timeout=3)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}", folder
    finally:
        server.should_exit = True
        thread.join(20)
        sock.close()
        assert not thread.is_alive(), "uvicorn did not stop"


def test_save_to_snapshot_10k(served: tuple[str, Path]) -> None:
    url, folder = served
    target = sorted((folder / "wbs").glob("*.yaml"))[0]
    sse = SSEClient(url + "/api/events")
    try:
        # the startup build of 10k tasks is done when the first real ready arrives
        deadline = time.monotonic() + 90
        service_ready = False
        while not service_ready:
            msg = sse.next("ready", max(1.0, deadline - time.monotonic()))
            service_ready = msg.get("event") == "ready"
        time.sleep(1.0)
        while not sse.events.empty():
            sse.events.get_nowait()

        ready_times: list[float] = []
        fetched_times: list[float] = []
        with httpx.Client(timeout=60.0, headers={"Accept-Encoding": "gzip"}) as client:
            for _ in range(3):
                _toggle_first_duration(target)
                t0 = time.perf_counter()
                msg = _wait_event(sse, "ready")
                t_ready = time.perf_counter() - t0
                response = client.get(url + "/api/snapshot")
                snap = json.loads(response.content)
                t_fetched = time.perf_counter() - t0
                assert response.headers.get("content-encoding") == "gzip"
                assert snap["meta"]["snapshot_id"] == msg["data"]["snapshot_id"]
                ready_times.append(t_ready)
                fetched_times.append(t_fetched)
                time.sleep(1.0)
                while not sse.events.empty():
                    sse.events.get_nowait()
    finally:
        sse.close()

    res = RESULTS.setdefault(10_000, {})
    res["save -> ready"] = min(ready_times)
    res["save -> fetched+parsed"] = min(fetched_times)
    print(f"\nsave -> ready runs: {ready_times}\nsave -> fetched runs: {fetched_times}")
    _print_table()
    assert min(fetched_times) < SAVE_TO_SNAPSHOT_TARGET_10K, (
        f"10k save -> snapshot fetched took {min(fetched_times):.2f}s"
    )
