"""An independent reading of requirements.yaml and register.yaml for the edit-layer tests.

It does not use the edit layer: records and rows come from
``planfiles.schema.load_yaml_as_json`` with the rules of reference section 10
written out again here, and fingerprints from ``planfiles.fingerprint`` on a
separate parse (the pure-Python PyYAML loader), as R01's contract tests do. Until
the loader (R03) fills ``LoadedPlan.requirement_records`` and ``register``, this is
what "edit then load" compares against.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.planfiles.fingerprint import (
    entry_spans,
    entry_start,
    fingerprint_lines,
    split_lines,
)
from project_planner.planfiles.schema import FileKind, load_yaml_as_json, rule_errors, schema_for

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


@dataclass
class ViewRow:
    """A row of the register as shown."""

    kind: str
    value: str
    indent: int
    tags: dict[str, str] = field(default_factory=dict)
    arranged: bool = True
    index: int | None = None
    fingerprint: str | None = None
    written: int = 0  # the indent as written (before the loader's clamp)

    def key(self) -> tuple[Any, ...]:
        return (self.kind, self.value, self.indent, tuple(sorted(self.tags.items())), self.arranged)


@dataclass
class View:
    """What a loader would show: records in file order, columns, register rows, retired IDs."""

    records: list[dict[str, Any]]
    columns: list[tuple[str, str]]
    rows: list[ViewRow]
    retired: list[str]
    record_prints: dict[str, str]
    row_prints: list[str]
    rule_problems: list[str]
    schema_problems: list[str]

    @property
    def record_ids(self) -> list[str]:
        return [r["id"] for r in self.records]

    def row_keys(self) -> list[tuple[Any, ...]]:
        return [r.key() for r in self.rows]


def _strip_bom(text: str) -> str:
    return text[1:] if text.startswith("\ufeff") else text


def _prints(text: str, key: str) -> list[str]:
    """Fingerprints of the entries of top-level list ``key``, as the loader computes them."""
    body = _strip_bom(text)
    lines = split_lines(body)
    root = yaml.compose(body, Loader=yaml.SafeLoader)
    if not isinstance(root, yaml.MappingNode):
        return []
    keys = [(k.value, k.start_mark.line + 1, v) for k, v in root.value]
    for i, (name, _, value) in enumerate(keys):
        if name != key or not isinstance(value, yaml.SequenceNode):
            continue
        end = keys[i + 1][1] if i + 1 < len(keys) else len(lines) + 1
        starts = [entry_start(lines, item.start_mark.line + 1) for item in value.value]
        return [fingerprint_lines(lines, s) for s in entry_spans(lines, starts, end)]
    return []


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _schema_errors(data: Any, kind: FileKind) -> list[str]:
    try:
        import jsonschema
    except ImportError:  # pragma: no cover
        return []
    validator = jsonschema.Draft202012Validator(schema_for(kind))
    return [
        f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}"
        for e in validator.iter_errors(data)
    ]


def view(requirements: str | None, register: str | None) -> View:
    """Read both texts (``None``: the file does not exist)."""
    req_data = load_yaml_as_json(_strip_bom(requirements)) if requirements else None
    reg_data = load_yaml_as_json(_strip_bom(register)) if register else None
    req_data = req_data or {}
    reg_data = reg_data or {}

    records: list[dict[str, Any]] = []
    record_prints: dict[str, str] = {}
    prints = _prints(requirements, "requirements") if requirements else []
    seen: set[str] = set()
    for i, record in enumerate(req_data.get("requirements") or []):
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            continue
        rid = record["id"]
        if not ID.fullmatch(rid) or rid in seen:
            continue
        seen.add(rid)
        records.append(record)
        record_prints[rid] = prints[i]
    known = {r["id"] for r in records}
    kinds = {r["id"]: r.get("kind", "requirement") for r in records}
    del kinds

    columns: list[tuple[str, str]] = []
    column_ids: set[str] = set()
    for column in reg_data.get("columns") or []:
        if (
            isinstance(column, dict)
            and isinstance(column.get("id"), str)
            and column.get("name")
            and column["id"] not in column_ids
        ):
            column_ids.add(column["id"])
            columns.append((column["id"], str(column["name"])))

    rows: list[ViewRow] = []
    row_prints = _prints(register, "rows") if register else []
    arranged: set[str] = set()
    previous = -1
    for index, row in enumerate(reg_data.get("rows") or []):
        if not isinstance(row, dict):
            continue
        present = [k for k in ("req", "title", "note") if k in row]
        if len(present) != 1:
            continue
        kind = present[0]
        value = row[kind]
        if not isinstance(value, str) or not value:
            continue
        if kind == "req":
            if value not in known or value in arranged:
                continue
            arranged.add(value)
        indent = row.get("indent", 0)
        if isinstance(indent, bool) or not isinstance(indent, int) or indent < 0:
            indent = 0
        written = indent
        indent = min(indent, previous + 1)
        previous = indent
        tags: dict[str, str] = {}
        for key, tag in (row.get("tags") or {}).items():
            text = _text(tag)
            if key in column_ids and text not in (None, ""):
                tags[key] = text  # type: ignore[assignment]
        rows.append(ViewRow(kind, value, indent, tags, True, index, row_prints[index], written))
    for record in records:
        if record["id"] not in arranged:
            rows.append(ViewRow("req", record["id"], 0, {}, False))

    retired = [r for r in (reg_data.get("retired_ids") or []) if isinstance(r, str)]
    problems = [str(e) for e in rule_errors("requirementsFile", req_data)]
    problems += [str(e) for e in rule_errors("registerFile", reg_data, known_ids=known)]
    schema = []
    if requirements is not None:
        schema += _schema_errors(req_data, FileKind.REQUIREMENTS)
    if register is not None:
        schema += _schema_errors(reg_data, FileKind.REGISTER)
    return View(records, columns, rows, retired, record_prints, row_prints, problems, schema)


def kind_of(record: dict[str, Any]) -> str:
    """A record's kind as the loader reads it."""
    return "assumption" if record.get("kind") == "assumption" else "requirement"
