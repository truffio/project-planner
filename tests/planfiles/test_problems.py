"""One test per problem kind: code, file, line, item, field and fallback (T03, #132)."""

from __future__ import annotations

import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from project_planner.engine.errors import Severity
from project_planner.engine.model import SizingMode
from project_planner.engine.schedule import schedule
from project_planner.planfiles.loader import NO_PLAN_ID, Loader, check_folder, plan_found
from project_planner.planfiles.model import Fallback, LoadedPlan, Problem

from .conftest import PLANS, codes, load, only, snippet, write

pytestmark = pytest.mark.unit

LEFT = Fallback.LEFT_OUT
DEFAULT = Fallback.DEFAULT_USED


def where(p: Problem) -> tuple[str, int | None, str | None, str | None, str, Fallback | None]:
    return (p.file, p.line, p.item_id, p.field, p.code, p.fallback)


# --- fixtures with documented problems ------------------------------------------


def test_four_problems_fixture() -> None:
    plan = load(PLANS / "four-problems")
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 15, "T-ROOF", "id", "DUPLICATE_ID", LEFT),
        ("plan.yaml", 22, "T-DOOR", "after", "UNKNOWN_REF", LEFT),
        ("plan.yaml", 25, "T-FLOOR", "duration", "NEGATIVE_VALUE", LEFT),
        ("plan.yaml", 28, "T-PAINT", "duration", "BAD_UNIT", LEFT),
    ]
    assert "line 11" in plan.problems[0].message or "plan.yaml:11" in plan.problems[0].message
    assert "T-HINGES" in plan.problems[1].message
    assert "-2d" in plan.problems[2].message
    assert "'m'" in plan.problems[3].message
    assert all(p.expected for p in plan.problems)
    assert not plan.project.node("T-FLOOR").is_sized
    assert plan.project.node("T-ROOF").name == "Fix the roof"
    schedule(plan.project)


def test_four_problems_fixed_one_at_a_time(tmp_path: Path) -> None:
    folder = tmp_path / "plan"
    shutil.copytree(PLANS / "four-problems", folder)
    text = (folder / "plan.yaml").read_text(encoding="utf-8")
    fixes = [
        (
            "- id: T-ROOF\n        name: Fix the roof again",
            "- id: T-ROOF2\n        name: Fix the roof again",
        ),
        ("after: [T-HINGES]", "after: [T-ROOF]"),
        ("duration: -2d", "duration: 2d"),
        ("duration: 6m", "duration: 6d"),
    ]
    expected = ["DUPLICATE_ID", "UNKNOWN_REF", "NEGATIVE_VALUE", "BAD_UNIT"]
    loader = Loader()
    for old, new in fixes:
        assert old in text
        text = text.replace(old, new)
        (folder / "plan.yaml").write_text(text, encoding="utf-8")
        expected.pop(0)
        assert codes(loader.check(folder)) == expected


def test_bad_entries_fixture() -> None:
    plan = load(PLANS / "bad-entries")
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 6, None, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE", DEFAULT),
        ("plan.yaml", 22, "T-INSULATE", "after", "UNKNOWN_REF", LEFT),
    ]
    assert plan.project.calendar.hours_per_day == 8
    assert "calendar.hours_per_day" in plan.defaults_used
    assert len(plan.not_used) == 2
    assert plan.project.has_dependency("T-CLEAR->T-INSULATE")


def test_a14_self_unknown_and_loop() -> None:
    plan = load(PLANS / "calc" / "A14")
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 6, "T-SELF", "after", "DEP_SELF", LEFT),
        ("plan.yaml", 7, "T-DANGLING", "after", "UNKNOWN_REF", LEFT),
        ("plan.yaml", 8, "L1", "after", "DEP_CYCLE", LEFT),
        ("plan.yaml", 9, "L2", "after", "DEP_CYCLE", None),
        ("plan.yaml", 10, "L3", "after", "DEP_CYCLE", None),
    ]
    for p in plan.problems[2:]:
        assert all(n in p.message for n in ("L1", "L2", "L3"))
    assert "L1 → L2 → L3 → L1" in plan.problems[2].message
    result = schedule(plan.project)
    assert result.nodes["T-OK"].scheduled
    for node in ("L1", "L2", "L3"):
        assert not result.nodes[node].scheduled
    assert result.project_finish is None or not result.complete
    assert plan.wbs["L1"].sizing_text == "1d"


def test_a27_impossible_calendar() -> None:
    plan = load(PLANS / "calc" / "A27")
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 6, None, "hours_per_day", "CAL_HOURS_PER_DAY_RANGE", DEFAULT),
        ("plan.yaml", 7, None, "working_weekdays", "CAL_NO_WORKING_WEEKDAYS", DEFAULT),
    ]
    assert {"calendar.hours_per_day", "calendar.working_weekdays"} <= plan.defaults_used


@pytest.mark.parametrize("name", ["renovation", "sprints", "structure-only", "gaps", "register"])
def test_clean_fixtures_have_no_problem(name: str) -> None:
    assert check_folder(PLANS / name) == []


# --- folder and file level ---------------------------------------------------------


def test_empty_folder_has_no_plan() -> None:
    plan = load(PLANS / "empty")
    assert [where(p) for p in plan.problems] == [("", None, None, None, "PLAN_FILE_MISSING", None)]
    assert not plan_found(plan)
    assert plan.project.id == NO_PLAN_ID
    assert plan.files == ()


def test_section_files_without_plan_yaml(tmp_path: Path) -> None:
    write(tmp_path, {"wbs/10-a.yaml": "id: G\nname: G\nitems: []\n"})
    plan = load(tmp_path)
    assert codes(plan.problems) == ["PLAN_FILE_MISSING"]
    assert "section files" in plan.problems[0].message
    assert plan.files == ("wbs/10-a.yaml",)


def test_missing_folder(tmp_path: Path) -> None:
    plan = load(tmp_path / "nope")
    assert codes(plan.problems) == ["PLAN_FILE_MISSING"]
    assert not plan_found(plan)


def test_yaml_syntax_leaves_only_that_file_out(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        "wbs:\n  - {id: T1, name: One, duration: 1d}\n",
        {
            "wbs/10-bad.yaml": "id: G\nname: [unclosed\n",
            "wbs/20-good.yaml": "id: T2\nname: Two\nduration: 1d\nafter: [T1]\n",
        },
    )
    p = only(plan, "YAML_SYNTAX")
    assert (p.file, p.fallback) == ("wbs/10-bad.yaml", LEFT)
    assert p.line is not None
    assert plan.project.has_node("T2") and not plan.project.has_node("G")
    assert plan.files == ("plan.yaml", "wbs/10-bad.yaml", "wbs/20-good.yaml")


def test_not_utf8(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": 'format: "0.2"\nproject: {id: P, name: X, start: 2026-10-05}\n'})
    (tmp_path / "wbs").mkdir()
    (tmp_path / "wbs" / "a.yaml").write_bytes(b"id: T\nname: \xff\xfe\n")
    p = only(load(tmp_path), "YAML_SYNTAX")
    assert (p.file, p.line) == ("wbs/a.yaml", 2)


def test_file_shape(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        "",
        {"wbs/10-a.yaml": "- id: T1\n  name: One\n", "backlog.yaml": "- {id: E, name: E}\n"},
    )
    assert sorted((p.file, p.code, p.fallback) for p in plan.problems) == [
        ("backlog.yaml", "FILE_SHAPE", LEFT),
        ("wbs/10-a.yaml", "FILE_SHAPE", LEFT),
    ]


def test_plan_yaml_not_a_mapping(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": "- 1\n"})
    plan = load(tmp_path)
    assert codes(plan.problems) == ["FILE_SHAPE"] and not plan_found(plan)


def test_other_files_ignored(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        "",
        {"README.md": "# x", "wbs/notes.txt": "x", "wbs/sub/x.yaml": "id: Q", "wbs/x.yml": "x"},
    )
    assert plan.problems == () and plan.files == ("plan.yaml",)


# --- format version --------------------------------------------------------------------


def test_unknown_format_version(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": "format: 9.9\nproject: {id: P, name: X, start: 2026-10-05}\n"})
    plan = load(tmp_path)
    p = only(plan, "FORMAT_UNSUPPORTED")
    assert (p.line, p.field, p.fallback) == (1, "format", DEFAULT)
    assert "9.9" in p.message and "0.1" in p.message
    assert plan.format_version == "9.9" and plan_found(plan)


@pytest.mark.parametrize("text", ['"0.2"', "0.2", "0.20"])
def test_current_format_is_silent(tmp_path: Path, text: str) -> None:
    write(
        tmp_path, {"plan.yaml": f"format: {text}\nproject: {{id: P, name: X, start: 2026-10-05}}\n"}
    )
    plan = load(tmp_path)
    assert plan.problems == () and plan.format_version == "0.2"


@pytest.mark.parametrize("text", ['"0.1"', "0.1", "0.10"])
def test_older_format_is_read_and_reported(tmp_path: Path, text: str) -> None:
    write(
        tmp_path,
        {
            "plan.yaml": f"# old plan\nformat: {text}\n"
            "project: {id: P, name: X, start: 2026-10-05}\n"
            "wbs: [{id: T, name: T, duration: 1d}]\n"
        },
    )
    plan = load(tmp_path)
    p = only(plan, "FORMAT_OLDER")
    assert (p.file, p.line, p.field, p.fallback, p.severity) == (
        "plan.yaml",
        2,
        "format",
        None,
        Severity.WARNING,
    )
    assert "0.2" in (p.expected or "") and "migrate" in (p.expected or "")
    assert codes(plan.problems) == ["FORMAT_OLDER"]
    assert plan.format_version == "0.1" and plan.project.node("T").is_sized


def test_missing_format(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": "project: {id: P, name: X, start: 2026-10-05}\n"})
    p = only(load(tmp_path), "FORMAT_MISSING")
    assert (p.fallback, p.severity) == (DEFAULT, Severity.WARNING)


# --- keys and items ----------------------------------------------------------------


def test_unknown_key_is_a_warning(tmp_path: Path) -> None:
    plan = snippet(tmp_path, "wbs:\n  - {id: T1, name: One, duration: 1d, colour: red}\n")
    p = only(plan, "UNKNOWN_KEY")
    assert where(p) == ("plan.yaml", 4, "T1", "colour", "UNKNOWN_KEY", LEFT)
    assert p.severity is Severity.WARNING
    assert plan.project.has_node("T1")


def test_item_without_id_or_name(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - name: No id
          - id: T2
          - id: T3
            name: Fine
            after: [T2]
        """,
    )
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 4, None, "id", "MISSING_KEY", LEFT),
        ("plan.yaml", 5, "T2", "name", "MISSING_KEY", LEFT),
        ("plan.yaml", 8, "T3", "after", "UNKNOWN_REF", LEFT),
    ]
    assert "left out" in plan.problems[2].message


def test_project_without_start_has_no_plan(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": 'format: "0.2"\nproject: {id: P, name: X}\nwbs: [{id: T}]\n'})
    plan = load(tmp_path)
    assert codes(plan.problems) == ["MISSING_KEY", "MISSING_KEY"]  # start; T without name
    assert not plan_found(plan)


def test_project_without_name_uses_id(tmp_path: Path) -> None:
    write(tmp_path, {"plan.yaml": 'format: "0.2"\nproject: {id: P, start: 2026-10-05}\n'})
    plan = load(tmp_path)
    p = only(plan, "MISSING_KEY")
    assert (p.field, p.fallback) == ("name", DEFAULT)
    assert plan.project.name == "P"


def test_duplicate_id_across_files(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        "people:\n  - {id: G, name: Gina}\n",
        {"wbs/10-g.yaml": "id: G\nname: Group\nitems:\n  - {id: T1, name: One, duration: 1d}\n"},
    )
    p = only(plan, "DUPLICATE_ID")
    assert where(p) == ("wbs/10-g.yaml", 1, "G", "id", "DUPLICATE_ID", LEFT)
    assert "plan.yaml:4" in p.message
    assert not plan.project.has_node("G") and not plan.project.has_node("T1")


def test_bad_project_values_use_defaults(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "plan.yaml": 'format: "0.2"\nproject: {id: P, name: X, start: 2026-10-05, '
            "currency: dollar, cost_report_unit: days}\n"
        },
    )
    plan = load(tmp_path)
    assert [(p.field, p.code, p.fallback) for p in plan.problems] == [
        ("cost_report_unit", "BAD_VALUE", DEFAULT),
        ("currency", "BAD_VALUE", DEFAULT),
    ]
    assert plan.project.currency == "USD"
    assert {"project.currency", "project.cost_report_unit"} <= plan.defaults_used


# --- sizing -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("5", "UNITLESS"),
        ('"5"', "UNITLESS"),
        ("3w", "BAD_UNIT"),
        ("5D", "BAD_UNIT"),
        ("-2d", "NEGATIVE_VALUE"),
        ("40000d", "OUT_OF_RANGE"),
        ("five days", "BAD_VALUE"),
        ("[1]", "BAD_VALUE"),
    ],
)
def test_bad_sizing_leaves_task_unsized(tmp_path: Path, value: str, code: str) -> None:
    plan = snippet(tmp_path, f"wbs:\n  - id: T1\n    name: One\n    effort: {value}\n")
    assert [where(p) for p in plan.problems] == [("plan.yaml", 6, "T1", "effort", code, LEFT)]
    assert plan.project.node("T1").sizing_mode is SizingMode.NONE


def test_sizing_kept_as_written(tmp_path: Path) -> None:
    plan = snippet(tmp_path, "wbs:\n  - {id: T1, name: One, duration: 2.50 days}\n")
    node = plan.project.node("T1")
    assert node.sizing is not None and node.sizing.value == Decimal("2.50")
    assert str(node.sizing.value) == "2.50"
    assert plan.wbs["T1"].sizing_text == "2.50 days"


def test_sizing_conflict(tmp_path: Path) -> None:
    plan = snippet(tmp_path, "wbs:\n  - id: T1\n    name: One\n    duration: 2d\n    effort: 3d\n")
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 7, "T1", "effort", "SIZING_CONFLICT", LEFT)
    ]
    assert not plan.project.node("T1").is_sized


def test_sizing_not_allowed_on_group_and_milestone(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        people: [{id: P-A, name: A}]
        wbs:
          - id: G
            name: G
            duration: 2d
            items:
              - {id: M, name: M, type: milestone, effort: 1d, people: [P-A]}
        """,
    )
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 7, "G", "duration", "SIZING_NOT_ALLOWED", LEFT),
        ("plan.yaml", 9, "M", "effort", "SIZING_NOT_ALLOWED", LEFT),
        ("plan.yaml", 9, "M", "people", "SIZING_NOT_ALLOWED", LEFT),
    ]


# --- people, allocations ----------------------------------------------------------------


def test_allocation_limits_and_duplicates(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        people: [{id: P-A, name: A}, {id: P-B, name: B}]
        wbs:
          - id: T1
            name: One
            effort: 2d
            people:
              - {person: P-A, percent: 0}
              - {person: P-B, percent: 120}
          - id: T2
            name: Two
            effort: 2d
            people: [P-A, {person: P-A, percent: 50}]
        """,
    )
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 9, "T1", "people", "ASSIGN_PERCENT_RANGE", LEFT),
        ("plan.yaml", 10, "T1", "people", "ASSIGN_PERCENT_RANGE", LEFT),
        ("plan.yaml", 14, "T2", "people", "DUPLICATE_ENTRY", LEFT),
    ]
    assert "120" in plan.problems[1].message
    assert [a.key_text for a in plan.project.assignments] == ["T2/P-A"]
    assert plan.project.assignments[0].percent == 100


def test_unknown_person_and_wrong_kind(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        people: [{id: P-A, name: A}]
        wbs:
          - {id: T0, name: Zero, duration: 1d}
          - {id: T1, name: One, duration: 1d, people: [P-X, T0], after: [P-A]}
        """,
    )
    assert [(p.code, p.field) for p in plan.problems] == [
        ("WRONG_REF_KIND", "after"),
        ("UNKNOWN_REF", "people"),
        ("WRONG_REF_KIND", "people"),
    ]
    assert plan.project.assignments == () and plan.project.dependencies == ()


def test_needs(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - id: T1
            name: One
            duration: 2d
            needs:
              - {role: Plasterer, count: 2, provenance: {kind: proposed, by: staffing-agent}}
              - {role: Painter, percent: 0}
              - {count: 1}
              - {role: Tiler, count: 0}
        """,
    )
    assert [(p.line, p.code) for p in plan.problems] == [
        (9, "OUT_OF_RANGE"),
        (10, "MISSING_KEY"),
        (11, "OUT_OF_RANGE"),
    ]
    (need,) = plan.needs
    assert (need.task_id, need.role, need.count, need.fte) == ("T1", "Plasterer", 2, 2)
    assert need.provenance is not None and need.provenance.by == "staffing-agent"
    assert plan.project.assignments == ()


# --- dependencies ------------------------------------------------------------------------


def test_dependency_on_group_names_the_group(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - id: G-A
            name: A
            items: [{id: T1, name: One, duration: 1d}]
          - {id: T2, name: Two, duration: 1d, after: [G-A]}
        """,
    )
    p = only(plan, "DEP_GROUP_ENDPOINT")
    assert where(p) == ("plan.yaml", 7, "T2", "after", "DEP_GROUP_ENDPOINT", LEFT)
    assert "G-A" in p.message


def test_after_on_a_group(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: T0, name: Zero, duration: 1d}
          - id: G
            name: G
            after: [T0]
            items: [{id: T1, name: One, duration: 1d}]
        """,
    )
    assert where(only(plan, "DEP_GROUP_ENDPOINT"))[:4] == ("plan.yaml", 7, "G", "after")


def test_duplicate_predecessor_and_defaults(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: T0, name: Zero, duration: 1d}
          - id: T1
            name: One
            duration: 1d
            after:
              - {item: T0, type: XX, lag: 2}
              - T0
        """,
    )
    assert [(p.line, p.code, p.fallback) for p in plan.problems] == [
        (9, "BAD_VALUE", DEFAULT),
        (9, "UNITLESS", DEFAULT),
        (10, "DUPLICATE_ENTRY", LEFT),
    ]
    dep = plan.project.dependency("T0->T1")
    assert dep.type == "FS" and dep.lag.value == 0


def test_dependency_entry_info(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: T0, name: Zero, duration: 1d}
          - id: T1
            name: One
            duration: 1d
            after:
              - {item: T0, type: SS, lag: -0.5d}
            provenance:
              after: {kind: proposed, by: planner-agent}
        """,
    )
    assert plan.problems == ()
    dep = plan.project.dependency("T0->T1")
    assert (dep.type, str(dep.lag)) == ("SS", "-0.5d")
    info = plan.dependencies["T0->T1"]
    assert info.location.line == 9 and info.provenance is not None
    assert info.provenance.by == "planner-agent"


def test_loop_through_milestone_and_successors_blocked(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: A, name: A, duration: 1d, after: [M]}
          - {id: M, name: M, type: milestone, after: [A]}
          - {id: Z, name: Z, duration: 1d, after: [M]}
        """,
    )
    assert codes(plan.problems) == ["DEP_CYCLE", "DEP_CYCLE"]
    result = schedule(plan.project)
    assert not any(result.nodes[n].scheduled for n in ("A", "M", "Z"))


# --- calendar --------------------------------------------------------------------------


def test_calendar_values(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        calendar:
          hours_per_day: 7.333
          working_days_per_year: 400
          working_weekdays: [Mon, Funday]
          workday_start: 10:30
          holidays:
            - 2026-12-25
            - {date: 2026-12-25, name: again}
            - not a date
          exceptions:
            - {date: 2026-12-25, kind: working}
            - {date: 2026-12-26, kind: sometimes}
        """,
    )
    assert [(p.line, p.field, p.code, p.fallback) for p in plan.problems] == [
        (4, "hours_per_day", "CAL_HOURS_PER_DAY_PRECISION", DEFAULT),
        (5, "working_days_per_year", "CAL_DAYS_PER_YEAR_RANGE", DEFAULT),
        (6, "working_weekdays", "CAL_BAD_VALUE", DEFAULT),
        (7, "workday_start", "CAL_BAD_VALUE", DEFAULT),
        (10, "holidays", "CAL_DUPLICATE_HOLIDAY", LEFT),
        (11, "holidays", "CAL_BAD_VALUE", LEFT),
        (13, "exceptions", "CAL_HOLIDAY_EXCEPTION_CONFLICT", LEFT),
        (14, "exceptions", "CAL_BAD_VALUE", LEFT),
    ]
    assert "number" in plan.problems[3].message  # unquoted 10:30
    assert len(plan.project.calendar.holidays) == 1
    assert plan.project.calendar.exceptions == ()


def test_workday_overflow(tmp_path: Path) -> None:
    plan = snippet(tmp_path, 'calendar: {hours_per_day: 20, workday_start: "10:00"}\n')
    assert [(p.field, p.code) for p in plan.problems] == [
        ("hours_per_day", "CAL_WORKDAY_OVERFLOW"),
        ("workday_start", "CAL_WORKDAY_OVERFLOW"),
    ]
    assert plan.project.calendar.hours_per_day == 8
    assert plan.project.calendar.workday_start.hour == 9


def test_calendar_text_weekdays(tmp_path: Path) -> None:
    plan = snippet(tmp_path, 'calendar: {working_weekdays: "Sun-Thu", workday_start: "08:30"}\n')
    assert plan.problems == ()
    assert len(plan.project.calendar.working_weekdays) == 5
    assert "calendar.working_weekdays" not in plan.defaults_used
    assert "calendar.hours_per_day" in plan.defaults_used


# --- provenance -------------------------------------------------------------------


def test_source_without_reference(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - id: T1
            name: One
            duration: 2d
            provenance:
              duration: {kind: source, quote: "two days"}
              item: {kind: proposed}
              colour: {kind: confirmed, by: owner}
        """,
    )
    assert [where(p) for p in plan.problems] == [
        ("plan.yaml", 8, "T1", "duration", "SOURCE_WITHOUT_REF", None),
        ("plan.yaml", 9, "T1", "item", "PROVENANCE_MISSING_BY", None),
        ("plan.yaml", 10, "T1", "colour", "UNKNOWN_KEY", LEFT),
    ]
    assert plan.problems[0].severity is Severity.WARNING
    assert plan.wbs["T1"].provenance["duration"].quote == "two days"
    assert plan.project.node("T1").is_sized


# --- sprints and backlog ---------------------------------------------------------


SPRINT_PLAN = """\
people: [{id: P-A, name: A}]
wbs:
  - {id: T1, name: One, duration: 1d}
  - {id: T2, name: Two, duration: 1d, after: [DEV]}
sprint_series:
  - id: DEV
    name: Dev
    sprint_length: 2w
    after: [T1]
    focus_factor: 1.5
    tracks:
      - id: A
        name: Team A
        members: [P-A, P-Z]
    placements:
      A1: [SF-1, SF-2]
      A2: [SF-1]
      C1: [SF-3]
backlog:
  - id: E
    name: Epic
    track: A
    estimate: 10pd
    items:
      - {id: SF-1, name: One, estimate: 4pd}
      - {id: SF-2, name: Two, estimate: 16h, track: Q}
      - {id: SF-3, name: Three}
"""


def test_sprint_series_and_backlog(tmp_path: Path) -> None:
    plan = snippet(tmp_path, SPRINT_PLAN)
    assert [(p.line, p.item_id, p.field, p.code, p.fallback) for p in plan.problems] == [
        (12, "DEV", "focus_factor", "OUT_OF_RANGE", DEFAULT),
        (16, "A", "members", "UNKNOWN_REF", LEFT),
        (19, "DEV", "placements", "MULTIPLE_PLACEMENTS", LEFT),
        (20, "DEV", "placements", "UNKNOWN_REF", LEFT),
        (25, "E", "estimate", "ESTIMATE_NOT_LEAF", LEFT),
        (28, "SF-2", "track", "UNKNOWN_REF", LEFT),
    ]
    (series,) = plan.sprint_series
    assert series.focus_factor is None and series.sprint_length_weeks == 2
    assert [m.person_id for m in series.tracks[0].members] == ["P-A"]
    assert [(p.item_id, p.sprint_id) for p in series.placements] == [
        ("SF-1", "A1"),
        ("SF-2", "A1"),
        ("SF-1", "A2"),
    ]
    assert [d.id for d in plan.series_dependencies] == ["DEV->T2", "T1->DEV"]
    assert set(plan.dependencies) == {"DEV->T2", "T1->DEV"}
    assert plan.project.dependencies == ()
    assert plan.project.node("DEV").kind == "group"
    assert plan.project.node("A").parent_id == "DEV"
    assert plan.wbs["DEV"].kind == "sprint_series" and plan.wbs["A"].kind == "track"
    assert [b.id for b in plan.backlog] == ["E", "SF-1", "SF-2", "SF-3"]
    assert plan.backlog[0].estimate is None and plan.backlog[2].estimate_text == "16h"
    assert plan.effective_track("SF-1") == "A" and plan.effective_track("SF-2") == "A"
    assert [n.id for n in plan.project.wbs_order()] == ["T1", "T2", "DEV", "A"]


def test_series_without_sprint_length_is_left_out(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: T2, name: Two, duration: 1d, after: [DEV]}
        sprint_series:
          - {id: DEV, name: Dev, sprint_length: 2d, tracks: [{id: A, name: A}]}
        """,
    )
    assert [(p.code, p.item_id) for p in plan.problems] == [
        ("UNKNOWN_REF", "T2"),
        ("BAD_UNIT", "DEV"),
    ]
    assert plan.sprint_series == ()


def test_track_whose_sprints_clash_with_an_id(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - {id: T1, name: One, duration: 1d}
        sprint_series:
          - {id: DEV, name: Dev, sprint_length: 2w, tracks: [{id: T, name: T}, {id: B, name: B}]}
        """,
    )
    p = only(plan, "DUPLICATE_ID")
    assert (p.item_id, p.fallback) == ("T", LEFT) and "T1" in p.message
    assert [t.id for t in plan.sprint_series[0].tracks] == ["B"]


def test_series_parent_and_order(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        wbs:
          - id: G
            name: G
            items: [{id: T1, name: One, duration: 1d}]
          - {id: T9, name: Nine, duration: 1d}
        sprint_series:
          - {id: S1, name: S1, sprint_length: 1w, parent: G, tracks: [{id: A, name: A}]}
          - {id: S2, name: S2, sprint_length: 1w, parent: T9, tracks: [{id: B, name: B}]}
        """,
    )
    p = only(plan, "WRONG_REF_KIND")
    assert (p.item_id, p.field, p.fallback) == ("S2", "parent", DEFAULT)
    assert [n.id for n in plan.project.wbs_order()] == ["G", "T1", "S1", "A", "T9", "S2", "B"]


# --- YAML level -------------------------------------------------------------------


def test_aliases_and_duplicate_keys(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        people: &ppl [{id: P-A, name: A}]
        wbs:
          - id: T1
            name: One
            name: Again
            duration: 1d
            people: *ppl
        """,
    )
    assert [(p.line, p.code, p.field) for p in plan.problems] == [
        (7, "DUPLICATE_ENTRY", "name"),
        (9, "BAD_VALUE", None),
    ]
    assert plan.project.node("T1").name == "One"


def test_locations_and_metadata_of_renovation() -> None:
    plan = load(PLANS / "renovation")
    assert plan.files == (
        "plan.yaml",
        "wbs/10-preparation.yaml",
        "wbs/20-works.yaml",
        "wbs/30-finishing.yaml",
        "requirements.yaml",
        "register.yaml",
    )
    assert plan.source_file("T-REWIRE") == "wbs/20-works.yaml"
    assert plan.source_file("L1-ELEC-001") == "requirements.yaml"
    assert plan.location_of("T-REWIRE") is not None
    assert plan.location_of("T-REWIRE").line == 14  # type: ignore[union-attr]
    assert plan.wbs["T-REWIRE"].requirement_ids == ()
    assert plan.wbs["T-REWIRE"].structure_tags["contractual"] == "Lot 2"
    assert plan.effective_structure_tag("T-SURVEY", "management") == "Permits"
    assert plan.people["P-ANA"].provenance["hourly_rate"].ref == "brief.md §6"
    assert plan.project.resource("P-DAN").hourly_rate == 60
    assert plan.assignments["T-PAINT/P-CARA"].provenance is not None
    assert plan.assignments["T-PAINT/P-CARA"].provenance.kind == "confirmed"
    assert plan.dependencies["T-DEMO->T-PLUMB"].provenance is not None
    assert [s.id for s in plan.structures] == ["technical", "contractual", "management"]
    assert plan.deliverables[1].produced_by == ("T-REWIRE", "T-INSPECT")
    assert plan.needs_for("T-PLASTER")[0].count == 2
    assert plan.project.currency == "USD"
    assert plan.project.calendar.workday_start.hour == 8
    assert [n.id for n in plan.project.children(None)] == ["G-PREP", "G-WORKS", "G-FINISH"]
    assert plan.requirements == ()


def test_structure_only_order() -> None:
    plan = load(PLANS / "structure-only")
    order = [n.id for n in plan.project.wbs_order()]
    assert order[:4] == ["G-DESIGN", "T-BRIEF", "T-DRAWINGS", "M-DESIGN-OK"]
    assert order[-1] == "M-READY"
    assert plan.wbs["T-BRIEF"].objective and plan.wbs["T-BRIEF"].description


def test_span_guard_keeps_the_engine_in_range(tmp_path: Path) -> None:
    plan = snippet(
        tmp_path,
        """\
        people: [{id: P-A, name: A}]
        wbs:
          - id: T1
            name: One
            effort: 36000d
            people: [{person: P-A, percent: 0.001}]
          - {id: T2, name: Two, duration: 1d, after: [T1]}
        """,
    )
    p = only(plan, "OUT_OF_RANGE")
    assert (p.item_id, p.field, p.fallback) == ("T1", "effort", LEFT)
    assert schedule(plan.project).nodes["T2"].scheduled is False


def test_load_is_deterministic() -> None:
    a = Loader().load(PLANS / "four-problems")
    b = Loader().load(PLANS / "four-problems")
    assert a.to_dict() == b.to_dict()


def _all_plans() -> list[LoadedPlan]:
    return [load(p.parent) for p in sorted(PLANS.rglob("plan.yaml"))]


def test_every_fixture_schedules() -> None:
    for plan in _all_plans():
        assert plan_found(plan)
        schedule(plan.project)
