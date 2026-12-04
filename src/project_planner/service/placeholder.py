"""The snapshot served before the first build has finished (contract/events.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

__all__ = ["placeholder_snapshot"]


def placeholder_snapshot(folder: str, branch: str | None = None) -> dict[str, Any]:
    """``meta.state = "recalculating"``, ``project = null``, every list empty."""
    return {
        "meta": {
            "schema_version": "1.0",
            "snapshot_id": "startup-placeholder",
            "fingerprint": "",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "state": "recalculating",
            "folder": folder,
            "branch": branch,
            "plan_format": None,
            "last_change": None,
        },
        "project": None,
        "people": [],
        "rows": [],
        "bars": [],
        "dependencies": [],
        "calendar": {"start": None, "end": None, "non_working": []},
        "loading": {"people": [], "needs": []},
        "team": {"team_size": "0", "named": [], "needs": []},
        "requirements": {"files": [], "records": [], "tasks_without_requirement": []},
        "deliverables": [],
        "sprints": {"series": [], "backlog": []},
        "problems": [],
        "gaps": [],
        "totals": {
            "start": None,
            "finish": None,
            "finish_complete": False,
            "working_span_days": None,
            "calendar_span_days": None,
            "effort_days": None,
            "effort_complete": True,
            "cost": None,
            "cost_complete": True,
            "work": None,
            "missing_rates": [],
            "counts": {
                "nodes": 0,
                "tasks": 0,
                "milestones": 0,
                "gaps": 0,
                "not_shown": 0,
                "sprint_series": 0,
                "sprints": 0,
                "deliverables": 0,
            },
        },
    }
