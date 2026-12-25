"""An index over one snapshot, built once and shared by every question about it.

The snapshot (``contract/snapshot.schema.json``) is the only input of the read layer: what the
assistant is told is what the viewer shows. :class:`PlanView` adds lookup maps (by ID, children,
dependencies both ways, gaps, register rows) so that each question answers in time on a
10,000-task plan; :func:`view_of` keeps the view of the last snapshot asked about.
"""

from __future__ import annotations

import datetime as dt
import threading
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal
from functools import cached_property
from typing import Any

from project_planner.engine.calendar import WorkingAxis
from project_planner.engine.model import Calendar, CalendarException, Holiday

__all__ = [
    "PlanView",
    "Refused",
    "origin_of",
    "qty_text",
    "view_of",
]

JSON = dict[str, Any]
"""One JSON object of an answer."""


class Refused(Exception):
    """A question the read layer cannot answer; becomes ``{ok: false, refused: {...}}``.

    Attributes:
        code: ``NO_PROJECT``, ``NOT_FOUND``, ``INVALID_VALUE`` or ``INVALID_REQUEST``.
        reason: In plain words, ready to pass on to the owner.
        items: The IDs the reason names.
    """

    def __init__(self, code: str, reason: str, items: Sequence[str] = ()) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.items = tuple(items)

    def answer(self) -> JSON:
        """The refusal as a tool answer."""
        refused: JSON = {"code": self.code, "reason": self.reason}
        if self.items:
            refused["items"] = list(self.items)
        return {"ok": False, "refused": refused}


def origin_of(provenance: Mapping[str, Any] | None) -> JSON | None:
    """A snapshot provenance record as a tool origin ``{kind, by, date, ref, quote, note}``.

    Only the keys present (and not null) are given; ``on`` is renamed ``date``. ``None`` when
    the value has no provenance.
    """
    if not provenance:
        return None
    out: JSON = {"kind": provenance["kind"]}
    for key, name in (("by", "by"), ("on", "date"), ("ref", "ref"), ("quote", "quote")):
        value = provenance.get(key)
        if value is not None:
            out[name] = value
    note = provenance.get("note")
    if note is not None:
        out["note"] = note
    return out


def qty_text(qty: Mapping[str, Any] | None) -> str | None:
    """A time quantity as written: ``{"value": "12", "unit": "d"}`` -> ``"12d"``."""
    if qty is None:
        return None
    return f"{qty['value']}{qty['unit']}"


class PlanView:
    """Lookup maps over one snapshot. Read-only; safe to share between threads once built.

    Raises:
        Refused: ``NO_PROJECT`` when the snapshot holds no plan (state ``empty`` or
            ``recalculating`` before the first build).
    """

    def __init__(self, snapshot: Mapping[str, Any]) -> None:
        self.snapshot = snapshot
        self._lock = threading.Lock()
        self._minutes: dict[str, int] = {}
        project = snapshot.get("project")
        if project is None:
            state = snapshot.get("meta", {}).get("state")
            if state == "recalculating":
                reason = "The plan is still being calculated; ask again in a moment."
            else:
                reason = (
                    "No plan is open: open or create one with the plans tool, or in the viewer."
                )
            raise Refused("NO_PROJECT", reason)
        self.project: Mapping[str, Any] = project
        self.settings: Mapping[str, Any] = project["settings"]
        self.rows: list[Mapping[str, Any]] = list(snapshot.get("rows", ()))
        self.row_by_id: dict[str, Mapping[str, Any]] = {}
        self.row_pos: dict[str, int] = {}
        self.children: dict[str | None, list[str]] = {}
        for i, row in enumerate(self.rows):
            self.row_by_id[row["id"]] = row
            self.row_pos[row["id"]] = i
            self.children.setdefault(row["parent"], []).append(row["id"])
        self.people: list[Mapping[str, Any]] = list(snapshot.get("people", ()))
        self.person_by_id = {p["id"]: p for p in self.people}
        reqs = snapshot.get("requirements") or {}
        self.records: list[Mapping[str, Any]] = list(reqs.get("records", ()))
        self.record_by_id = {r["id"]: r for r in self.records}
        sprints = snapshot.get("sprints") or {}
        self.series: list[Mapping[str, Any]] = list(sprints.get("series", ()))
        self.series_by_id = {s["id"]: s for s in self.series}
        self.track_by_id: dict[str, Mapping[str, Any]] = {}
        self.track_series: dict[str, str] = {}
        self.sprints_by_track: dict[str, list[Mapping[str, Any]]] = {}
        for s in self.series:
            for t in s.get("tracks", ()):
                self.track_by_id[t["id"]] = t
                self.track_series[t["id"]] = s["id"]
            for sp in s.get("sprints", ()):
                self.sprints_by_track.setdefault(sp["track"], []).append(sp)
        self.backlog: list[Mapping[str, Any]] = list(sprints.get("backlog", ()))
        self.backlog_by_id = {b["id"]: b for b in self.backlog}
        self.backlog_children: dict[str | None, list[str]] = {}
        for b in self.backlog:
            self.backlog_children.setdefault(b.get("parent"), []).append(b["id"])
        self.dependencies: list[Mapping[str, Any]] = list(snapshot.get("dependencies", ()))
        self.deps_in: dict[str, list[Mapping[str, Any]]] = {}
        self.deps_out: dict[str, list[Mapping[str, Any]]] = {}
        for d in self.dependencies:
            self.deps_in.setdefault(d["succ"], []).append(d)
            self.deps_out.setdefault(d["pred"], []).append(d)
        self.gaps: list[Mapping[str, Any]] = list(snapshot.get("gaps", ()))
        self.gap_by_item = {g["item"]: g for g in self.gaps}
        register = snapshot.get("register") or {}
        self.register_rows: list[Mapping[str, Any]] = list(register.get("rows", ()))
        self.register_columns: list[Mapping[str, Any]] = list(register.get("columns", ()))
        sow = snapshot.get("sow_register") or {}
        self.sow_register_rows: list[Mapping[str, Any]] = list(sow.get("rows", ()))
        self.sow_register_columns: list[Mapping[str, Any]] = list(sow.get("columns", ()))
        std = snapshot.get("std_register") or {}
        self.std_register_rows: list[Mapping[str, Any]] = list(std.get("rows", ()))
        self.std_register_columns: list[Mapping[str, Any]] = list(std.get("columns", ()))
        #: A record's row and the register it is in (requirements, sow or standards, #377).
        self.register_row_of: dict[str, Mapping[str, Any]] = {}
        self.register_of: dict[str, str] = {}
        for name, rows in (
            ("requirements", self.register_rows),
            ("sow", self.sow_register_rows),
            ("standards", self.std_register_rows),
        ):
            for r in rows:
                if r.get("kind") == "req" and r.get("id"):
                    self.register_row_of[r["id"]] = r
                    self.register_of[r["id"]] = name
        loading = snapshot.get("loading") or {}
        self.loading_by_person = {p["person"]: p for p in loading.get("people", ())}
        self.totals: Mapping[str, Any] = snapshot.get("totals") or {}
        self.calendar_axis: Mapping[str, Any] = snapshot.get("calendar") or {}

    # ------------------------------------------------------------------ items

    def kind_of(self, item_id: str) -> str | None:
        """The item's kind as ``find`` names it, or ``None`` for an unknown ID."""
        row = self.row_by_id.get(item_id)
        if row is not None:
            return str(row["kind"])
        if item_id in self.person_by_id:
            return "person"
        record = self.record_by_id.get(item_id)
        if record is not None:
            return str(record["kind"])
        if item_id in self.backlog_by_id:
            return "backlog_item"
        return None

    def name_of(self, item_id: str) -> str:
        """The item's name (a requirement's ID; the ID itself when unknown)."""
        for table in (self.row_by_id, self.person_by_id, self.backlog_by_id):
            item = table.get(item_id)
            if item is not None:
                return str(item["name"])
        return item_id

    def require(self, item_id: str, kinds: Sequence[str] | None = None, what: str = "") -> str:
        """The kind of a known item, else :class:`Refused` (``NOT_FOUND`` / ``INVALID_VALUE``)."""
        kind = self.kind_of(item_id)
        if kind is None:
            raise Refused(
                "NOT_FOUND",
                f"There is no item {item_id} in the plan. Use find to look up IDs.",
                (item_id,),
            )
        if kinds is not None and kind not in kinds:
            label = kind.replace("_", " ")
            raise Refused(
                "INVALID_VALUE",
                f"{item_id} ({self.name_of(item_id)}) is a {label}; {what or 'this'} takes "
                f"{_words(kinds)}.",
                (item_id,),
            )
        return kind

    def descendants(self, row_id: str) -> Iterator[str]:
        """The IDs of every row below ``row_id``, in display order (rows are depth-first)."""
        pos = self.row_pos[row_id]
        depth = self.rows[pos]["depth"]
        for row in self.rows[pos + 1 :]:
            if row["depth"] <= depth:
                return
            yield row["id"]

    def below(self, group_id: str) -> frozenset[str]:
        """Every row and backlog item below a group or sprint series (for ``within``)."""
        rows = set(self.descendants(group_id))
        if self.row_by_id[group_id]["kind"] == "sprint_series":
            series = rows | {group_id}
        else:
            series = {r for r in rows if self.row_by_id[r]["kind"] == "sprint_series"}
        items = {b["id"] for b in self.backlog if b.get("series") in series}
        return frozenset(rows | items)

    def within(self, group_id: str | None) -> frozenset[str] | None:
        """``below(group_id)`` after checking the ID names a group or series; ``None``: all."""
        if group_id is None:
            return None
        self.require(group_id, ("group", "sprint_series"), "within")
        return self.below(group_id)

    # --------------------------------------------------------------- calendar

    @cached_property
    def calendar(self) -> Calendar:
        """The plan's working calendar as the engine used it (the settings' values)."""
        s = self.settings
        return Calendar(
            working_weekdays=frozenset(s["working_weekdays"]["value"]),
            hours_per_day=Decimal(s["hours_per_day"]["value"]),
            working_days_per_year=int(s["working_days_per_year"]["value"]),
            workday_start=s["workday_start"]["value"],
            holidays=tuple(
                Holiday(dt.date.fromisoformat(h["date"]), h.get("name") or "")
                for h in s["holidays"]["value"]
            ),
            exceptions=tuple(
                CalendarException(dt.date.fromisoformat(e["date"]), e["kind"], e.get("name") or "")
                for e in s["exceptions"]["value"]
            ),
        )

    @cached_property
    def axis(self) -> WorkingAxis:
        """The working-time axis of the plan (minute 0: the first working instant)."""
        start = dt.date.fromisoformat(self.settings["start"]["value"])
        return WorkingAxis(self.calendar, start)

    def minute(self, value: str) -> int:
        """A snapshot datetime (``YYYY-MM-DDTHH:MM``) as an axis minute."""
        found = self._minutes.get(value)
        if found is None:
            with self._lock:  # the axis extends itself lazily: one thread at a time
                found = self.axis.to_axis(dt.datetime.fromisoformat(value))
            self._minutes[value] = found
        return found


def _words(kinds: Sequence[str]) -> str:
    names = [k.replace("_", " ") for k in kinds]
    if len(names) == 1:
        return f"a {names[0]}"
    return "a " + ", a ".join(names[:-1]) + f" or a {names[-1]}"


_CACHE_LOCK = threading.Lock()
_CACHE: list[tuple[Mapping[str, Any], PlanView]] = []


def view_of(snapshot: Mapping[str, Any] | PlanView) -> PlanView:
    """The view of ``snapshot``, reusing the one built for the same object last time.

    Pass the same snapshot object for every question about one state of the plan (the
    service keeps it until the next build); a new object gets a new view.

    Raises:
        Refused: ``NO_PROJECT`` when the snapshot holds no plan.
    """
    if isinstance(snapshot, PlanView):
        return snapshot
    with _CACHE_LOCK:
        if _CACHE and _CACHE[0][0] is snapshot:
            return _CACHE[0][1]
    view = PlanView(snapshot)
    with _CACHE_LOCK:
        _CACHE[:] = [(snapshot, view)]
    return view
