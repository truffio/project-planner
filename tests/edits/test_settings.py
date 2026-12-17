"""set_setting (project_planner.edits.settings, M04 #326): plan settings, TO #311 and #312."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.settings import apply_setting_edit, project_fingerprint
from project_planner.planfiles import load_folder

from .conftest import ANSWER_SCHEMA
from .test_staffing import TEXTS, diff, load

pytestmark = pytest.mark.unit

PLAN = TEXTS["plan.yaml"] or ""


def run(request: dict[str, Any], plan: str = PLAN) -> tuple[int, dict[str, Any], str]:
    result = apply_setting_edit({"plan.yaml": plan}, {"op": "set_setting", **request})
    ANSWER_SCHEMA.validate(result.answer)
    if result.status != 200:
        assert result.writes == ()
    written = dict(result.writes)
    assert set(written) <= {"plan.yaml"}
    return result.status, result.answer, written.get("plan.yaml", plan)


@pytest.mark.parametrize(
    ("key", "value", "line"),
    [
        ("name", "Flat renovation", "  name: Flat renovation"),
        ("name", "Reno: phase 2", '  name: "Reno: phase 2"'),
        ("start", "2027-04-05", "  start: 2027-04-05"),
        ("currency", "GBP", "  currency: GBP"),
        ("cost_report_unit", "person_hours", "  cost_report_unit: person_hours"),
    ],
)
def test_each_setting_is_written_on_its_own_line(
    tmp_path: Path, key: str, value: str, line: str
) -> None:
    status, answer, written = run({"key": key, "value": value})
    assert status == 200
    old = next(x for x in PLAN.splitlines() if x.startswith(f"  {key}:"))
    assert diff("plan.yaml", written) == [f"-{old}", f"+{line}"]
    assert answer == {
        "ok": True,
        "items": [
            {
                "kind": "settings",
                "id": "RENO",
                "change": "changed",
                "fingerprint": project_fingerprint(written),
            }
        ],
    }
    plan = load(tmp_path, {"plan.yaml": written})
    assert not plan.problems
    project = plan.project
    got = {
        "name": getattr(project, "name", None),
        "start": project.start,
        "currency": project.currency,
        "cost_report_unit": str(getattr(project, "cost_report_unit", "")),
    }[key]
    expected: Any = dt.date.fromisoformat(value) if key == "start" else value
    if key == "cost_report_unit":
        assert value in got
    else:
        assert got == expected


@pytest.mark.parametrize(("key", "default"), [("currency", "USD"), ("cost_report_unit", None)])
def test_reset_removes_the_key_and_the_default_applies(
    tmp_path: Path, key: str, default: str | None
) -> None:
    status, _, written = run({"key": key, "value": None})
    assert status == 200
    old = next(x for x in PLAN.splitlines() if x.startswith(f"  {key}:"))
    assert diff("plan.yaml", written) == [f"-{old}"]
    plan = load(tmp_path, {"plan.yaml": written})
    assert f"project.{key}" in plan.defaults_used
    if default is not None:
        assert plan.project.currency == default


def test_resetting_a_key_not_written_is_already_done() -> None:
    plan = PLAN.replace("  currency: USD\n", "")
    assert run({"key": "currency", "value": None}, plan) == (200, {"ok": True}, plan)


def test_the_same_value_writes_nothing() -> None:
    assert run({"key": "currency", "value": "USD"}) == (200, {"ok": True}, PLAN)


def test_a_missing_key_is_added_in_its_place() -> None:
    plan = PLAN.replace("  currency: USD\n", "")
    status, _, written = run({"key": "currency", "value": "CHF"}, plan)
    assert status == 200
    lines = written.splitlines()
    assert lines[lines.index("  currency: CHF") - 1] == "  start: 2027-03-01"


def test_a_comment_after_the_value_is_kept() -> None:
    plan = PLAN.replace("  currency: USD\n", "  currency: USD  # agreed with the client\n")
    _, _, written = run({"key": "currency", "value": "GBP"}, plan)
    assert "  currency: GBP  # agreed with the client\n" in written


@pytest.mark.parametrize(
    ("key", "value", "words"),
    [
        ("start", "2027-02-30", "does not exist"),
        ("start", "1 March 2027", "YYYY-MM-DD"),
        ("start", "9999-01-01", "too late"),
        ("start", None, "cannot be removed"),
        ("name", None, "cannot be removed"),
        ("name", "   ", "cannot be empty"),
        ("name", "two\nlines", "one line"),
        ("currency", "usd", "three upper-case letters"),
        ("currency", "DOLLAR", "three upper-case letters"),
        ("cost_report_unit", "furlongs", "person_hours, person_days or person_years"),
    ],
)
def test_an_invalid_setting_is_refused_with_the_reason(
    key: str, value: str | None, words: str
) -> None:
    status, answer, written = run({"key": key, "value": value})
    assert status == 400
    assert answer["problem"]["code"] == "INVALID_VALUE"
    assert words in answer["problem"]["message"]
    assert written == PLAN


@pytest.mark.parametrize(
    "request_",
    [
        {"key": "description", "value": "x"},
        {"key": "name"},
        {"key": "name", "value": 3},
        {"key": "name", "value": "x", "origin": {"kind": "owner"}},
        {"key": "name", "value": "x", "fingerprint": "XYZ"},
    ],
)
def test_requests_off_the_schema_are_invalid(request_: dict[str, Any]) -> None:
    status, answer, _ = run(request_)
    assert (status, answer["problem"]["code"]) == (400, "INVALID_REQUEST")


def test_the_project_fingerprint_is_checked() -> None:
    fp = project_fingerprint(PLAN)
    assert fp is not None
    assert run({"key": "currency", "value": "GBP", "fingerprint": fp})[0] == 200
    status, answer, written = run(
        {"key": "currency", "value": "GBP", "fingerprint": "0123456789ab"}
    )
    assert status == 409
    assert answer["conflict"] == {
        "item": {"kind": "settings", "id": "RENO"},
        "yours": "GBP",
        "theirs": "USD",
    }
    assert written == PLAN


def test_the_project_fingerprint_ignores_the_rest_of_plan_yaml() -> None:
    other = PLAN.replace("hours_per_day: 8", "hours_per_day: 7")
    assert project_fingerprint(other) == project_fingerprint(PLAN)
    other = PLAN.replace("currency: USD", "currency: GBP")
    assert project_fingerprint(other) != project_fingerprint(PLAN)


def test_a_project_on_one_line_is_not_changed() -> None:
    plan = 'format: "0.2"\nproject: {id: X, name: X, start: 2027-03-01}\n'
    status, answer, _ = run({"key": "currency", "value": "GBP"}, plan)
    assert (status, answer["problem"]["code"]) == (400, "NOT_ALLOWED")


def test_an_unreadable_plan_is_refused() -> None:
    status, answer, _ = run({"key": "currency", "value": "GBP"}, "project: [\n")
    assert (status, answer["problem"]["code"]) == (400, "FILE_NOT_READABLE")


def test_to_311_each_setting_then_a_reset(tmp_path: Path) -> None:
    plan = PLAN
    for key, value in [
        ("name", "Flat renovation"),
        ("start", "2027-04-06"),
        ("currency", "GBP"),
        ("cost_report_unit", "person_hours"),
        ("currency", None),
    ]:
        status, _, plan = run({"key": key, "value": value}, plan)
        assert status == 200
    changed = sorted(diff("plan.yaml", plan))
    assert changed == sorted(
        [
            "-  name: House renovation",
            "-  start: 2027-03-01",
            "-  currency: USD",
            "-  cost_report_unit: person_days",
            "+  name: Flat renovation",
            "+  start: 2027-04-06",
            "+  cost_report_unit: person_hours",
        ]
    )
    loaded = load(tmp_path, {"plan.yaml": plan})
    assert loaded.project.start == dt.date(2027, 4, 6)
    assert loaded.project.currency == "USD"
    assert not loaded.problems
    assert load_folder(tmp_path).project.start == dt.date(2027, 4, 6)
