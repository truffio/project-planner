"""Calendar and people edits (project_planner.edits.plan_settings): Working calendar and Resources.

Each test applies one request to a small ``plan.yaml`` and checks the exact text written: only
the lines concerned change, values are checked as the loader checks them, nothing is invented.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.plan_settings import (
    apply_plan_edit,
    calendar_fingerprint,
    person_fingerprints,
)
from project_planner.planfiles import load_folder

from .conftest import ANSWER_SCHEMA

pytestmark = pytest.mark.unit

PLAN = """\
format: "0.2"

project:
  id: DEMO
  name: Demo
  start: 2027-03-01

calendar:
  hours_per_day: 8
  # four-day week agreed with the client
  working_weekdays: [Mon, Tue, Wed, Thu]
  holidays:
    - {date: 2027-04-05, name: Easter Monday}

people:
  - id: P-ANA
    name: Ana
    role: Electrician
    hourly_rate: 55
    provenance:
      hourly_rate: {kind: source, ref: "brief.md §6", quote: "55 an hour"}
      item: {kind: source, ref: "brief.md §2"}
  - {id: P-BEN, name: Ben, hourly_rate: 50, provenance: {hourly_rate: {kind: proposed, by: x}}}
"""

NO_CALENDAR = """\
format: "0.2"

project:
  id: DEMO
  name: Demo
  start: 2027-03-01

people:
  - id: P-ANA
    name: Ana
"""


def run(text: str, request: dict[str, Any], **kw: Any) -> tuple[int, dict[str, Any], str]:
    result = apply_plan_edit({"plan.yaml": text}, request, **kw)
    ANSWER_SCHEMA.validate(result.answer)
    written = dict(result.writes).get("plan.yaml", text)
    return result.status, result.answer, written


def cal(text: str = PLAN) -> str | None:
    return calendar_fingerprint(text)


def person(pid: str, text: str = PLAN) -> str:
    return person_fingerprints(text)[pid]


def changed(before: str, after: str) -> tuple[list[str], list[str]]:
    """(lines removed, lines added), ignoring order of unchanged lines."""
    a, b = before.splitlines(), after.splitlines()
    return [x for x in a if x not in b], [x for x in b if x not in a]


# --------------------------------------------------------------------------- calendar


def test_set_a_setting_changes_its_line_only() -> None:
    status, answer, out = run(
        PLAN, {"op": "set_calendar", "key": "hours_per_day", "value": "7.5", "fingerprint": cal()}
    )
    assert (status, answer) == (200, {"ok": True, "fingerprint": cal(out)})
    assert changed(PLAN, out) == (["  hours_per_day: 8"], ["  hours_per_day: 7.5"])


def test_a_missing_setting_is_added_at_the_end_of_the_calendar() -> None:
    _, _, out = run(
        PLAN, {"op": "set_calendar", "key": "workday_start", "value": "07:30", "fingerprint": cal()}
    )
    assert '    - {date: 2027-04-05, name: Easter Monday}\n  workday_start: "07:30"\n' in out


def test_weekdays_are_normalised_and_written_as_a_list() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_calendar",
            "key": "working_weekdays",
            "value": "friday mon, TUE",
            "fingerprint": cal(),
        },
    )
    assert "  working_weekdays: [Mon, Tue, Fri]\n" in out
    assert "  # four-day week agreed with the client\n" in out


def test_clearing_a_setting_removes_its_key_and_the_default_applies(tmp_path: Path) -> None:
    _, _, out = run(
        PLAN, {"op": "set_calendar", "key": "hours_per_day", "value": None, "fingerprint": cal()}
    )
    assert "hours_per_day" not in out
    (tmp_path / "plan.yaml").write_text(out, encoding="utf-8")
    assert "calendar.hours_per_day" in load_folder(tmp_path).defaults_used


def test_the_calendar_is_created_after_the_project_when_absent() -> None:
    status, _, out = run(
        NO_CALENDAR,
        {"op": "set_calendar", "key": "hours_per_day", "value": "7", "fingerprint": None},
    )
    assert status == 200
    assert "  start: 2027-03-01\n\ncalendar:\n  hours_per_day: 7\n\npeople:\n" in out


@pytest.mark.parametrize(
    ("key", "value", "words"),
    [
        ("hours_per_day", "0", "more than 0"),
        ("hours_per_day", "7.333", "whole minutes"),
        ("hours_per_day", "17", "midnight"),
        ("working_days_per_year", "400", "1 to 366"),
        ("working_weekdays", "Mon, Funday", "not a day"),
        ("working_weekdays", " , ", "At least one"),
        ("workday_start", "8h", "HH:MM"),
        ("workday_start", "20:00", "midnight"),
    ],
)
def test_bad_values_are_refused_and_nothing_is_written(key: str, value: str, words: str) -> None:
    status, answer, out = run(
        PLAN, {"op": "set_calendar", "key": key, "value": value, "fingerprint": cal()}
    )
    assert status == 400
    assert answer["problem"]["code"] == "INVALID_VALUE"
    assert words in answer["problem"]["message"]
    assert out == PLAN


def test_a_stale_calendar_is_a_conflict() -> None:
    status, answer, out = run(
        PLAN,
        {"op": "set_calendar", "key": "hours_per_day", "value": "7", "fingerprint": "0" * 12},
    )
    assert status == 409
    assert answer["conflict"]["item"] == {"kind": "calendar"}
    assert out == PLAN


def test_a_calendar_on_one_line_is_not_edited() -> None:
    text = PLAN.replace(
        "calendar:\n  hours_per_day: 8\n  # four-day week agreed with the client\n"
        "  working_weekdays: [Mon, Tue, Wed, Thu]\n  holidays:\n"
        "    - {date: 2027-04-05, name: Easter Monday}\n",
        "calendar: {hours_per_day: 8}\n",
    )
    status, answer, _ = run(
        text,
        {"op": "set_calendar", "key": "hours_per_day", "value": "7", "fingerprint": cal(text)},
    )
    assert (status, answer["problem"]["code"]) == (400, "NOT_ALLOWED")


def test_holidays_are_replaced_sorted_one_per_line() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_calendar_days",
            "key": "holidays",
            "days": [
                {"date": "2027-05-01", "name": "Labour Day: closed"},
                {"date": "2027-04-05", "name": "Easter Monday"},
            ],
            "fingerprint": cal(),
        },
    )
    assert (
        "  holidays:\n    - {date: 2027-04-05, name: Easter Monday}\n"
        '    - {date: 2027-05-01, name: "Labour Day: closed"}\n'
    ) in out


def test_exceptions_are_added_and_cannot_fall_on_a_holiday() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_calendar_days",
            "key": "exceptions",
            "days": [{"date": "2027-04-10", "kind": "working", "name": "Saturday shift"}],
            "fingerprint": cal(),
        },
    )
    assert "  exceptions:\n    - {date: 2027-04-10, kind: working, name: Saturday shift}\n" in out
    status, answer, _ = run(
        PLAN,
        {
            "op": "set_calendar_days",
            "key": "exceptions",
            "days": [{"date": "2027-04-05", "kind": "nonworking"}],
            "fingerprint": cal(),
        },
    )
    assert status == 400 and "holiday" in answer["problem"]["message"]


def test_an_empty_list_removes_the_key() -> None:
    _, _, out = run(
        PLAN,
        {"op": "set_calendar_days", "key": "holidays", "days": [], "fingerprint": cal()},
    )
    assert "holidays" not in out and "Easter" not in out


@pytest.mark.parametrize(
    "days",
    [
        [{"date": "2027-02-30", "name": "x"}],
        [{"date": "2027-05-01"}, {"date": "2027-05-01"}],
    ],
)
def test_bad_or_repeated_dates_are_refused(days: list[dict[str, str]]) -> None:
    status, answer, _ = run(
        PLAN, {"op": "set_calendar_days", "key": "holidays", "days": days, "fingerprint": cal()}
    )
    assert (status, answer["problem"]["code"]) == (400, "INVALID_VALUE")


# --------------------------------------------------------------------------- people


def test_a_new_rate_replaces_the_line_and_drops_only_its_provenance() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": person("P-ANA"),
            "field": "hourly_rate",
            "value": "58",
        },
    )
    removed, added = changed(PLAN, out)
    assert added == ["    hourly_rate: 58"]
    assert removed == [
        "    hourly_rate: 55",
        '      hourly_rate: {kind: source, ref: "brief.md §6", quote: "55 an hour"}',
    ]
    assert "      item: {kind: source" in out
    assert "confirmed" not in out


def test_a_person_on_one_line_stays_on_one_line() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-BEN",
            "fingerprint": person("P-BEN"),
            "field": "role",
            "value": "Plumber: senior",
        },
    )
    expected = (
        "  - {id: P-BEN, name: Ben, hourly_rate: 50, "
        'provenance: {hourly_rate: {kind: proposed, by: x}}, role: "Plumber: senior"}\n'
    )
    assert expected in out
    _, _, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-BEN",
            "fingerprint": person("P-BEN"),
            "field": "hourly_rate",
            "value": None,
        },
    )
    assert "  - {id: P-BEN, name: Ben}\n" in out


def test_a_missing_field_is_added_and_a_field_can_be_cleared() -> None:
    _, _, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": person("P-ANA"),
            "field": "description",
            "value": "Certified for\nthree-phase work",
        },
    )
    assert "    description: |-\n      Certified for\n      three-phase work\n" in out
    _, _, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": person("P-ANA"),
            "field": "role",
            "value": None,
        },
    )
    assert "Electrician" not in out


@pytest.mark.parametrize(("field", "value"), [("name", ""), ("name", None), ("hourly_rate", "-1")])
def test_bad_person_values_are_refused(field: str, value: str | None) -> None:
    status, answer, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": person("P-ANA"),
            "field": field,
            "value": value,
        },
    )
    assert (status, answer["problem"]["code"], out) == (400, "INVALID_VALUE", PLAN)


def test_a_changed_or_removed_person_is_a_conflict() -> None:
    request = {
        "op": "set_person",
        "id": "P-ANA",
        "fingerprint": "0" * 12,
        "field": "role",
        "value": "Lead",
    }
    status, answer, _ = run(PLAN, request)
    assert status == 409
    assert answer["conflict"] == {
        "item": {"kind": "person", "id": "P-ANA"},
        "yours": "Lead",
        "theirs": "Electrician",
    }
    status, answer, _ = run(PLAN, {**request, "id": "P-ZOE"})
    assert status == 409 and answer["conflict"]["theirs"] is None


def test_add_person_forms_a_unique_id_from_the_name() -> None:
    status, answer, out = run(
        PLAN,
        {"op": "add_person", "name": "Ana-Lucía Pérez", "role": "Painter", "hourly_rate": "40.50"},
        used_ids=frozenset({"T-1"}),
    )
    assert (status, answer) == (
        200,
        {"ok": True, "created_id": "P-ANA-2", "fingerprint": person("P-ANA-2", out)},
    )
    assert out.endswith(
        "  - id: P-ANA-2\n    name: Ana-Lucía Pérez\n    role: Painter\n    hourly_rate: 40.5\n"
    )


def test_add_person_creates_the_list_when_the_plan_has_none() -> None:
    text = NO_CALENDAR.split("people:")[0].rstrip("\n") + "\n"
    _, answer, out = run(text, {"op": "add_person", "name": "Zoé"})
    assert answer["created_id"] == "P-ZOE"
    assert out.endswith("  start: 2027-03-01\n\npeople:\n  - id: P-ZOE\n    name: Zoé\n")


def test_add_person_follows_one_line_entries() -> None:
    text = 'format: "0.2"\npeople:\n  - {id: P-A, name: A}\n'
    _, _, out = run(text, {"op": "add_person", "name": "Bo", "hourly_rate": "30"})
    assert out.endswith("  - {id: P-A, name: A}\n  - {id: P-BO, name: Bo, hourly_rate: 30}\n")


def test_people_in_another_file_are_edited_there(tmp_path: Path) -> None:
    team = "people:\n  - id: P-CY\n    name: Cy\n"
    result = apply_plan_edit(
        {"plan.yaml": NO_CALENDAR.split("people:")[0], "team.yaml": team},
        {
            "op": "set_person",
            "id": "P-CY",
            "fingerprint": person_fingerprints(team, "team.yaml")["P-CY"],
            "field": "hourly_rate",
            "value": "35",
        },
    )
    assert result.status == 200
    assert dict(result.writes) == {"team.yaml": team + "    hourly_rate: 35\n"}


def test_delete_person_is_refused_while_named_by_work() -> None:
    status, answer, out = run(
        PLAN,
        {"op": "delete_person", "id": "P-ANA", "fingerprint": person("P-ANA")},
        references={"P-ANA": ["T-WIRE", "track A of S1"]},
    )
    assert (status, answer["problem"]["code"], out) == (400, "NOT_ALLOWED", PLAN)
    assert "T-WIRE, track A of S1" in answer["problem"]["message"]


def test_delete_person_removes_the_entry() -> None:
    _, _, out = run(PLAN, {"op": "delete_person", "id": "P-ANA", "fingerprint": person("P-ANA")})
    assert "P-ANA" not in out and "Electrician" not in out and "P-BEN" in out
    gone = {"op": "delete_person", "id": "P-ANA", "fingerprint": "0" * 12}
    status, answer, again = run(out, gone)
    assert (status, answer, again) == (200, {"ok": True}, out)


def test_the_example_requests_answer_as_the_contract_says(tmp_path: Path) -> None:
    examples = Path(__file__).resolve().parents[2] / "contract" / "examples"
    requests = json.loads((examples / "plan-edit-requests.json").read_text(encoding="utf-8"))
    for request in requests.values():
        body = {k: v for k, v in request.items() if k != "token"}
        for text in (PLAN, NO_CALENDAR, "people: [", ""):
            ANSWER_SCHEMA.validate(apply_plan_edit({"plan.yaml": text}, body).answer)


def test_the_answer_carries_the_new_fingerprint_for_the_next_edit() -> None:
    _, answer, out = run(
        PLAN,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": person("P-ANA"),
            "field": "role",
            "value": "Lead",
        },
    )
    assert answer["fingerprint"] == person("P-ANA", out) != person("P-ANA")
    status, _, _ = run(
        out,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": answer["fingerprint"],
            "field": "hourly_rate",
            "value": "60",
        },
    )
    assert status == 200
    _, answer, out = run(
        NO_CALENDAR,
        {"op": "set_calendar", "key": "hours_per_day", "value": None, "fingerprint": None},
    )
    assert answer == {"ok": True, "fingerprint": None}
