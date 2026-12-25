"""Fixtures of the assistant's acceptance tests (M17, #339): a service with an assistant on it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from .helpers import copy_fixture
from .mcp_client import Assistant


@pytest.fixture
def assistant_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[Path], Assistant]]:
    """Start a service on a plan folder; every service started is stopped at the end."""
    monkeypatch.setenv("PLANNER_CONFIG_DIR", str(tmp_path / "config"))  # its own recent plans
    started: list[Assistant] = []

    def start(folder: Path) -> Assistant:
        assistant = Assistant(folder)
        started.append(assistant)
        assistant.start()
        return assistant

    yield start
    for assistant in started:
        assistant.stop()


@pytest.fixture
def assistant(tmp_path: Path, assistant_on: Callable[[Path], Assistant]) -> Assistant:
    """An assistant connected to a copy of the ``assistant`` fixture."""
    return assistant_on(copy_fixture("assistant", tmp_path))
