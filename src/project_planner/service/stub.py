"""STUB snapshot builder -- for tests only; the service uses the real builder by default.

It does **not** read the plan. It returns the contract example ``contract/examples/
renovation.json`` for a folder with a ``plan.yaml`` and ``empty.json`` for a folder without
one, with ``meta`` adjusted (folder, fingerprint of the folder's files, time). Useful where a
test needs a known, fast snapshot without real plan files (source checkout only).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from .placeholder import placeholder_snapshot
from .watch import IGNORED_DIRS

__all__ = ["folder_fingerprint", "stub_build_snapshot"]

_EXAMPLES = Path(__file__).resolve().parents[3] / "contract" / "examples"


@lru_cache(maxsize=4)
def _example(name: str) -> dict[str, Any] | None:
    try:
        with open(_EXAMPLES / name, encoding="utf-8") as fh:
            data: dict[str, Any] = json.load(fh)
            return data
    except (OSError, ValueError):
        return None


def folder_fingerprint(folder: Path) -> str:
    """sha256 over the relative paths and bytes of the folder's files (no ``.git``)."""
    digest = hashlib.sha256()
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != ".git" and d not in IGNORED_DIRS)
        for name in sorted(files):
            path = Path(root) / name
            rel = path.relative_to(folder).as_posix()
            try:
                data = path.read_bytes()
            except OSError:
                continue
            digest.update(rel.encode("utf-8") + b"\0" + data + b"\0")
    return "sha256:" + digest.hexdigest()[:12]


def stub_build_snapshot(folder: Path) -> dict[str, Any]:
    """STUB: return a contract example for ``folder`` (see module docstring)."""
    folder = Path(folder)
    has_plan = (folder / "plan.yaml").is_file()
    example = _example("renovation.json" if has_plan else "empty.json")
    if example is None:  # examples not shipped (installed package): empty placeholder
        snapshot = placeholder_snapshot(str(folder))
        snapshot["meta"]["state"] = "empty"
    else:
        snapshot = copy.deepcopy(example)
    meta = snapshot["meta"]
    meta["folder"] = str(folder)
    meta["fingerprint"] = folder_fingerprint(folder)
    meta["generated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    meta["last_change"] = None  # filled in by the service
    return snapshot
