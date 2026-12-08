"""A stand-in for the loader's requirements part, so the snapshot builder can be tested alone.

R03's loader fills ``LoadedPlan.requirement_records`` and ``LoadedPlan.register``. Until it is
merged, :func:`with_register` reads ``requirements.yaml`` and ``register.yaml`` of a *well-formed*
fixture the simple way (YAML nodes for the lines, ``planfiles.fingerprint`` for the fingerprints)
and puts the result in the plan returned by the real loader. It reports no problems and handles
no malformed input: it is a test helper, not a second loader.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from project_planner.planfiles import load_folder
from project_planner.planfiles.fingerprint import (
    entry_spans,
    entry_start,
    fingerprint_lines,
    split_lines,
)
from project_planner.planfiles.model import (
    REGISTER_FILE,
    REQUIREMENTS_FILE,
    LoadedPlan,
    Provenance,
    Register,
    RegisterColumn,
    RegisterRow,
    RegisterRowKind,
    Requirement,
    SourceLocation,
)

_KNOWN = {"id", "kind", "level", "requirement_type", "statement", "rationale", "status"}


def _entries(path: Path, key: str) -> tuple[list[str], list[tuple[Any, tuple[int, int]]]]:
    """Lines of the file, and for each entry of the list ``key``: its value and line span."""
    text = path.read_text(encoding="utf-8")
    lines = split_lines(text)
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    nodes = dict((k.value, (k, v)) for k, v in root.value)
    if key not in nodes:
        return lines, []
    items = nodes[key][1].value
    starts = [entry_start(lines, item.start_mark.line + 1) for item in items]
    later = [k.start_mark.line + 1 for k, _ in root.value if k.start_mark.line + 1 > starts[-1]]
    end = min(later) if later else len(lines) + 1
    values = yaml.safe_load(text)[key]
    return lines, list(zip(values, entry_spans(lines, starts, end), strict=True))


def _text(value: Any) -> str:
    if isinstance(value, (list, dict)):
        return yaml.safe_dump(value, default_flow_style=True, width=10**6).strip()
    return str(value)


def records(folder: Path) -> tuple[Requirement, ...]:
    """The records of ``requirements.yaml``, in file order."""
    path = folder / REQUIREMENTS_FILE
    if not path.is_file():
        return ()
    lines, entries = _entries(path, "requirements")
    out: list[Requirement] = []
    for value, span in entries:
        prov = value.get("provenance")
        out.append(
            Requirement(
                id=value["id"],
                location=SourceLocation(REQUIREMENTS_FILE, span[0]),
                statement=value.get("statement", ""),
                kind=value.get("kind", "requirement"),
                level=None if value.get("level") is None else str(value["level"]),
                requirement_type=value.get("requirement_type"),
                rationale=value.get("rationale"),
                status=value.get("status"),
                provenance=Provenance.from_dict(prov) if prov else None,
                other_fields={
                    k: _text(v) for k, v in value.items() if k not in _KNOWN | {"provenance"}
                },
                last_line=span[1],
                fingerprint=fingerprint_lines(lines, span),
            )
        )
    return tuple(out)


def register(folder: Path) -> Register:
    """The register of ``register.yaml`` (every row usable and in order)."""
    path = folder / REGISTER_FILE
    if not path.is_file():
        return Register()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    lines, entries = _entries(path, "rows")
    columns = tuple(
        RegisterColumn(c["id"], c["name"], SourceLocation(REGISTER_FILE))
        for c in data.get("columns", [])
    )
    rows: list[RegisterRow] = []
    for index, (value, span) in enumerate(entries):
        kind = next(k for k in ("req", "title", "note") if k in value)
        rows.append(
            RegisterRow(
                RegisterRowKind(kind),
                value.get("indent", 0),
                req_id=value["req"] if kind == "req" else None,
                text=value[kind] if kind != "req" else None,
                tags={k: str(v) for k, v in (value.get("tags") or {}).items() if v is not None},
                index=index,
                location=SourceLocation(REGISTER_FILE, span[0]),
                last_line=span[1],
                fingerprint=fingerprint_lines(lines, span),
            )
        )
    return Register(REGISTER_FILE, columns, tuple(rows), tuple(data.get("retired_ids", [])))


def with_register(folder: str | Path) -> LoadedPlan:
    """The real loader's plan with the stand-in's records and register (and their files)."""
    folder = Path(folder)
    plan = load_folder(folder)
    files = list(plan.files)
    for name in (REQUIREMENTS_FILE, REGISTER_FILE):
        if (folder / name).is_file() and name not in files:
            files.append(name)
    return replace(
        plan, files=tuple(files), requirement_records=records(folder), register=register(folder)
    )
