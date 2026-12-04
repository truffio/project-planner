"""Build the ``sprints`` fixture (tests/fixtures/plans/sprints) as a LoadedPlan in code.

The loader (T03) is not available to this task, so the plan is assembled by hand
from the fixture's files (backlog.yaml is read with PyYAML for the backlog only).
T09/T18 re-check the same figures through the real loader.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from project_planner.engine.model import (
    Assignment,
    Calendar,
    Dependency,
    Holiday,
    NodeKind,
    Project,
    Resource,
    SizingMode,
    TimeQty,
    TimeUnit,
    WbsNode,
    days,
)
from project_planner.planfiles.model import (
    BacklogItem,
    BacklogLevel,
    LoadedPlan,
    Placement,
    SourceLocation,
    SprintSeries,
    Track,
    TrackMember,
    dependency_id,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "sprints"
LOC = SourceLocation("sprints.yaml", 1)
LEVELS = (BacklogLevel.EPIC, BacklogLevel.FEATURE, BacklogLevel.SUB_FEATURE)


def parse_estimate(text: str) -> TimeQty:
    m = re.fullmatch(r"([0-9.]+)\s*(pd|d|h)", text)
    assert m, text
    unit = TimeUnit.HOURS if m.group(2) == "h" else TimeUnit.DAYS
    return TimeQty(Decimal(m.group(1)), unit)


def backlog_from(entries: Sequence[Mapping[str, Any]]) -> tuple[BacklogItem, ...]:
    """Backlog items from YAML-like entries (depth-first order)."""
    out: list[BacklogItem] = []

    def walk(items: Sequence[Mapping[str, Any]], parent: str | None, depth: int) -> None:
        for e in items:
            est = e.get("estimate")
            out.append(
                BacklogItem(
                    id=e["id"],
                    name=e.get("name", e["id"]),
                    level=LEVELS[min(depth, 2)],
                    location=SourceLocation("backlog.yaml", len(out) + 1),
                    order=len(out),
                    parent_id=parent,
                    estimate=parse_estimate(str(est)) if est is not None else None,
                    estimate_text=str(est) if est is not None else None,
                    track_id=e.get("track"),
                )
            )
            walk(e.get("items", []), e["id"], depth + 1)

    walk(entries, None, 0)
    return tuple(out)


def fixture_backlog_entries() -> list[dict[str, Any]]:
    data = yaml.safe_load((FIXTURE / "backlog.yaml").read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = data["backlog"]
    return entries


def members(*people: str | tuple[str, int]) -> tuple[TrackMember, ...]:
    out = []
    for p in people:
        pid, pct = (p, 100) if isinstance(p, str) else p
        out.append(TrackMember(pid, LOC, Decimal(pct)))
    return tuple(out)


DEFAULT_PLACEMENTS: dict[str, list[str]] = {
    "A1": ["SF-A01", "SF-A02"],
    "A2": ["SF-A03", "SF-A04"],
    "A3": ["SF-A05", "SF-A06"],
}


def sprints_plan(
    *,
    backlog_entries: list[dict[str, Any]] | None = None,
    placements: Mapping[str, Iterable[str]] | None = None,
    track_a: tuple[TrackMember, ...] | None = None,
    track_b: tuple[TrackMember, ...] | None = None,
    focus_factor: Decimal | None = Decimal("0.8"),
    series_after: bool = True,
    series_start: dt.date | None = None,
    sprint_weeks: int = 2,
    holidays: Iterable[dt.date] = (dt.date(2027, 5, 6),),
    extra_series_deps: Iterable[Dependency] = (),
) -> LoadedPlan:
    """The ``sprints`` fixture as a LoadedPlan, with optional variations."""
    nodes = [
        WbsNode("G-INCEPTION", "Inception", NodeKind.GROUP, None, 0),
        WbsNode("T-WORKSHOP", "Backlog workshop", NodeKind.TASK, "G-INCEPTION", 0,
                SizingMode.DURATION, days(5)),
        WbsNode("M-BACKLOG", "Backlog agreed", NodeKind.MILESTONE, "G-INCEPTION", 1),
        WbsNode("G-DEV", "Development", NodeKind.GROUP, None, 1),
        WbsNode("DEV", "Development sprints", NodeKind.GROUP, "G-DEV", 0),
        WbsNode("A", "Portal team", NodeKind.GROUP, "DEV", 0),
        WbsNode("B", "Back-office team", NodeKind.GROUP, "DEV", 1),
        WbsNode("G-RELEASE", "Release", NodeKind.GROUP, None, 2),
        WbsNode("T-INTEGRATION", "Integration testing", NodeKind.TASK, "G-RELEASE", 0,
                SizingMode.DURATION, days(10)),
        WbsNode("T-ACCEPT", "Acceptance", NodeKind.TASK, "G-RELEASE", 1,
                SizingMode.DURATION, days(5)),
        WbsNode("M-GOLIVE", "Go-live", NodeKind.MILESTONE, "G-RELEASE", 2),
    ]  # fmt: skip
    people = [
        ("P-PO", "Priya", 90), ("P-A1", "Arun", 80), ("P-A2", "Alba", 80),
        ("P-A3", "Amir", 75), ("P-B1", "Bea", 80), ("P-B2", "Bruno", 70),
        ("P-QA", "Quinn", 65),
    ]  # fmt: skip
    project = Project(
        id="BOOK",
        name="Booking platform",
        start=dt.date(2027, 3, 1),
        calendar=Calendar(holidays=tuple(Holiday(d, "holiday") for d in holidays)),
        nodes=tuple(nodes),
        resources=tuple(Resource(i, n, Decimal(r)) for i, n, r in people),
        assignments=(
            Assignment("T-WORKSHOP", "P-PO", Decimal(100)),
            Assignment("T-INTEGRATION", "P-QA", Decimal(100)),
            Assignment("T-ACCEPT", "P-PO", Decimal(100)),
        ),
        dependencies=(
            Dependency(dependency_id("T-WORKSHOP", "M-BACKLOG"), "T-WORKSHOP", "M-BACKLOG"),
            Dependency(dependency_id("T-INTEGRATION", "T-ACCEPT"), "T-INTEGRATION", "T-ACCEPT"),
            Dependency(dependency_id("T-ACCEPT", "M-GOLIVE"), "T-ACCEPT", "M-GOLIVE"),
        ),
    )
    placed = DEFAULT_PLACEMENTS if placements is None else placements
    series = SprintSeries(
        id="DEV",
        name="Development sprints",
        location=LOC,
        sprint_length_weeks=sprint_weeks,
        sprint_length_text=f"{sprint_weeks}w",
        parent_id="G-DEV",
        start=series_start,
        focus_factor=focus_factor,
        tracks=(
            Track(
                "A",
                "Portal team",
                "DEV",
                LOC,
                members("P-A1", "P-A2", "P-A3") if track_a is None else track_a,
            ),
            Track(
                "B",
                "Back-office team",
                "DEV",
                LOC,
                members("P-B1", "P-B2") if track_b is None else track_b,
            ),
        ),  # fmt: skip
        placements=tuple(
            Placement(item, sid, "DEV", SourceLocation("sprints.yaml", 10 + n))
            for n, (sid, items) in enumerate(placed.items())
            for item in items
        ),
    )
    series_deps = [
        Dependency(dependency_id("DEV", "T-INTEGRATION"), "DEV", "T-INTEGRATION"),
    ]
    if series_after:
        series_deps.append(Dependency(dependency_id("M-BACKLOG", "DEV"), "M-BACKLOG", "DEV"))
    series_deps.extend(extra_series_deps)
    entries = fixture_backlog_entries() if backlog_entries is None else backlog_entries
    return LoadedPlan(
        folder=str(FIXTURE),
        format_version="0.1",
        project=project,
        series_dependencies=tuple(series_deps),
        sprint_series=(series,),
        backlog=backlog_from(entries),
    )


def find(entries: list[dict[str, Any]], item_id: str) -> dict[str, Any]:
    for e in entries:
        if e["id"] == item_id:
            return e
        found = find_or_none(e.get("items", []), item_id)
        if found is not None:
            return found
    raise KeyError(item_id)


def find_or_none(entries: list[dict[str, Any]], item_id: str) -> dict[str, Any] | None:
    try:
        return find(entries, item_id)
    except KeyError:
        return None


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)
