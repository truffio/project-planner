"""Build time of the snapshot on 10,000 tasks (M08, #330; D41).

The plan is the ``assistant`` fixture's 10,000-task variant (``make_large.py``). D41 allows 5 s
from a saved file to the snapshot on screen, of which the build is the largest part
(``docs/performance.md``: about 2.4 s warm, 3.0 s cold before M08). The stages M08 added
(fingerprints, origins, the proposed list) must stay a small part of it. Run with
``pytest -m perf tests/snapshot/test_perf.py -s``.
"""

from __future__ import annotations

import importlib.util
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from project_planner.planfiles import load_folder
from project_planner.snapshot import _fingerprints
from project_planner.snapshot.build import build_snapshot

pytestmark = pytest.mark.perf

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "assistant"

TASKS = 10_000
BUILD_BUDGET = 5.0
"""D41: save -> screen within 5 s; the build alone must leave room for the rest."""
ADDED_COLD = 1.0
ADDED_WARM = 0.5


@pytest.fixture(scope="module")
def large(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    spec = importlib.util.spec_from_file_location("assistant_make_large", FIXTURE / "make_large.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module.make_large(tmp_path_factory.mktemp("large") / "plan", tasks=TASKS)


def best_of(runs: int, call) -> float:  # type: ignore[no-untyped-def]
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        call()
        best = min(best, time.perf_counter() - start)
    return best


def test_build_of_10k_tasks_is_within_the_budget(large: Path) -> None:
    snapshot = build_snapshot(large, meta_extra={"in_git": False})
    assert len(snapshot["rows"]) >= TASKS
    seconds = best_of(3, lambda: build_snapshot(large, meta_extra={"in_git": False}))
    print(
        f"\nbuild_snapshot, {len(snapshot['rows'])} rows: {seconds:.2f} s (budget {BUILD_BUDGET})"
    )
    assert seconds < BUILD_BUDGET


def test_every_row_is_fingerprinted_and_the_proposed_list_is_complete(large: Path) -> None:
    snapshot = build_snapshot(large, meta_extra={"in_git": False})
    assert all(len(r["fingerprint"]) == 12 for r in snapshot["rows"])
    # about a third of the generated tasks carry a proposed estimate, plus the fixture's seven
    proposed = snapshot["proposed"]
    assert len(proposed) > TASKS // 4
    assert [p["item"] for p in proposed[:3]] == ["T-DEMO", "T-REWIRE", "T-PLASTER"]
    assert proposed[-1]["item"] == "ASM-001"


def test_fingerprints_of_10k_rows_cold_and_warm(large: Path) -> None:
    plan = load_folder(large)
    items = [(info.location.file, wid) for wid, info in plan.wbs.items()]

    def run() -> int:
        prints = _fingerprints.PlanPrints(large)
        return sum(1 for file, wid in items if prints.item(file, wid) is not None)

    _fingerprints._file_prints.cache_clear()
    start = time.perf_counter()
    assert run() == len(items)
    cold = time.perf_counter() - start
    warm = best_of(3, run)
    print(f"\nfingerprints of {len(items)} items: cold {cold:.2f} s, warm {warm:.2f} s")
    assert cold < ADDED_COLD
    assert warm < ADDED_WARM
