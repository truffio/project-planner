"""The snapshot's ``requirements`` and ``register`` sections (D45, D50, D52, D53).

Both are built from what the loader put in the ``LoadedPlan``
(:mod:`project_planner.planfiles.model`): ``requirement_records``, ``register`` and
``register_rows()``.
They hold no links (D48, D49): a record says nothing about tasks.

Fingerprints are the loader's (:func:`project_planner.planfiles.fingerprint.fingerprint` of the
entry's lines). When the loader gave none for a record or an arranged row (old level files,
objects built by hand), it is computed here from the same lines of the file, or from the text
read when the file cannot be read.
"""

from __future__ import annotations

from pathlib import Path

from project_planner.planfiles.fingerprint import fingerprint, fingerprint_lines, split_lines
from project_planner.planfiles.model import (
    REQUIREMENTS_DIR,
    REQUIREMENTS_FILE,
    REQUIREMENTS_OUTLINE,
    SOW_OUTLINE,
    STANDARDS_OUTLINE,
    LoadedPlan,
    Outline,
    RecordKind,
    RegisterRow,
    RegisterRowKind,
    Requirement,
)
from project_planner.snapshot._context import provenance_dict
from project_planner.snapshot.types import (
    Register,
    RegisterColumn,
    RegisterCounts,
    Requirements,
    RequirementsLayout,
)
from project_planner.snapshot.types import RegisterRow as RegisterRowDict
from project_planner.snapshot.types import Requirement as RequirementDict

__all__ = [
    "empty_register",
    "empty_requirements",
    "register",
    "requirements",
    "sow_register",
    "std_register",
]


def empty_requirements() -> Requirements:
    """The ``requirements`` section of a folder without a plan."""
    return {"layout": "none", "files": [], "records": []}


def empty_register() -> Register:
    """The ``register`` section of a folder without a plan."""
    return {
        "columns": [],
        "rows": [],
        "counts": {"requirements": 0, "assumptions": 0, "titles": 0, "notes": 0},
    }


# ------------------------------------------------------------------------- fingerprints


def _file_lines(root: Path, file: str) -> list[str] | None:
    try:
        return split_lines((root / file).read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None


def _lines_fingerprint(
    root: Path, file: str, first: int | None, last: int | None, fallback_text: str
) -> str:
    """Fingerprint of lines ``first``..``last`` of ``file``; of ``fallback_text`` if unreadable."""
    if first is not None:
        lines = _file_lines(root, file)
        if lines is not None and 1 <= first <= len(lines):
            stop = min(last if last is not None else first, len(lines))
            return fingerprint_lines(lines, (first, max(stop, first)))
    return fingerprint(fallback_text + "\n")


# ------------------------------------------------------------------------- requirements


def _is_legacy(record: Requirement) -> bool:
    return record.location.file.split("/", 1)[0] == REQUIREMENTS_DIR


def _layout(plan: LoadedPlan) -> RequirementsLayout:
    if any(_is_legacy(r) for r in plan.requirement_records):
        return "legacy"
    if REQUIREMENTS_FILE in plan.files or plan.requirement_records:
        return "yaml"
    return "none"


def _fields(record: Requirement) -> dict[str, str]:
    """Every key besides the ones the record has by name: rationale and status first, then the
    other keys in file order."""
    out: dict[str, str] = {}
    if record.rationale is not None:
        out["rationale"] = record.rationale
    if record.status is not None:
        out["status"] = record.status
    for key, value in record.other_fields.items():
        out[key] = value
    return out


def _requirement(root: Path, record: Requirement) -> RequirementDict:
    item: RequirementDict = {
        "id": record.id,
        "kind": record.kind.value,
        "level": record.level,
        "requirement_type": record.requirement_type,
        "statement": record.statement,
        "fields": _fields(record),
        "file": record.location.file,
        "line": record.location.line or 1,
        "fingerprint": record.fingerprint
        or _lines_fingerprint(
            root, record.location.file, record.location.line, record.last_line, record.statement
        ),
    }
    if record.layout:
        item["as_written"] = dict(record.layout)
    prov = provenance_dict(record.provenance)
    if prov is not None:
        item["provenance"] = prov
    return item


def requirements(plan: LoadedPlan) -> Requirements:
    """The ``requirements`` section: layout, files and the records in file order."""
    root = Path(plan.folder)
    return {
        "layout": _layout(plan),
        "files": list(
            dict.fromkeys(  # once each, in reading order
                f
                for f in plan.files
                if f == REQUIREMENTS_FILE or f.startswith(REQUIREMENTS_DIR + "/")
            )
        ),
        "records": [_requirement(root, r) for r in plan.requirement_records],
    }


# ----------------------------------------------------------------------------- register


def _row(
    root: Path, plan: LoadedPlan, row: RegisterRow, columns: frozenset[str]
) -> RegisterRowDict:
    out: RegisterRowDict = {
        "index": row.index,
        "kind": row.kind.value,
        "indent": row.indent,
        "tags": {k: v for k, v in row.tags.items() if k in columns},
        "fingerprint": None,
        "arranged": row.arranged,
    }
    if row.req_id is not None:
        out["id"] = row.req_id
    if row.text is not None:
        out["text"] = row.text
    if row.arranged:
        if row.fingerprint is not None:
            out["fingerprint"] = row.fingerprint
        else:
            file = row.location.file if row.location is not None else (plan.register.file or "")
            first = row.location.line if row.location is not None else None
            out["fingerprint"] = _lines_fingerprint(
                root, file, first, row.last_line, row.req_id or row.text or ""
            )
    return out


def register(plan: LoadedPlan) -> Register:
    """The ``register`` section: columns, rows in display order and counts.

    The rows are the plan's :meth:`~project_planner.planfiles.model.LoadedPlan.register_rows`:
    the arranged rows in register order (``index``, ``fingerprint``), then every record no row
    names, unindented, in file order (``arranged`` false, ``index`` and ``fingerprint`` null).
    A ``req`` row whose record does not exist, or a second row of the same record, is not shown,
    so that every record appears exactly once.
    """
    return _outline(plan, REQUIREMENTS_OUTLINE)


def sow_register(plan: LoadedPlan) -> Register:
    """The ``sow_register`` section (#359): the statement-of-work outline, built like
    :func:`register` from ``sow_columns`` and :meth:`LoadedPlan.sow_register_rows`. Only records of
    kind ``sow`` are shown; ``counts.requirements`` counts them."""
    return _outline(plan, SOW_OUTLINE)


def std_register(plan: LoadedPlan) -> Register:
    """The ``std_register`` section (#363): the industry-standards outline, built like
    :func:`register` from ``std_columns`` and ``std_rows``. Only records of kind ``standard`` are
    shown; ``counts.requirements`` counts them."""
    return _outline(plan, STANDARDS_OUTLINE)


def _outline(plan: LoadedPlan, outline: Outline) -> Register:
    root = Path(plan.folder)
    loaded_columns = plan.register.columns_of(outline)
    columns: list[RegisterColumn] = [{"id": c.id, "name": c.name} for c in loaded_columns]
    column_ids = frozenset(c["id"] for c in columns)
    kinds = {r.id: r.kind for r in plan.requirement_records if r.kind in outline.kinds}
    shown_rows = plan.outline_rows(outline)
    seen: set[str] = set()
    rows: list[RegisterRowDict] = []
    counts: RegisterCounts = {"requirements": 0, "assumptions": 0, "titles": 0, "notes": 0}
    for row in shown_rows:
        if row.kind is RegisterRowKind.REQ:
            rid = row.req_id
            if rid is None or rid not in kinds or rid in seen:
                continue
            seen.add(rid)
            if kinds[rid] is RecordKind.ASSUMPTION:
                counts["assumptions"] += 1
            else:
                counts["requirements"] += 1
        elif row.kind is RegisterRowKind.TITLE:
            counts["titles"] += 1
        else:
            counts["notes"] += 1
        rows.append(_row(root, plan, row, column_ids))
    return {"columns": columns, "rows": rows, "counts": counts}
