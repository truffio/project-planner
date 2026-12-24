"""Property tests: build_snapshot never raises and always validates for corrupted plans.

Same approach as ``tests/planfiles/test_properties.py``: valid fixtures are read as data,
corrupted at random places (keys deleted, values of the wrong type, bad units, random
references, extra dependencies making loops, duplicated items, extreme dates and sizes),
written back, and built. The snapshot must validate against the contract schema, keep
its cross-references, and never fall back to a failed calculation.
"""

from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_planner.planfiles.loader import plan_file_paths
from project_planner.snapshot.build import build_snapshot

from .conftest import PLANS, schema_errors

pytestmark = pytest.mark.property

SOURCES = [
    "renovation",
    "sprints",
    "gaps",
    "four-problems",
    "calc/A05",
    "calc/A17",
    "calc/team-needs",
    "structure-only",
    "register",
]


def _read(name: str) -> dict[str, Any]:
    folder = PLANS / name
    return {
        rel: yaml.safe_load((folder / rel).read_text(encoding="utf-8"))
        for rel in plan_file_paths(folder)
        if rel.endswith(".yaml")
    }


ORIGINALS = {name: _read(name) for name in SOURCES}


def _ids(data: Any, out: set[str]) -> set[str]:
    if isinstance(data, dict):
        for key, value in data.items():
            if key in ("id", "item", "person", "track") and isinstance(value, str):
                out.add(value)
            _ids(value, out)
    elif isinstance(data, list):
        for value in data:
            _ids(value, out)
    return out


def _paths(data: Any, prefix: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    out: list[tuple[Any, ...]] = []
    if isinstance(data, dict):
        for key, value in data.items():
            out.append((*prefix, key))
            out.extend(_paths(value, (*prefix, key)))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            out.append((*prefix, i))
            out.extend(_paths(value, (*prefix, i)))
    return out


def _values(ids: list[str]) -> st.SearchStrategy[Any]:
    return st.one_of(
        st.none(),
        st.booleans(),
        st.integers(-5, 10**6),
        st.floats(allow_nan=True, allow_infinity=True),
        st.sampled_from(
            [
                "5",
                "3w",
                "-2d",
                "40000d",
                "36600d",
                "0d",
                "0.001h",
                "8 hours",
                "5D",
                "10:30",
                "25:00",
                "Mon-Sun",
                "Sat-Sun",
                "Funday",
                "FS",
                "SF",
                "XX",
                "2w",
                "0w",
                "-1d",
                "16pd",
                "84h",
                "source",
                "proposed",
                "",
                " ",
                "a b",
                "9.9",
                "person_years",
                "person_hours",
            ]
        ),
        st.sampled_from(ids) if ids else st.just("T-X"),
        st.dates(min_value=dt.date(1, 1, 1), max_value=dt.date(9999, 12, 31)),
        st.lists(st.sampled_from(ids or ["T-X"]), max_size=3),
        st.dictionaries(
            st.sampled_from(["id", "name", "kind", "item", "person", "percent", "lag", "x"]),
            st.sampled_from([*ids[:5], "1d", 0, 150, "source", None]),
            max_size=3,
        ),
    )


def _get(data: Any, path: tuple[Any, ...]) -> Any:
    for key in path:
        data = data[key]
    return data


@st.composite
def corrupted(draw: st.DrawFn) -> dict[str, Any]:
    name = draw(st.sampled_from(SOURCES))
    files = yaml.safe_load(yaml.safe_dump(ORIGINALS[name]))  # deep copy
    ids = sorted(_ids(files, set()))
    for _ in range(draw(st.integers(1, 8))):
        rel = draw(st.sampled_from(sorted(files)))
        paths = _paths(files[rel])
        op = draw(st.sampled_from(["delete", "replace", "replace", "after", "duplicate"]))
        if not paths:
            files[rel] = draw(_values(ids))
            continue
        path = draw(st.sampled_from(paths))
        parent = _get(files[rel], path[:-1])
        key = path[-1]
        if op == "delete":
            del parent[key]
        elif op == "replace":
            parent[key] = draw(_values(ids))
        elif op == "duplicate" and isinstance(parent, list):
            parent.append(yaml.safe_load(yaml.safe_dump(parent[key])))
        else:
            target = parent[key]
            if isinstance(target, dict) and ids:
                entry: Any = draw(st.sampled_from(ids))
                if draw(st.booleans()):
                    entry = {
                        "item": entry,
                        "type": draw(st.sampled_from(["FS", "SS", "FF", "SF"])),
                        "lag": draw(st.sampled_from(["-3d", "2d", "36000d", "0h"])),
                    }
                after = target.get("after")
                target["after"] = [*after, entry] if isinstance(after, list) else [entry]
    return files


def _write(folder: Path, files: dict[str, Any]) -> None:
    for rel, data in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), "utf-8")


def _check(folder: Path) -> None:
    s = build_snapshot(folder, meta_extra={"generated_at": "2026-12-04T10:00:00+01:00"})
    assert schema_errors(s) == []
    assert all(p["code"] != "CALCULATION_FAILED" for p in s["problems"]), s["problems"]
    shown = sorted(r["id"] for r in s["register"]["rows"] if r["kind"] == "req")
    assert shown == sorted(r["id"] for r in s["requirements"]["records"])
    rows = {r["id"] for r in s["rows"]}
    assert len(rows) == len(s["rows"])
    for r in s["rows"]:
        assert r["parent"] is None or r["parent"] in rows
    for d in s["dependencies"]:
        assert d["pred"] in rows and d["succ"] in rows
    n = len(s["team"]["named"])
    assert all(len(p["avg"]) == n for p in s["loading"]["people"])
    not_shown = [p for p in s["problems"] if p["fallback"] != "reported"]
    assert s["totals"]["counts"]["not_shown"] == len(not_shown)
    if s["meta"]["state"] == "ready":
        assert not s["gaps"] and not not_shown
        assert s["totals"]["finish_complete"] and s["totals"]["cost_complete"]


@settings(
    max_examples=120,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(corrupted())
def test_corrupted_plans_build_valid_snapshots(files: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        _write(folder, files)
        _check(folder)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.sampled_from(["renovation", "sprints", "four-problems", "register"]), st.data())
def test_mangled_text_builds_valid_snapshots(name: str, data: st.DataObject) -> None:
    src = PLANS / name
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for rel in plan_file_paths(src):
            text = (src / rel).read_text(encoding="utf-8")
            if data.draw(st.booleans()):
                i = data.draw(st.integers(0, max(0, len(text) - 1)))
                j = data.draw(st.integers(i, min(len(text), i + 40)))
                insert = data.draw(st.sampled_from(["", "  ", ":", "- ", "\t", "{", "&a", "]"]))
                text = text[:i] + insert + text[j:]
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        _check(folder)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    start=st.dates(min_value=dt.date(1, 1, 1), max_value=dt.date(9999, 12, 31)),
    sizes=st.lists(
        st.sampled_from(["36600d", "1d", "0d", "4h", "36600 days"]), min_size=1, max_size=6
    ),
    percent=st.sampled_from(["0.0001", "50", "100"]),
    weekdays=st.sampled_from(["[Sun]", "[Mon, Tue, Wed, Thu, Fri]", "Sat-Sun"]),
)
def test_extreme_dates_and_sizes(
    start: dt.date, sizes: list[str], percent: str, weekdays: str
) -> None:
    lines = [
        'format: "0.1"',
        f"project: {{id: P, name: X, start: {start.isoformat()}}}",
        f"calendar: {{working_weekdays: {weekdays}}}",
        "people: [{id: P-A, name: A, hourly_rate: 10}]",
        "wbs:",
    ]
    prev = None
    for i, size in enumerate(sizes):
        key = "effort" if i % 2 else "duration"
        after = f", after: [{{item: {prev}, lag: 3600d}}]" if prev else ""
        lines.append(
            f"  - {{id: T{i}, name: T, {key}: {size}, "
            f"people: [{{person: P-A, percent: {percent}}}], "
            f"needs: [{{role: R, count: 2}}]{after}}}"
        )
        prev = f"T{i}"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "plan.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        _check(folder)


# ----------------------------------------------------- requirements and register (R04)

_IDS = ["A-1", "A-2", "B-1", "B-2", "C-1", "X-9"]


@st.composite
def _requirements_plans(draw: st.DrawFn) -> Any:
    """Records and register rows made by hand: unknown and repeated IDs, skipped indexes,
    tags for declared and undeclared columns."""
    from project_planner.planfiles.model import (
        RecordKind,
        Register,
        RegisterColumn,
        RegisterRow,
        RegisterRowKind,
        Requirement,
        SourceLocation,
    )

    known = draw(st.lists(st.sampled_from(_IDS[:-1]), unique=True, max_size=5))
    records = tuple(
        Requirement(
            rid,
            SourceLocation("requirements.yaml", 3 + 2 * i),
            draw(st.text(max_size=20)),
            # the register's kinds; SOW items have an outline of their own (tests/edits/test_sow.py)
            kind=draw(st.sampled_from([RecordKind.REQUIREMENT, RecordKind.ASSUMPTION])),
            level=draw(st.sampled_from([None, "L0", "L1"])),
            other_fields=draw(st.dictionaries(st.sampled_from(["a", "b"]), st.text(max_size=5))),
            fingerprint=draw(st.sampled_from([None, "0123456789ab"])),
        )
        for i, rid in enumerate(known)
    )
    rows: list[RegisterRow] = []
    index = 0
    for _ in range(draw(st.integers(0, 8))):
        index += draw(st.integers(1, 3))
        kind = draw(st.sampled_from(list(RegisterRowKind)))
        is_req = kind is RegisterRowKind.REQ
        rows.append(
            RegisterRow(
                kind,
                draw(st.integers(0, 3)),
                req_id=draw(st.sampled_from(_IDS)) if is_req else None,
                text=None if is_req else draw(st.text(min_size=1, max_size=8)),
                tags=draw(st.dictionaries(st.sampled_from(["c1", "zz"]), st.text(max_size=4))),
                index=index - 1,
                location=SourceLocation("register.yaml", 3 + index),
                fingerprint=draw(st.sampled_from([None, "ba9876543210"])),
            )
        )
    column = RegisterColumn("c1", "C1", SourceLocation("register.yaml", 2))
    return records, Register("register.yaml", (column,), tuple(rows))


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_requirements_plans())
def test_hand_built_requirements_and_register_validate(built: Any) -> None:
    from dataclasses import replace
    from unittest import mock

    from project_planner.planfiles import load_folder

    records, register = built
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "plan.yaml").write_text(
            'format: "0.2"\nproject: {id: P, name: P, start: "2027-03-01"}\n', encoding="utf-8"
        )
        plan = replace(load_folder(folder), requirement_records=records, register=register)
        with mock.patch("project_planner.snapshot.build.load_folder", lambda _f: plan):
            s = build_snapshot(folder, meta_extra={"generated_at": "2026-12-04T10:00:00+01:00"})
    assert schema_errors(s) == []
    ids = [r["id"] for r in s["requirements"]["records"]]
    shown = [r["id"] for r in s["register"]["rows"] if r["kind"] == "req"]
    assert ids == [r.id for r in records]
    assert sorted(shown) == sorted(ids)  # every record exactly once
    counts = s["register"]["counts"]
    assert counts["requirements"] + counts["assumptions"] == len(ids)
    for r in s["register"]["rows"]:
        assert (r["index"] is None) == (not r["arranged"]) == (r["fingerprint"] is None)
        assert set(r["tags"]) <= {"c1"}
    arranged = [r["index"] for r in s["register"]["rows"] if r["arranged"]]
    assert arranged == sorted(arranged)
