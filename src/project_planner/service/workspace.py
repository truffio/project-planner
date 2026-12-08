"""The workspace: the project the service shows now, and switching to another one.

The service starts with one plan folder, or with none (``planner view`` outside a plan: the
viewer shows its start screen). Opening a project from the viewer's File menu builds a new
:class:`PlanService`, editor and edit queue for that folder, makes them current, and stops the
old ones. Their event streams end; each stream then sends ``project`` so every open page
reloads on the new project (``contract/events.md``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .core import PlanService
from .editing import EditQueue, PlanEditor

__all__ = ["Project", "Workspace"]


@dataclass(frozen=True)
class Project:
    """One open plan folder: its service (snapshots, events), editor and edit queue."""

    service: PlanService
    editor: PlanEditor
    queue: EditQueue

    @property
    def folder(self) -> Path:
        return self.service.folder


class Workspace:
    """The current project (or none) of a running service; thread-safe."""

    def __init__(self, make_project: Callable[[Path], Project], folder: Path | None) -> None:
        self._make = make_project
        self._lock = threading.Lock()
        self._started = False
        #: Counts the projects opened; a stream that sees it change tells its page to reload.
        self.generation = 0
        self.project: Project | None = make_project(folder) if folder is not None else None

    def start(self) -> None:
        with self._lock:
            self._started = True
            project = self.project
        if project is not None:
            project.service.start()

    def stop(self) -> None:
        with self._lock:
            self._started = False
            project = self.project
        if project is not None:
            project.service.stop()

    def close_streams(self) -> None:
        project = self.project
        if project is not None:
            project.service.close_streams()

    def open(self, folder: Path) -> Project:
        """Make ``folder`` the current project (a new service), stop the old one; blocking."""
        new = self._make(folder)
        with self._lock:
            started = self._started
        if started:
            new.service.start()
        with self._lock:
            old, self.project = self.project, new
            self.generation += 1
        if old is not None:
            old.service.close_streams()
            old.service.stop()
        return new
