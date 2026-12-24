"""Industry standards (#363): a standard saved to a file of its own, and imported into a plan.

A standard's requirements are records of kind ``standard`` in ``requirements.yaml``, arranged in
the industry-standards outline of ``register.yaml`` (``std_columns``, ``std_rows``). Every row of a
standard carries a tag naming it, in the outline's **Standard** column: the view groups the rows
by that tag, and **Save standard…** saves the rows of one standard.

A **standard file** is the same kind of file as the plan's requirement files: the records (as in
``requirements.yaml``), with the outline and the tag columns (as in ``register.yaml``)::

    # Industry standard: Provincial soccer regulation
    columns:
      - {id: topic, name: Topic}
    rows:
      - {title: Coaches}
      - {req: STD-001, indent: 1, tags: {topic: Safety}}
    requirements:
      - id: STD-001
        kind: standard
        statement: Every coach holds a first-aid certificate.

The file's name names the standard. Its record IDs only link its rows to its records: an import
gives every record a new ID, as every new record gets one (``STD-001``…, never an ID in use or
retired), so importing the same standard twice adds a second copy, named ``name (2)``.

* :func:`import_batch` turns a standard file into one ``batch`` of the edit layer
  (``contract/edit.schema.json``): a title naming the standard at the end of the outline, the
  file's rows under it (one level deeper), each tagged with the standard, and the file's columns
  added where the outline has none of that name. Applied like any edit: all or nothing.
* :func:`export_standard` writes the rows tagged with one standard, and their records, as a
  standard file.
* :func:`standard_names` lists the standards of a plan, for **Save standard…**.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._yaml import flow_mapping, key_text, scalar
from project_planner.planfiles.fingerprint import split_lines
from project_planner.planfiles.model import (
    STANDARDS_OUTLINE,
    LoadedPlan,
    RegisterRow,
    RegisterRowKind,
)

__all__ = [
    "STANDARD_COLUMN",
    "StandardFile",
    "StandardFileError",
    "export_standard",
    "file_name_for",
    "import_batch",
    "read_standard",
    "standard_column",
    "standard_names",
    "unique_name",
]

STANDARD_COLUMN = "Standard"
"""Name of the tag column that names the standard of each row of the outline."""

REGISTER = STANDARDS_OUTLINE.name
"""The ``register`` of the row and column operations an import sends."""

# Keys of a record that are not fields of add_requirement: given in their own keys, made anew
# (id, kind) or not kept (the record's origin is the standard file).
_OWN_KEYS = ("id", "kind", "level", "requirement_type", "statement", "provenance")
# Keys of the old layout, never written to a record (reference §10).
_OLD_KEYS = ("type", "parents", "Parent(s)")


class StandardFileError(ValueError):
    """The text is not a standard file that can be imported, or there is no such standard.

    The message says what is wrong in plain words; nothing was written.
    """


@dataclass(frozen=True)
class StandardFile:
    """A standard file as read: its columns, its rows in order and its records by ID.

    Attributes:
        columns: ``(id, name)`` of each usable column, in written order.
        rows: Each usable row: ``{"kind": "req"|"title"|"note", "value": ID or text, "indent":
            n, "tags": {column id: text}}``, in written order; then one ``req`` row for each
            record no row names, in file order. Indents are as written (checked on import).
        records: Each usable record by its ID in the file: ``{key: value}`` as written.
    """

    columns: list[tuple[str, str]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    records: dict[str, dict[str, Any]] = field(default_factory=dict)


def _text(value: Any) -> str | None:
    """A scalar as the text the plan keeps (a number or ``true`` as written), else ``None``."""
    if value is None or isinstance(value, (dict, list)):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    return text if text.strip() else None


def read_standard(text: str) -> StandardFile:
    """Read a standard file.

    Rows that cannot be used (no or several of ``req``/``title``/``note``, a ``req`` no record
    has, a second row of the same record) are left out, as the plan's loader does.

    Raises:
        StandardFileError: The text is not YAML, not a mapping, has no ``requirements`` list,
            has no usable record, or a record has no statement.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        raise StandardFileError(f"The file is not valid YAML{where}.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("requirements"), list):
        raise StandardFileError(
            "The file is not a standard: it needs a requirements list (records as in "
            "requirements.yaml), with optional rows and columns (as in register.yaml)."
        )
    out = StandardFile()
    for number, record in enumerate(data["requirements"], start=1):
        if not isinstance(record, dict):
            continue
        rid = _text(record.get("id")) or f"#{number}"
        if _text(record.get("statement")) is None:
            raise StandardFileError(f"Record {rid} of the file has no statement.")
        if rid not in out.records:
            out.records[rid] = record
    if not out.records:
        raise StandardFileError("The file has no requirements to import.")
    columns = data.get("columns")
    for column in columns if isinstance(columns, list) else []:
        if isinstance(column, dict):
            cid, name = _text(column.get("id")), _text(column.get("name"))
            if cid is not None and name is not None and all(c != cid for c, _ in out.columns):
                out.columns.append((cid, name))
    known = {cid for cid, _ in out.columns}
    shown: set[str] = set()
    rows = data.get("rows")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        present = [k for k in ("req", "title", "note") if k in row]
        if len(present) != 1:
            continue
        kind = present[0]
        value = _text(row[kind])
        if value is None or (kind == "req" and (value not in out.records or value in shown)):
            continue
        if kind == "req":
            shown.add(value)
        indent = row.get("indent", 0)
        if isinstance(indent, bool) or not isinstance(indent, int) or indent < 0:
            indent = 0
        tags_in = row.get("tags")
        tags = {
            str(k): t
            for k, v in (tags_in.items() if isinstance(tags_in, dict) else [])
            if str(k) in known and (t := _text(v)) is not None
        }
        out.rows.append({"kind": kind, "value": value, "indent": indent, "tags": tags})
    for rid in out.records:
        if rid not in shown:
            out.rows.append({"kind": "req", "value": rid, "indent": 0, "tags": {}})
    return out


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def standard_column(plan: LoadedPlan) -> str | None:
    """The ID of the outline's Standard column (by name, case and spaces ignored), or ``None``."""
    for column in plan.register.std_columns:
        if _name_key(column.name) == _name_key(STANDARD_COLUMN):
            return column.id
    return None


def standard_names(plan: LoadedPlan) -> list[str]:
    """The standards of the plan: each value of the Standard column, in outline order."""
    cid = standard_column(plan)
    if cid is None:
        return []
    names: dict[str, None] = {}
    for row in plan.outline_rows(STANDARDS_OUTLINE):
        value = row.tags.get(cid)
        if value:
            names.setdefault(value, None)
    return list(names)


def unique_name(plan: LoadedPlan, name: str) -> str:
    """``name``, or ``name (2)``, ``name (3)``… when the plan has a standard of that name: a
    standard imported again is a copy of its own, saved on its own."""
    taken = {_name_key(n) for n in standard_names(plan)}
    candidate, number = name, 2
    while _name_key(candidate) in taken:
        candidate, number = f"{name} ({number})", number + 1
    return candidate


def _field_text(value: Any) -> str | None:
    """A record value as the text of an add_requirement field (a list or mapping in flow
    style, as the plan keeps it)."""
    if isinstance(value, (dict, list)):
        text = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=10**9)
        return text.strip() or None
    return _text(value)


def _last_row(plan: LoadedPlan) -> dict[str, Any] | None:
    """The last row of the industry-standards outline as a RowRef, or ``None`` when empty."""
    rows = plan.outline_rows(STANDARDS_OUTLINE)
    if not rows:
        return None
    last = rows[-1]
    if last.index is not None and last.fingerprint is not None:
        return {"index": last.index, "fingerprint": last.fingerprint}
    return {"id": last.req_id}


def import_batch(plan: LoadedPlan, name: str, text: str) -> dict[str, Any]:
    """The ``batch`` request that imports the standard file ``text`` as the standard ``name``.

    Its operations, all on the industry-standards outline: the Standard column and each of the
    file's columns that the outline has no column of that name for (``add_column``); a title
    ``name`` after the outline's last row; then the file's rows in order, each directly below the
    one before, one level deeper than in the file (``add_row`` for titles and notes,
    ``add_requirement`` of kind ``standard`` for records, with the record's level,
    requirement_type and other fields, and the file as its origin); and the tags of each row,
    the Standard tag included (``set_tag``). New IDs are made by the edit layer.

    Raises:
        StandardFileError: ``name`` is empty or more than one line, or the file cannot be
            imported (see :func:`read_standard`).
    """
    name = " ".join(name.split()) if name else ""
    if not name:
        raise StandardFileError("The standard needs a name (the name of its file).")
    standard = read_standard(text)
    name = unique_name(plan, name)
    ops: list[dict[str, Any]] = []
    existing = {_name_key(c.name): c.id for c in plan.register.std_columns}

    def column(column_name: str, label: str) -> str:
        found = existing.get(_name_key(column_name))
        if found is not None:
            return found
        ops.append({"op": "add_column", "name": column_name, "register": REGISTER, "label": label})
        existing[_name_key(column_name)] = f"@{label}"
        return f"@{label}"

    standard_id = column(STANDARD_COLUMN, "standard_column")
    columns = {
        cid: column(cname, f"column_{i}")
        for i, (cid, cname) in enumerate(standard.columns)
        if _name_key(cname) != _name_key(STANDARD_COLUMN)
    }
    ops.append(
        {
            "op": "add_row",
            "kind": "title",
            "text": name,
            "after": _last_row(plan),
            "indent": 0,
            "register": REGISTER,
            "label": "standard",
        }
    )
    origin = {"kind": "source", "ref": name}
    previous, deepest = "@standard", 1  # the title is at 0: its first row at most at 1
    for i, row in enumerate(standard.rows):
        indent = min(row["indent"] + 1, deepest)
        label = f"row_{i}"
        after = {"id": previous}
        if row["kind"] == "req":
            record = standard.records[row["value"]]
            op: dict[str, Any] = {
                "op": "add_requirement",
                "kind": "standard",
                "statement": _text(record["statement"]),
                "after": after,
                "indent": indent,
                "label": label,
                "origin": origin,
            }
            for key in ("level", "requirement_type"):
                value = _text(record.get(key))
                if value is not None:
                    op[key] = value
            fields = {
                str(k): t
                for k, v in record.items()
                if str(k) not in _OWN_KEYS
                and str(k) not in _OLD_KEYS
                and str(k).strip()
                and (t := _field_text(v)) is not None
            }
            if fields:
                op["fields"] = fields
        else:
            op = {
                "op": "add_row",
                "kind": row["kind"],
                "text": row["value"],
                "after": after,
                "indent": indent,
                "register": REGISTER,
                "label": label,
            }
        ops.append(op)
        tags = {columns[k]: v for k, v in row["tags"].items() if k in columns}
        tags[standard_id] = name
        for cid, value in tags.items():
            ops.append(
                {
                    "op": "set_tag",
                    "row": {"id": f"@{label}"},
                    "column": cid,
                    "value": value,
                    "register": REGISTER,
                }
            )
        previous, deepest = f"@{label}", indent + 1
    return {"op": "batch", "ops": ops}


def _row_line(row: RegisterRow, indent: int, tags: Mapping[str, str]) -> str:
    kind = row.kind.value
    value = row.req_id if row.kind is RegisterRowKind.REQ else row.text
    items = [(kind, scalar(value or "", flow=True))]
    if indent:
        items.append(("indent", str(indent)))
    if tags:
        tag_items = [(key_text(k, flow=True), scalar(v, flow=True)) for k, v in tags.items()]
        items.append(("tags", flow_mapping(tag_items)))
    return "  - " + flow_mapping(items)


def export_standard(plan: LoadedPlan, name: str, requirements_text: str) -> str:
    """The standard file of the standard ``name``: the rows of the industry-standards outline
    tagged with it (their indents moved left so the first is at 0), the outline's other columns
    that these rows use, and their records as written in ``requirements.yaml``.

    Args:
        plan: The plan as loaded.
        name: A value of the Standard column (:func:`standard_names`).
        requirements_text: The text of ``requirements.yaml`` the plan was loaded from.

    Raises:
        StandardFileError: No row is tagged with this standard, or none of its rows is a
            requirement.
    """
    cid = standard_column(plan)
    rows = [
        r
        for r in plan.outline_rows(STANDARDS_OUTLINE)
        if cid is not None and r.tags.get(cid) == name
    ]
    records = {r.id: r for r in plan.requirement_records}
    reqs = [r for r in rows if r.kind is RegisterRowKind.REQ and r.req_id in records]
    if not reqs:
        raise StandardFileError(f"No requirement is tagged with the standard {name!r}.")
    others = [c for c in plan.register.std_columns if c.id != cid]
    used = {k for r in rows for k in r.tags if k != cid}
    columns = [c for c in others if c.id in used]
    lines = [
        f"# Industry standard: {name}",
        "# Saved by the project planner. Import it in a plan with View > Industry standards >",
        "# Import standard...; its requirements then get new IDs.",
    ]
    if columns:
        lines.append("columns:")
        for c in columns:
            lines.append(
                "  - " + flow_mapping([("id", scalar(c.id, True)), ("name", scalar(c.name, True))])
            )
    lines.append("rows:")
    base = min(r.indent for r in rows)
    previous = -1
    for row in rows:
        indent = min(row.indent - base, previous + 1)
        tags = {k: v for k, v in row.tags.items() if k != cid and k in used}
        lines.append(_row_line(row, indent, tags))
        previous = indent
    lines.append("requirements:")
    text_lines = split_lines(requirements_text)
    for row in reqs:
        record = records[row.req_id or ""]
        first = record.location.line
        last = record.last_line if record.last_line is not None else first
        if first is None or first < 1:
            continue
        lines.extend(text_lines[first - 1 : last])
    return "\n".join(lines) + "\n"


def file_name_for(name: str) -> str:
    """A file name for the standard ``name``: its name with ``.yaml``, the characters a file
    name cannot hold replaced by ``-``."""
    safe = "".join("-" if ch in '<>:"/\\|?*' or ord(ch) < 32 else ch for ch in name).strip(" .")
    return f"{safe or 'standard'}.yaml"
