"""Build the example snapshots in ``contract/examples/``.

Usage::

    python contract/examples/make_examples.py           # rewrite the examples
    python contract/examples/make_examples.py --check   # exit 1 if any file differs

The examples stand in for the real snapshot builder (T09) so viewer work can start
early. They are hand-specified plans whose derived figures (durations, rollups,
loading, team FTE, sprint capacity and load, gaps, counts) are computed here from
whole-day schedules, so each example is self-consistent. Dates of ``renovation``
were checked against the engine. This script is not the builder and does no
dependency scheduling: task dates are given in the specs.

Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
J = dict[str, Any]
HUNDRED = Decimal(100)

# --------------------------------------------------------------------------- formatting


def num(x: Decimal | int | str, places: int = 2) -> str:
    """Decimal string rounded half-even, without trailing zeros or exponent."""
    q = Decimal(x).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
    text = format(q.normalize(), "f")
    return "0" if text in ("-0", "") else text


def start_dt(d: date) -> str:
    return f"{d.isoformat()}T09:00"


def finish_dt(d: date) -> str:
    return f"{d.isoformat()}T17:00"


def prov(
    kind: str,
    *,
    ref: str | None = None,
    quote: str | None = None,
    by: str | None = None,
    on: str | None = None,
) -> J:
    p: J = {"kind": kind}
    if ref is not None:
        p["ref"] = ref
    if quote is not None:
        p["quote"] = quote
    if by is not None:
        p["by"] = by
    if on is not None:
        p["on"] = on
    return p


def flag(code: str, severity: str, label: str, text: str) -> J:
    return {"code": code, "severity": severity, "label": label, "text": text}


WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def human(d: date) -> str:
    return f"{WEEKDAY_NAMES[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


# --------------------------------------------------------------------------- calendar


@dataclass
class Cal:
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)
    hours_per_day: Decimal = Decimal(8)
    holidays: dict[date, str] = field(default_factory=dict)
    exceptions: dict[date, tuple[str, str]] = field(default_factory=dict)

    def working(self, d: date) -> bool:
        if d in self.exceptions:
            return self.exceptions[d][0] == "working"
        return d.weekday() in self.weekdays and d not in self.holidays

    def add(self, start: date, n: int) -> date:
        """Last working date of ``n`` working days starting on ``start`` (a working date)."""
        d, left = start, n
        while True:
            if self.working(d):
                left -= 1
                if left == 0:
                    return d
            d += timedelta(days=1)

    def next_working(self, d: date) -> date:
        while not self.working(d):
            d += timedelta(days=1)
        return d

    def count(self, a: date, b: date) -> int:
        return sum(1 for d in days(a, b) if self.working(d))

    def non_working(self, a: date, b: date) -> list[J]:
        spans: list[J] = []
        for d in days(a, b):
            if self.working(d):
                continue
            if d in self.holidays:
                kind, name = "holiday", self.holidays[d]
            elif d in self.exceptions:
                kind, name = "nonworking", self.exceptions[d][1]
            else:
                kind, name = "weekend", ""
            last = spans[-1] if spans else None
            prev = (d - timedelta(days=1)).isoformat()
            if last and last["end"] == prev and last["kind"] == kind and kind == "weekend":
                last["end"] = d.isoformat()
            else:
                span: J = {"start": d.isoformat(), "end": d.isoformat(), "kind": kind}
                if name:
                    span["name"] = name
                spans.append(span)
        return spans


def days(a: date, b: date) -> Iterator[date]:
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


# --------------------------------------------------------------------------- plan model


@dataclass
class PersonSpec:
    id: str
    name: str
    hourly: Decimal | None
    role: str | None = None
    count: int = 1
    file: str = "plan.yaml"
    provenance: J | None = None


@dataclass
class Node:
    id: str
    name: str
    kind: str  # group, task, milestone, sprint_series, track
    parent: str | None
    file: str
    # leaf inputs
    sizing: J | None = None  # {"mode", "qty": {"value", "unit"}, "provenance"?}
    people: list[tuple[str, Decimal, J | None]] = field(default_factory=list)
    needs: list[tuple[str, Decimal, J | None]] = field(default_factory=list)
    start: date | None = None  # scheduled first working date (milestone: its date)
    finish: date | None = None  # scheduled last working date
    reason: str | None = None
    gap: J | None = None  # gap flag when unscheduled
    extra: J = field(default_factory=dict)  # description, objective, structures, ...
    assumptions: list[J] = field(default_factory=list)
    flags: list[J] = field(default_factory=list)
    # track data
    team: list[tuple[str, Decimal]] = field(default_factory=list)
    sprint_ranges: list[tuple[date, date]] = field(default_factory=list)


@dataclass
class SprintSpec:
    label: str
    start: date
    finish: date
    cards: list[tuple[str, bool]]  # (item id, forecast)


@dataclass
class TrackSpec:
    id: str
    name: str
    team: list[tuple[str, Decimal]]
    sprints: list[SprintSpec]


@dataclass
class SeriesSpec:
    id: str
    name: str
    length: J
    focus: Decimal | None
    tracks: list[TrackSpec]


@dataclass
class BacklogSpec:
    id: str
    kind: str
    name: str
    parent: str | None
    series: str | None
    estimate: tuple[str, str] | None  # (value, unit)
    provenance: J | None
    file: str = "backlog.yaml"


# --------------------------------------------------------------------------- requirements

# The examples are not built from fixture files. The lines of requirements.yaml and
# register.yaml are rendered here from the specs below (in the canonical style plan §3
# shows), to give every record a line number and every record and row a fingerprint.
REQ_FILE = "requirements.yaml"
REG_FILE = "register.yaml"


def fingerprint(lines: list[str]) -> str:
    """Fingerprint as plan §3 specifies it: the first 12 hex characters of the SHA-1 of the
    item's lines (``\\n`` line endings). planfiles/fingerprint.py (R01) is the reference; the
    values here only need to have its form."""
    return hashlib.sha1(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()[:12]


def person_lines(pid: str, p: PersonSpec) -> list[str]:
    """The person's entry as plan.yaml would hold it (for its example fingerprint)."""
    lines = [f"  - id: {pid}", f"    name: {p.name}"]
    if p.role is not None:
        lines.append(f"    role: {p.role}")
    if p.hourly is not None:
        lines.append(f"    hourly_rate: {p.hourly}")
    return lines


def _scalar(value: str) -> str:
    """A YAML scalar: plain when obviously safe, else double-quoted (valid YAML)."""
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'()/-]*", value) and not value.endswith(" "):
        return value
    return json.dumps(value, ensure_ascii=False)


def _flow(d: J) -> str:
    """A YAML flow mapping on one line."""
    parts = [f"{k}: {_flow(v) if isinstance(v, dict) else _scalar(str(v))}" for k, v in d.items()]
    return "{" + ", ".join(parts) + "}"


@dataclass
class ReqSpec:
    """A record of requirements.yaml (D50, D53)."""

    id: str
    statement: str
    level: str | None = None
    requirement_type: str | None = None
    kind: str = "requirement"
    fields: dict[str, str] = field(default_factory=dict)
    provenance: J | None = None

    def lines(self) -> list[str]:
        out = [f"  - id: {self.id}"]
        if self.kind != "requirement":
            out.append(f"    kind: {self.kind}")
        if self.level is not None:
            out.append(f"    level: {self.level}")
        if self.requirement_type is not None:
            out.append(f"    requirement_type: {self.requirement_type}")
        out.append(f"    statement: {_scalar(self.statement)}")
        out += [f"    {k}: {_scalar(v)}" for k, v in self.fields.items()]
        if self.provenance:
            out.append(f"    provenance: {_flow(self.provenance)}")
        return out


@dataclass
class RegisterSpec:
    """register.yaml (D45): columns, rows (one per line, in file form) and retired IDs.

    ``rows`` entries look like the file: ``{"title": ...}``, ``{"note": ...}`` or
    ``{"req": ...}``, with optional ``indent`` and ``tags``. ``present`` False means the
    plan has no register.yaml (every requirement is shown unarranged).
    """

    columns: list[tuple[str, str]] = field(default_factory=list)
    rows: list[J] = field(default_factory=list)
    retired_ids: list[str] = field(default_factory=list)
    present: bool = True


def requirements_sections(records: list[ReqSpec], register: RegisterSpec) -> tuple[J, J]:
    """The snapshot's ``requirements`` and ``register`` from the two files' specs.

    Rows naming an unknown ID, or a requirement already listed, are left out (the caller
    adds the problem); requirements missing from the rows follow, unindented, in file order.
    """
    out_records: list[J] = []
    line = 3  # line 1 a comment, line 2 "requirements:"
    for spec in records:
        lines = spec.lines()
        rec: J = {
            "id": spec.id,
            "kind": spec.kind,
            "level": spec.level,
            "requirement_type": spec.requirement_type,
            "statement": spec.statement,
            "fields": dict(spec.fields),
        }
        if spec.provenance:
            rec["provenance"] = spec.provenance
        rec |= {"file": REQ_FILE, "line": line, "fingerprint": fingerprint(lines)}
        out_records.append(rec)
        line += len(lines)
    kinds = {r["id"]: r["kind"] for r in out_records}
    column_ids = [cid for cid, _ in register.columns]
    rows: list[J] = []
    placed: set[str] = set()
    for index, spec_row in enumerate(register.rows if register.present else []):
        row: J = {"index": index}
        if "req" in spec_row:
            rid = spec_row["req"]
            if rid not in kinds or rid in placed:
                continue
            placed.add(rid)
            row |= {"kind": "req", "id": rid}
        else:
            kind = "title" if "title" in spec_row else "note"
            row |= {"kind": kind, "text": spec_row[kind]}
        tags = spec_row.get("tags", {})
        row |= {
            "indent": spec_row.get("indent", 0),
            "tags": {c: tags[c] for c in column_ids if c in tags},
            "fingerprint": fingerprint([f"  - {_flow(spec_row)}"]),
            "arranged": True,
        }
        rows.append(row)
    for rec in out_records:
        if rec["id"] not in placed:
            rows.append(
                {
                    "index": None,
                    "kind": "req",
                    "id": rec["id"],
                    "indent": 0,
                    "tags": {},
                    "fingerprint": None,
                    "arranged": False,
                }
            )
    req_rows = [kinds[r["id"]] for r in rows if r["kind"] == "req"]
    requirements = {
        "layout": "yaml" if records else "none",
        "files": [REQ_FILE] if records else [],
        "records": out_records,
    }
    reg = {
        "columns": [{"id": cid, "name": name} for cid, name in register.columns]
        if register.present
        else [],
        "rows": rows,
        "counts": {
            "requirements": req_rows.count("requirement"),
            "assumptions": req_rows.count("assumption"),
            "titles": sum(r["kind"] == "title" for r in rows),
            "notes": sum(r["kind"] == "note" for r in rows),
        },
    }
    return requirements, reg


class Plan:
    """A hand-specified plan turned into a snapshot dict."""

    def __init__(self, cal: Cal, hours_per_day: Decimal = Decimal(8)) -> None:
        self.cal = cal
        self.hpd = hours_per_day
        self.people: dict[str, PersonSpec] = {}
        self.nodes: dict[str, Node] = {}
        self.order: list[str] = []
        self.deps: list[J] = []
        self.series: list[SeriesSpec] = []
        self.backlog: list[BacklogSpec] = []
        self.requirements: list[ReqSpec] = []
        self.register = RegisterSpec(present=False)
        self.deliverables: list[J] = []
        self.problems: list[J] = []

    # -- specs
    def person(self, p: PersonSpec) -> None:
        self.people[p.id] = p

    def node(self, n: Node) -> Node:
        self.nodes[n.id] = n
        self.order.append(n.id)
        return n

    def dep(
        self,
        dep_id: str,
        pred: str,
        succ: str,
        type_: str = "FS",
        lag: str = "0",
        unit: str = "d",
        provenance: J | None = None,
    ) -> None:
        lag_days = Decimal(lag) / (self.hpd if unit == "h" else 1)
        d: J = {"id": dep_id, "pred": pred, "succ": succ, "type": type_}
        if lag_days:
            d["lag"] = {"value": lag, "unit": unit}
            d["lag_days"] = num(lag_days)
        if provenance:
            d["provenance"] = provenance
        self.deps.append(d)

    def children(self, parent: str | None) -> list[str]:
        return [i for i in self.order if self.nodes[i].parent == parent]

    # -- derived
    def rate_pd(self, pid: str) -> Decimal | None:
        hourly = self.people[pid].hourly
        return None if hourly is None else hourly * self.hpd

    def leaf_work(self, n: Node) -> list[tuple[str, Decimal, Decimal]]:
        """(person, percent, person-days) per assignment of a scheduled leaf."""
        if n.kind == "track":
            assert n.sprint_ranges
            wd = sum(self.cal.count(a, b) for a, b in n.sprint_ranges)
            return [(pid, pct, pct / HUNDRED * wd * self.people[pid].count) for pid, pct in n.team]
        if n.start is None or n.finish is None or n.kind == "milestone":
            return []
        wd = self.cal.count(n.start, n.finish)
        return [(pid, pct, pct / HUNDRED * wd * self.people[pid].count) for pid, pct, _ in n.people]

    def active_days(self, n: Node) -> list[date]:
        if n.kind == "track":
            return [d for a, b in n.sprint_ranges for d in days(a, b) if self.cal.working(d)]
        if n.start is None or n.finish is None or n.kind == "milestone":
            return []
        return [d for d in days(n.start, n.finish) if self.cal.working(d)]

    def build(self, meta: J, project: J | None) -> J:  # noqa: C901 - one linear recipe
        cal = self.cal
        rows: list[J] = []
        bars: list[J] = []
        results: dict[str, J] = {}
        wbs: dict[str, str] = {}
        leaves_under: dict[str, list[str]] = {}

        def walk(parent: str | None, prefix: str, depth: int) -> None:
            letters = iter("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            number = 0
            for cid in self.children(parent):
                n = self.nodes[cid]
                if n.kind == "track":
                    label = next(letters)
                else:
                    number += 1
                    label = str(number)
                wbs[cid] = f"{prefix}.{label}" if prefix else label
                rows.append({"id": cid, "depth": depth})
                walk(cid, wbs[cid], depth + 1)

        walk(None, "", 0)

        def leaves(nid: str) -> list[str]:
            if nid not in leaves_under:
                kids = self.children(nid)
                n = self.nodes[nid]
                if n.kind in ("task", "milestone", "track") and not kids:
                    leaves_under[nid] = [nid]
                else:
                    leaves_under[nid] = [x for k in kids for x in leaves(k)]
            return leaves_under[nid]

        # leaf results
        for nid in self.order:
            n = self.nodes[nid]
            if n.kind not in ("task", "milestone", "track"):
                continue
            work = self.leaf_work(n)
            res: J = {
                "status": "scheduled" if n.start else ("unschedulable" if n.gap else "blocked"),
                "start": None,
                "finish": None,
                "duration_days": None,
                "calendar_days": None,
                "effort_days": None,
                "cost": None,
                "cost_complete": False,
            }
            if n.kind == "track":
                res["status"] = "rollup"
                first, last = n.sprint_ranges[0][0], n.sprint_ranges[-1][1]
                res["start"], res["finish"] = start_dt(first), finish_dt(last)
                res["duration_days"] = num(cal.count(first, last))
                res["calendar_days"] = num((last - first).days + 1)
            elif n.kind == "milestone" and n.start:
                res["start"] = res["finish"] = finish_dt(n.start)
                res["duration_days"] = res["calendar_days"] = res["effort_days"] = "0"
                res["cost"], res["cost_complete"] = "0", True
            elif n.start and n.finish:
                res["start"], res["finish"] = start_dt(n.start), finish_dt(n.finish)
                res["duration_days"] = num(cal.count(n.start, n.finish))
                res["calendar_days"] = num((n.finish - n.start).days + 1)
            if n.reason:
                res["reason"] = n.reason
            if n.kind != "milestone" and (n.start or n.kind == "track"):
                effort = sum((w for _, _, w in work), Decimal(0))
                res["effort_days"] = num(effort)
                cost = Decimal(0)
                complete = True
                people = []
                for pid, _pct, w in work:
                    rate = self.rate_pd(pid)
                    c = None if rate is None else w * rate
                    complete = complete and c is not None
                    cost += c or 0
                    people.append(
                        {
                            "person": pid,
                            "work": num(w),
                            "cost": None if c is None else num(c),
                        }
                    )
                res["cost"], res["cost_complete"] = num(cost), complete
                if people:
                    res["people"] = people
            elif n.sizing and n.sizing["mode"] == "effort":
                qty = n.sizing["qty"]
                value = Decimal(qty["value"]) / (self.hpd if qty["unit"] == "h" else 1)
                res["effort_days"] = num(value)
            results[nid] = res

        # rollups
        for nid in reversed(self.order):
            n = self.nodes[nid]
            if n.kind not in ("group", "sprint_series"):
                continue
            kid_res = [results[k] for k in self.children(nid)]
            starts = [r["start"] for r in kid_res if r["start"]]
            finishes = [r["finish"] for r in kid_res if r["finish"]]
            res = {
                "status": "rollup",
                "start": min(starts) if starts else None,
                "finish": max(finishes) if finishes else None,
            }
            if starts:
                a = date.fromisoformat(res["start"][:10])
                b = date.fromisoformat(res["finish"][:10])
                if res["start"].endswith("T17:00"):  # starts with a milestone
                    a += timedelta(days=1)
                res["duration_days"] = num(cal.count(a, b))
                res["calendar_days"] = num((b - date.fromisoformat(res["start"][:10])).days + 1)
            else:
                res["duration_days"] = res["calendar_days"] = None
            efforts = [Decimal(r["effort_days"]) for r in kid_res if r["effort_days"]]
            res["effort_days"] = num(sum(efforts, Decimal(0)))
            res["cost"] = num(sum((Decimal(r["cost"]) for r in kid_res if r["cost"]), Decimal(0)))
            res["cost_complete"] = all(r["cost_complete"] for r in kid_res)
            results[nid] = res
            gap_leaves = [x for x in leaves(nid) if self.nodes[x].gap]
            if gap_leaves:
                names = ", ".join(f"{wbs[x]} {self.nodes[x].name}" for x in gap_leaves)
                n.flags.append(
                    flag(
                        "incomplete",
                        "info",
                        "incomplete",
                        f"Includes tasks with missing inputs: {names}.",
                    )
                )

        # loading per person (whole days)
        axis_a, axis_b = self.axis()
        axis = list(days(axis_a, axis_b))
        index = {d: i for i, d in enumerate(axis)}
        load: dict[str, list[Decimal]] = {pid: [Decimal(0)] * len(axis) for pid in self.people}
        active: dict[str, list[list[tuple[str, Decimal]]]] = {
            pid: [[] for _ in axis] for pid in self.people
        }
        needs_fte = [Decimal(0)] * len(axis)
        need_rows: dict[str, tuple[Decimal, list[str]]] = {}
        person_tasks: dict[str, list[str]] = {pid: [] for pid in self.people}
        for nid in self.order:
            n = self.nodes[nid]
            assigned = n.team if n.kind == "track" else [(p, pct) for p, pct, _ in n.people]
            for pid, _ in assigned:
                if nid not in person_tasks[pid]:
                    person_tasks[pid].append(nid)
            for role, count, _ in n.needs:
                c, tasks = need_rows.get(role, (Decimal(0), []))
                need_rows[role] = (max(c, count), [*tasks, nid])
            for d in self.active_days(n):
                for pid, pct in assigned:
                    load[pid][index[d]] += pct
                    active[pid][index[d]].append((nid, pct))
                for _, count, _ in n.needs:
                    needs_fte[index[d]] += count

        loading_people: list[J] = []
        named_fte = [Decimal(0)] * len(axis)
        for pid, p in self.people.items():
            series: list[str | None] = []
            overloads: list[J] = []
            run: list[int] = []
            for i, d in enumerate(axis):
                if not cal.working(d):
                    series.append(None)
                    continue
                series.append(num(load[pid][i]))
                named_fte[i] += load[pid][i] / HUNDRED * p.count
                if load[pid][i] > HUNDRED:
                    run.append(i)
                elif run:
                    overloads.append(self._overload(pid, run, axis, load, active))
                    run = []
            if run:
                overloads.append(self._overload(pid, run, axis, load, active))
            peak = max(load[pid], default=Decimal(0))
            loading_people.append(
                {
                    "person": pid,
                    "peak_percent": num(peak),
                    "overloaded": peak > HUNDRED,
                    "avg": series,
                    "overloads": overloads,
                    "tasks": person_tasks[pid],
                }
            )
            for ov in overloads:
                for t in ov["tasks"]:
                    others = [x for x in ov["tasks"] if x["task"] != t["task"]]
                    with_ = ", ".join(
                        f"{wbs[x['task']]} {self.nodes[x['task']].name}" for x in others
                    )
                    a = date.fromisoformat(ov["start"][:10])
                    b = date.fromisoformat(ov["finish"][:10])
                    when = human(a) if a == b else f"{human(a)} – {human(b)}"
                    self.nodes[t["task"]].flags.append(
                        flag(
                            "overload",
                            "warning",
                            f"{ov['peak']}%",
                            f"{p.name} is loaded at {ov['peak']}% on {when} (with {with_}).",
                        )
                    )

        # sprints first: they add flags to track rows
        sprints_json, sprint_bars, sprint_gaps = self._sprints()

        # rows
        out_rows: list[J] = []
        gaps: list[J] = []
        for r in rows:
            n = self.nodes[r["id"]]
            row: J = {
                "id": n.id,
                "wbs": wbs[n.id],
                "parent": n.parent,
                "depth": r["depth"],
                "kind": n.kind,
                "name": n.name,
                "file": n.file,
            }
            row.update({k: v for k, v in n.extra.items() if k in ("description", "objective")})
            if n.kind in ("task", "milestone"):
                inputs: J = {"sizing": n.sizing}
                if n.needs:
                    inputs["needs"] = [
                        _with_prov({"role": role, "count": num(c)}, pv) for role, c, pv in n.needs
                    ]
                if n.people:
                    inputs["assignments"] = [
                        _with_prov({"person": pid, "percent": num(pct)}, pv)
                        for pid, pct, pv in n.people
                    ]
                if n.assumptions:
                    inputs["assumptions"] = n.assumptions
                row["inputs"] = inputs
            row["results"] = results[n.id]
            for key in ("structures", "deliverables"):
                if key in n.extra:
                    row[key] = n.extra[key]
            all_flags = ([n.gap] if n.gap else []) + n.flags
            if all_flags:
                row["flags"] = all_flags
            out_rows.append(row)
            if n.gap:
                gaps.append(
                    {
                        "item": n.id,
                        "item_kind": "row",
                        "name": n.name,
                        "file": n.file,
                        "missing": [n.gap],
                    }
                )

        bars += sprint_bars
        gaps += sprint_gaps
        # people
        people_json: list[J] = []
        missing_rates: list[str] = []
        for pid, p in self.people.items():
            pj: J = {
                "id": pid,
                "name": p.name,
                "role": p.role,
                "count": p.count,
                "hourly_rate": None if p.hourly is None else num(p.hourly, 6),
                "rate": None if p.hourly is None else num(p.hourly * self.hpd, 6),
                "file": p.file,
                "fingerprint": fingerprint(person_lines(pid, p)),
            }
            if p.provenance:
                pj["provenance"] = p.provenance
            if p.hourly is None:
                missing_rates.append(pid)
                f = flag("missing_rate", "gap", "rate", f"{p.name} has no rate; costs are partial.")
                pj["flags"] = [f]
                gaps.append(
                    {
                        "item": pid,
                        "item_kind": "person",
                        "name": p.name,
                        "file": p.file,
                        "missing": [f],
                    }
                )
            people_json.append(pj)

        # bars order: rows order, sprint bars after their track
        order = {r["id"]: i for i, r in enumerate(out_rows)}
        bars.sort(key=lambda b: (order[b["row"]], b["start"]))

        tops = self.children(None)
        top_res = [results[t] for t in tops]
        starts = [r["start"] for r in top_res if r["start"]]
        finishes = [r["finish"] for r in top_res if r["finish"]]
        n_gaps = sum(len(g["missing"]) for g in gaps)
        complete = n_gaps == 0 and not self.problems
        leaf_rows = [r for r in out_rows if r["kind"] in ("task", "milestone")]
        all_people_work = [
            Decimal(pr["work"]) for r in out_rows for pr in r["results"].get("people", [])
        ]
        totals: J = {
            "start": min(starts) if starts else None,
            "finish": max(finishes) if finishes else None,
            "finish_complete": complete and bool(finishes),
            "working_span_days": None,
            "calendar_span_days": None,
            "effort_days": None,
            "effort_complete": not any(
                r.get("flags") and any(f["code"] == "missing_sizing" for f in r["flags"])
                for r in leaf_rows
            ),
            "cost": None,
            "cost_complete": all(r["cost_complete"] for r in top_res) and not self.problems,
            "work": num(sum(all_people_work, Decimal(0)), 6) if out_rows else None,
            "missing_rates": missing_rates,
            "counts": {
                "nodes": sum(1 for r in out_rows if r["kind"] != "track"),
                "tasks": sum(1 for r in out_rows if r["kind"] == "task"),
                "milestones": sum(1 for r in out_rows if r["kind"] == "milestone"),
                "gaps": n_gaps,
                "not_shown": len(self.problems),
                "sprint_series": len(self.series),
                "sprints": sum(len(t.sprints) for s in self.series for t in s.tracks),
                "deliverables": len(self.deliverables),
            },
        }
        if top_res:
            totals["effort_days"] = num(sum(Decimal(r["effort_days"] or 0) for r in top_res))
            totals["cost"] = num(sum(Decimal(r["cost"] or 0) for r in top_res))
        if starts:
            a = date.fromisoformat(min(starts)[:10])
            b = date.fromisoformat(max(finishes)[:10])
            totals["working_span_days"] = num(cal.count(a, b))
            totals["calendar_span_days"] = num((b - a).days + 1)

        state = "ready" if complete else "incomplete"
        meta = {**meta, "state": state if self.order else "empty"}
        requirements, register = requirements_sections(self.requirements, self.register)
        return {
            "meta": meta,
            "project": project,
            "people": people_json,
            "rows": out_rows,
            "bars": bars,
            "dependencies": self.deps,
            "calendar": {
                "start": axis_a.isoformat() if self.order else None,
                "end": axis_b.isoformat() if self.order else None,
                "non_working": cal.non_working(axis_a, axis_b) if self.order else [],
            },
            "loading": {
                "people": loading_people if self.order else [],
                "needs": [
                    {"role": role, "count": num(c), "tasks": t}
                    for role, (c, t) in need_rows.items()
                ],
            },
            "team": {
                "team_size": num(sum(Decimal(p.count) for p in self.people.values())),
                "named": [
                    None if not cal.working(d) else num(named_fte[i]) for i, d in enumerate(axis)
                ]
                if self.order
                else [],
                "needs": [
                    None if not cal.working(d) else num(needs_fte[i]) for i, d in enumerate(axis)
                ]
                if self.order
                else [],
            },
            "requirements": requirements,
            "register": register,
            "deliverables": self.deliverables,
            "sprints": sprints_json,
            "problems": self.problems,
            "gaps": gaps,
            "totals": totals,
        }

    # -- helpers of build
    def axis(self) -> tuple[date, date]:
        dates = [d for n in self.nodes.values() for d in (n.start, n.finish) if d]
        dates += [d for n in self.nodes.values() for r in n.sprint_ranges for d in r]
        if not dates:
            today = date(2027, 1, 4)
            return today, today
        first, last = min(dates), max(dates)
        first -= timedelta(days=first.weekday())  # Monday of the first week
        last += timedelta(days=6 - last.weekday())  # Sunday of the last week
        return first, last

    def _overload(
        self,
        pid: str,
        run: list[int],
        axis: list[date],
        load: dict[str, list[Decimal]],
        active: dict[str, list[list[tuple[str, Decimal]]]],
    ) -> J:
        peak = max(load[pid][i] for i in run)
        tasks: dict[str, Decimal] = {}
        for i in run:
            for nid, pct in active[pid][i]:
                tasks[nid] = pct
        return {
            "start": start_dt(axis[run[0]]),
            "finish": finish_dt(axis[run[-1]]),
            "peak": num(peak),
            "tasks": [
                {
                    "task": nid,
                    "percent": num(pct),
                    "start": start_dt(self.nodes[nid].start),  # type: ignore[arg-type]
                    "finish": finish_dt(self.nodes[nid].finish),  # type: ignore[arg-type]
                }
                for nid, pct in tasks.items()
            ],
        }

    def _sprints(self) -> tuple[J, list[J], list[J]]:
        items = {b.id: b for b in self.backlog}
        est: dict[str, Decimal | None] = {}
        for b in self.backlog:
            if b.estimate is None:
                est[b.id] = None
            else:
                value, unit = b.estimate
                est[b.id] = Decimal(value) / (self.hpd if unit == "h" else 1)
        placed: dict[str, tuple[str, bool]] = {}
        series_json: list[J] = []
        bars: list[J] = []
        gaps: list[J] = []
        for s in self.series:
            tracks: list[J] = []
            sprints: list[J] = []
            for t in s.tracks:
                fte = sum((pct / HUNDRED * self.people[p].count for p, pct in t.team), Decimal(0))
                focus = s.focus if s.focus is not None else Decimal(1)
                full = None
                for i, sp in enumerate(t.sprints, start=1):
                    wd = self.cal.count(sp.start, sp.finish)
                    cap = fte * wd * focus if fte else None
                    if full is None and wd == 10:
                        full = cap
                    load_ = sum((est[c] or Decimal(0) for c, _ in sp.cards), Decimal(0))
                    state = (
                        "no_capacity"
                        if cap is None
                        else "over"
                        if load_ > cap
                        else "full"
                        if load_ == cap
                        else "room"
                    )
                    forecast = bool(sp.cards) and all(f for _, f in sp.cards)
                    sid = f"{s.id}/{sp.label}"
                    for c, f in sp.cards:
                        placed[c] = (sid, f)
                    sprints.append(
                        {
                            "id": sid,
                            "label": sp.label,
                            "track": t.id,
                            "index": i,
                            "start": start_dt(sp.start),
                            "finish": finish_dt(sp.finish),
                            "working_days": num(wd),
                            "capacity": None if cap is None else num(cap),
                            "load": num(load_),
                            "room": None if cap is None else num(cap - load_),
                            "state": state,
                            "forecast": forecast,
                            "cards": [{"item": c, "forecast": f} for c, f in sp.cards],
                        }
                    )
                    bar: J = {
                        "row": t.id,
                        "sprint": sid,
                        "label": sp.label,
                        "start": start_dt(sp.start),
                        "finish": finish_dt(sp.finish),
                        "load": num(load_),
                        "capacity": None if cap is None else num(cap),
                        "state": state,
                        "forecast": forecast,
                    }
                    bars.append(bar)
                    if state == "over":
                        self.nodes[t.id].flags.append(
                            flag(
                                "over_capacity",
                                "warning",
                                f"{sp.label} over",
                                f"Sprint {sp.label} holds {num(load_)} pd for {num(cap or 0)} pd "
                                "of capacity.",
                            )
                        )
                tflags = [f for f in self.nodes[t.id].flags]
                track: J = {
                    "id": t.id,
                    "name": t.name,
                    "team": [{"person": p, "percent": num(pct)} for p, pct in t.team],
                    "team_fte": num(fte),
                    "capacity_per_sprint": None if full is None else num(full),
                    "sprints_needed": len(t.sprints),
                    "finish": finish_dt(t.sprints[-1].finish) if t.sprints else None,
                }
                if tflags:
                    track["flags"] = tflags
                tracks.append(track)
            ends = [t["finish"] for t in tracks if t["finish"]]
            starts = [sp["start"] for sp in sprints]
            leaves = [
                b
                for b in self.backlog
                if b.series == s.id
                and b.kind != "epic"
                and not any(c.parent == b.id for c in self.backlog)
            ]
            total = sum((est[b.id] or Decimal(0) for b in leaves), Decimal(0))
            unplaced = sum(
                (
                    est[b.id] or Decimal(0)
                    for b in leaves
                    if placed.get(b.id, ("", True))[1] is not False
                ),
                Decimal(0),
            )
            series_json.append(
                {
                    "id": s.id,
                    "name": s.name,
                    "sprint_length": s.length,
                    "focus_factor": None if s.focus is None else num(s.focus),
                    "start": min(starts) if starts else None,
                    "finish": max(ends) if ends else None,
                    "finish_forecast": any(sp["forecast"] for sp in sprints),
                    "backlog_days": num(total),
                    "unplaced_days": num(unplaced),
                    "unestimated": sum(1 for b in leaves if est[b.id] is None),
                    "tracks": tracks,
                    "sprints": sprints,
                }
            )

        def depth(b: BacklogSpec) -> int:
            return 0 if b.parent is None else 1 + depth(items[b.parent])

        def total_of(b: BacklogSpec) -> Decimal:
            kids = [c for c in self.backlog if c.parent == b.id]
            if not kids:
                return est[b.id] or Decimal(0)
            return sum((total_of(c) for c in kids), Decimal(0))

        backlog_json: list[J] = []
        for b in self.backlog:
            where = placed.get(b.id)
            days_ = est[b.id]
            item: J = {
                "id": b.id,
                "kind": b.kind,
                "name": b.name,
                "parent": b.parent,
                "depth": depth(b),
                "series": b.series,
                "estimate": None
                if b.estimate is None
                else {"value": b.estimate[0], "unit": b.estimate[1]},
                "estimate_days": None if days_ is None else num(days_),
                "total_days": num(total_of(b)),
                "placement": "none" if where is None else ("forecast" if where[1] else "explicit"),
                "sprint": None if where is None else where[0],
                "file": b.file,
            }
            if b.provenance:
                item["provenance"] = b.provenance
            is_leaf = not any(c.parent == b.id for c in self.backlog)
            if is_leaf and b.estimate is None:
                gap_flag = flag(
                    "missing_estimate",
                    "gap",
                    "estimate",
                    f"{b.id} has no estimate: it is not counted and not placed.",
                )
                item["flags"] = [gap_flag]
                gaps.append(
                    {
                        "item": b.id,
                        "item_kind": "backlog_item",
                        "name": b.name,
                        "file": b.file,
                        "missing": [gap_flag],
                    }
                )
            backlog_json.append(item)
        return {"series": series_json, "backlog": backlog_json}, bars, gaps


def _with_prov(d: J, p: J | None) -> J:
    if p:
        d["provenance"] = p
    return d


def settings(file: str, **given: Any) -> J:
    """Project settings: given values are explicit, the rest are defaults."""
    defaults: J = {
        "start": "2027-01-04",
        "working_weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri"],
        "workday_start": "09:00",
        "hours_per_day": "8",
        "working_days_per_year": 220,
        "holidays": [],
        "exceptions": [],
        "currency": "USD",
        "cost_report_unit": "person_days",
        "max_assignment_percent": "100",
    }
    forced_default = set(given.pop("_defaulted", ()))
    out: J = {}
    for key, value in defaults.items():
        explicit = key in given and key not in forced_default
        out[key] = {"value": given.get(key, value), "default": not explicit, "file": file}
    return out


def meta(
    state_hint: str,
    snapshot_id: str,
    folder: str,
    branch: str | None,
    last_change: J | None,
    fingerprint: str,
) -> J:
    return {
        "schema_version": "2.0",
        "snapshot_id": snapshot_id,
        "fingerprint": fingerprint,
        "generated_at": "2026-12-03T14:31:07+01:00",
        "state": state_hint,
        "folder": folder,
        "branch": branch,
        "plan_format": "0.2",
        "last_change": last_change,
    }


# --------------------------------------------------------------------------- renovation

RENO_CAL = Cal(
    holidays={date(2027, 3, 26): "Good Friday", date(2027, 5, 31): "Spring bank holiday"},
    exceptions={date(2027, 5, 8): ("working", "Saturday catch-up day")},
)
AGENT = "agent/claude"


def renovation_plan() -> Plan:
    p = Plan(RENO_CAL)
    p.person(PersonSpec("P-RUIZ", "Ana Ruiz", Decimal(105), role="Architect"))
    p.person(PersonSpec("P-OKAFOR", "Jo Okafor", Decimal(70), role="Librarian"))
    p.person(
        PersonSpec(
            "P-CARP",
            "Carpenter",
            Decimal("87.5"),
            role="Carpenter",
            count=2,
            provenance=prov("proposed", by=AGENT, on="2026-12-03"),
        )
    )
    design, build, fit = "wbs/10-design.yaml", "wbs/20-construction.yaml", "wbs/30-fitout.yaml"
    proposed = prov("proposed", by=AGENT, on="2026-12-03")
    p.node(Node("G-ALL", "Library renovation", "group", None, "plan.yaml"))
    p.node(Node("G-DESIGN", "Design and permits", "group", "G-ALL", design))
    p.node(
        Node(
            "T-SURVEY",
            "Site survey",
            "task",
            "G-DESIGN",
            design,
            sizing={
                "mode": "duration",
                "qty": {"value": "5", "unit": "d"},
                "provenance": prov(
                    "source",
                    ref="brief.md §2.1",
                    quote="a five-day survey of the existing building",
                ),
            },
            people=[("P-RUIZ", Decimal(100), proposed)],
            start=date(2027, 3, 1),
            finish=date(2027, 3, 5),
            extra={
                "objective": "Record the condition of the existing building.",
                "structures": {"management": "Phase A"},
            },
        )
    )
    p.node(
        Node(
            "T-DESIGN",
            "Architectural design",
            "task",
            "G-DESIGN",
            design,
            sizing={"mode": "effort", "qty": {"value": "80", "unit": "h"}, "provenance": proposed},
            people=[("P-RUIZ", Decimal(100), proposed)],
            start=date(2027, 3, 8),
            finish=date(2027, 3, 19),
            extra={"structures": {"management": "Phase A"}},
        )
    )
    p.node(
        Node(
            "M-PERMIT-SUB",
            "Building permit submitted",
            "milestone",
            "G-DESIGN",
            design,
            start=date(2027, 3, 19),
        )
    )
    p.node(
        Node(
            "T-PERMIT-WAIT",
            "Permit approval wait",
            "task",
            "G-DESIGN",
            design,
            sizing={
                "mode": "duration",
                "qty": {"value": "20", "unit": "d"},
                "provenance": prov(
                    "source", ref="brief.md §4", quote="the council answers within four weeks"
                ),
            },
            start=date(2027, 3, 22),
            finish=date(2027, 4, 19),
            extra={"description": "Waiting for the building permit; nobody works on it."},
            assumptions=[{"text": "The council does not ask for changes.", "provenance": proposed}],
        )
    )
    p.node(Node("G-BUILD", "Construction", "group", "G-ALL", build))
    p.node(
        Node(
            "T-STRIP",
            "Strip-out",
            "task",
            "G-BUILD",
            build,
            reason="Not scheduled — sizing missing",
            gap=flag(
                "missing_sizing",
                "gap",
                "sizing",
                "No duration or effort is given, so this task cannot be scheduled.",
            ),
            extra={
                "structures": {"technical": "Interior works", "contractual": "Lot 1 Demolition"}
            },
        )
    )
    p.node(
        Node(
            "T-REWIRE",
            "Electrical rewiring",
            "task",
            "G-BUILD",
            build,
            sizing={"mode": "effort", "qty": {"value": "120", "unit": "h"}, "provenance": proposed},
            needs=[
                (
                    "Electrician",
                    Decimal(1),
                    prov("source", ref="brief.md §3.2", quote="licensed electrician"),
                )
            ],
            reason="Not scheduled — people missing",
            gap=flag(
                "missing_people",
                "gap",
                "people",
                "Not scheduled: effort task with no named people. The staffing need "
                "(Electrician × 1) does not count as people, so the duration cannot be "
                "worked out.",
            ),
            extra={
                "structures": {"technical": "Building services", "contractual": "Lot 3 Electrical"},
            },
        )
    )
    p.node(
        Node(
            "T-CARPENTRY",
            "Carpentry and shelving",
            "task",
            "G-BUILD",
            build,
            sizing={
                "mode": "duration",
                "qty": {"value": "15", "unit": "d"},
                "provenance": proposed,
            },
            people=[("P-CARP", Decimal(100), proposed)],
            start=date(2027, 4, 20),
            finish=date(2027, 5, 8),
            extra={
                "structures": {
                    "technical": "Interior works",
                    "contractual": "Lot 2 Joinery",
                    "management": "Phase B",
                },
            },
        )
    )
    p.node(Node("G-FITOUT", "Fit-out and reopening", "group", "G-ALL", fit))
    p.node(
        Node(
            "T-FURNITURE",
            "Furniture installation",
            "task",
            "G-FITOUT",
            fit,
            sizing={
                "mode": "duration",
                "qty": {"value": "4", "unit": "d"},
                "provenance": prov("confirmed", by="owner", on="2026-12-02"),
            },
            people=[("P-OKAFOR", Decimal(80), proposed)],
            start=date(2027, 5, 10),
            finish=date(2027, 5, 13),
            extra={"deliverables": ["DL-01"]},
        )
    )
    p.node(
        Node(
            "T-CATALOGUE",
            "Catalogue system setup",
            "task",
            "G-FITOUT",
            fit,
            sizing={"mode": "duration", "qty": {"value": "6", "unit": "d"}, "provenance": proposed},
            people=[("P-OKAFOR", Decimal(50), proposed)],
            needs=[("IT technician", Decimal(1), proposed)],
            start=date(2027, 5, 12),
            finish=date(2027, 5, 19),
            extra={"deliverables": ["DL-01"]},
        )
    )
    p.node(
        Node(
            "M-REOPEN",
            "Public reopening",
            "milestone",
            "G-FITOUT",
            fit,
            start=date(2027, 5, 19),
            extra={"deliverables": ["DL-01"]},
        )
    )
    p.dep("D-01", "T-SURVEY", "T-DESIGN", provenance=proposed)
    p.dep("D-02", "T-DESIGN", "M-PERMIT-SUB", provenance=proposed)
    p.dep("D-03", "M-PERMIT-SUB", "T-PERMIT-WAIT", provenance=prov("source", ref="brief.md §4"))
    p.dep("D-04", "T-PERMIT-WAIT", "T-STRIP", provenance=prov("source", ref="brief.md §4"))
    p.dep("D-05", "T-PERMIT-WAIT", "T-REWIRE", provenance=prov("source", ref="brief.md §4"))
    p.dep("D-06", "T-PERMIT-WAIT", "T-CARPENTRY", provenance=prov("source", ref="brief.md §4"))
    p.dep("D-07", "T-CARPENTRY", "T-FURNITURE", provenance=proposed)
    p.dep("D-08", "T-FURNITURE", "T-CATALOGUE", "SS", "2", provenance=proposed)
    p.dep("D-09", "T-CATALOGUE", "M-REOPEN", provenance=proposed)
    p.dep("D-10", "T-FURNITURE", "M-REOPEN", provenance=proposed)

    # requirements.yaml: records in file order. L1-LIB-012 was just added by an agent and is
    # not in register.yaml yet (shown at the bottom, unarranged); ASM-001 is an assumption.
    src = "source"
    p.requirements = [
        ReqSpec(
            "L0-LIB-001",
            "The library shall reopen with modern reading spaces.",
            "L0",
            "Functional",
            fields={"rationale": "The reading rooms date from 1974.", "status": "Approved"},
            provenance=prov(src, ref="brief.md §1"),
        ),
        ReqSpec(
            "L1-LIB-010",
            "The reading room shall seat 80 patrons.",
            "L1",
            "Functional",
            fields={"status": "Approved"},
            provenance=prov(src, ref="brief.md §2", quote="seating for 80"),
        ),
        ReqSpec(
            "L1-LIB-011",
            "The entrance shall be step-free.",
            "L1",
            "Constraint",
            fields={"status": "Draft"},
            provenance=prov(src, ref="brief.md §2"),
        ),
        ReqSpec(
            "L0-ELC-001",
            "The building shall meet current electrical code.",
            "L0",
            "Constraint",
            fields={"status": "Approved"},
            provenance=prov(src, ref="brief.md §3"),
        ),
        ReqSpec(
            "L1-ELC-020",
            "Reading room wiring shall meet current code.",
            "L1",
            "Constraint",
            fields={"status": "Draft"},
            provenance=prov(src, ref="brief.md §3.2"),
        ),
        ReqSpec(
            "L1-ELC-021",
            "Every study desk shall have a power outlet.",
            "L1",
            "Functional",
            fields={"status": "Draft", "verification": "Inspection"},
            provenance=proposed,
        ),
        ReqSpec(
            "L1-CAT-030",
            "Patrons shall search the catalogue on site.",
            "L1",
            "Functional",
            fields={"status": "Approved"},
            provenance=prov(src, ref="brief.md §5"),
        ),
        ReqSpec(
            "ASM-001",
            "The main electrical supply can take the load of the new desk outlets.",
            kind="assumption",
            fields={"status": "Open"},
            provenance=proposed,
        ),
        ReqSpec(
            "L1-LIB-012",
            "The shelving shall hold 20,000 volumes.",
            "L1",
            fields={"status": "Draft"},
            provenance=proposed,
        ),
    ]
    # register.yaml: titles, a note and two tag columns; L1-LIB-009 was deleted earlier.
    p.register = RegisterSpec(
        columns=[("origin", "Origin"), ("category", "Category")],
        rows=[
            {"title": "Reading spaces", "tags": {"origin": "Brief"}},
            {"req": "L0-LIB-001", "indent": 1, "tags": {"origin": "Brief", "category": "Scope"}},
            {"req": "L1-LIB-010", "indent": 2, "tags": {"origin": "Brief", "category": "Capacity"}},
            {"req": "L1-LIB-011", "indent": 2, "tags": {"origin": "Brief", "category": "Access"}},
            {"note": "Confirm the seat count with the city before the design review.", "indent": 2},
            {"title": "Power and data", "tags": {"origin": "Brief"}},
            {"req": "L0-ELC-001", "indent": 1, "tags": {"category": "Code"}},
            {"req": "L1-ELC-020", "indent": 2, "tags": {"origin": "Brief", "category": "Code"}},
            {"req": "L1-ELC-021", "indent": 2, "tags": {"origin": "Agent"}},
            {"req": "ASM-001", "indent": 2, "tags": {"origin": "Agent", "category": "Supply"}},
            {"title": "Catalogue"},
            {"req": "L1-CAT-030", "indent": 1, "tags": {"origin": "Brief"}},
        ],
        retired_ids=["L1-LIB-009"],
    )
    p.deliverables.append(
        {
            "id": "DL-01",
            "name": "Reopened library",
            "file": fit,
            "tasks": ["T-FURNITURE", "T-CATALOGUE"],
            "milestone": "M-REOPEN",
            "date": finish_dt(date(2027, 5, 19)),
            "provenance": prov("source", ref="brief.md §6"),
        }
    )
    return p


RENO_FOLDER = r"C:\Users\owner\plans\library-renovation"


def renovation_project() -> J:
    return {
        "id": "library-renovation",
        "name": "Library renovation",
        "file": "plan.yaml",
        "settings": settings(
            "plan.yaml",
            start="2027-03-01",
            hours_per_day="8",
            holidays=[
                {"date": "2027-03-26", "name": "Good Friday"},
                {"date": "2027-05-31", "name": "Spring bank holiday"},
            ],
            exceptions=[{"date": "2027-05-08", "kind": "working", "name": "Saturday catch-up day"}],
        ),
        "schedule_start": "2027-03-01T09:00",
        "start_note": None,
        "calendar_fingerprint": fingerprint(
            [
                "calendar:",
                "  hours_per_day: 8",
                "  holidays:",
                "    - {date: 2027-03-26, name: Good Friday}",
                "    - {date: 2027-05-31, name: Spring bank holiday}",
                "  exceptions:",
                "    - {date: 2027-05-08, kind: working, name: Saturday catch-up day}",
            ]
        ),
    }


def renovation() -> J:
    return renovation_plan().build(
        meta(
            "ready",
            "20261203T143107-renovation",
            RENO_FOLDER,
            "agent/estimates-v2",
            {
                "file": "wbs/20-construction.yaml",
                "time": "2026-12-03T14:31:00+01:00",
                "author": AGENT,
            },
            "sha256:5d1c0f6e2a7b",
        ),
        renovation_project(),
    )


def bad_entries() -> J:
    p = renovation_plan()
    p.nodes["T-CARPENTRY"].flags.append(
        flag(
            "not_used",
            "warning",
            "not used",
            'A dependency on "T-PAINT" was left out: no task or milestone has that ID.',
        )
    )
    p.problems += [
        {
            "code": "DEP_UNKNOWN_ID",
            "file": "wbs/20-construction.yaml",
            "line": 41,
            "item": "T-CARPENTRY",
            "item_name": "Carpentry and shelving",
            "field": "depends_on",
            "value": "T-PAINT",
            "message": 'depends on "T-PAINT", which doesn\'t exist',
            "expected": "the ID of a task or milestone in this plan",
            "fallback": "left_out",
            "fallback_text": "dependency ignored",
        },
        {
            "code": "CAL_HOURS_PER_DAY_RANGE",
            "file": "plan.yaml",
            "line": 9,
            "item": "calendar",
            "item_name": "Calendar",
            "field": "hours_per_day",
            "value": "25",
            "message": "hours per day must be at most 24",
            "expected": "a number of hours greater than 0 and at most 24",
            "fallback": "default_used",
            "fallback_text": "default of 8 h used until fixed",
        },
    ]
    project = renovation_project()
    project["settings"]["hours_per_day"]["default"] = True
    return p.build(
        meta(
            "ready",
            "20261203T143312-bad-entries",
            RENO_FOLDER,
            "agent/estimates-v2",
            {"file": "plan.yaml", "time": "2026-12-03T14:33:00+01:00", "author": "owner"},
            "sha256:9b04e1c37d2a",
        ),
        project,
    )


def empty() -> J:
    p = Plan(Cal())
    snap = p.build(
        meta(
            "empty",
            "20261203T090000-empty",
            r"C:\Users\owner\plans\new-folder",
            "main",
            None,
            "sha256:e3b0c44298fc",
        ),
        None,
    )
    snap["meta"]["plan_format"] = None
    return snap


# --------------------------------------------------------------------------- sprints

SPR_CAL = Cal(holidays={date(2027, 5, 31): "Spring bank holiday"})


def sprints() -> J:
    p = Plan(SPR_CAL)
    proposed = prov("proposed", by=AGENT, on="2026-12-03")
    for pid, name, role, rate in [
        ("P-HADDAD", "Mira Haddad", "Business analyst", 80),
        ("P-LEE", "Dana Lee", "Developer", 75),
        ("P-PATEL", "Sam Patel", "Developer", 75),
        ("P-NOVAK", "Kim Novak", "Developer", 75),
        ("P-BERG", "Ola Berg", "Data engineer", 70),
        ("P-IYER", "Raj Iyer", "Data engineer", 70),
        ("P-MOREAU", "Tess Moreau", "Test engineer", 65),
    ]:
        p.person(PersonSpec(pid, name, Decimal(rate), role=role))
    f_inc, f_ver = "wbs/10-inception.yaml", "wbs/30-verification.yaml"
    p.node(Node("G-ALL", "Library digital catalogue", "group", None, "plan.yaml"))
    p.node(Node("G-INCEPTION", "Inception", "group", "G-ALL", f_inc))
    p.node(
        Node(
            "T-SOW",
            "Statement of work analysis",
            "task",
            "G-INCEPTION",
            f_inc,
            sizing={
                "mode": "duration",
                "qty": {"value": "10", "unit": "d"},
                "provenance": prov("source", ref="sow.md §1"),
            },
            people=[("P-HADDAD", Decimal(100), proposed)],
            start=date(2027, 3, 1),
            finish=date(2027, 3, 12),
        )
    )
    p.node(
        Node(
            "M-BACKLOG",
            "Backlog agreed",
            "milestone",
            "G-INCEPTION",
            f_inc,
            start=date(2027, 3, 19),
        )
    )
    p.node(
        Node(
            "S-DEV",
            "Development sprints",
            "sprint_series",
            "G-ALL",
            "sprints.yaml",
            extra={"description": "2-week sprints on two parallel tracks."},
        )
    )

    def sp(label: str, a: date, cards: list[tuple[str, bool]]) -> SprintSpec:
        return SprintSpec(label, a, a + timedelta(days=11), cards)

    starts = [date(2027, 3, 22) + timedelta(weeks=2 * i) for i in range(7)]
    track_a = TrackSpec(
        "TR-A",
        "Track A — Team A",
        [("P-LEE", Decimal(100)), ("P-PATEL", Decimal(100)), ("P-NOVAK", Decimal(100))],
        [
            sp("A1", starts[0], [("F-11", False), ("F-12", False), ("SF-131", False)]),
            sp("A2", starts[1], [("F-14", False), ("F-15", False), ("SF-132", False)]),
            sp("A3", starts[2], [("F-16", False), ("F-17", False), ("F-18", False)]),
            sp("A4", starts[3], [("F-19", False), ("F-20", False)]),
            sp(
                "A5",
                starts[4],
                [("SF-311", True), ("SF-312", True), ("F-32", True), ("F-41", True)],
            ),
            sp("A6", starts[5], [("F-42", True), ("F-43", True)]),
            sp("A7", starts[6], [("F-44", True), ("F-45", True)]),
        ],
    )
    track_b = TrackSpec(
        "TR-B",
        "Track B — Team B",
        [("P-BERG", Decimal(100)), ("P-IYER", Decimal(100))],
        [
            sp("B1", starts[0], [("F-21", False)]),
            sp("B2", starts[1], [("F-22", False), ("F-23", False)]),
            sp("B3", starts[2], [("F-24", False)]),
            sp("B4", starts[3], [("F-25", True)]),
        ],
    )
    for t in (track_a, track_b):
        p.node(
            Node(
                t.id,
                t.name,
                "track",
                "S-DEV",
                "sprints.yaml",
                team=t.team,
                sprint_ranges=[(s.start, s.finish) for s in t.sprints],
            )
        )
    p.series.append(
        SeriesSpec(
            "S-DEV",
            "Development sprints",
            {"value": "2", "unit": "w"},
            Decimal("0.8"),
            [track_a, track_b],
        )
    )
    p.node(Node("G-VERIF", "Verification", "group", "G-ALL", f_ver))
    for tid, name, n, a, need in [
        ("T-INTEG", "Integration testing", 10, date(2027, 6, 28), None),
        ("T-ACCEPT", "Acceptance testing", 15, date(2027, 7, 12), "Test engineer"),
        ("T-VALID", "Validation", 10, date(2027, 8, 2), None),
    ]:
        p.node(
            Node(
                tid,
                name,
                "task",
                "G-VERIF",
                f_ver,
                sizing={
                    "mode": "duration",
                    "qty": {"value": str(n), "unit": "d"},
                    "provenance": proposed,
                },
                people=[("P-MOREAU", Decimal(100), proposed)],
                needs=[(need, Decimal(1), proposed)] if need else [],
                start=a,
                finish=SPR_CAL.add(a, n),
            )
        )
    f_del = "wbs/40-deliverables.yaml"
    p.node(Node("G-DELIV", "Deliverables", "group", "G-ALL", f_del))
    p.node(
        Node(
            "M-REL",
            "D-01 Catalogue release 1.0",
            "milestone",
            "G-DELIV",
            f_del,
            start=date(2027, 8, 13),
            extra={"deliverables": ["DL-01"]},
        )
    )
    p.node(
        Node(
            "T-DOCS",
            "D-02 User and staff documentation",
            "task",
            "G-DELIV",
            f_del,
            sizing={
                "mode": "duration",
                "qty": {"value": "10", "unit": "d"},
                "provenance": proposed,
            },
            people=[("P-HADDAD", Decimal(50), proposed)],
            start=date(2027, 8, 16),
            finish=date(2027, 8, 27),
            extra={"deliverables": ["DL-02"]},
        )
    )
    p.node(Node("M-GOLIVE", "Go-live", "milestone", "G-ALL", "plan.yaml", start=date(2027, 8, 27)))
    p.dep("D-01", "T-SOW", "M-BACKLOG", lag="5", provenance=proposed)
    p.dep("D-02", "M-BACKLOG", "S-DEV", provenance=prov("source", ref="sow.md §2"))
    p.dep("D-03", "S-DEV", "T-INTEG", provenance=proposed)
    p.dep("D-04", "T-INTEG", "T-ACCEPT", provenance=proposed)
    p.dep("D-05", "T-ACCEPT", "T-VALID", provenance=proposed)
    p.dep("D-06", "T-VALID", "M-REL", provenance=proposed)
    p.dep("D-07", "M-REL", "T-DOCS", provenance=proposed)
    p.dep("D-08", "T-DOCS", "M-GOLIVE", provenance=proposed)
    p.deliverables += [
        {
            "id": "DL-01",
            "name": "Catalogue release 1.0",
            "file": f_del,
            "tasks": [],
            "milestone": "M-REL",
            "date": finish_dt(date(2027, 8, 13)),
        },
        {
            "id": "DL-02",
            "name": "User and staff documentation",
            "file": f_del,
            "tasks": ["T-DOCS"],
            "milestone": None,
            "date": finish_dt(date(2027, 8, 27)),
        },
    ]
    src = prov("source", ref="sow.md §3")

    def bl(
        bid: str,
        kind: str,
        name: str,
        parent: str | None,
        estimate: str | None,
        unit: str = "d",
        provenance: J | None = proposed,
    ) -> None:
        p.backlog.append(
            BacklogSpec(
                bid,
                kind,
                name,
                parent,
                "S-DEV",
                None if estimate is None else (estimate, unit),
                provenance if estimate is not None else None,
            )
        )

    bl("E-01", "epic", "Catalogue search and loans", None, None)
    bl("F-11", "feature", "Search catalogue", "E-01", "8", provenance=src)
    bl("F-12", "feature", "Book detail page", "E-01", "5")
    bl("F-13", "feature", "Patron account", "E-01", None)
    bl("SF-131", "sub_feature", "Patron login", "F-13", "72", unit="h")
    bl("SF-132", "sub_feature", "Password reset", "F-13", "8")
    bl("F-14", "feature", "Reserve a book", "E-01", "13", provenance=src)
    bl("F-15", "feature", "Cancel reservation", "E-01", "3")
    bl("F-16", "feature", "Loan history", "E-01", "8")
    bl("F-17", "feature", "Renew a loan", "E-01", "5")
    bl("F-18", "feature", "Notifications", "E-01", "13.5")
    bl("F-19", "feature", "Reading lists", "E-01", "13")
    bl("F-20", "feature", "Share a list", "E-01", "8")
    bl("E-02", "epic", "Data migration", None, None)
    bl("F-21", "feature", "Import legacy records", "E-02", "12", provenance=src)
    bl("F-22", "feature", "ISBN enrichment", "E-02", "8")
    bl("F-23", "feature", "Cover images", "E-02", "8")
    bl("F-24", "feature", "Duplicate cleanup", "E-02", "15")
    bl("F-25", "feature", "Data quality report", "E-02", "9.5")
    bl("E-03", "epic", "Self-service kiosk", None, None)
    bl("F-31", "feature", "Kiosk check-out", "E-03", None)
    bl("SF-311", "sub_feature", "Scan barcode", "F-31", "5")
    bl("SF-312", "sub_feature", "Print receipt", "F-31", "24", unit="h")
    bl("SF-313", "sub_feature", "Card payment for fines", "F-31", None)
    bl("F-32", "feature", "Kiosk accessibility mode", "E-03", "8")
    bl("E-04", "epic", "Staff dashboard", None, None)
    bl("F-41", "feature", "Daily loans report", "E-04", "40", unit="h")
    bl("F-42", "feature", "Overdue reminders", "E-04", "8")
    bl("F-43", "feature", "Usage statistics", "E-04", "10")
    bl("F-44", "feature", "Export to spreadsheet", "E-04", "6")
    bl("F-45", "feature", "Branch comparison", "E-04", "7")
    project = {
        "id": "library-catalogue",
        "name": "Library digital catalogue",
        "file": "plan.yaml",
        "settings": settings(
            "plan.yaml",
            start="2027-03-01",
            holidays=[{"date": "2027-05-31", "name": "Spring bank holiday"}],
        ),
        "schedule_start": "2027-03-01T09:00",
        "start_note": None,
    }
    snap = p.build(
        meta(
            "ready",
            "20261203T143107-sprints",
            r"C:\Users\owner\plans\library-catalogue",
            "agent/sprints-v1",
            {"file": "sprints.yaml", "time": "2026-12-03T14:31:00+01:00", "author": AGENT},
            "sha256:2f7a90c4be11",
        ),
        project,
    )
    # B11 load states, as the test procedures expect.
    states = {
        s["label"]: (s["load"], s["capacity"], s["state"])
        for s in snap["sprints"]["series"][0]["sprints"]
    }
    assert states["A1"] == ("22", "24", "room"), states["A1"]
    assert states["A2"] == ("24", "24", "full"), states["A2"]
    assert states["A3"] == ("26.5", "24", "over"), states["A3"]
    return snap


# --------------------------------------------------------------------------- large


def large_1k() -> J:
    """1,000 rows: 9 phases x 9 work packages x (9 tasks + 1 milestone), plus closure."""
    snap = large(9, 9, 9, 98)
    assert len(snap["rows"]) == 1000, len(snap["rows"])
    return snap


def large(phases: int, packages: int, tasks: int, closure: int, people: int = 20) -> J:
    """A generated plan; sizes are parameters so bigger snapshots can be measured."""
    cal = Cal(holidays={date(2027, 12, 24): "Holiday", date(2027, 12, 31): "Holiday"})
    p = Plan(cal)
    for i in range(1, people + 1):
        rate = None if i == people else Decimal(60 + i % 40)
        p.person(PersonSpec(f"P-{i:02d}", f"Person {i:02d}", rate, role=f"Role {1 + i % 5}"))
    p.node(Node("G-ROOT", "Generated programme", "group", None, "plan.yaml"))
    phase_start = cal.next_working(date(2027, 1, 4))
    dep_n = 0
    prev_last: str | None = None
    for ph in range(1, phases + 1):
        gid = f"G-{ph:02d}"
        file = f"wbs/{ph:02d}-phase.yaml"
        p.node(Node(gid, f"Phase {ph}", "group", "G-ROOT", file))
        phase_end = phase_start
        for wp in range(1, packages + 1):
            wid = f"G-{ph:02d}-{wp:02d}"
            p.node(Node(wid, f"Work package {ph}.{wp}", "group", gid, file))
            d = phase_start
            prev: str | None = None
            for t in range(1, tasks + 1):
                tid = f"T-{ph:02d}-{wp:02d}-{t:02d}"
                n = 1 + (ph * 7 + wp * 3 + t) % 5
                k = ph * 100 + wp * 10 + t
                unsized = k % 97 == 0
                pid = f"P-{1 + (ph * 9 + wp * 3 + t) % people:02d}"
                pct = Decimal(50 if t % 3 == 0 else 100)
                node = Node(tid, f"Task {ph}.{wp}.{t}", "task", wid, file)
                if unsized:
                    node.reason = "Not scheduled — sizing missing"
                    node.gap = flag(
                        "missing_sizing",
                        "gap",
                        "sizing",
                        "No duration or effort is given, so this task cannot be scheduled.",
                    )
                else:
                    unit_h = t % 4 == 0
                    node.sizing = {
                        "mode": "duration",
                        "qty": {
                            "value": str(n * 8 if unit_h else n),
                            "unit": "h" if unit_h else "d",
                        },
                    }
                    node.people = [(pid, pct, None)]
                    node.start = d
                    node.finish = cal.add(d, n)
                    d = cal.next_working(node.finish + timedelta(days=1))
                p.node(node)
                if prev is not None:
                    dep_n += 1
                    p.dep(f"D-{dep_n:05d}", prev, tid)
                if not unsized:
                    prev = tid
            mid = f"M-{ph:02d}-{wp:02d}"
            last = cal.add(phase_start, 1)
            for t in range(tasks, 0, -1):
                nd = p.nodes[f"T-{ph:02d}-{wp:02d}-{t:02d}"]
                if nd.finish:
                    last = nd.finish
                    break
            p.node(Node(mid, f"Work package {ph}.{wp} done", "milestone", wid, file, start=last))
            if prev:
                dep_n += 1
                p.dep(f"D-{dep_n:05d}", prev, mid)
            if prev_last and wp == 1:
                dep_n += 1
                p.dep(f"D-{dep_n:05d}", prev_last, f"T-{ph:02d}-{wp:02d}-01")
            phase_end = max(phase_end, last)
        prev_last = f"M-{ph:02d}-01"
        phase_start = cal.next_working(phase_end + timedelta(days=1))
    # 1 root + 9 phases + 81 packages + 729 tasks + 81 milestones = 901; + 1 + 98 = 1,000.
    p.node(Node("G-99", "Closure", "group", "G-ROOT", "wbs/99-closure.yaml"))
    for t in range(1, closure + 1):
        tid = f"T-99-{t:02d}"
        d = phase_start
        p.node(
            Node(
                tid,
                f"Closure task {t}",
                "task",
                "G-99",
                "wbs/99-closure.yaml",
                sizing={"mode": "duration", "qty": {"value": "1", "unit": "d"}},
                people=[(f"P-{1 + (t - 1) % people:02d}", Decimal(100), None)],
                start=cal.add(d, t),
                finish=cal.add(d, t),
            )
        )
    # No register.yaml: every requirement is shown unarranged, in file order.
    p.requirements = [
        ReqSpec(f"L0-{ph:02d}", f"Phase {ph} outcome shall be delivered.", "L0", "Functional",
                fields={"status": "Draft"})
        for ph in range(1, phases + 1)
    ]  # fmt: skip
    project = {
        "id": "generated-1k",
        "name": "Generated programme (1k)",
        "file": "plan.yaml",
        "settings": settings(
            "plan.yaml",
            start="2027-01-04",
            holidays=[
                {"date": "2027-12-24", "name": "Holiday"},
                {"date": "2027-12-31", "name": "Holiday"},
            ],
        ),
        "schedule_start": "2027-01-04T09:00",
        "start_note": None,
    }
    snap = p.build(
        meta(
            "ready",
            "20261203T120000-large-1k",
            r"C:\Users\owner\plans\generated-1k",
            "main",
            {
                "file": "wbs/05-phase.yaml",
                "time": "2026-12-03T12:00:00+01:00",
                "author": "generator",
            },
            "sha256:0a1b2c3d4e5f",
        ),
        project,
    )
    return snap


# --------------------------------------------------------------------------- edit API

# POST /api/edit bodies and answers, addressed against the register of renovation.json.
EDIT_TOKEN = "k7Qd2v9RmX4sT1pZ"


def _renovation_register() -> tuple[Plan, J, J]:
    p = renovation_plan()
    requirements, register = requirements_sections(p.requirements, p.register)
    return p, requirements, register


def edit_requests() -> J:
    """One valid request per operation (contract/edit.schema.json), keyed by op."""
    _, requirements, register = _renovation_register()
    rows = register["rows"]
    rec = {r["id"]: r for r in requirements["records"]}

    def at(i: int) -> J:
        assert rows[i]["arranged"]
        return {"index": rows[i]["index"], "fingerprint": rows[i]["fingerprint"]}

    def ident(rid: str) -> J:
        return {"id": rid, "fingerprint": rec[rid]["fingerprint"]}

    unarranged = {"id": "L1-LIB-012"}
    assert not next(r for r in rows if r.get("id") == "L1-LIB-012")["arranged"]
    t = {"token": EDIT_TOKEN}
    return {
        "add_row": {
            **t,
            "op": "add_row",
            "kind": "note",
            "after": at(3),
            "indent": 2,
            "text": "Ramp gradient to be checked by the access officer.",
        },
        "set_row_text": {
            **t,
            "op": "set_row_text",
            "row": at(5),
            "text": "Power, data and lighting",
        },
        "delete_rows": {**t, "op": "delete_rows", "rows": [at(4)]},
        "move_rows": {**t, "op": "move_rows", "rows": [at(10), at(11)], "after": at(4)},
        "indent_rows": {**t, "op": "indent_rows", "rows": [unarranged], "delta": 1},
        "add_requirement": {
            **t,
            "op": "add_requirement",
            "kind": "requirement",
            "after": at(3),
            "indent": 2,
            "statement": "Study desks shall have task lighting.",
        },
        "set_field": {
            **t,
            "op": "set_field",
            **ident("L1-LIB-011"),
            "field": "status",
            "value": "Approved",
        },
        "delete_requirement": {**t, "op": "delete_requirement", **ident("L1-ELC-021")},
        "change_kind": {**t, "op": "change_kind", "row": at(5), "kind": "note"},
        "set_tag": {**t, "op": "set_tag", "row": at(6), "column": "origin", "value": "Brief"},
        "add_column": {**t, "op": "add_column", "name": "Owner", "at": 1},
        "rename_column": {**t, "op": "rename_column", "id": "category", "name": "Theme"},
        "move_column": {**t, "op": "move_column", "id": "category", "to": 0},
        "remove_column": {**t, "op": "remove_column", "id": "origin"},
    }


def plan_edit_requests() -> J:
    """One valid request per calendar or people operation (PlanEditOp), keyed by op."""
    snap = renovation()
    cal = snap["project"]["calendar_fingerprint"]
    people = {p["id"]: p["fingerprint"] for p in snap["people"]}
    first, *rest = people
    last = rest[-1] if rest else first
    t = {"token": EDIT_TOKEN}
    return {
        "set_calendar": {
            **t,
            "op": "set_calendar",
            "key": "hours_per_day",
            "value": "7.5",
            "fingerprint": cal,
        },
        "set_calendar_days": {
            **t,
            "op": "set_calendar_days",
            "key": "holidays",
            "days": [
                {"date": "2027-03-26", "name": "Good Friday"},
                {"date": "2027-03-29", "name": "Easter Monday"},
                {"date": "2027-05-31", "name": "Spring bank holiday"},
            ],
            "fingerprint": cal,
        },
        "add_person": {
            **t,
            "op": "add_person",
            "name": "Grace Okafor",
            "role": "Painter",
            "hourly_rate": "42",
        },
        "set_person": {
            **t,
            "op": "set_person",
            "id": first,
            "fingerprint": people[first],
            "field": "hourly_rate",
            "value": "58",
        },
        "delete_person": {**t, "op": "delete_person", "id": last, "fingerprint": people[last]},
    }


def edit_answers() -> J:
    """One example per answer, with its HTTP status and the request it answers."""
    p, _, _ = _renovation_register()
    requests = edit_requests()
    # set_tag on L0-ELC-001 (index 6): its line gets the tag, so its fingerprint changes.
    tagged = {**p.register.rows[6], "tags": {"origin": "Brief", "category": "Code"}}
    # add_requirement below L1-LIB-011: the next number of L1-LIB- (009 retired, 012 in use).
    new_req = ReqSpec("L1-LIB-013", "Study desks shall have task lighting.")
    new_row = {"req": "L1-LIB-013", "indent": 2}
    conflict_request = {
        **requests["set_field"],
        "id": "L1-LIB-010",
        "fingerprint": fingerprint(p.requirements[1].lines()),
        "field": "statement",
        "value": "The reading room shall seat 90 patrons.",
    }
    return {
        "ok": {
            "status": 200,
            "request": requests["set_tag"],
            "body": {
                "ok": True,
                "rows": [
                    {"index": 6, "fingerprint": fingerprint([f"  - {_flow(tagged)}"]),
                     "id": "L0-ELC-001"},
                ],
            },
        },
        "created": {
            "status": 200,
            "request": requests["add_requirement"],
            "body": {
                "ok": True,
                "created_id": "L1-LIB-013",
                "rows": [
                    {"index": 4, "fingerprint": fingerprint([f"  - {_flow(new_row)}"]),
                     "id": "L1-LIB-013"},
                ],
                "requirements": [
                    {"id": "L1-LIB-013", "fingerprint": fingerprint(new_req.lines())},
                ],
            },
        },
        "problem": {
            "status": 400,
            "request": {**requests["set_field"], "field": "id", "value": "L1-LIB-099"},
            "body": {
                "problem": {
                    "code": "FIELD_LOCKED",
                    "message": "A requirement's ID cannot be changed.",
                }
            },
        },
        "forbidden": {
            "status": 403,
            "request": {**requests["set_tag"], "token": "stale-token"},
            "body": {
                "problem": {
                    "code": "FORBIDDEN",
                    "message": "Edits are accepted only from the viewer page this service "
                    "opened. Reload the page.",
                }
            },
        },
        "conflict": {
            "status": 409,
            "request": conflict_request,
            "body": {
                "conflict": {
                    "item": {"kind": "requirement", "id": "L1-LIB-010"},
                    "yours": "The reading room shall seat 90 patrons.",
                    "theirs": "The reading room shall seat 80 patrons and 6 wheelchair users.",
                }
            },
        },
        "conflict_row": {
            "status": 409,
            "request": requests["set_row_text"],
            "body": {
                "conflict": {
                    "item": {"kind": "row", "index": 5},
                    "yours": "Power, data and lighting",
                    "theirs": "Power and IT",
                }
            },
        },
        "retry": {
            "status": 503,
            "request": requests["move_rows"],
            "body": {"retry": 5, "file": REG_FILE},
        },
    }  # fmt: skip


# --------------------------------------------------------------------------- talking to the plan

# M01 (#323): the snapshot fields for talking to the plan, the change operations of
# ChangeOp with their answers, and the changed event. Addressed against renovation.json
# (WBS, people, records) and sprints.json (series, tracks, backlog).
ASSISTANT_DAY = "2026-12-12"


def _owner() -> J:
    return prov("owner", by="owner", on=ASSISTANT_DAY)


def _item_lines(row: J) -> list[str]:
    """Stand-in lines of a WBS item for its example fingerprint (the builder hashes the
    item's real lines; reference.md, Fingerprints)."""
    return [f"  - id: {row['id']}", f"    name: {_scalar(row['name'])}"]


def _qty(q: J) -> str:
    return f"{q['value']}{q['unit']}"


def _proposed(item: str, item_kind: str, name: str, field: str, value: str, p: J) -> J:
    return {
        "item": item,
        "item_kind": item_kind,
        "name": name,
        "field": field,
        "value": value,
        "note": p.get("note"),
        "by": p.get("by"),
        "on": p.get("on"),
    }


def proposed_values(snap: J) -> list[J]:
    """The snapshot's ``proposed`` list, in its order: rows in WBS order (the item's own
    keys, its sizing, then its people, needs and dependencies), people, deliverables,
    backlog items, then requirement and assumption records."""
    out: list[J] = []
    after_of: dict[str, list[J]] = {}
    for dep in snap["dependencies"]:
        after_of.setdefault(dep["succ"], []).append(dep)
    for row in snap["rows"]:
        rid, name = row["id"], row["name"]

        def add(field: str, value: str, p: J | None, rid: str = rid, name: str = name) -> None:
            if p is not None and p["kind"] == "proposed":
                out.append(_proposed(rid, "row", name, field, value, p))

        for key, p in row.get("provenance", {}).items():
            add(key, name if key in ("item", "name") else str(row.get(key, "")), p)
        inputs = row.get("inputs") or {}
        sizing = inputs.get("sizing")
        if sizing:
            add(sizing["mode"], _qty(sizing["qty"]), sizing.get("provenance"))
        for a in inputs.get("assignments", []):
            add(f"people:{a['person']}", f"{a['percent']}%", a.get("provenance"))
        for n in inputs.get("needs", []):
            each = "" if n.get("percent", "100") == "100" else f" at {n['percent']}%"
            add(f"needs:{n['role']}", f"{n['role']} \u00d7 {n['count']}{each}", n.get("provenance"))
        for dep in after_of.get(rid, []):
            lag = ""
            if "lag" in dep:
                sign = "" if dep["lag"]["value"].startswith("-") else "+"
                lag = f" {sign}{_qty(dep['lag'])}"
            add(f"after:{dep['pred']}", dep["type"] + lag, dep.get("provenance"))
    for person in snap["people"]:
        p = person.get("provenance")
        if p is not None and p["kind"] == "proposed":
            out.append(
                _proposed(
                    person["id"],
                    "person",
                    person["name"],
                    "hourly_rate",
                    person["hourly_rate"] or "",
                    p,
                )
            )
    for d in snap["deliverables"]:
        p = d.get("provenance")
        if p is not None and p["kind"] == "proposed":
            out.append(_proposed(d["id"], "deliverable", d["name"], "item", d["name"], p))
    for b in snap["sprints"]["backlog"]:
        p = b.get("provenance", {}).get("estimate")
        if p is not None and p["kind"] == "proposed" and b.get("estimate"):
            out.append(
                _proposed(b["id"], "backlog_item", b["name"], "estimate", _qty(b["estimate"]), p)
            )
    for r in snap["requirements"]["records"]:
        p = r.get("provenance")
        if p is not None and p["kind"] == "proposed":
            out.append(_proposed(r["id"], "requirement", r["id"], "item", r["statement"], p))
    return out  # fmt: skip


def assistant() -> J:
    """renovation.json as the snapshot gives it once the builder fills the fields for
    talking to the plan (M08): row fingerprints and provenance, values of kind owner,
    project.in_git and project.fingerprint, the proposed list, and a last change made by
    the assistant. The folder is not in Git, so there is no branch."""
    snap = renovation()
    snap["meta"].update(
        snapshot_id="20261212T101500-assistant",
        generated_at="2026-12-12T10:15:00+01:00",
        branch=None,
        last_change={
            "file": "wbs/10-design.yaml",
            "time": "2026-12-12T10:14:58+01:00",
            "author": None,
            "by": "assistant",
            "summary": "1 sizing changed",
        },
    )
    snap["project"]["in_git"] = False
    snap["project"]["fingerprint"] = fingerprint(
        [
            "project:",
            "  id: library-renovation",
            "  name: Library renovation",
            "  start: 2027-03-01",
        ]
    )
    rows = {r["id"]: r for r in snap["rows"]}
    for row in snap["rows"]:
        row["fingerprint"] = fingerprint(_item_lines(row))
    # The owner said the design takes 80 h (set_sizing with origin owner, by the assistant).
    rows["T-DESIGN"]["inputs"]["sizing"]["provenance"] = _owner()
    rows["T-SURVEY"]["provenance"] = {
        "item": prov("source", ref="brief.md \u00a72.1", by="assistant", on=ASSISTANT_DAY),
        "objective": _owner(),
    }
    rows["G-FITOUT"]["provenance"] = {
        "name": {**prov("proposed", by="assistant", on=ASSISTANT_DAY),
                 "note": "the brief calls the last phase the fit-out"},
    }  # fmt: skip
    snap["proposed"] = proposed_values(snap)
    return snap


def _assistant_ids() -> tuple[J, dict[str, str]]:
    snap = assistant()
    return snap, {r["id"]: r["fingerprint"] for r in snap["rows"]}


def change_requests() -> J:
    """One valid request per operation of ChangeOp, keyed by op, as the /mcp tools send
    them (no token; POST /api/edit adds it)."""
    snap, fp = _assistant_ids()
    people = {p["id"]: p["fingerprint"] for p in snap["people"]}
    assert "P-OKAFOR" in people
    proposed = snap["proposed"]
    source = {"kind": "source", "ref": "brief.md \u00a75", "quote": "a two-week snagging period"}
    return {
        "add_item": {"op": "add_item", "kind": "task", "parent": "G-BUILD",
                     "place_after": "T-REWIRE", "name": "Fire alarm wiring",
                     "description": "Wire the new fire alarm panel and detectors.",
                     "label": "alarm",
                     "origin": {"kind": "proposed", "note": "the rewiring needs a fire alarm"}},
        "set_item": {"op": "set_item", "id": "T-STRIP", "fingerprint": fp["T-STRIP"],
                     "name": "Strip-out and asbestos check",
                     "objective": "Leave bare walls with no asbestos.",
                     "origin": {"kind": "owner"}},
        "move_item": {"op": "move_item", "id": "T-CATALOGUE", "fingerprint": fp["T-CATALOGUE"],
                      "parent": "G-BUILD", "place_after": None},
        "delete_item": {"op": "delete_item", "id": "G-BUILD", "fingerprint": fp["G-BUILD"]},
        "set_sizing": {"op": "set_sizing", "id": "T-STRIP", "fingerprint": fp["T-STRIP"],
                       "duration": "4d", "origin": {"kind": "owner", "note": "said on the phone"}},
        "clear_sizing": {"op": "clear_sizing", "id": "T-CATALOGUE"},
        "add_dependency": {"op": "add_dependency", "predecessor": "T-STRIP",
                           "successor": "T-REWIRE", "type": "SS", "lag": "2d",
                           "origin": {"kind": "proposed",
                                      "note": "rewiring follows the strip-out room by room"}},
        "set_dependency": {"op": "set_dependency", "predecessor": "T-FURNITURE",
                           "successor": "T-CATALOGUE", "type": "FS", "lag": None,
                           "fingerprint": fp["T-CATALOGUE"], "origin": {"kind": "owner"}},
        "remove_dependency": {"op": "remove_dependency", "predecessor": "T-FURNITURE",
                              "successor": "M-REOPEN", "confirmed": True},
        "set_assignment": {"op": "set_assignment", "task": "T-STRIP", "person": "P-OKAFOR",
                           "percent": 50, "origin": {"kind": "owner"}},
        "remove_assignment": {"op": "remove_assignment", "task": "T-CATALOGUE",
                              "person": "P-OKAFOR"},
        "set_need": {"op": "set_need", "task": "T-REWIRE", "role": "Electrician", "count": 2,
                     "percent": "80", "origin": source | {"ref": "brief.md \u00a73.2",
                                                          "quote": "two licensed electricians"}},
        "remove_need": {"op": "remove_need", "task": "T-CATALOGUE", "role": "IT technician",
                        "confirmed": True},
        "add_series": {"op": "add_series", "name": "Support sprints", "parent": "G-ALL",
                       "place_after": "S-DEV", "sprint_length": "1w", "start": "2027-09-06",
                       "focus_factor": 0.6, "label": "support",
                       "origin": {"kind": "proposed", "note": "a weekly rhythm for small fixes"}},
        "set_series": {"op": "set_series", "id": "S-DEV", "field": "focus_factor", "value": "0.75",
                       "origin": {"kind": "owner"}},
        "remove_series": {"op": "remove_series", "id": "S-DEV", "confirmed": True},
        "add_track": {"op": "add_track", "series": "S-DEV", "place_after": "TR-B",
                      "name": "Mobile team",
                      "members": [{"person": "P-LEE", "percent": 50}, {"person": "P-IYER"}],
                      "label": "mobile", "origin": {"kind": "owner"}},
        "set_track": {"op": "set_track", "id": "TR-B",
                      "members": [{"person": "P-BERG", "percent": "100"}],
                      "origin": {"kind": "owner"}},
        "remove_track": {"op": "remove_track", "id": "TR-B"},
        "add_backlog_item": {"op": "add_backlog_item", "parent": "F-13", "place_after": "SF-132",
                             "name": "Remember me", "estimate": "3pd",
                             "origin": {"kind": "proposed", "note": "like sign-in, smaller"}},
        "set_backlog_item": {"op": "set_backlog_item", "id": "F-12", "field": "estimate",
                             "value": "12pd", "origin": {"kind": "owner"}},
        "move_backlog_item": {"op": "move_backlog_item", "id": "F-15", "parent": "E-02",
                              "place_after": None},
        "delete_backlog_item": {"op": "delete_backlog_item", "id": "F-17", "confirmed": True},
        "place_item": {"op": "place_item", "item": "F-25", "sprint": "B3"},
        "unplace_item": {"op": "unplace_item", "item": "F-11"},
        "set_setting": {"op": "set_setting", "key": "currency", "value": "GBP",
                        "fingerprint": snap["project"]["fingerprint"]},
        "confirm_values": {"op": "confirm_values", "values": [
            {"item": v["item"], "field": v["field"], "fingerprint": fp[v["item"]]}
            for v in proposed[:2]]},
        "batch": {"op": "batch", "ops": [
            {"op": "add_item", "kind": "group", "parent": "G-ALL", "place_after": "G-FITOUT",
             "name": "Handover", "label": "handover", "origin": source},
            {"op": "add_item", "kind": "task", "parent": "@handover", "name": "Snagging",
             "label": "snag", "origin": source},
            {"op": "set_sizing", "id": "@snag", "duration": "10d", "origin": source},
            {"op": "add_dependency", "predecessor": "M-REOPEN", "successor": "@snag",
             "origin": {"kind": "owner"}},
            {"op": "set_assignment", "task": "@snag", "person": "P-RUIZ", "percent": "20",
             "origin": {"kind": "proposed", "note": "one day a week of the architect's time"}},
        ]},
    }  # fmt: skip


def change_answers() -> J:
    """One example per kind of answer to the operations of ChangeOp, with its HTTP status
    and the request it answers."""
    snap, fp = _assistant_ids()
    requests = change_requests()
    batch = requests["batch"]
    loop = {"op": "batch", "ops": [
        requests["set_sizing"],
        {"op": "add_dependency", "predecessor": "M-REOPEN", "successor": "T-SURVEY",
         "origin": {"kind": "owner"}},
    ]}  # fmt: skip
    stale = {"op": "batch", "ops": [
        requests["clear_sizing"],
        {**requests["set_sizing"], "fingerprint": "0123456789ab"},
    ]}  # fmt: skip
    proposed = snap["proposed"]
    not_proposed = {
        "op": "confirm_values",
        "values": [
            {"item": proposed[0]["item"], "field": proposed[0]["field"]},
            {"item": "T-SURVEY", "field": "duration"},
        ],
    }
    new = {
        "G-001": ["  - id: G-001", "    name: Handover", "    items:"],
        "T-001": ["      - id: T-001", "        name: Snagging", "        duration: 10d"],
    }
    return {
        "batch_ok": {
            "status": 200,
            "request": batch,
            "body": {
                "ok": True,
                "created": [
                    {"index": 0, "label": "handover", "id": "G-001"},
                    {"index": 1, "label": "snag", "id": "T-001"},
                ],
                "items": [
                    {"kind": "group", "id": "G-001", "change": "added",
                     "fingerprint": fingerprint(new["G-001"])},
                    {"kind": "task", "id": "T-001", "change": "added",
                     "fingerprint": fingerprint(new["T-001"])},
                ],
            },
        },
        "created": {
            "status": 200,
            "request": requests["add_item"],
            "body": {
                "ok": True,
                "created_id": "T-001",
                "created": [{"index": 0, "label": "alarm", "id": "T-001"}],
                "items": [{"kind": "task", "id": "T-001", "change": "added",
                           "fingerprint": fingerprint(["  - id: T-001",
                                                       "    name: Fire alarm wiring"])}],
            },
        },
        "confirmed": {
            "status": 200,
            "request": requests["confirm_values"],
            "body": {
                "ok": True,
                "items": [
                    {"kind": "task", "id": v["item"], "change": "changed",
                     "fingerprint": fingerprint([
                         *_item_lines({"id": v["item"], "name": v["name"]}),
                         "    provenance: {people: {kind: confirmed, by: owner, "
                         f"date: {ASSISTANT_DAY}}}}}",
                     ])}
                    for v in proposed[:2]
                ],
            },
        },
        "needs_confirmation": {
            "status": 400,
            "request": requests["delete_item"],
            "body": {
                "problem": {
                    "code": "NEEDS_CONFIRMATION",
                    "message": "Deleting Construction (G-BUILD) also deletes its 3 tasks, and "
                    "Furniture installation (T-FURNITURE) starts after one of them. Ask the "
                    "owner, then send it again with confirmed: true.",
                    "item": {"id": "G-BUILD", "name": "Construction"},
                    "dependents": [
                        {"id": "T-STRIP", "name": "Strip-out",
                         "how": "under G-BUILD, deleted with it"},
                        {"id": "T-REWIRE", "name": "Electrical rewiring",
                         "how": "under G-BUILD, deleted with it"},
                        {"id": "T-CARPENTRY", "name": "Carpentry and shelving",
                         "how": "under G-BUILD, deleted with it"},
                        {"id": "T-FURNITURE", "name": "Furniture installation",
                         "how": "starts after T-CARPENTRY"},
                    ],
                }
            },
        },
        "batch_refused": {
            "status": 400,
            "request": loop,
            "body": {
                "problem": {
                    "code": "DEPENDENCY_LOOP",
                    "message": "Change 2 (index 1) would make a loop: Site survey (T-SURVEY) "
                    "would start after Public reopening (M-REOPEN), which already comes after "
                    "it. Nothing was saved.",
                    "index": 1,
                    "items": ["T-SURVEY", "T-DESIGN", "M-PERMIT-SUB", "T-PERMIT-WAIT",
                              "T-CARPENTRY", "T-FURNITURE", "M-REOPEN"],
                }
            },
        },
        "not_found": {
            "status": 400,
            "request": {k: v for k, v in requests["set_sizing"].items() if k != "fingerprint"}
            | {"id": "T-NOPE"},
            "body": {
                "problem": {
                    "code": "NOT_FOUND",
                    "message": "There is no item T-NOPE in the plan.",
                    "items": ["T-NOPE"],
                }
            },
        },
        "not_proposed": {
            "status": 400,
            "request": not_proposed,
            "body": {
                "problem": {
                    "code": "NOT_PROPOSED",
                    "message": "The duration of Site survey (T-SURVEY) is not proposed (it is "
                    "from the brief), so there is nothing to confirm. Nothing was confirmed.",
                    "index": 1,
                    "items": ["T-SURVEY"],
                }
            },
        },
        "batch_conflict": {
            "status": 409,
            "request": stale,
            "body": {
                "conflict": {
                    "item": {"kind": "task", "id": "T-STRIP"},
                    "yours": "4d",
                    "theirs": "3d",
                    "index": 1,
                }
            },
        },
    }  # fmt: skip


def changed_events() -> J:
    """One ``changed`` event (contract/events.md) per author."""
    answers = change_answers()
    return {
        "assistant": {
            "author": "assistant",
            "items": [{k: i[k] for k in ("kind", "id", "change")}
                      for i in answers["batch_ok"]["body"]["items"]],
            "summary": "1 group added under 1 Library renovation \u00b7 1 task added under "
            "1.4 Handover \u00b7 1 sizing changed \u00b7 1 dependency added \u00b7 "
            "1 assignment changed",
            "files": ["plan.yaml"],
        },
        "owner_chat": {
            "author": "owner-chat",
            "items": [{"kind": "task", "id": "T-STRIP", "change": "changed"}],
            "summary": "1 sizing changed",
            "files": ["wbs/20-construction.yaml"],
        },
        "owner_viewer": {
            "author": "owner-viewer",
            "items": [{"kind": "requirement", "id": "L1-LIB-011", "change": "changed"}],
            "summary": "1 requirement changed",
            "files": [REQ_FILE],
        },
        "deleted": {
            "author": "assistant",
            "items": [
                {"kind": "group", "id": "G-BUILD", "change": "deleted"},
                {"kind": "task", "id": "T-STRIP", "change": "deleted"},
                {"kind": "task", "id": "T-REWIRE", "change": "deleted"},
                {"kind": "task", "id": "T-CARPENTRY", "change": "deleted"},
                {"kind": "task", "id": "T-FURNITURE", "change": "changed"},
            ],
            "summary": "1 item deleted",
            "files": ["plan.yaml", "wbs/30-fitout.yaml", "wbs/20-construction.yaml"],
        },
        "file": {
            "author": "file",
            "items": [],
            "summary": "wbs/30-fitout.yaml changed",
            "files": ["wbs/30-fitout.yaml"],
        },
    }  # fmt: skip


# --------------------------------------------------------------------------- typed TS examples

TS_EXAMPLES = HERE.parent.parent / "viewer" / "src" / "contract" / "examples.ts"


def typescript_examples() -> str:
    """viewer/src/contract/examples.ts: examples as typed values, so that the viewer's
    typecheck proves the TypeScript types accept them (contract.test.ts compares them
    with the JSON files)."""

    def value(data: Any) -> str:
        return json.dumps(data, ensure_ascii=False, indent=2)

    return "\n".join(
        [
            "// Contract examples as typed values: `npm run typecheck` proves the generated types",
            "// accept them, and contract.test.ts checks they equal the JSON files in",
            "// contract/examples. Test data only; the app never imports this file.",
            "// GENERATED by contract/examples/make_examples.py -- do not edit.",
            "import type {",
            "  ChangeOp,",
            "  EditConflictAnswer,",
            "  EditOk,",
            "  EditOp,",
            "  PlanEditOp,",
            "  EditProblemAnswer,",
            "  EditRequest,",
            "  EditRetryAnswer,",
            "} from './edit'",
            "import type { ChangedEvent, Snapshot } from './snapshot'",
            "",
            "/** An answer of POST /api/edit with its HTTP status and the request it answers. */",
            "export type EditExchange =",
            "  | { status: 200; request: EditRequest; body: EditOk }",
            "  | { status: 400 | 403; request: EditRequest; body: EditProblemAnswer }",
            "  | { status: 409; request: EditRequest; body: EditConflictAnswer }",
            "  | { status: 503; request: EditRequest; body: EditRetryAnswer }",
            "",
            f"export const renovation: Snapshot = {value(renovation())}",
            "",
            "export const editRequests: { [K in EditOp]: Extract<EditRequest, { op: K }> } = "
            f"{value(edit_requests())}",
            "",
            "export const planEditRequests: "
            "{ [K in PlanEditOp]: Extract<EditRequest, { op: K }> } = "
            f"{value(plan_edit_requests())}",
            "",
            f"export const editAnswers: Record<string, EditExchange> = {value(edit_answers())}",
            "",
            f"export const assistant: Snapshot = {value(assistant())}",
            "",
            "export const changeRequests: "
            "{ [K in ChangeOp]: Extract<EditRequest, { op: K }> } = "
            f"{value(change_requests())}",
            "",
            f"export const changeAnswers: Record<string, EditExchange> = {value(change_answers())}",
            "",
            f"export const changedEvents: Record<string, ChangedEvent> = {value(changed_events())}",
            "",
        ]
    )


# --------------------------------------------------------------------------- main

EXAMPLES = {
    "renovation.json": renovation,
    "sprints.json": sprints,
    "bad-entries.json": bad_entries,
    "empty.json": empty,
    "large-1k.json": large_1k,
    "edit-requests.json": edit_requests,
    "plan-edit-requests.json": plan_edit_requests,
    "edit-answers.json": edit_answers,
    "assistant.json": assistant,
    "change-requests.json": change_requests,
    "change-answers.json": change_answers,
    "changed-events.json": changed_events,
}


def render(name: str) -> str:
    data = EXAMPLES[name]()
    if name == "large-1k.json":  # compact, as the service sends it
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def outputs() -> dict[Path, str]:
    """Generated text per output path: the JSON examples and the typed TS examples."""
    out = {HERE / name: render(name) for name in EXAMPLES}
    out[TS_EXAMPLES] = typescript_examples()
    return out


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the example snapshots.")
    parser.add_argument("--check", action="store_true", help="fail if a file differs")
    args = parser.parse_args(list(argv) if argv is not None else None)
    stale = []
    for path, text in outputs().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current is not None:
            current = current.replace("\r\n", "\n")  # Git may check out CRLF
        if current == text:
            continue
        if args.check:
            stale.append(path.name)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.name} ({len(text.encode()):,} bytes)")
    for name in stale:
        print(f"out of date: {name}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
