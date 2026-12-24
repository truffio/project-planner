"""Rules of the plan files that a JSON Schema cannot express (format 0.2).

The JSON Schema (``planfiles.schema.json``) checks each value on its own. The rules
here compare entries of one file with each other, so they are checked in Python
on the same JSON data (:func:`~project_planner.planfiles.schema.load_yaml_as_json`)
and reported with the same JSON paths (``rows/3/indent``):

* ``requirements.yaml``: every record ``id`` is unique.
* ``register.yaml``:
  * column ``id`` values are unique;
  * a row's ``tags`` name declared columns only;
  * a requirement has at most one row;
  * a row's ``indent`` is at most one more than the row above it (the first row:
    0); for the rows after a too-deep row, its indent counts as clamped;
  * with ``known_ids``, a ``req`` row names an existing record (a row naming none
    is skipped by the indent rule, as the loader leaves it out).

The loader applies the same rules tolerantly: it reports each case as a problem
and carries on (reference section 10). Entries the schema already refuses are
skipped here: a row that is not a mapping with exactly one of ``req``, ``title``
or ``note`` (non-empty text) takes no part in the row rules, and an indent that
is not a whole number >= 0 counts as 0.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple

from project_planner.planfiles.model import OUTLINES

__all__ = ["RuleError", "rule_errors"]


class RuleError(NamedTuple):
    """One broken rule: the JSON path of the offending value and what is wrong."""

    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


def rule_errors(kind: str, data: Any, *, known_ids: Iterable[str] | None = None) -> list[RuleError]:
    """The rules of this module broken by one file's data, in file order.

    Args:
        kind: The file kind: a :class:`~project_planner.planfiles.schema.FileKind`
            or its value. Kinds without such rules give ``[]``.
        data: The file as JSON data.
        known_ids: For ``register.yaml``: the IDs of the plan's records. When
            given, a ``req`` row naming another ID is an error.
    """
    if kind == "requirementsFile":
        return _requirements(data)
    if kind == "registerFile":
        return _register(data, None if known_ids is None else set(known_ids))
    return []


def _list(data: Any, key: str) -> list[Any]:
    if isinstance(data, dict) and isinstance(data.get(key), list):
        return list(data[key])
    return []


def _requirements(data: Any) -> list[RuleError]:
    errors: list[RuleError] = []
    seen: dict[str, int] = {}
    for i, record in enumerate(_list(data, "requirements")):
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            continue
        rid = record["id"]
        if rid in seen:
            errors.append(
                RuleError(
                    f"requirements/{i}/id",
                    f"ID {rid!r} is already used by record {seen[rid]}",
                )
            )
        else:
            seen[rid] = i
    return errors


def _usable_row(row: Any) -> bool:
    """A mapping with exactly one of ``req`` (an ID), ``title`` or ``note`` (non-empty text)."""
    if not isinstance(row, dict):
        return False
    present = [key for key in ("req", "title", "note") if key in row]
    if len(present) != 1:
        return False
    value = row[present[0]]
    return isinstance(value, str) and value != ""


def _register(data: Any, known: set[str] | None) -> list[RuleError]:
    """Every outline of ``register.yaml``: the requirements register (``columns``, ``rows``),
    the statement of work (``sow_columns``, ``sow_rows``, #359) and the industry standards
    (``std_columns``, ``std_rows``, #363), each checked on its own."""
    errors: list[RuleError] = []
    for outline in OUTLINES:
        errors += _outline(data, known, outline.columns_key, outline.rows_key)
    return errors


def _outline(data: Any, known: set[str] | None, columns_key: str, rows_key: str) -> list[RuleError]:
    errors: list[RuleError] = []
    columns: dict[str, int] = {}
    for i, column in enumerate(_list(data, columns_key)):
        if not isinstance(column, dict) or not isinstance(column.get("id"), str):
            continue
        cid = column["id"]
        if cid in columns:
            errors.append(
                RuleError(
                    f"{columns_key}/{i}/id", f"column {cid!r} is already declared ({columns[cid]})"
                )
            )
        else:
            columns[cid] = i

    rows_of: dict[str, int] = {}
    previous = -1  # indent of the row above; the first row may have indent 0 only
    for i, row in enumerate(_list(data, rows_key)):
        if not _usable_row(row):
            continue
        req = row.get("req")
        if isinstance(req, str):
            if known is not None and req not in known:
                errors.append(RuleError(f"{rows_key}/{i}/req", f"no record has the ID {req!r}"))
                continue
            if req in rows_of:
                errors.append(
                    RuleError(f"{rows_key}/{i}/req", f"{req!r} already has a row ({rows_of[req]})")
                )
                continue
            rows_of[req] = i
        tags = row.get("tags")
        if isinstance(tags, dict):
            for key in tags:
                if key not in columns:
                    errors.append(
                        RuleError(f"{rows_key}/{i}/tags/{key}", f"no column has the id {key!r}")
                    )
        indent = row.get("indent", 0)
        if isinstance(indent, bool) or not isinstance(indent, int) or indent < 0:
            indent = 0
        if indent > previous + 1:
            errors.append(
                RuleError(
                    f"{rows_key}/{i}/indent",
                    f"indent {indent} is more than one level deeper than the row above "
                    f"(at most {previous + 1})",
                )
            )
            indent = previous + 1
        previous = indent
    return errors
