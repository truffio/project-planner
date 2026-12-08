"""Writing the records of the old level files as ``requirements.yaml`` and ``register.yaml``.

Canonical block style of ``docs/format/reference.md`` section 10: one record per list entry, keys
in the order ``id``, ``kind`` (assumptions only), ``level``, ``requirement_type``,
``statement``, ``rationale``, ``status``, ``provenance`` (one flow mapping), then the other
fields in the order read; a blank line between records. The register has one unindented
``{req: ID}`` row per record, in the same order. The text is written with the same helpers as
the edit layer, so a later edit finds it in the style it writes.
"""

from __future__ import annotations

from collections.abc import Sequence

import yaml

from project_planner.edits._records import value_lines
from project_planner.edits._yaml import flow_mapping, key_text, scalar
from project_planner.planfiles.model import Provenance, RecordKind, Requirement

__all__ = ["MigrationError", "render_register", "render_requirements"]

_DASH = 2
_COLUMN = _DASH + 2


class MigrationError(Exception):
    """Something the migration cannot do without losing data; nothing has been changed."""


def _provenance(p: Provenance) -> str:
    items: list[tuple[str, str]] = [("kind", p.kind.value)]
    if p.by is not None:
        items.append(("by", scalar(p.by, flow=True)))
    if p.ref is not None:
        items.append(("ref", scalar(p.ref, flow=True)))
    if p.quote is not None:
        items.append(("quote", scalar(p.quote, flow=True)))
    if p.date is not None:
        items.append(("date", p.date.isoformat()))
    if p.note is not None:
        items.append(("note", scalar(p.note, flow=True)))
    return flow_mapping(items)


def _record_lines(record: Requirement) -> list[str]:
    pad = " " * _COLUMN
    lines = value_lines(" " * _DASH + "- ", "id", record.id, _COLUMN)
    if record.kind is RecordKind.ASSUMPTION:
        lines.append(f"{pad}kind: assumption")
    for key, value in (
        ("level", record.level),
        ("requirement_type", record.requirement_type),
        ("statement", record.statement),
        ("rationale", record.rationale),
        ("status", record.status),
    ):
        if value is not None:
            lines += value_lines(pad, key, value, _COLUMN)
    if record.provenance is not None:
        lines.append(f"{pad}provenance: {_provenance(record.provenance)}")
    for name, value in record.other_fields.items():
        lines += value_lines(pad, key_text(name, flow=False), value, _COLUMN)
    return lines


def render_requirements(records: Sequence[Requirement], newline: str = "\n") -> str:
    """The text of ``requirements.yaml`` for ``records`` (in the order given).

    Raises:
        MigrationError: if the text would not read back as the same records.
    """
    out = [
        "# Requirements: converted from requirements/L*.md by `planner migrate` (format 0.2).",
        "# How they are arranged in the register is in register.yaml.",
    ]
    if not records:
        out.append("requirements: []")
    else:
        out.append("requirements:")
        for i, record in enumerate(records):
            if i:
                out.append("")
            out += _record_lines(record)
    text = newline.join(out) + newline
    _verify(text, records)
    return text


def render_register(records: Sequence[Requirement], newline: str = "\n") -> str:
    """The text of ``register.yaml``: one unindented ``{req: ID}`` row per record."""
    out = [
        "# The register: how the records of requirements.yaml are shown in the requirements view.",
        "# One row per line, in display order. Indentation is layout only: it links nothing.",
    ]
    if not records:
        out.append("rows: []")
    else:
        out.append("rows:")
        out += [f"  - {{req: {scalar(r.id, flow=True)}}}" for r in records]
    return newline.join(out) + newline


def _verify(text: str, records: Sequence[Requirement]) -> None:
    """Read the text back with YAML and compare every field (a bug here must never lose data)."""
    data = yaml.safe_load(text)
    got = data.get("requirements") if isinstance(data, dict) else None
    if not isinstance(got, list) or len(got) != len(records):
        raise MigrationError("internal error: requirements.yaml does not read back")
    for entry, record in zip(got, records, strict=True):
        expected: dict[str, object] = {"id": record.id}
        if record.kind is RecordKind.ASSUMPTION:
            expected["kind"] = "assumption"
        for key, value in (
            ("level", record.level),
            ("requirement_type", record.requirement_type),
            ("statement", record.statement),
            ("rationale", record.rationale),
            ("status", record.status),
        ):
            if value is not None:
                expected[key] = value
        if record.provenance is not None:
            p = record.provenance
            expected["provenance"] = {
                k: v
                for k, v in (
                    ("kind", p.kind.value),
                    ("by", p.by),
                    ("ref", p.ref),
                    ("quote", p.quote),
                    ("date", p.date),
                    ("note", p.note),
                )
                if v is not None
            }
        expected.update(record.other_fields)
        if entry != expected:
            raise MigrationError(
                f"internal error: {record.id} would not read back the same "
                f"(wrote {entry!r}, expected {expected!r})"
            )
