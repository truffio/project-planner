"""Origins: the provenance of a row's own keys, and the snapshot's ``proposed`` list.

The contract has no separate ``origin`` key: an origin is the plan files' ``provenance`` record
(``kind`` owner, source, proposed or confirmed, with ``by``, ``on``, ``ref``, ``note``), given
on the value it belongs to:

* a row's own keys (``item``, ``name``, ``description``, ``objective``; for a series
  ``sprint_length``, ``start``, ``focus_factor``) in ``Row.provenance``;
* its sizing in ``inputs.sizing``, each entry of ``people``, ``needs`` and ``after`` on the entry
  (a record written for the whole list is given to every entry that inherits it);
* a person, deliverable, backlog item and requirement on the item.

``proposed`` lists every value whose provenance is proposed, in the contract's order: rows in
WBS order (each row's own keys in the order its provenance map writes them, the sizing at the
place of its ``effort`` or ``duration`` key, then its people, needs and dependencies, a track's
members), then people, deliverables, backlog items, then requirement and assumption records in
file order. ``item`` and ``field`` are what ``confirm_values`` takes: ``field`` is the key of
the item's provenance map the record is written under, or ``<list>:<entry>`` for an entry
with a record of its own. A record written for a whole list (``provenance: {after: ...}``)
gives **one** entry whose ``field`` is the list's key (``after``, ``people``, ``needs``,
``members``) and whose ``value`` joins the entries that inherit it with ``", "``, each as
``<entry> <value>`` (``T-DEMO FS, T-WALLS SS +1d``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from typing import NamedTuple

from project_planner.planfiles.model import BacklogItem as PlanBacklogItem
from project_planner.planfiles.model import Provenance, ProvenanceKind, StaffingNeed
from project_planner.snapshot._context import Context, provenance_dict
from project_planner.snapshot.types import (
    BacklogItem,
    Deliverable,
    Dependency,
    Person,
    ProposedItemKind,
    ProposedValue,
    Row,
    RowInputs,
)
from project_planner.snapshot.types import Provenance as ProvenanceDict

__all__ = ["own_provenance", "proposed_values", "quantity_text"]

_TIMES = "×"
SIZING_KEYS = ("effort", "duration")
LIST_KEYS = ("after", "people", "needs", "members", "requirements")
"""Keys of a provenance map that stand for a list; their records are on the list's entries."""


def own_provenance(prov: Mapping[str, Provenance]) -> dict[str, ProvenanceDict]:
    """``Row.provenance``: the records of the item's own keys, as written, without the sizing
    and the lists (those are on ``inputs`` and the entries)."""
    out: dict[str, ProvenanceDict] = {}
    for key, record in prov.items():
        if key in SIZING_KEYS or key in LIST_KEYS:
            continue
        made = provenance_dict(record)
        if made is not None:
            out[key] = made
    return out


def quantity_text(value: str, unit: str) -> str:
    """``"12"`` and ``"d"`` -> ``"12d"``."""
    return f"{value}{unit}"


def _number(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text


def _is_proposed(record: Provenance | None) -> bool:
    return record is not None and record.kind is ProvenanceKind.PROPOSED


def _entry(
    item: str,
    item_kind: ProposedItemKind,
    name: str,
    field: str,
    value: str,
    record: Provenance,
) -> ProposedValue:
    return {
        "item": item,
        "item_kind": item_kind,
        "name": name,
        "field": field,
        "value": value,
        "note": record.note,
        "by": record.by,
        "on": record.date.isoformat() if record.date is not None else None,
    }


# ---------------------------------------------------------------------------- list entries


class _Entry(NamedTuple):
    """One entry of a list: its ID, its value, the record it has and how a joined list reads it."""

    entry_id: str
    value: str
    record: Provenance | None
    joined: str


def _list_entries(
    key: str, entries: Iterable[_Entry], whole: Provenance | None
) -> list[tuple[str, str, Provenance]]:
    """``(field, value, record)`` of the proposed entries of one list.

    ``whole`` is the record written for the whole list. An entry whose record *is* ``whole``
    inherits it: those give one result, at the place of the first of them.
    """
    out: list[tuple[str, str, Provenance]] = []
    inherited: list[str] = []
    slot: int | None = None
    for entry_id, value, record, joined in entries:
        if record is None:
            continue
        if whole is not None and record is whole:
            if slot is None:
                slot = len(out)
                out.append((key, "", record))
            inherited.append(joined)
        elif _is_proposed(record):
            out.append((f"{key}:{entry_id}", value, record))
    if slot is not None and whole is not None:
        if _is_proposed(whole):
            out[slot] = (key, ", ".join(inherited), whole)
        else:
            del out[slot]
    return out


# --------------------------------------------------------------------------------- rows


def _own_value(ctx: Context, row: Row, key: str) -> str:
    """The value of one of a row's own keys, in plain text."""
    if key in ("item", "name"):
        return row["name"]
    if key == "description":
        return row.get("description", "")
    if key == "objective":
        return row.get("objective", "")
    if key == "structure":
        return ", ".join(f"{k}: {v}" for k, v in row.get("structures", {}).items())
    for series in ctx.plan.sprint_series:
        if series.id != row["id"]:
            continue
        if key == "sprint_length":
            return series.sprint_length_text.replace(" ", "")
        if key == "focus_factor" and series.focus_factor is not None:
            return _number(series.focus_factor)
        if key == "start" and series.start is not None:
            return series.start.isoformat()
    return ""


def _dependency_value(dep: Dependency) -> str:
    text: str = dep["type"]
    lag = dep.get("lag")
    if lag is not None:
        sign = "" if lag["value"].startswith("-") else "+"
        text += f" {sign}{lag['value']}{lag['unit']}"
    return text


def _need_value(role: str, count: str, percent: Decimal) -> str:
    each = "" if percent == Decimal(100) else f" at {_number(percent)}%"
    return f"{role} {_TIMES} {count}{each}"


def _member_entries(ctx: Context, track_id: str) -> list[_Entry]:
    for series in ctx.plan.sprint_series:
        for track in series.tracks:
            if track.id == track_id:
                return [
                    _Entry(
                        m.person_id,
                        f"{_number(m.percent)}%",
                        m.provenance,
                        f"{m.person_id} {_number(m.percent)}%",
                    )
                    for m in track.members
                ]
    return []


def _row_values(
    ctx: Context,
    row: Row,
    deps: list[Dependency],
    needs_of: Mapping[str, list[StaffingNeed]],
    out: list[ProposedValue],
) -> None:
    rid, name = row["id"], row["name"]
    info = ctx.plan.wbs.get(rid)
    pmap: Mapping[str, Provenance] = info.provenance if info is not None else {}
    inputs: RowInputs = row.get("inputs") or {"sizing": None}
    sizing = inputs["sizing"]

    def add(field: str, value: str, record: Provenance) -> None:
        out.append(_entry(rid, "row", name, field, value, record))

    for key, record in pmap.items():
        if key in LIST_KEYS or not _is_proposed(record):
            continue
        if key in SIZING_KEYS:
            if sizing is not None and sizing["mode"] == key:
                add(key, quantity_text(sizing["qty"]["value"], sizing["qty"]["unit"]), record)
            continue
        add(key, _own_value(ctx, row, key), record)

    people = []
    for a in inputs.get("assignments", []):
        entry = ctx.plan.assignments.get(f"{rid}/{a['person']}")
        text = f"{a['percent']}%"
        people.append(
            _Entry(
                a["person"],
                text,
                entry.provenance if entry is not None else None,
                f"{a['person']} {text}",
            )
        )
    for field, value, record in _list_entries("people", people, pmap.get("people")):
        add(field, value, record)

    needs = []
    for n in needs_of.get(rid, ()):
        text = _need_value(n.role, str(n.count), n.percent)
        needs.append(_Entry(n.role, text, n.provenance, text))
    for field, value, record in _list_entries("needs", needs, pmap.get("needs")):
        add(field, value, record)

    after = []
    for d in deps:
        found = ctx.plan.dependencies.get(d["id"])
        text = _dependency_value(d)
        after.append(
            _Entry(
                d["pred"],
                text,
                found.provenance if found is not None else None,
                f"{d['pred']} {text}",
            )
        )
    for field, value, record in _list_entries("after", after, pmap.get("after")):
        add(field, value, record)

    if row["kind"] == "track":
        members = _member_entries(ctx, rid)
        for field, value, record in _list_entries("members", members, pmap.get("members")):
            add(field, value, record)


# ---------------------------------------------------------------------------- the list


def _item_values(
    out: list[ProposedValue],
    item: str,
    item_kind: ProposedItemKind,
    name: str,
    prov: Mapping[str, Provenance],
    value_of: Callable[[str], str | None],
) -> None:
    for key, record in prov.items():
        if not _is_proposed(record):
            continue
        value = value_of(key)
        if value is None:
            continue
        out.append(_entry(item, item_kind, name, key, value, record))


def proposed_values(
    ctx: Context,
    rows: list[Row],
    dependencies: list[Dependency],
    people: list[Person],
    deliverables: list[Deliverable],
    backlog: list[BacklogItem],
) -> list[ProposedValue]:
    """The snapshot's ``proposed`` list (the module's docstring gives the order)."""
    out: list[ProposedValue] = []
    deps_of: dict[str, list[Dependency]] = {}
    for dep in dependencies:
        deps_of.setdefault(dep["succ"], []).append(dep)
    needs_of: dict[str, list[StaffingNeed]] = {}
    for need in ctx.plan.needs:
        needs_of.setdefault(need.task_id, []).append(need)
    for row in rows:
        _row_values(ctx, row, deps_of.get(row["id"], []), needs_of, out)

    for person in people:
        info = ctx.plan.people.get(person["id"])
        if info is None:
            continue

        def person_value(
            key: str, person: Person = person, role: str | None = info.role
        ) -> str | None:
            if key == "hourly_rate":
                return person["hourly_rate"]
            if key in ("item", "name"):
                return person["name"]
            if key == "role":
                return role
            if key == "description":
                return person.get("description")
            return None

        _item_values(out, person["id"], "person", person["name"], info.provenance, person_value)

    plan_deliverables = {d.id: d for d in ctx.plan.deliverables}
    for entry in deliverables:
        d = plan_deliverables.get(entry["id"])
        if d is None:
            continue

        def deliverable_value(key: str, entry: Deliverable = entry) -> str | None:
            if key in ("item", "name"):
                return entry["name"]
            if key == "milestone":
                return entry["milestone"]
            if key == "produced_by":
                return ", ".join(entry["tasks"])
            return None

        _item_values(
            out, entry["id"], "deliverable", entry["name"], d.provenance, deliverable_value
        )

    plan_backlog = {b.id: b for b in ctx.plan.backlog}
    for card in backlog:
        b = plan_backlog.get(card["id"])
        if b is None:
            continue

        def backlog_value(key: str, b: PlanBacklogItem = b, card: BacklogItem = card) -> str | None:
            if key in ("item", "name"):
                return card["name"]
            if key == "estimate":
                est = card.get("estimate")
                if est is None:
                    return None
                text = (b.estimate_text or "").replace(" ", "").lower()
                unit = "pd" if text.endswith("pd") else est["unit"]
                return quantity_text(est["value"], unit)
            if key == "description":
                return b.description
            return None

        _item_values(out, card["id"], "backlog_item", card["name"], b.provenance, backlog_value)

    for record in ctx.plan.requirement_records:
        if _is_proposed(record.provenance) and record.provenance is not None:
            out.append(
                _entry(
                    record.id, "requirement", record.id, "item", record.statement, record.provenance
                )
            )
    return out
