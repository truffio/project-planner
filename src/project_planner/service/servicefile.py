"""``.planner/service.json``: how an assistant's bridge finds the service of a plan folder (M09).

While a service shows a plan folder, the folder holds ``.planner/service.json`` (D66; plan §2,
"Access" and "Bridge")::

    {
      "service": "project-planner",
      "version": "3.0.0",
      "pid": 12345,                         # the service's process
      "host": "127.0.0.1",
      "port": 8765,
      "url": "http://127.0.0.1:8765/",      # the viewer
      "mcp": "http://127.0.0.1:8765/mcp",   # the assistant's endpoint
      "token": "...",                       # send as Authorization: Bearer <token> on /mcp
      "folder": "C:\\Plans\\House",
      "started": "2026-12-13T10:15:00+01:00",
      "idle_stop": 1800                     # seconds; null when the service never stops alone
    }

* Written when the service starts (and when another project is opened from the File menu or
  through ``/mcp``: the old folder's file is removed, the new folder's written), removed when it
  stops. A file left by a service that crashed names a process that is gone or a port that does
  not answer: the bridge (M10) treats it as stale.
* Written atomically (a temporary file, then a replace), readable by the user only where the
  system has such permissions; no handle stays open. ``.planner/.gitignore`` (``*``) keeps the
  folder out of Git; the watcher ignores ``.planner/``.
* Removed only when it is still this service's (same token): a second service on the same
  folder that started later keeps its own file.

:func:`read_service_file` is for the bridge.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import __version__

__all__ = [
    "SERVICE_DIR",
    "SERVICE_FILE",
    "ServiceAddress",
    "ServiceFile",
    "read_service_file",
    "service_file_path",
]

#: The service's folder inside a plan folder, and the file in it.
SERVICE_DIR = ".planner"
SERVICE_FILE = "service.json"
_GITIGNORE = "*\n"

log = logging.getLogger(__name__)


def service_file_path(folder: str | os.PathLike[str]) -> Path:
    """``<folder>/.planner/service.json``."""
    return Path(folder) / SERVICE_DIR / SERVICE_FILE


def read_service_file(folder: str | os.PathLike[str]) -> dict[str, Any] | None:
    """The service file of ``folder``, or ``None`` when there is none or it cannot be read."""
    try:
        data = json.loads(service_file_path(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


@dataclass(frozen=True)
class ServiceAddress:
    """Where the service listens."""

    host: str
    port: int

    @property
    def base(self) -> str:
        shown = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{shown}:{self.port}"


def _write_private(path: Path, data: bytes, attempts: int = 20) -> None:
    """Write ``data`` to ``path`` atomically, the new file readable by the owner only (POSIX)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        for attempt in range(attempts):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows: a reader has the file open for a moment
                if attempt == attempts - 1:
                    raise
                time.sleep(0.05)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def _remove(path: Path, attempts: int = 20) -> None:
    for attempt in range(attempts):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


class ServiceFile:
    """Keeps ``.planner/service.json`` of the folder shown, for one running service."""

    def __init__(
        self, address: ServiceAddress, token: str, idle_stop: float | None = None
    ) -> None:
        self.address = address
        self.token = token
        self.idle_stop = idle_stop
        self.started = datetime.now().astimezone().isoformat(timespec="seconds")
        self._lock = threading.Lock()
        self.folder: Path | None = None

    def content(self, folder: Path) -> dict[str, Any]:
        base = self.address.base
        return {
            "service": "project-planner",
            "version": __version__,
            "pid": os.getpid(),
            "host": self.address.host,
            "port": self.address.port,
            "url": f"{base}/",
            "mcp": f"{base}/mcp",
            "token": self.token,
            "folder": str(folder),
            "started": self.started,
            "idle_stop": self.idle_stop,
        }

    def publish(self, folder: Path | None) -> None:
        """Make ``folder`` the folder whose file names this service (``None``: none)."""
        with self._lock:
            old, self.folder = self.folder, folder
            if old is not None and old != folder:
                self._withdraw(old)
            if folder is not None:
                self._write(folder)

    def withdraw(self) -> None:
        """Remove the file (the service stops)."""
        with self._lock:
            old, self.folder = self.folder, None
            if old is not None:
                self._withdraw(old)

    def _write(self, folder: Path) -> None:
        directory = folder / SERVICE_DIR
        try:
            directory.mkdir(exist_ok=True)
            ignore = directory / ".gitignore"
            if not ignore.exists():
                ignore.write_text(_GITIGNORE, encoding="utf-8", newline="\n")
            data = json.dumps(self.content(folder), indent=2).encode("utf-8") + b"\n"
            _write_private(directory / SERVICE_FILE, data)
        except OSError:
            # A read-only plan folder still shows; only the bridge cannot find the service.
            log.warning("could not write %s", directory / SERVICE_FILE, exc_info=True)

    def _withdraw(self, folder: Path) -> None:
        current = read_service_file(folder)
        if current is None or current.get("token") != self.token:
            return  # not ours any more (another service on the same folder)
        try:
            _remove(service_file_path(folder))
        except OSError:
            log.warning("could not remove %s", service_file_path(folder), exc_info=True)
