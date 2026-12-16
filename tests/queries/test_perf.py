"""Questions on the 10,000-task plan answer within 200 ms from a built snapshot (M06 #328).

Run: ``pytest -m perf tests/queries/test_perf.py -s``. The snapshot is built once (not timed);
each question is timed on a fresh snapshot object (the view's lookup maps built as part of the
first question, as after every change of the plan) and again on the same object.
"""

from __future__ import annotations

import copy
import importlib.util
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from project_planner.queries import answer
from project_planner.snapshot import build_snapshot

from .conftest import ASSISTANT

pytestmark = pytest.mark.perf

LIMIT = 0.200


def _make_large() -> Callable[..., Path]:
    spec = importlib.util.spec_from_file_location("make_large", ASSISTANT / "make_large.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.make_large  # type: ignore[no-any-return]


@pytest.fixture(scope="module")
def large(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = _make_large()(tmp_path_factory.mktemp("large") / "plan", tasks=10_000)
    snap = dict(build_snapshot(folder))
    assert snap["totals"]["counts"]["tasks"] == 10_000
    return snap


def _last_task(snap: dict[str, Any]) -> str:
    return str(next(r["id"] for r in reversed(snap["rows"]) if r["kind"] == "task"))


QUESTIONS: list[tuple[str, dict[str, Any]]] = [
    ("plan_overview", {}),
    ("find", {"text": "plaster"}),
    ("find", {"kind": ["task"], "within": "G-WORKS"}),
    ("find", {"text": "zzz-no-match"}),
    ("get_item", {"id": "T-REWIRE"}),
    ("results", {}),
    ("results", {"of": "G-WORKS"}),
    ("results", {"of": "P-BEN", "from": "2027-04-01", "to": "2027-04-30"}),
    ("explain_date", {}),
    ("explain_date", {"id": "T-PLASTER", "which": "start"}),
    ("explain_date", {"id": "G-WORKS"}),
    ("list_proposed", {}),
    ("get_register", {}),
]


@pytest.mark.parametrize(("tool", "args"), QUESTIONS, ids=[f"{t}{a}" for t, a in QUESTIONS])
def test_question_within_200_ms(large: dict[str, Any], tool: str, args: dict[str, Any]) -> None:
    fresh = copy.copy(large)  # a new object: the view is built inside the timed call
    t0 = time.perf_counter()
    first = answer(tool, fresh, args)
    cold = time.perf_counter() - t0
    t0 = time.perf_counter()
    again = answer(tool, fresh, args)
    warm = time.perf_counter() - t0
    print(f"{tool} {args}: {cold * 1000:.1f} ms first, {warm * 1000:.1f} ms again")
    assert first["ok"] and again == first
    assert cold < LIMIT and warm < LIMIT


def test_explaining_the_last_task_within_200_ms(large: dict[str, Any]) -> None:
    fresh = copy.copy(large)
    task = _last_task(fresh)
    t0 = time.perf_counter()
    a = answer("explain_date", fresh, {"id": task})
    elapsed = time.perf_counter() - t0
    print(f"explain_date {task}: {elapsed * 1000:.1f} ms, chain of {len(a['chain'])}")
    assert a["ok"] and a["chain"][-1]["id"] == task
    assert elapsed < LIMIT
