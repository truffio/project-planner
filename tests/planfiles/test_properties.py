"""Property tests: corrupted plans never make the loader or the engine raise (T03, #132).

Valid fixtures are read as data, corrupted at random places (keys deleted, values of
the wrong type, bad units, random references, extra dependencies making loops,
duplicated items, extreme dates and sizes), written back and loaded. The loader must
not raise, and ``engine.schedule`` must accept the project it builds.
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

from project_planner.engine.schedule import schedule
from project_planner.planfiles.loader import Loader, plan_file_paths, plan_found
from project_planner.planfiles.model import LoadedPlan

from .conftest import PLANS

pytestmark = pytest.mark.property

SOURCES = ["renovation", "sprints", "calc/A05", "calc/A17", "calc/groups", "four-problems"]


def _read(name: str) -> dict[str, Any]:
    folder = PLANS / name
    return {
        rel: yaml.safe_load((folder / rel).read_text(encoding="utf-8"))
        for rel in plan_file_paths(folder)
    }


ORIGINALS = {name: _read(name) for name in SOURCES}


def _ids(data: Any, out: set[str]) -> set[str]:
    if isinstance(data, dict):
        for key, value in data.items():
            if key in ("id", "item", "person") and isinstance(value, str):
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
                "Funday",
                "FS",
                "XX",
                "2w",
                "0w",
                "-1d",
                "16pd",
                "source",
                "proposed",
                "",
                " ",
                "a b",
                "9.9",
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
        st.lists(st.integers(), max_size=2),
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


def _invariants(plan: LoadedPlan) -> None:
    assert list(plan.problems) == sorted(plan.problems, key=lambda p: p.sort_key())
    for problem in plan.problems:
        assert problem.file == "" or problem.file in plan.files
        assert problem.message
    if plan_found(plan):
        node_ids = {n.id for n in plan.project.nodes}
        assert set(plan.wbs) == node_ids
        assert set(plan.people) == {r.id for r in plan.project.resources}
        assert set(plan.assignments) == {a.key_text for a in plan.project.assignments}
        result = schedule(plan.project)  # must not raise
        assert set(result.nodes) == node_ids


@settings(
    max_examples=150,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(corrupted())
def test_corrupted_plans_never_raise(files: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        _write(folder, files)
        _invariants(Loader().load(folder))


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.sampled_from(["renovation", "four-problems", "sprints"]),
    st.data(),
)
def test_mangled_text_never_raises(name: str, data: st.DataObject) -> None:
    folder_src = PLANS / name
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for rel in plan_file_paths(folder_src):
            text = (folder_src / rel).read_text(encoding="utf-8")
            if data.draw(st.booleans()):
                i = data.draw(st.integers(0, max(0, len(text) - 1)))
                j = data.draw(st.integers(i, min(len(text), i + 40)))
                insert = data.draw(
                    st.sampled_from(["", "  ", ":", "- ", "\t", "{", "&a", "*a", "]"])
                )
                text = text[:i] + insert + text[j:]
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        _invariants(Loader().load(folder))


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    start=st.dates(min_value=dt.date(1, 1, 1), max_value=dt.date(9999, 12, 31)),
    sizes=st.lists(
        st.sampled_from(["36600d", "878400h", "1d", "0d", "36600 days"]), min_size=1, max_size=40
    ),
    percent=st.sampled_from(["0.0001", "0.5", "100"]),
    weekdays=st.sampled_from(["[Sun]", "[Mon, Tue, Wed, Thu, Fri]", "Sat-Sun"]),
)
def test_extreme_dates_and_sizes_schedule(
    start: dt.date, sizes: list[str], percent: str, weekdays: str
) -> None:
    lines = [
        'format: "0.2"',
        f"project: {{id: P, name: X, start: {start.isoformat()}}}",
        f"calendar: {{working_weekdays: {weekdays}}}",
        "people: [{id: P-A, name: A}]",
        "wbs:",
    ]
    prev = None
    for i, size in enumerate(sizes):
        key = "effort" if i % 2 else "duration"
        after = f", after: [{{item: {prev}, lag: 36000d}}]" if prev else ""
        lines.append(
            f"  - {{id: T{i}, name: T, {key}: {size}, "
            f"people: [{{person: P-A, percent: {percent}}}]{after}}}"
        )
        prev = f"T{i}"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "plan.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        _invariants(Loader().load(folder))
