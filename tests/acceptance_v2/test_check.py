"""Validate planning files and get precise errors (feature #4 and checks of other features).

TO #51, #55, #61, #67, #73, #79 (and the validation scenarios of the old suite: A14, A27, the
assignment limits).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .helpers import (
    build,
    check,
    codes,
    copy_fixture,
    dates,
    edit_text,
    key,
    keys,
    row,
    write_plan,
)

# ------------------------------------------------------------------------------ TO #51

FOUR = [
    ("DUPLICATE_ID", "T-ROOF", "id", 15),
    ("UNKNOWN_REF", "T-DOOR", "after", 22),
    ("NEGATIVE_VALUE", "T-FLOOR", "duration", 25),
    ("BAD_UNIT", "T-PAINT", "duration", 28),
]

#: one fix per problem, as an exact replacement in plan.yaml
FIXES = {
    "DUPLICATE_ID": (
        "id: T-ROOF\n        name: Fix the roof again",
        "id: T-ROOF-2\n        name: Fix the roof again",
    ),
    "UNKNOWN_REF": ("after: [T-HINGES]", "after: [T-ROOF]"),
    "NEGATIVE_VALUE": ("duration: -2d", "duration: 2d"),
    "BAD_UNIT": ("duration: 6m", "duration: 6d"),
}


def test_problem_locations(tmp_path: Path) -> None:
    """TO #51: four seeded problems are reported with file, item, field, what is wrong and what
    is expected; fixing each removes exactly that problem from the next check."""
    folder = copy_fixture("four-problems", tmp_path)
    problems = check(folder)
    assert len(problems) == 4
    assert sorted(keys(problems)) == sorted((c, i, f) for c, i, f, _ in FOUR)
    for p in problems:
        # file, item ID, field, what is wrong, what is expected: all present.
        assert p.file == "plan.yaml"
        assert p.item_id and p.field
        assert p.message.strip() and p.expected and p.expected.strip()
        assert p.line is not None
    by_code = {p.code: p for p in problems}
    for code, item, field, line in FOUR:
        assert (by_code[code].item_id, by_code[code].field, by_code[code].line) == (
            item,
            field,
            line,
        )
    # What is wrong names the offending value; what is expected says what would be accepted.
    assert "T-ROOF" in by_code["DUPLICATE_ID"].message
    assert "T-HINGES" in by_code["UNKNOWN_REF"].message
    assert "-2d" in by_code["NEGATIVE_VALUE"].message
    assert "'m'" in by_code["BAD_UNIT"].message and "h" in by_code["BAD_UNIT"].expected
    # Every problem is also what the viewer lists as not used (same four, nothing else).
    snap = build(folder)
    assert sorted((p["code"], p["item"], p["field"]) for p in snap["problems"]) == sorted(
        (c, i, f) for c, i, f, _ in FOUR
    )

    # Fix one at a time, cumulatively: each fix removes exactly its problem.
    remaining = {c: (c, i, f) for c, i, f, _ in FOUR}
    for code, _, _, _ in FOUR:
        old, new = FIXES[code]
        edit_text(folder, "plan.yaml", old, new)
        del remaining[code]
        assert sorted(keys(check(folder))) == sorted(remaining.values())
    assert check(folder) == []
    assert build(folder)["problems"] == []


@pytest.mark.parametrize("fixed", [c for c, *_ in FOUR])
def test_problem_locations_each_fix_alone(fixed: str, tmp_path: Path) -> None:
    """TO #51: whichever problem is fixed first, the other three stay exactly as they were."""
    folder = copy_fixture("four-problems", tmp_path)
    before = check(folder)
    old, new = FIXES[fixed]
    edit_text(folder, "plan.yaml", old, new)
    after = check(folder)
    assert sorted(keys(after)) == sorted(key(p) for p in before if p.code != fixed)
    for p in after:  # the other problems keep their message and expectation
        twin = next(b for b in before if b.code == p.code)
        assert (p.message, p.expected) == (twin.message, twin.expected)


# ------------------------------------------------------------------------------ TO #55


@pytest.mark.parametrize(
    ("where", "item", "field"),
    [
        ("task duration", "T1", "duration"),
        ("task effort with a quote only", "T2", "effort"),
        ("person rate", "P1", "hourly_rate"),
    ],
)
def test_source_claim_without_reference(where: str, item: str, field: str, tmp_path: Path) -> None:
    """TO #55: a source-derived value without a reference is reported, naming item and field."""
    folder = write_plan(
        tmp_path / "plan",
        [
            {
                "id": "T1",
                "name": "Task one",
                "duration": "2d",
                "provenance": {"duration": {"kind": "source"}},
            },
            {
                "id": "T2",
                "name": "Task two",
                "effort": "1d",
                "people": ["P1"],
                "provenance": {"effort": {"kind": "source", "quote": "a quote but no place"}},
            },
        ],
        people=[
            {
                "id": "P1",
                "name": "Pat",
                "hourly_rate": 10,
                "provenance": {"hourly_rate": {"kind": "source"}},
            }
        ],
    )
    found = [
        p
        for p in check(folder)
        if p.code == "SOURCE_WITHOUT_REF" and (p.item_id, p.field) == (item, field)
    ]
    assert len(found) == 1, where
    assert item in found[0].message and field in found[0].message
    assert found[0].file == "plan.yaml" and found[0].line is not None


def test_source_claim_with_reference_is_accepted(tmp_path: Path) -> None:
    """TO #55 (control): the same claim with a reference raises nothing."""
    folder = write_plan(
        tmp_path / "plan",
        [
            {
                "id": "T1",
                "name": "One",
                "duration": "2d",
                "provenance": {"duration": {"kind": "source", "ref": "brief.md §1"}},
            }
        ],
    )
    assert check(folder) == []


# ------------------------------------------------------------------------------ TO #61


def test_dependency_on_group(tmp_path: Path) -> None:
    """TO #61: a dependency whose endpoint is a group is reported, naming the group (D5)."""
    folder = write_plan(
        tmp_path / "plan",
        [
            {
                "id": "G-BUILD",
                "name": "Build",
                "items": [{"id": "T1", "name": "One", "duration": "2d"}],
            },
            {"id": "T2", "name": "Two", "duration": "1d", "after": ["G-BUILD"]},
        ],
    )
    problems = [p for p in check(folder) if p.code == "DEP_GROUP_ENDPOINT"]
    assert len(problems) == 1
    p = problems[0]
    assert (p.item_id, p.field) == ("T2", "after")
    assert "G-BUILD" in p.message and "group" in p.message
    snap = build(folder)
    shown = [x for x in snap["problems"] if x["code"] == "DEP_GROUP_ENDPOINT"]
    assert (
        len(shown) == 1 and "G-BUILD" in shown[0]["message"] and shown[0]["fallback"] == "left_out"
    )
    # The dependency is not used; the rest of the plan is still calculated.
    assert snap["dependencies"] == []
    assert dates(snap, "T2") == ("2026-10-05T09:00", "2026-10-05T17:00")
    assert dates(snap, "T1") == ("2026-10-05T09:00", "2026-10-06T17:00")
    assert snap["meta"]["state"] == "incomplete"


# ------------------------------------------------------------------------------ TO #67


def test_A14_cycles_and_references() -> None:
    """TO #67 (A14): self-dependency, unknown ID and a three-task loop are each reported,
    naming every task involved; the loop's tasks show no dates claimed as valid."""
    from .helpers import fixture

    problems = check("calc/A14")
    by_item = {(p.code, p.item_id): p for p in problems}
    assert by_item[("DEP_SELF", "T-SELF")].field == "after"
    assert "T-SELF" in by_item[("DEP_SELF", "T-SELF")].message
    unknown = by_item[("UNKNOWN_REF", "T-DANGLING")]
    assert unknown.field == "after" and "T-UNKNOWN" in unknown.message
    cycles = [p for p in problems if p.code == "DEP_CYCLE"]
    assert {p.item_id for p in cycles} == {"L1", "L2", "L3"}
    for p in cycles:  # every report of the loop names every task of the loop
        assert all(t in p.message for t in ("L1", "L2", "L3"))
    assert len(problems) == 5 and fixture("calc/A14").is_dir()

    snap = build("calc/A14")
    for t in ("L1", "L2", "L3"):
        r = row(snap, t)
        assert r["results"]["start"] is None and r["results"]["finish"] is None
        assert r["results"]["status"] in ("unschedulable", "blocked")
        assert "loop" in r["results"]["reason"]
        assert "cycle" in codes(r["flags"])
    # The other tasks are scheduled; no completion is claimed while the loop is unscheduled.
    assert dates(snap, "T-OK") == ("2026-10-05T09:00", "2026-10-05T17:00")
    assert dates(snap, "T-SELF") == (
        "2026-10-05T09:00",
        "2026-10-05T17:00",
    )  # its dependency left out
    assert dates(snap, "T-DANGLING") == ("2026-10-05T09:00", "2026-10-05T17:00")
    assert snap["totals"]["finish_complete"] is False
    assert snap["meta"]["state"] == "incomplete"
    # The not-used list names the entries (the loop once, by the dependency cut).
    assert {(p["code"], p["item"]) for p in snap["problems"]} == {
        ("DEP_SELF", "T-SELF"),
        ("UNKNOWN_REF", "T-DANGLING"),
        ("DEP_CYCLE", "L1"),
    }


# ------------------------------------------------------------------------------ TO #73


def test_A27_impossible_calendar() -> None:
    """TO #73 (A27): 25 h per day and no working weekday are both reported; the plan is still
    shown and the entries-not-used list says the defaults were used (D35)."""
    problems = check("calc/A27")
    assert sorted((p.code, p.field) for p in problems) == [
        ("CAL_HOURS_PER_DAY_RANGE", "hours_per_day"),
        ("CAL_NO_WORKING_WEEKDAYS", "working_weekdays"),
    ]
    assert all(p.file == "plan.yaml" and p.line for p in problems)
    snap = build("calc/A27")
    used = {p["field"]: p for p in snap["problems"]}
    assert set(used) == {"hours_per_day", "working_weekdays"}
    assert all(p["fallback"] == "default_used" for p in used.values())
    assert "8" in used["hours_per_day"]["fallback_text"]
    assert "Mon-Fri" in used["working_weekdays"]["fallback_text"]
    settings = snap["project"]["settings"]
    assert (settings["hours_per_day"]["value"], settings["hours_per_day"]["default"]) == ("8", True)
    assert settings["working_weekdays"]["value"] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert settings["working_weekdays"]["default"] is True
    # The plan is still shown, with the default calendar.
    assert dates(snap, "T1") == ("2026-10-05T09:00", "2026-10-09T17:00")
    assert row(snap, "T1")["results"]["cost"] == "4000"
    assert snap["meta"]["state"] == "incomplete" and snap["totals"]["counts"]["not_shown"] == 2


# ------------------------------------------------------------------------------ TO #79


def _alloc_plan(tmp_path: Path, people: list) -> Path:
    return write_plan(
        tmp_path / "plan",
        [{"id": "T1", "name": "One", "duration": "1d", "people": people}],
        people=[
            {"id": "P1", "name": "Pat", "hourly_rate": 10},
            {"id": "P2", "name": "Sam", "hourly_rate": 10},
        ],
    )


@pytest.mark.parametrize(
    ("people", "code", "named"),
    [
        ([{"person": "P1", "percent": 0}], "ASSIGN_PERCENT_RANGE", "0"),
        ([{"person": "P1", "percent": 120}], "ASSIGN_PERCENT_RANGE", "120"),
        ([{"person": "P1", "percent": -10}], "ASSIGN_PERCENT_RANGE", "-10"),
        ([{"person": "P1", "percent": 150}], "ASSIGN_PERCENT_RANGE", "150"),
        (
            [{"person": "P1", "percent": 50}, {"person": "P1", "percent": 30}],
            "DUPLICATE_ENTRY",
            "P1",
        ),
    ],
    ids=["0%", "120%", "-10%", "150%", "same person twice"],
)
def test_allocation_limits_and_duplicates(
    people: list, code: str, named: str, tmp_path: Path
) -> None:
    """TO #79: an assignment of 0% or above the default maximum of 100% is reported, and so is
    the same person assigned twice to one task."""
    folder = _alloc_plan(tmp_path, people)
    found = [p for p in check(folder) if p.code == code]
    assert len(found) == 1
    assert (found[0].item_id, found[0].field) == ("T1", "people")
    assert "P1" in found[0].message and named in found[0].message
    assert [k[0] for k in keys(check(folder))] == [code]  # and nothing else
    snap = build(folder)
    maximum = snap["project"]["settings"]["max_assignment_percent"]
    assert (maximum["value"], maximum["default"]) == ("100", True)
    assert [(p["code"], p["item"]) for p in snap["problems"]] == [(code, "T1")]
    kept = row(snap, "T1")["inputs"].get("assignments")
    # An out-of-range entry is left out; of a duplicated person only the first entry counts.
    assert kept == ([{"person": "P1", "percent": "50"}] if code == "DUPLICATE_ENTRY" else None)


def test_allocation_of_exactly_100_percent_is_accepted(tmp_path: Path) -> None:
    """TO #79 (control): 100% is the limit and is accepted."""
    assert check(_alloc_plan(tmp_path, [{"person": "P1", "percent": 100}])) == []
