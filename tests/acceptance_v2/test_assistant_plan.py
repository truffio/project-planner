"""People, sprints, calendar, settings and plans by talking: TO #305-#313 (M17, #339)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .helpers import check, copy_fixture
from .mcp_client import OWNER, Assistant, proposed

# ============================================================================ people


def rate(person: str, value: str | None, origin: dict[str, Any] = OWNER) -> dict[str, Any]:
    return {"op": "set_person", "id": person, "field": "hourly_rate", "value": value,
            "origin": origin}  # fmt: skip


def test_to305_people_and_rates_are_managed(assistant: Assistant) -> None:
    """TO #305: "Marie, electrician, $65/h"; Ben's rate changed, cleared and proposed."""
    answer = assistant.change(
        "change_people",
        {"op": "add_person", "name": "Marie", "role": "Electrician", "hourly_rate": "65",
         "origin": OWNER},
    )  # fmt: skip
    assert [c["id"] for c in answer["created"]] == ["P-MARIE"]
    marie = assistant.item("P-MARIE")["values"]
    assert (marie["role"]["value"], marie["hourly_rate"]["value"]) == ("Electrician", "65")

    def ben() -> tuple[str, str]:
        value = assistant.item("P-BEN")["values"]["hourly_rate"]
        return value["value"], value["origin"]["kind"]

    # Ben works 9 days of 8 hours, at 50: 3,600 of the plan's 20,280.
    assert assistant.results()["cost"] == "20280"
    assistant.change("change_people", rate("P-BEN", "60"))
    assert ben() == ("60", "owner")
    assert assistant.results()["cost"] == "21000"

    assistant.change("change_people", {k: v for k, v in rate("P-BEN", None).items()
                                       if k != "origin"})  # fmt: skip
    assert assistant.item("P-BEN")["values"]["hourly_rate"]["value"] is None
    assert "hourly_rate" not in assistant.person("P-BEN")
    plan = assistant.results()
    assert plan["cost_complete"] is False and plan["cost"] == "16680"  # without Ben's
    assert "P-BEN" in {g["id"] for g in plan["gaps"]}

    assistant.change("change_people", rate("P-BEN", "55", proposed("typical local rate")))
    assert ben() == ("55", "proposed")
    plan = assistant.results()
    assert plan["cost_complete"] is True and plan["cost"] == "20640"
    assert check(assistant.folder) == []


def test_to306_a_person_on_tasks_is_removed_only_when_confirmed(assistant: Assistant) -> None:
    """TO #306: the first call names Ben's tasks; confirmed, he is off them and out."""
    delete = {"op": "delete_person", "id": "P-BEN"}
    asked = assistant.asks("change_people", delete)
    assert asked["item"] == {"id": "P-BEN", "name": "Ben"}
    assert {(d["id"], d["name"]) for d in asked["dependents"]} == {
        ("T-PLUMB", "Bathroom plumbing"),
        ("T-TILES", "Bathroom tiling"),
    }
    assistant.change("change_people", {**delete, "confirmed": True})
    assert "P-BEN" not in {p["id"] for p in assistant.snapshot()["people"]}
    assert assistant.item("T-PLUMB")["people"] == assistant.item("T-TILES")["people"] == []
    assert check(assistant.folder) == []


# ============================================================================ sprints


def test_to307_sprints_are_set_up(assistant: Assistant) -> None:
    """TO #307: a two-week series after the design, two tracks, a backlog, one item placed."""

    def feature(name: str, estimate: str, track: str, label: str) -> dict[str, Any]:
        return {"op": "add_backlog_item", "name": name, "estimate": estimate, "track": track,
                "label": label, "origin": OWNER}  # fmt: skip

    answer = assistant.change(
        "change_sprints",
        {"op": "add_series", "name": "Development", "sprint_length": "2w", "parent": "G-IT",
         "focus_factor": "0.8", "label": "dev", "origin": OWNER},
        {"op": "add_track", "series": "@dev", "name": "Network", "label": "net",
         "members": [{"person": "P-ANA"}], "origin": OWNER},
        {"op": "add_track", "series": "@dev", "name": "Devices", "label": "devices",
         "members": [{"person": "P-BEN", "percent": 50}], "origin": OWNER},
        feature("Plan the network", "6pd", "@net", "plan"),
        feature("Pull the cables", "4pd", "@net", "pull"),
        feature("Install the router", "3pd", "@devices", "router"),
    )  # fmt: skip
    ids = {c["label"]: c["id"] for c in answer["created"]}
    assistant.change(
        "set_dependencies",
        {"op": "add_dependency", "predecessor": "T-DESIGN", "successor": ids["dev"],
         "origin": OWNER},
    )  # fmt: skip
    net = ids["net"]

    def series() -> dict[str, Any]:
        found: dict[str, Any] = next(
            s for s in assistant.snapshot()["sprints"]["series"] if s["id"] == ids["dev"]
        )
        return found

    labels = [s["label"] for s in series()["sprints"] if s["track"] == net]
    third = f"{labels[0].rstrip('0123456789')}3"
    assistant.change("change_sprints", {"op": "place_item", "item": ids["pull"], "sprint": third})

    # In the files
    written = next(s for s in assistant.data("sprints.yaml")["sprint_series"]
                   if s["id"] == ids["dev"])  # fmt: skip
    assert written["sprint_length"] == "2w"
    assert [t["name"] for t in written["tracks"]] == ["Network", "Devices"]
    assert written["placements"] == {third: [ids["pull"]]}
    estimates = {i["id"]: i["estimate"] for i in assistant.data("backlog.yaml")["backlog"]
                 if i["id"] in ids.values()}  # fmt: skip
    assert estimates == {ids["plan"]: "6pd", ids["pull"]: "4pd", ids["router"]: "3pd"}

    # In the snapshot: it starts after the design (Fri 03-05), Ana gives 80% of 10 days.
    shown = series()
    assert shown["start"] == "2027-03-08T08:00"
    sprints = {s["label"]: s for s in shown["sprints"]}
    assert sprints[labels[0]]["capacity"] == "8"
    assert sprints[labels[0]]["load"] == "6" and sprints[third]["load"] == "4"
    cards = {c["item"]: c["forecast"] for s in shown["sprints"] for c in s["cards"]}
    assert cards == {ids["plan"]: True, ids["pull"]: False, ids["router"]: True}
    assert check(assistant.folder) == []


def test_to308_an_overfilled_sprint_is_accepted_and_flagged(assistant: Assistant) -> None:
    """TO #308: sprint 2 holds 4 days; with 7 placed it is over capacity (B11)."""

    def second() -> dict[str, Any]:
        sprints = assistant.snapshot()["sprints"]["series"][0]["sprints"]
        found: dict[str, Any] = next(s for s in sprints if s["label"] == "C2")
        return found

    assert (second()["capacity"], second()["state"]) == ("4", "full")
    assistant.change(
        "change_sprints",
        {"op": "add_backlog_item", "name": "Build a wardrobe", "estimate": "3pd",
         "parent": "E-JOBS", "label": "wardrobe", "origin": OWNER},
        {"op": "place_item", "item": "F-SHELVES", "sprint": "C2"},
        {"op": "place_item", "item": "F-SKIRTING", "sprint": "C2"},
        {"op": "place_item", "item": "@wardrobe", "sprint": "C2"},
    )  # fmt: skip
    over = second()
    assert (over["load"], over["room"], over["state"]) == ("7", "-3", "over")


# ============================================================================ calendar, settings


def view_message(assistant: Assistant, **request: Any) -> str:
    """What the viewer is told when its own edit of the same thing is refused."""
    answer = assistant.viewer_edit(**request)
    assert answer.status_code == 400, answer.text
    return str(answer.json()["problem"]["message"])


def test_to309_the_calendar_is_changed_and_reset(assistant: Assistant) -> None:
    """TO #309: Sunday to Thursday, three holidays added, hours per day back to the default."""
    assert assistant.results("T-DESIGN")["finish"] == "2027-03-05T16:00"  # Wed, Thu, Fri
    holidays = assistant.call("plan_overview")["project"]["calendar"]["holidays"]
    christmas = [{"date": f"2027-12-{d}", "name": "Christmas"} for d in (24, 25, 26)]
    assistant.change("change_calendar",
                     {"op": "set_calendar", "key": "hours_per_day", "value": "7"})  # fmt: skip
    assistant.change(
        "change_calendar",
        {"op": "set_calendar", "key": "working_weekdays", "value": "Sun-Thu"},
        {"op": "set_calendar_days", "key": "holidays", "days": [*holidays, *christmas]},
        {"op": "set_calendar", "key": "hours_per_day", "value": None},
    )
    calendar = assistant.data("plan.yaml")["calendar"]
    assert set(calendar["working_weekdays"]) == {"Sun", "Mon", "Tue", "Wed", "Thu"}
    assert [h["date"] for h in calendar["holidays"]] == [
        dt.date(2027, 4, 5), *(dt.date(2027, 12, d) for d in (24, 25, 26)),
    ]  # fmt: skip
    assert "hours_per_day" not in calendar
    told = assistant.call("plan_overview")["project"]["calendar"]
    assert told["hours_per_day"] == "8"
    assert assistant.results("T-DESIGN")["finish"] == "2027-03-07T16:00"  # Wed, Thu, Sun
    # No task starts on a Friday any more.
    starts = [r["results"]["start"] for r in assistant.snapshot()["rows"] if r["kind"] == "task"]
    assert all(dt.datetime.fromisoformat(s).strftime("%a") != "Fri" for s in starts)
    assert check(assistant.folder) == []


def test_to310_calendar_changes_get_the_checks_of_the_view(assistant: Assistant) -> None:
    """TO #310: refused with the very words the Working calendar view gets."""
    cases: list[dict[str, Any]] = [
        {"op": "set_calendar", "key": "hours_per_day", "value": "7.33"},
        {"op": "set_calendar", "key": "workday_start", "value": "18:00"},  # ends at 02:00
        {"op": "set_calendar_days", "key": "exceptions",
         "days": [{"date": "2027-04-05", "kind": "working", "name": "On Easter Monday"}]},
    ]  # fmt: skip
    fingerprint = assistant.snapshot()["project"]["calendar_fingerprint"]
    for case in cases:
        refused = assistant.refusal("change_calendar", case)
        assert view_message(assistant, **case, fingerprint=fingerprint) in refused["reason"]


def setting(key: str, value: str | None) -> dict[str, Any]:
    return {"op": "set_setting", "key": key, "value": value}


def test_to311_plan_settings_are_changed_and_reset(assistant: Assistant) -> None:
    """TO #311: name, start, currency and cost report unit read back; one goes back to default."""
    wanted = {"name": "Villa renovation", "start": "2027-03-08", "currency": "GBP",
              "cost_report_unit": "person_hours"}  # fmt: skip
    end = assistant.finish()
    assistant.change("change_settings", *(setting(k, v) for k, v in wanted.items()))
    project = assistant.call("plan_overview")["project"]
    assert {k: project[k] for k in wanted} == wanted
    assert project["schedule_start"] == "2027-03-08T08:00"
    assert project["finish"] == assistant.finish() > end
    assert assistant.results()["currency"] == "GBP"

    assistant.change("change_settings", setting("cost_report_unit", None))
    assert "cost_report_unit" not in assistant.data("plan.yaml")["project"]
    shown = assistant.snapshot()["project"]["settings"]["cost_report_unit"]
    assert shown["default"] is True
    assert assistant.call("plan_overview")["project"]["cost_report_unit"] == shown["value"]
    assert check(assistant.folder) == []


def test_to312_an_invalid_setting_is_refused_with_the_reason(assistant: Assistant) -> None:
    """TO #312: a date that does not exist and an unknown unit."""
    for key, value in (("start", "2027-02-30"), ("cost_report_unit", "furlongs")):
        refused = assistant.refusal("change_settings", setting(key, value))
        assert refused["code"] == "INVALID_VALUE" and value in refused["reason"], refused


# ============================================================================ plans


def test_to313_plans_are_created_listed_and_opened(
    tmp_path: Path, assistant: Assistant, assistant_on: Callable[[Path], Assistant]
) -> None:
    """TO #313: a new plan is the one File > New project writes; the plan opened is current."""
    first = assistant.folder
    second = tmp_path / "Office move"
    new = {"name": "Office move", "start": "2027-03-01"}
    made = assistant.call("plans", action="create", folder=str(second), **new)
    assert made["ok"] is True, made
    assert assistant.folder == second.resolve()
    assert assistant.call("plan_overview")["project"]["name"] == "Office move"

    # The same through the viewer, on another service.
    viewer = assistant_on(copy_fixture("assistant", tmp_path, as_name="other"))
    (tmp_path / "by_hand").mkdir()
    by_hand = tmp_path / "by_hand" / "Office move"
    saved = viewer.viewer_post("/api/project/new", folder=str(by_hand), **new)
    assert saved.status_code == 200, saved.text
    for name in ("plan.yaml", "AGENTS.md"):
        assert (second / name).read_bytes() == (by_hand / name).read_bytes(), name

    listed = assistant.call("plans", action="list")["plans"]
    assert {"Office move", "House renovation"} <= {p["name"] for p in listed}
    assert {str(first), str(second.resolve())} <= {p["folder"] for p in listed}

    assert assistant.call("plans", action="open", folder=str(first))["ok"] is True
    assert assistant.folder == first
    assert assistant.call("plan_overview")["project"]["name"] == "House renovation"
