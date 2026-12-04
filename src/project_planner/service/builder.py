"""The service's default snapshot builder: the real one (:mod:`project_planner.snapshot`).

Who fills ``meta``: the builder computes the plan and everything derived from the files
(``fingerprint``, ``state``, ``schema_version``, ``generated_at``); the service owns the live
fields and fills them after each build (``snapshot_id``, ``folder``, ``branch``, and
``last_change`` from Git and the last save it saw). So the builder is called without
``meta_extra`` here; standalone callers (tests, tools) can still give it those values.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

__all__ = ["default_build_snapshot"]


def default_build_snapshot(folder: Path) -> dict[str, Any]:
    """Build the snapshot of ``folder`` with the real builder (``build_snapshot``)."""
    from project_planner.snapshot import build_snapshot  # heavy import, only when building

    return cast(dict[str, Any], build_snapshot(folder))
