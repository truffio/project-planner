"""``explain_date``: the chain of items that drives an item's start or finish (TO #269).

The snapshot's dates are read back onto the plan's working-time axis (the calendar of the
settings), and :mod:`engine.driving` finds, link by link, the predecessors whose date plus lag
gives exactly the date asked about, back to the plan start or a fixed date. Every date in the
answer is the snapshot's own text; nothing is recalculated.

Answer::

    {ok, item, which, date, complete, chain: [element...], missing: [...], ties?: [...]}

Each element of ``chain`` (from the first driver to the item)::

    {id, name, kind, start, finish, duration_days,
     driven: "start" | "finish",            # the date the previous link (or starts_at) sets
     starts_at?: {kind: plan_start | fixed_start, date, note?},     # first element only
     through?: "sprints",                    # a series whose own sprints set its finish
     also?: [{id, name, type, lag, sets} | {kind: plan_start}],     # other drivers, same date
     link: {kind: "dependency", id, type, lag, lag_days, from, sets, skipped: [span]}
         | {kind: "within"}                  # this item's date is the group's
         | {kind: "series"}                  # a track starts with its series
         | null}                             # the last element

``from`` is the date of this element the dependency counts from (FS and FF: finish, SS and SF:
start), ``sets`` the date of the next element it sets; ``skipped`` lists the non-working days
(weekends, holidays, non-working exceptions) between the two. For a group the chain ends with
the group (the item whose date is the group's comes just before it); for the plan's own date
(``id`` absent) it ends with the item whose date is the plan's, and ``item`` is null.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any

from project_planner.engine.driving import DateKind, Driver, Link, Network, Step, Timing
from project_planner.engine.model import DependencyType, TimeQty, TimeUnit
from project_planner.queries._facts import missing_for
from project_planner.queries._view import JSON, PlanView, Refused, qty_text, view_of

__all__ = ["explain_date", "network_of"]

_UNITS = {"h": TimeUnit.HOURS, "d": TimeUnit.DAYS}
_RIGID = ("task", "milestone")
_EXPLAINED = ("group", "task", "milestone", "sprint_series", "track")
_MAX_TIED_CHAINS = 50


class _Timings(Mapping[str, Timing]):
    """The timings of the snapshot's dated tasks, milestones and series, made on first use."""

    def __init__(self, view: PlanView) -> None:
        self._view = view
        self._made: dict[str, Timing | None] = {}

    def _make(self, node: str) -> Timing | None:
        view = self._view
        row = view.row_by_id.get(node)
        if row is None or row["kind"] not in (*_RIGID, "sprint_series"):
            return None
        res = row["results"]
        if res["start"] is None or res["finish"] is None:
            return None
        start, finish = view.minute(res["start"]), view.minute(res["finish"])
        if row["kind"] != "sprint_series":
            return Timing(node, start, finish)
        series = view.series_by_id.get(node, {})
        ends = [view.minute(t["finish"]) for t in series.get("tracks", ()) if t.get("finish")]
        own = max(ends, default=start)
        # The snapshot does not repeat a series' fixed start date: when nothing else gives its
        # start (no dependency, not the plan start), the fixed date is what set it.
        fixed = None if self._start_explained(node, start) else start
        return Timing(node, start, finish, elastic=True, own_finish=own, fixed_start=fixed)

    def _start_explained(self, node: str, start: int) -> bool:
        if start == 0:
            return True
        for link in net_links(self._view, node):
            pred = self.get(link.pred)
            if (
                link.sets == "start"
                and pred is not None
                and pred.date(link.uses) + link.lag_minutes == start
            ):
                return True
        return False

    def __getitem__(self, node: str) -> Timing:
        if node not in self._made:
            self._made[node] = self._make(node)
        timing = self._made[node]
        if timing is None:
            raise KeyError(node)
        return timing

    def __iter__(self) -> Iterator[str]:
        return (r["id"] for r in self._view.rows if r["id"] in self)

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def __contains__(self, node: object) -> bool:
        if not isinstance(node, str):
            return False
        try:
            self[node]
        except KeyError:
            return False
        return True


def lag_minutes(view: PlanView, dep: Mapping[str, Any]) -> int:
    """A dependency's lag in working minutes, rounded as the engine rounds it."""
    lag = dep.get("lag")
    if lag is None:
        return 0
    qty = TimeQty(Decimal(lag["value"]), _UNITS[lag["unit"]])
    return qty.to_minutes(view.calendar.minutes_per_day)


def _link(view: PlanView, dep: Mapping[str, Any]) -> Link:
    return Link(
        dep["id"], dep["pred"], dep["succ"], DependencyType(dep["type"]), lag_minutes(view, dep)
    )


def net_links(view: PlanView, node: str) -> list[Link]:
    """The incoming dependencies of one node as links."""
    return [_link(view, d) for d in view.deps_in.get(node, ())]


class _SnapshotNetwork(Network):
    """A :class:`Network` whose links are made per node, on first use."""

    def __init__(self, view: PlanView) -> None:
        super().__init__(_Timings(view), ())
        self._view = view
        self._made: set[str] = set()

    def incoming(self, node: str) -> tuple[Link, ...]:
        self._load(node)
        return super().incoming(node)

    def drivers(self, node: str, which: DateKind = "start") -> tuple[Driver, ...]:
        self._load(node)
        return super().drivers(node, which)

    def _load(self, node: str) -> None:
        if node not in self._made:
            self._made.add(node)
            self._incoming[node] = net_links(self._view, node)


def network_of(view: PlanView) -> Network:
    """The driving network of a snapshot (one per view, built lazily)."""
    net = view.__dict__.get("_driving_network")
    if net is None:
        net = _SnapshotNetwork(view)
        view.__dict__["_driving_network"] = net
    return net


# ------------------------------------------------------------------------- answer


def explain_date(
    snapshot: Mapping[str, Any] | PlanView, id: str | None = None, which: str = "finish"
) -> JSON:
    """Why an item (or the plan, ``id`` absent) starts or finishes when it does.

    Raises:
        Refused: ``NO_PROJECT``; ``NOT_FOUND`` for an unknown ID; ``INVALID_VALUE`` for an item
            without dates of its own (person, requirement, backlog item) or a bad ``which``.
    """
    view = view_of(snapshot)
    if which not in ("start", "finish"):
        raise Refused("INVALID_VALUE", f"which must be start or finish, not {which!r}.")
    date_kind: DateKind = "start" if which == "start" else "finish"
    net = network_of(view)
    if id is None:
        return _explain_plan(view, net, date_kind)
    kind = view.require(id, _EXPLAINED, "explain_date")
    row = view.row_by_id[id]
    res = row["results"]
    date = res[date_kind]
    answer: JSON = {
        "ok": True,
        "item": id,
        "which": date_kind,
        "date": date,
        "complete": True,
        "chain": [],
        "missing": [],
    }
    if date is None:
        answer["complete"] = False
        answer["missing"] = missing_for(view, _scope(view, id))
        answer["reason"] = res.get("reason")
        return answer
    if kind in _RIGID or kind == "sprint_series":
        answer["chain"] = _elements(view, net.chain(id, date_kind))
    elif kind == "track":
        series = row["parent"]
        steps = net.chain(series, "start")
        chain = _elements(view, steps)
        chain[-1]["link"] = {"kind": "series"}
        chain.append(_element(view, id, "start"))
        if date_kind == "finish":
            chain[-1]["through"] = "sprints"
        answer["chain"] = chain
    else:
        chain, ties = _rollup(view, net, list(view.descendants(id)), date_kind, date)
        if chain:
            chain[-1]["link"] = {"kind": "within"}
            chain.append(_element(view, id, date_kind))
        answer["chain"] = chain
        if ties:
            answer["ties"] = ties
        missing = missing_for(view, _scope(view, id))
        if missing:
            answer["complete"] = False
            answer["missing"] = missing
    return answer


def _scope(view: PlanView, item: str) -> list[str]:
    return [item, *view.descendants(item)]


def _explain_plan(view: PlanView, net: Network, which: DateKind) -> JSON:
    totals = view.totals
    date = totals.get(which)
    complete = bool(totals.get("finish_complete", False)) if which == "finish" else True
    answer: JSON = {
        "ok": True,
        "item": None,
        "which": which,
        "date": date,
        "complete": complete,
        "chain": [],
        "missing": [],
    }
    if date is not None:
        chain, ties = _rollup(view, net, [r["id"] for r in view.rows], which, date)
        answer["chain"] = chain
        if ties:
            answer["ties"] = ties
    if not complete:
        answer["missing"] = missing_for(view, [r["id"] for r in view.rows], whole_plan=True)
    return answer


def _rollup(
    view: PlanView, net: Network, ids: list[str], which: DateKind, date: str
) -> tuple[list[JSON], list[JSON]]:
    """The chain of the item whose date is a group's (or the plan's), and the others tied."""
    target = view.minute(date)
    candidates: list[str] = []
    for rid in ids:
        row = view.row_by_id[rid]
        if row["kind"] not in (*_RIGID, "sprint_series"):
            continue
        value = row["results"][which]
        if value is not None and view.minute(value) == target:
            candidates.append(rid)
    if not candidates:
        return [], []
    best: tuple[Step, ...] | None = None
    for rid in candidates[:_MAX_TIED_CHAINS]:
        steps = net.chain(rid, which)
        if best is None or len(steps) > len(best):
            best = steps
    assert best is not None
    on_chain = {s.node for s in best}
    ties = [_ref(view, c) for c in candidates if c not in on_chain]
    return _elements(view, best), ties


def _ref(view: PlanView, item: str) -> JSON:
    return {"id": item, "name": view.name_of(item)}


def _element(view: PlanView, node: str, driven: DateKind) -> JSON:
    row = view.row_by_id[node]
    res = row["results"]
    return {
        "id": node,
        "name": row["name"],
        "kind": row["kind"],
        "start": res["start"],
        "finish": res["finish"],
        "duration_days": res.get("duration_days"),
        "driven": driven,
        "link": None,
    }


def _elements(view: PlanView, steps: tuple[Step, ...]) -> list[JSON]:
    """The answer's chain from the engine's steps (a series' two steps become one element)."""
    groups: list[list[Step]] = []
    for step in steps:
        if groups and groups[-1][0].node == step.node:
            groups[-1].append(step)
        else:
            groups.append([step])
    out: list[JSON] = []
    for k, group in enumerate(groups):
        first = group[0]
        element = _element(view, first.node, first.date)
        if k == 0:
            element["starts_at"] = _anchor(view, first.driver, first.node)
        if len(group) > 1:
            element["through"] = "sprints"  # its finish follows its start through its sprints
        also = [_tie(view, d) for s in group for d in s.ties if d.kind != "own_work"]
        if also:
            element["also"] = also
        if k + 1 < len(groups):
            driver = groups[k + 1][0].driver
            if driver is not None and driver.link is not None:
                element["link"] = _dependency(view, driver.link)
        out.append(element)
    return out


def _anchor(view: PlanView, driver: Driver | None, node: str) -> JSON | None:
    if driver is None:
        return None
    if driver.kind == "plan_start":
        anchor: JSON = {"kind": "plan_start", "date": view.project["schedule_start"]}
        note = view.project.get("start_note")
        if note:
            anchor["note"] = note
        return anchor
    if driver.kind == "fixed_start":
        return {"kind": "fixed_start", "date": view.row_by_id[node]["results"]["start"]}
    return None


def _tie(view: PlanView, driver: Driver) -> JSON:
    if driver.link is None:
        return {"kind": driver.kind}
    dep = _dep_entry(view, driver.link)
    return {
        "id": driver.link.pred,
        "name": view.name_of(driver.link.pred),
        "type": driver.link.type.value,
        "lag": qty_text(dep.get("lag")) if dep else None,
        "sets": driver.sets,
    }


def _dep_entry(view: PlanView, link: Link) -> Mapping[str, Any] | None:
    for dep in view.deps_in.get(link.succ, ()):
        if dep["id"] == link.id:
            return dep
    return None


def _dependency(view: PlanView, link: Link) -> JSON:
    dep = _dep_entry(view, link) or {}
    pred = view.row_by_id[link.pred]["results"][link.uses]
    succ = view.row_by_id[link.succ]["results"][link.sets]
    return {
        "kind": "dependency",
        "id": link.id,
        "type": link.type.value,
        "lag": qty_text(dep.get("lag")),
        "lag_days": dep.get("lag_days", "0"),
        "from": link.uses,
        "sets": link.sets,
        "skipped": _skipped(view, pred, succ),
    }


def _skipped(view: PlanView, after: str | None, before: str | None) -> list[JSON]:
    """The non-working spans strictly between two snapshot datetimes (by date)."""
    if after is None or before is None:
        return []
    first = dt.datetime.fromisoformat(after).date()
    last = dt.datetime.fromisoformat(before).date()
    out: list[JSON] = []
    for span in view.calendar_axis.get("non_working", ()):
        start = dt.date.fromisoformat(span["start"])
        end = dt.date.fromisoformat(span["end"])
        lo, hi = max(start, first + dt.timedelta(days=1)), min(end, last - dt.timedelta(days=1))
        if lo <= hi:
            entry: JSON = {"start": lo.isoformat(), "end": hi.isoformat(), "kind": span["kind"]}
            if span.get("name"):
                entry["name"] = span["name"]
            out.append(entry)
    return out
