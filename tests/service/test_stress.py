"""Stress: 200 random saves over about 20 s with a slow builder.

Every snapshot ever served must equal a state the folder actually passed through (in order),
builds never overlap, and the final state is always built (no lost last update).
Marked ``slow`` (about 25 s); it runs in the default suite. Skip it with ``-m "not slow"``.
"""

from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from project_planner.service.core import PlanService

from .conftest import content_snapshot, drain, wait_for, write

FILES = [f"wbs/{i}0-part.yaml" for i in range(1, 6)]
VALUE = re.compile(r"^v: (\d+)\n$")


class SlowStableBuilder:
    """Reads every file until two consecutive reads agree, then works slowly (0.3 s)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.built: list[dict[str, int]] = []

    def _read(self, folder: Path) -> dict[str, int] | None:
        out: dict[str, int] = {}
        for rel in FILES:
            match = VALUE.match((folder / rel).read_text(encoding="utf-8"))
            if match is None:
                return None  # caught mid-write
            out[rel] = int(match.group(1))
        return out

    def __call__(self, folder: Path) -> dict[str, Any]:
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            state: dict[str, int] | None = None
            while True:
                first = self._read(folder)
                time.sleep(0.01)
                second = self._read(folder)
                if first is not None and first == second:
                    state = first
                    break
            time.sleep(0.3)
            with self.lock:
                self.built.append(state)
            return content_snapshot(state, folder)  # type: ignore[arg-type]
        finally:
            with self.lock:
                self.active -= 1


@pytest.mark.slow
def test_random_saves_never_lose_the_last_update(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    for rel in FILES:
        write(folder / rel, "v: 0\n")
    write(folder / "plan.yaml", "project:\n  name: Stress\n")
    history: list[dict[str, int]] = [dict.fromkeys(FILES, 0)]
    rng = random.Random(1234)

    builder = SlowStableBuilder()
    service = PlanService(folder, builder)
    sub = service.subscribe()
    served: list[str] = []  # fingerprints of snapshots seen by a polling "client"
    stop_polling = threading.Event()

    def poll() -> None:
        while not stop_polling.is_set():
            current = service.current
            if current.build_number > 0:
                served.append(current.json()["meta"]["fingerprint"])
            time.sleep(0.05)

    try:
        service.start()
        assert service.wait_watching(10)
        wait_for(sub, "ready")
        poller = threading.Thread(target=poll, daemon=True)
        poller.start()

        state = dict(history[0])
        deadline = time.monotonic() + 20
        for seq in range(1, 201):
            rel = rng.choice(FILES)
            write(folder / rel, f"v: {seq}\n")
            state[rel] = seq
            history.append(dict(state))
            # mostly quick saves, sometimes a pause long enough for a build
            pause = rng.choice([0.0, 0.02, 0.05, 0.05, 0.1, 0.25])
            remaining = (deadline - time.monotonic()) / max(1, 200 - seq)
            time.sleep(min(pause, max(0.0, remaining * 2)))

        final = history[-1]
        end = time.monotonic() + 20
        while json.loads(service.current.json()["meta"]["fingerprint"]) != final:
            assert time.monotonic() < end, "the final state was never built"
            time.sleep(0.05)
        events = [e for e in drain(sub, 1.5) if e.name != "changed"]  # announced saves (M09)
        stop_polling.set()
        poller.join(5)

        # the last thing said is "ready" for the final state
        assert events, "no events after the burst"
        assert events[-1].name == "ready"
        assert events[-1].data["snapshot_id"] == service.current.snapshot_id
        assert json.loads(service.current.json()["meta"]["fingerprint"]) == final
        assert all(e.name in {"recalculating", "ready"} for e in events)

        # never two builds at once, and far fewer builds than saves
        assert builder.max_active == 1
        assert service.max_concurrent_builds == 1
        assert 2 <= len(builder.built) < 120

        # every build and every served snapshot is a real folder state, in order
        index = {json.dumps(h, sort_keys=True): i for i, h in enumerate(history)}
        positions = [index[json.dumps(b, sort_keys=True)] for b in builder.built]
        assert positions == sorted(positions)
        for fingerprint in served:
            assert json.dumps(json.loads(fingerprint), sort_keys=True) in index
    finally:
        stop_polling.set()
        service.stop()
    assert not service.threads_alive
