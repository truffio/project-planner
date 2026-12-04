"""Performance benchmarks (T42). Run with ``pytest -m perf tests/perf -s``.

Measures the engine operations on generated projects of 1k, 10k and
50k tasks, prints a results table, and asserts only the spec 4.1 targets for 10k
(schedule < 2 s, leveling < 30 s). Everything else is recorded, not asserted.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from project_planner.engine import schedule as engine_schedule

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from generate_large_project import generate  # noqa: E402

pytestmark = pytest.mark.perf

SIZES = (1_000, 10_000, 50_000)
SEED = 0
SCHEDULE_TARGET_10K = 2.0
LEVEL_TARGET_10K = 30.0

RESULTS: dict[int, dict[str, float]] = {}
OPS = (
    "generate",
    "schedule",
    "level",
)


def _time(fn: Callable[[], object], repeats: int) -> float:
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best


def _print_table() -> None:
    sizes = sorted(RESULTS)
    lines = [
        "",
        "Benchmark results (seconds, best of N)",
        f"{'operation':<16}" + "".join(f"{n:>12,}" for n in sizes),
    ]
    for op in OPS:
        row = "".join(
            f"{RESULTS[n][op]:>12.4f}" if op in RESULTS[n] else f"{'-':>12}" for n in sizes
        )
        lines.append(f"{op:<16}{row}")
    print("\n".join(lines))


@pytest.mark.parametrize("n", SIZES)
def test_benchmark(n: int) -> None:
    repeats = 1 if n >= 50_000 else 3
    res: dict[str, float] = {}
    RESULTS[n] = res

    t0 = time.perf_counter()
    project = generate(n, SEED)
    res["generate"] = time.perf_counter() - t0

    base = engine_schedule.schedule(project)
    assert base.complete
    res["schedule"] = _time(lambda: engine_schedule.schedule(project), repeats)
    res["level"] = _time(lambda: engine_schedule.level(project, base), repeats)

    _print_table()
    if n == 10_000:
        assert res["schedule"] < SCHEDULE_TARGET_10K, f"schedule 10k took {res['schedule']:.2f}s"
        assert res["level"] < LEVEL_TARGET_10K, f"level 10k took {res['level']:.2f}s"
