"""What every part of the snapshot builder shares: the computed plan and small helpers."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.model import Project
from project_planner.engine.results import ScheduleResult
from project_planner.links import DeliverableLinks, StructureLinks
from project_planner.planfiles.model import LoadedPlan, Problem, Provenance
from project_planner.snapshot.types import Flag, FlagCode
from project_planner.snapshot.types import Provenance as ProvenanceDict
from project_planner.sprints import SprintPlan

__all__ = ["Context", "flag", "provenance_dict", "short_date", "span_text"]


@dataclass(slots=True)
class Context:
    """One build's inputs, computed once.

    Attributes:
        plan: The loaded plan after the links layer (its ``problems`` hold the loader's
            and the links layer's).
        deliverables: The deliverables' links (task and milestone producers).
        structures: The structure tags' links.
        sprints: The sprint layer's results (expanded project and its schedule).
        project: The expanded engine project (sprints, series milestones).
        schedule: Its engine schedule.
        axis: The schedule's working axis.
        hours_per_unit: Hours in one report unit (``cost_report_unit``).
        problems: Every problem of every layer (including report-only ones).
        not_used: Problems whose entry was not used, de-duplicated and sorted.
        names: Item ID -> display name, for every kind of item.
        hidden: Engine nodes that are not rows (sprints, series milestones, anchors).
        sprint_track: Sprint ID -> its track ID (a row).
        row_ids: Row ID -> position in display order (filled by the rows step).
        wbs_numbers: Row ID -> displayed WBS number (filled by the rows step).
    """

    plan: LoadedPlan
    deliverables: DeliverableLinks
    structures: StructureLinks
    sprints: SprintPlan
    project: Project
    schedule: ScheduleResult
    axis: WorkingAxis
    hours_per_unit: Decimal
    problems: tuple[Problem, ...]
    not_used: tuple[Problem, ...]
    names: Mapping[str, str]
    hidden: frozenset[str]
    sprint_track: Mapping[str, str]
    row_ids: dict[str, int] = field(default_factory=dict)
    wbs_numbers: dict[str, str] = field(default_factory=dict)

    by_item: dict[str, list[Problem]] = field(default_factory=dict)
    not_used_by_item: dict[str, list[Problem]] = field(default_factory=dict)
    issues_by_node: dict[str, set[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for issue in self.schedule.issues:
            if issue.object_id is not None:
                self.issues_by_node.setdefault(issue.object_id, set()).add(issue.code)
        for p in self.problems:
            if p.item_id is not None:
                self.by_item.setdefault(p.item_id, []).append(p)
        for p in self.not_used:
            if p.item_id is not None:
                self.not_used_by_item.setdefault(p.item_id, []).append(p)

    def problems_of(self, item_id: str) -> list[Problem]:
        """Every problem (any fallback) concerning ``item_id``."""
        return self.by_item.get(item_id, [])

    def not_used_of(self, item_id: str) -> list[Problem]:
        """Problems with a fallback concerning ``item_id``."""
        return self.not_used_by_item.get(item_id, [])

    def row_of(self, node_id: str) -> str | None:
        """The row standing for an engine node: itself, its track for a sprint, else None."""
        if node_id in self.row_ids:
            return node_id
        return self.sprint_track.get(node_id)

    def label(self, row_id: str) -> str:
        """``"1.2 Strip-out"``: WBS number and name of a row."""
        number = self.wbs_numbers.get(row_id, "")
        name = self.names.get(row_id, row_id)
        return f"{number} {name}".strip()


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def flag(code: FlagCode, severity: str, label: str, text: str) -> Flag:
    """A contract ``Flag``."""
    if severity == "gap":
        return {"code": code, "severity": "gap", "label": label, "text": text}
    if severity == "warning":
        return {"code": code, "severity": "warning", "label": label, "text": text}
    return {"code": code, "severity": "info", "label": label, "text": text}


def provenance_dict(prov: Provenance | None) -> ProvenanceDict | None:
    """Contract ``Provenance`` (keys absent when not recorded), or ``None``."""
    if prov is None:
        return None
    out: ProvenanceDict = {"kind": prov.kind.value}
    if prov.ref is not None:
        out["ref"] = prov.ref
    if prov.quote is not None:
        out["quote"] = prov.quote
    if prov.by is not None:
        out["by"] = prov.by
    if prov.date is not None:
        out["on"] = prov.date.isoformat()
    if prov.note is not None:
        out["note"] = prov.note
    return out


def short_date(moment: dt.datetime | dt.date) -> str:
    """``"Wed 12 May 2027"``."""
    day = moment.date() if isinstance(moment, dt.datetime) else moment
    return f"{_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]} {day.year}"


def span_text(start: dt.datetime, finish: dt.datetime) -> str:
    """``"Wed 12 May 2027"`` or ``"Wed 12 May 2027 – Thu 13 May 2027"``."""
    a, b = short_date(start), short_date(finish)
    return a if a == b else f"{a} – {b}"
