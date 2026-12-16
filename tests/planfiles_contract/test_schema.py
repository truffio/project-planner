"""Schema tests: the JSON Schema is valid, every fixture except the broken ones validates,
and the schema refuses what the format forbids."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from project_planner.planfiles.schema import (
    FileKind,
    kind_of,
    load_schema,
    load_yaml_as_json,
    schema_for,
)

from .conftest import BROKEN, PLANS, REPO, fixture_folders, folder_errors, jsonschema, schema_errors

pytestmark = pytest.mark.unit


def test_schema_document_is_valid_draft_2020_12():
    jsonschema.Draft202012Validator.check_schema(load_schema())
    for kind in FileKind:
        jsonschema.Draft202012Validator.check_schema(schema_for(kind))


@pytest.mark.parametrize("folder", [f for f in fixture_folders() if f not in BROKEN])
def test_fixture_validates(folder: str):
    assert folder_errors(PLANS / folder) == {}


@pytest.mark.parametrize(
    ("folder", "expected"),
    [
        ("four-problems", {"wbs/0/items/3/duration", "wbs/0/items/4/duration"}),
        ("bad-entries", {"calendar/hours_per_day"}),
        ("calc/A27", {"calendar/hours_per_day", "calendar/working_weekdays"}),
    ],
)
def test_broken_fixture_fails_where_seeded(folder: str, expected: set[str]):
    errors = folder_errors(PLANS / folder)
    assert set(errors) == {"plan.yaml"}
    paths = {e.split(": ", 1)[0] for e in errors["plan.yaml"]}
    assert paths == expected


def test_legacy_fixture_fails_only_on_task_links():
    """The old layout's only shape left out of format 0.2 is ``requirements`` on tasks."""
    unexpected = "Additional properties are not allowed ('requirements' was unexpected)"
    assert folder_errors(PLANS / "legacy-requirements") == {
        "wbs/20-works.yaml": [f"items/1: {unexpected}", f"items/2: {unexpected}"],
        "wbs/30-finishing.yaml": [f"items/0: {unexpected}", f"items/1: {unexpected}"],
    }
    folder = PLANS / "legacy-requirements"
    assert sorted(p.name for p in (folder / "requirements").iterdir()) == ["L0.md", "L1.md"]
    assert not (folder / "requirements.yaml").exists()
    assert not (folder / "register.yaml").exists()


def test_every_fixture_folder_has_a_readme():
    folders = [*fixture_folders(), "empty"]
    missing = [f for f in folders if not (PLANS / f / "README.md").is_file()]
    assert missing == []
    assert (PLANS / "empty" / ".gitkeep").is_file()
    assert not (PLANS / "empty" / "plan.yaml").exists()


def test_fixtures_named_in_test_procedures_exist():
    text = (REPO / "docs" / "test-procedures.md").read_text(encoding="utf-8")
    calc = set(re.findall(r"`(calc/[A-Za-z0-9-]+)`", text))
    assert len(calc) >= 20
    top = {
        "renovation",
        "structure-only",
        "gaps",
        "four-problems",
        "bad-entries",
        "sprints",
        "empty",
    }
    for name in top:
        assert f"`{name}`" in text, name
    missing = sorted(n for n in calc | top if not (PLANS / n).is_dir())
    assert missing == []


def test_fixtures_named_in_register_procedures_exist():
    text = (REPO / "docs" / "test-procedures-register.md").read_text(encoding="utf-8")
    for name in ("register", "legacy-requirements", "renovation", "sprints"):
        assert f"`{name}`" in text, name
        assert (PLANS / name / "plan.yaml").is_file(), name


@pytest.mark.parametrize("folder", ["renovation", "sprints", "register"])
def test_converted_fixtures_use_the_new_requirements_layout(folder: str):
    root = PLANS / folder
    assert load_yaml_as_json((root / "plan.yaml").read_text(encoding="utf-8"))["format"] == "0.2"
    assert (root / "requirements.yaml").is_file()
    assert (root / "register.yaml").is_file()
    assert not (root / "requirements").exists()
    for path in root.rglob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        assert "Parent(s)" not in text, path
        assert re.search(r"^ +requirements:", text, flags=re.M) is None, path


def test_calc_fixtures_cover_the_spec_scenarios():
    spec = (REPO / "docs" / "functional-spec.md").read_text(encoding="utf-8")
    scenarios = set(re.findall(r"^\| (A\d\d) \|", spec, flags=re.M))
    assert len(scenarios) == 17
    calc = {p.name for p in (PLANS / "calc").iterdir() if p.is_dir()}
    assert scenarios <= calc
    assert {
        "groups",
        "defaults",
        "start-saturday",
        "week-summary",
        "team",
        "team-needs",
        "B09",
    } <= calc


def test_guide_complete_example_is_the_renovation_fixture():
    guide = (REPO / "docs" / "format" / "guide.md").read_text(encoding="utf-8")
    blocks = re.findall(r"<!-- file: (\S+) -->\n\n(`{3,4})\w*\n(.*?)\n\2\n", guide, flags=re.S)
    assert [name for name, _, _ in blocks] == [
        "plan.yaml",
        "wbs/10-preparation.yaml",
        "wbs/20-works.yaml",
        "wbs/30-finishing.yaml",
        "requirements.yaml",
        "register.yaml",
        "brief.md",
    ]
    folder = PLANS / "renovation"
    for name, _, body in blocks:
        assert body + "\n" == (folder / name).read_text(encoding="utf-8"), name


def test_kind_of():
    assert kind_of("plan.yaml") is FileKind.PLAN
    assert kind_of("wbs/10-design.yaml") is FileKind.WBS
    assert kind_of("wbs\\10-design.yaml") is FileKind.WBS
    assert kind_of("backlog.yaml") is FileKind.BACKLOG
    assert kind_of("sprints.yaml") is FileKind.SPRINTS
    assert kind_of("requirements.yaml") is FileKind.REQUIREMENTS
    assert kind_of("register.yaml") is FileKind.REGISTER
    for other in (
        "README.md",
        "requirements/L0.md",
        "wbs/a/b.yaml",
        "wbs/x.yml",
        "x/plan.yaml",
        "requirements/requirements.yaml",
    ):
        assert kind_of(other) is None


def test_yaml_as_json_keeps_dates_and_times_as_text():
    data = load_yaml_as_json("start: 2027-03-01\nat: '08:00'\nn: 7.5\nlag: -1d\n")
    assert data == {"start": "2027-03-01", "at": "08:00", "n": 7.5, "lag": "-1d"}


def _plan(**sections: object) -> dict[str, object]:
    base: dict[str, object] = {
        "format": "0.1",
        "project": {"id": "P", "name": "P", "start": "2027-03-01"},
    }
    base.update(sections)
    return base


def _task(**keys: object) -> dict[str, object]:
    return {"id": "T1", "name": "Task", **keys}


VALID_SNIPPETS = {
    "minimal": _plan(),
    "numeric format": {**_plan(), "format": 0.1},
    "format 0.2": {**_plan(), "format": "0.2"},
    "numeric format 0.2": {**_plan(), "format": 0.2},
    "duration words": _plan(wbs=[_task(duration="2.5 days")]),
    "effort hours": _plan(wbs=[_task(effort="40h")]),
    "unsized task": _plan(wbs=[_task()]),
    "all dependency forms": _plan(
        wbs=[
            _task(id="A"),
            _task(id="B", after=["A", {"item": "A", "type": "SF", "lag": "-0.5d"}]),
        ]
    ),
    "weekday text": _plan(calendar={"working_weekdays": "Sun-Thu"}),
    "bare holiday date": _plan(calendar={"holidays": ["2027-04-05"]}),
    "null rate": _plan(people=[{"id": "P1", "name": "N", "hourly_rate": None}]),
    "empty group": _plan(wbs=[{"id": "G", "name": "G", "type": "group"}]),
    "milestone after": _plan(
        wbs=[_task(id="A"), {"id": "M", "name": "M", "type": "milestone", "after": ["A"]}]
    ),
    "owner provenance (D67)": _plan(
        wbs=[
            _task(
                duration="5d",
                provenance={"duration": {"kind": "owner", "by": "owner", "date": "2026-12-12"}},
            )
        ]
    ),
    "owner provenance without by": _plan(wbs=[_task(provenance={"item": {"kind": "owner"}})]),
    "retired ids (M01)": _plan(retired_ids=["T-TILES", "G-IT", "P-OLD"]),
}

INVALID_SNIPPETS = {
    "no format": {"project": {"id": "P", "name": "P", "start": "2027-03-01"}},
    "unknown format": {**_plan(), "format": "9.9"},
    "task requirements (not in 0.2, D49)": _plan(wbs=[_task(requirements=["R-1"])]),
    "no start": {"format": "0.1", "project": {"id": "P", "name": "P"}},
    "unknown top-level key": _plan(tasks=[]),
    "bad id": _plan(wbs=[_task(id="-x")]),
    "duration and effort": _plan(wbs=[_task(duration="1d", effort="8h")]),
    "unitless duration": _plan(wbs=[_task(duration=5)]),
    "weeks duration": _plan(wbs=[_task(duration="2w")]),
    "negative effort": _plan(wbs=[_task(effort="-1d")]),
    "unknown dependency type": _plan(wbs=[_task(after=[{"item": "A", "type": "XX"}])]),
    "unitless lag": _plan(wbs=[_task(after=[{"item": "A", "lag": 2}])]),
    "zero percent": _plan(wbs=[_task(people=[{"person": "P1", "percent": 0}])]),
    "need count zero": _plan(wbs=[_task(needs=[{"role": "Dev", "count": 0}])]),
    "group with sizing": _plan(wbs=[{"id": "G", "name": "G", "items": [], "duration": "1d"}]),
    "group with after": _plan(wbs=[{"id": "G", "name": "G", "type": "group", "after": ["A"]}]),
    "milestone with duration": _plan(wbs=[_task(type="milestone", duration="1d")]),
    "task type with items": _plan(wbs=[_task(type="task", items=[])]),
    "source without ref": _plan(wbs=[_task(provenance={"item": {"kind": "source"}})]),
    "proposed without by": _plan(wbs=[_task(provenance={"item": {"kind": "proposed"}})]),
    "unknown provenance kind": _plan(
        wbs=[_task(provenance={"item": {"kind": "guess", "by": "x"}})]
    ),
    "retired id that is not an ID": _plan(retired_ids=["-x"]),
    "retired ids not a list": _plan(retired_ids="T-1"),
    "unquoted time read as number": _plan(calendar={"workday_start": 630}),
    "time out of range": _plan(calendar={"workday_start": "25:00"}),
    "hours per day zero": _plan(calendar={"hours_per_day": 0}),
    "days per year fraction": _plan(calendar={"working_days_per_year": 220.5}),
    "bad weekday": _plan(calendar={"working_weekdays": ["Monday"]}),
    "exception kind": _plan(calendar={"exceptions": [{"date": "2027-01-01", "kind": "holiday"}]}),
    "negative rate": _plan(people=[{"id": "P1", "name": "N", "hourly_rate": -1}]),
    "lower-case currency": _plan(
        project={"id": "P", "name": "P", "start": "2027-03-01", "currency": "eur"}
    ),
    "bad report unit": _plan(
        project={"id": "P", "name": "P", "start": "2027-03-01", "cost_report_unit": "days"}
    ),
}

SERIES = {"id": "S", "name": "S", "sprint_length": "2w", "tracks": [{"id": "A", "name": "A"}]}

INVALID_SPRINTS = {
    "start and after": {**SERIES, "start": "2027-03-01", "after": ["M"]},
    "length in days": {**SERIES, "sprint_length": "10d"},
    "no tracks": {**SERIES, "tracks": []},
    "focus above 1": {**SERIES, "focus_factor": 1.2},
    "placement not a list": {**SERIES, "placements": {"A1": "X"}},
}

INVALID_BACKLOG = {
    "estimate on a parent": [{"id": "E", "name": "E", "estimate": "1pd", "items": []}],
    "estimate without unit": [{"id": "E", "name": "E", "estimate": 3}],
    "estimate in weeks": [{"id": "E", "name": "E", "estimate": "1w"}],
    "fourth level": [
        {
            "id": "E",
            "name": "E",
            "items": [{"id": "F", "name": "F", "items": [{"id": "S", "name": "S", "items": []}]}],
        }
    ],
}


@pytest.mark.parametrize("name", sorted(VALID_SNIPPETS))
def test_valid_snippet(name: str):
    assert schema_errors(VALID_SNIPPETS[name]) == []


@pytest.mark.parametrize("name", sorted(INVALID_SNIPPETS))
def test_invalid_snippet(name: str):
    assert schema_errors(INVALID_SNIPPETS[name]) != []


@pytest.mark.parametrize("name", sorted(INVALID_SPRINTS))
def test_invalid_sprint_series(name: str):
    assert schema_errors({"sprint_series": [SERIES]}, FileKind.SPRINTS) == []
    assert schema_errors({"sprint_series": [INVALID_SPRINTS[name]]}, FileKind.SPRINTS) != []


@pytest.mark.parametrize("name", sorted(INVALID_BACKLOG))
def test_invalid_backlog(name: str):
    assert schema_errors({"backlog": INVALID_BACKLOG[name]}, FileKind.BACKLOG) != []


def test_wbs_file_is_one_item():
    item = {"id": "G", "name": "G", "items": [_task()]}
    assert schema_errors(item, FileKind.WBS) == []
    assert schema_errors([item], FileKind.WBS) != []
    assert schema_errors({"wbs": [item]}, FileKind.WBS) != []


def test_schema_file_is_packaged_next_to_the_module():
    import project_planner.planfiles.schema as mod

    assert (Path(mod.__file__).parent / "planfiles.schema.json").is_file()
