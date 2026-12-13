"""Two-step deletion (M07, #329, D65): dependents, NEEDS_CONFIRMATION, references and retired IDs.

The plan is the ``assistant`` fixture (its README is the oracle: "Deleting").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from project_planner.edits import PlanFiles, apply_change
from project_planner.edits.dependents import (
    CannotRemove,
    backlog_item_dependents,
    person_dependents,
    remove_references,
    retire,
    series_dependents,
    track_dependents,
    wbs_item_dependents,
)
from project_planner.edits.plan_settings import person_fingerprints
from project_planner.planfiles.loader import plan_file_paths

from .conftest import ANSWER_SCHEMA

ASSISTANT = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "assistant"


def fixture_files() -> PlanFiles:
    return PlanFiles(
        {
            n: (ASSISTANT / n).read_bytes().decode("utf-8").replace("\r\n", "\n")
            for n in plan_file_paths(ASSISTANT)
        }
    )


@pytest.fixture(scope="module")
def files() -> PlanFiles:
    return fixture_files()


def deps(found: Any) -> list[tuple[str, str]]:
    assert found is not None
    return [(d["id"], d["how"]) for d in found.dependents]


# ------------------------------------------------------------------ each kind of dependency


def test_a_group_has_the_items_under_it(files: PlanFiles) -> None:
    found = wbs_item_dependents(files, {"id": "G-IT"})
    assert found is not None and found.item == {"id": "G-IT", "name": "IT and home network"}
    assert deps(found) == [
        ("T-CABLING", "under G-IT, deleted with it"),
        ("T-WIFI", "under G-IT, deleted with it"),
    ]


def test_a_task_has_the_items_that_start_after_it(files: PlanFiles) -> None:
    assert deps(wbs_item_dependents(files, {"id": "T-TILES"})) == [
        ("T-CLEAN", "starts after T-TILES")
    ]


def test_dependency_types_are_said_in_words(files: PlanFiles) -> None:
    # T-PLUMB starts with T-DEMO (SS +1d); T-REWIRE after it (FS); the series S-JOBS after it
    found = deps(wbs_item_dependents(files, {"id": "T-DEMO"}))
    assert ("T-PLUMB", "starts when T-DEMO starts") in found
    assert ("T-REWIRE", "starts after T-DEMO") in found
    assert ("S-JOBS", "starts after T-DEMO") in found


def test_a_group_counts_its_series_and_what_names_its_items(files: PlanFiles) -> None:
    found = deps(wbs_item_dependents(files, {"id": "G-WORKS"}))
    under = [i for i, how in found if how == "under G-WORKS, deleted with it"]
    assert under == ["T-DEMO", "T-REWIRE", "T-PLUMB", "T-PLASTER", "S-JOBS"]
    assert ("T-PAINT", "starts after T-PLASTER") in found
    assert ("T-TILES", "starts after T-PLUMB") in found
    assert ("D-ELEC-CERT", "produced by T-REWIRE") in found
    assert ("C", "under G-WORKS, deleted with it") not in found  # a track goes with its series
    assert not any(i in ("T-DEMO", "T-REWIRE") and "starts" in how for i, how in found)


def test_a_milestone_has_deliverables_delivered_at_it(files: PlanFiles) -> None:
    found = deps(wbs_item_dependents(files, {"id": "M-PERMIT"}))
    assert found == [("T-DEMO", "starts after M-PERMIT"), ("D-PERMIT", "delivered at M-PERMIT")]


def test_a_person_has_their_tasks_and_tracks(files: PlanFiles) -> None:
    found = person_dependents(files, {"id": "P-CARA"})
    assert found is not None and found.item == {"id": "P-CARA", "name": "Cara"}
    assert deps(found) == [
        ("T-DEMO", "assigned 100%"),
        ("T-PAINT", "assigned 50%"),
        ("T-CLEAN", "assigned 100%"),
        ("C", "member of track C"),
    ]


def test_a_series_has_its_placements(files: PlanFiles) -> None:
    assert deps(series_dependents(files, {"id": "S-JOBS"})) == [
        ("F-DOORS", "placed in sprint C1"),
        ("E-JOBS", "forecast in track C"),
    ]


def test_a_track_has_its_placements_and_items_forecast_in_it(files: PlanFiles) -> None:
    assert deps(track_dependents(files, {"id": "C"})) == [
        ("F-DOORS", "placed in sprint C1"),
        ("E-JOBS", "forecast in track C"),
    ]


def test_a_backlog_item_has_its_sub_items_and_placements(files: PlanFiles) -> None:
    assert deps(backlog_item_dependents(files, {"id": "F-DOORS"})) == [
        ("C1", "F-DOORS placed in sprint C1")
    ]
    found = deps(backlog_item_dependents(files, {"id": "E-JOBS"}))
    assert found[:3] == [
        ("F-DOORS", "under E-JOBS, deleted with it"),
        ("F-SHELVES", "under E-JOBS, deleted with it"),
        ("F-SKIRTING", "under E-JOBS, deleted with it"),
    ]
    assert found[3:] == [("C1", "F-DOORS placed in sprint C1")]


@pytest.mark.parametrize(
    ("lookup", "item_id"),
    [
        (wbs_item_dependents, "T-WIFI"),
        (backlog_item_dependents, "F-SHELVES"),
    ],
)
def test_a_free_item_has_none(files: PlanFiles, lookup: Any, item_id: str) -> None:
    found = lookup(files, {"id": item_id})
    assert found is not None and found.dependents == []


def test_a_new_person_has_none_and_an_unknown_item_gives_nothing(files: PlanFiles) -> None:
    result = apply_change(files, {"op": "add_person", "name": "Zoe"})
    found = person_dependents(result.files, {"id": "P-ZOE"})
    assert found is not None and found.dependents == []
    for lookup in (wbs_item_dependents, person_dependents, series_dependents, track_dependents):
        assert lookup(files, {"id": "NOPE"}) is None
    assert wbs_item_dependents(files, {"id": "S-JOBS"}) is None  # a series is not a WBS item


# ------------------------------------------------------------------ delete_person, two steps


def ben(files: PlanFiles, **extra: Any) -> dict[str, Any]:
    plan = files.text("plan.yaml") or ""
    return {
        "op": "delete_person",
        "id": "P-BEN",
        "fingerprint": person_fingerprints(plan)["P-BEN"],
        **extra,
    }


def test_delete_person_on_tasks_needs_confirmation_and_writes_nothing(files: PlanFiles) -> None:
    for extra in ({}, {"confirmed": False}):
        result = apply_change(files, ben(files, **extra))
        ANSWER_SCHEMA.validate(result.answer)
        assert result.status == 400 and result.writes == () and result.files is files
        problem = result.answer["problem"]
        assert problem["code"] == "NEEDS_CONFIRMATION"
        assert problem["item"] == {"id": "P-BEN", "name": "Ben"}
        assert problem["dependents"] == [
            {"id": "T-PLUMB", "name": "Bathroom plumbing", "how": "assigned 100%"},
            {"id": "T-TILES", "name": "Bathroom tiling", "how": "assigned 100%"},
        ]
        assert "T-PLUMB" in problem["message"] and "confirmed: true" in problem["message"]


def test_confirmed_delete_person_removes_assignments_and_retires_the_id(files: PlanFiles) -> None:
    result = apply_change(files, ben(files, confirmed=True))
    ANSWER_SCHEMA.validate(result.answer)
    assert result.status == 200, result.answer
    texts = dict(result.writes)
    # references first, then the file that loses the person (and retires the ID)
    assert [n for n, _ in result.writes] == [
        "wbs/20-works.yaml",
        "wbs/30-finishing.yaml",
        "plan.yaml",
    ]
    works, finishing, plan = (files.text(n) or "" for n in [n for n, _ in result.writes])
    assert texts["wbs/20-works.yaml"] == works.replace("    people: [P-BEN]\n", "", 1)
    assert texts["wbs/30-finishing.yaml"] == finishing.replace("    people: [P-BEN]\n", "", 1)
    entry = (
        "  - id: P-BEN\n    name: Ben\n    role: Plumber\n    hourly_rate: 50\n    provenance:\n"
        "      hourly_rate: {kind: owner, by: owner, date: 2026-12-01}\n"
    )
    assert texts["plan.yaml"] == plan.replace(entry, "", 1) + "\nretired_ids: [P-BEN]\n"
    after = result.files.plan()
    assert "P-BEN" not in after.people and after.retired_ids == ("P-BEN",)
    assert not [p for p in after.problems if p.severity == "error"]
    items = {(i["kind"], i["id"], i["change"]) for i in result.answer["items"]}
    assert {
        ("person", "P-BEN", "deleted"),
        ("task", "T-PLUMB", "changed"),
        ("task", "T-TILES", "changed"),
    } <= items


def test_a_track_member_is_removed_with_the_person(files: PlanFiles) -> None:
    plan = files.text("plan.yaml") or ""
    request = {
        "op": "delete_person",
        "id": "P-CARA",
        "fingerprint": person_fingerprints(plan)["P-CARA"],
        "confirmed": True,
    }
    result = apply_change(files, request)
    assert result.status == 200, result.answer
    texts = dict(result.writes)
    assert "members" not in texts["sprints.yaml"]
    assert texts["sprints.yaml"] == (files.text("sprints.yaml") or "").replace(
        "        members:\n          - {person: P-CARA, percent: 100}\n", "", 1
    )
    finishing = texts["wbs/30-finishing.yaml"]
    assert "      - {person: P-EVA, percent: 100}\n    after" in finishing  # T-PAINT keeps Eva
    for name, text in texts.items():
        if name != "plan.yaml":
            assert "P-CARA" not in (text or ""), name
    assert (texts["plan.yaml"] or "").endswith("\nretired_ids: [P-CARA]\n")


def test_a_retired_person_id_is_not_given_again(files: PlanFiles) -> None:
    result = apply_change(
        files,
        {"op": "batch", "ops": [ben(files, confirmed=True), {"op": "add_person", "name": "Ben"}]},
    )
    assert result.status == 200, result.answer
    assert result.answer["created"] == [{"index": 1, "id": "P-BEN-2"}]


def test_a_person_already_gone_answers_200(files: PlanFiles) -> None:
    done = apply_change(files, ben(files, confirmed=True)).files
    again = apply_change(done, {**ben(files), "fingerprint": "0" * 12})
    assert (again.status, again.writes) == (200, ())


def test_operations_with_nothing_depending_never_ask(files: PlanFiles) -> None:
    from project_planner.edits._records import Records
    from project_planner.edits._yaml import parse_doc

    records = Records(parse_doc("requirements.yaml", files.text("requirements.yaml") or ""))
    request = {
        "op": "delete_requirement",
        "id": "REQ-031",
        "fingerprint": records.by_id["REQ-031"].entry.fingerprint,
    }
    result = apply_change(files, request)
    assert result.status == 200, result.answer
    assert [n for n, _ in result.writes] == ["register.yaml", "requirements.yaml"]
    assert "plan.yaml" not in dict(result.writes)  # records retire in register.yaml


# ------------------------------------------------------------------ references, line by line


def removed(name: str, text: str, gone: dict[str, str]) -> str:
    return remove_references(PlanFiles({name: text}), gone).get(name, text) or ""


def test_flow_and_block_lists_lose_only_the_entry() -> None:
    text = (
        "id: T-X\nname: X\n"
        "after: [T-A, T-GONE, {item: T-B, lag: 1d}]  # keep me\n"
        "people:\n  - P-A\n  - {person: P-GONE, percent: 50, provenance: {kind: owner}}\n"
        "  # last\n  - {person: P-C}\n"
    )
    out = removed("wbs/10-x.yaml", text, {"T-GONE": "task", "P-GONE": "person"})
    assert out == (
        "id: T-X\nname: X\n"
        "after: [T-A, {item: T-B, lag: 1d}]  # keep me\n"
        "people:\n  - P-A\n  # last\n  - {person: P-C}\n"
    )


def test_a_list_left_empty_loses_its_key() -> None:
    text = (
        "id: G\nname: G\nitems:\n  - id: T-A\n    name: A\n    after:\n      - T-GONE\n"
        "    duration: 1d\n"
    )
    out = removed("wbs/10-x.yaml", text, {"T-GONE": "task"})
    assert out == "id: G\nname: G\nitems:\n  - id: T-A\n    name: A\n    duration: 1d\n"


def test_an_item_on_one_line_is_rewritten_on_its_line() -> None:
    text = "wbs:\n  - {id: T-A, name: A, after: [T-GONE], duration: 1d}\n  - {id: T-B, name: B}\n"
    out = removed("plan.yaml", text, {"T-GONE": "task"})
    assert out == "wbs:\n  - {id: T-A, name: A, duration: 1d}\n  - {id: T-B, name: B}\n"


def test_deliverables_placements_and_tracks_are_cleaned() -> None:
    plan = (
        "people:\n  - {id: P-GONE, name: Gone}\n"
        "deliverables:\n  - id: D\n    name: D\n    produced_by: [T-A, T-GONE]\n"
        "    milestone: T-GONE\n"
    )
    out = removed("plan.yaml", plan, {"T-GONE": "task", "P-GONE": "person"})
    # a top-level people entry is a person written, not a reference
    assert out == (
        "people:\n  - {id: P-GONE, name: Gone}\n"
        "deliverables:\n  - id: D\n    name: D\n    produced_by: [T-A]\n"
    )
    sprints = (
        "sprint_series:\n  - id: S\n    name: S\n    sprint_length: 1w\n    tracks:\n"
        "      - {id: A, name: A}\n    placements:\n      A1: [F-X, F-GONE]\n      B2: [F-Y]\n"
    )
    out = removed("sprints.yaml", sprints, {"F-GONE": "backlog_item", "B": "track"})
    assert out.endswith("    placements:\n      A1: [F-X]\n")
    backlog = "backlog:\n  - id: E\n    name: E\n    track: B\n    items: []\n"
    assert removed("backlog.yaml", backlog, {"B": "track"}) == (
        "backlog:\n  - id: E\n    name: E\n    items: []\n"
    )


def test_a_reference_that_starts_its_entry_cannot_be_removed() -> None:
    with pytest.raises(CannotRemove):
        removed(
            "wbs/10-x.yaml",
            "id: G\nname: G\nitems:\n  - after: [T-GONE]\n    id: T\n",
            {"T-GONE": "task"},
        )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("format: '0.2'\n", "format: '0.2'\n\nretired_ids: [T-A, G-B]\n"),
        (
            "format: '0.2'\nretired_ids: [X]  # old\n",
            "format: '0.2'\nretired_ids: [X, T-A, G-B]  # old\n",
        ),
        (
            "retired_ids:\n  - X\nformat: '0.2'\n",
            "retired_ids:\n  - X\n  - T-A\n  - G-B\nformat: '0.2'\n",
        ),
        ("format: '0.2'\nretired_ids: [T-A, G-B]\n", "format: '0.2'\nretired_ids: [T-A, G-B]\n"),
    ],
)
def test_retire_adds_each_id_once(before: str, after: str) -> None:
    assert retire(before, ["T-A", "G-B", "T-A"]) == after


def test_retire_refuses_a_retired_ids_that_is_not_a_list() -> None:
    with pytest.raises(CannotRemove):
        retire("retired_ids: T-A\n", ["X"])
