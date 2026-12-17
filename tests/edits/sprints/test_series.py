"""Sprint series and track operations: valid, refused, conflict (M05, #327).

The fixtures are ``sprints`` (series DEV, tracks A and B, 40 backlog items, T-INTEGRATION after
DEV) and ``assistant`` (series S-JOBS, track C). Every edit is also loaded back with the real
loader: it must give no problem the plan did not have.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.sprints import fingerprints

from .conftest import after, conflict, diff, fixture_texts, ok, problems_of, refused, run

pytestmark = pytest.mark.unit

Texts = dict[str, str | None]


@pytest.fixture
def sprints() -> Texts:
    return fixture_texts("sprints")


@pytest.fixture
def assistant() -> Texts:
    return fixture_texts("assistant")


# ----------------------------------------------------------------------------- add_series


def test_add_series_written_after_the_last_series_with_origin(
    sprints: Texts, tmp_path: Path
) -> None:
    result = ok(
        sprints,
        {
            "op": "add_series",
            "name": "Support sprints",
            "parent": "G-DEV",
            "sprint_length": "1w",
            "start": "2027-09-06",
            "focus_factor": 0.6,
            "label": "support",
            "origin": {"kind": "proposed", "note": "a weekly rhythm"},
        },
        author="assistant",
    )
    assert result.answer["created_id"] == "S-001"
    assert result.answer["created"] == [{"index": 0, "label": "support", "id": "S-001"}]
    assert [w[0] for w in result.writes] == ["sprints.yaml"]
    removed, added = diff(sprints["sprints.yaml"], (result.texts or {})["sprints.yaml"])
    assert removed == []
    assert added == [
        "  - id: S-001",
        "    name: Support sprints",
        "    parent: G-DEV",
        "    sprint_length: 1w",
        "    start: 2027-09-06",
        "    focus_factor: 0.6",
        "    provenance:",
        "      item: {kind: proposed, by: assistant, date: 2026-12-13, note: a weekly rhythm}",
    ]
    assert result.answer["items"][0]["kind"] == "sprint_series"
    # the plan says the new series has no sprints yet, and nothing else
    assert all("no tracks" in p for p in problems_of(result.texts or {}, tmp_path))


def test_add_series_origin_by_follows_the_author(sprints: Texts) -> None:
    request = {
        "op": "add_series",
        "name": "X",
        "sprint_length": "2w",
        "origin": {"kind": "proposed", "note": "n"},
    }
    viewer = (after(sprints, request)["sprints.yaml"]) or ""
    assert "by: owner" in viewer
    assistant = (after(sprints, request, author="assistant")["sprints.yaml"]) or ""
    assert "by: assistant" in assistant


def test_add_series_without_origin_has_no_provenance(sprints: Texts) -> None:
    new = after(sprints, {"op": "add_series", "name": "X", "sprint_length": "2 weeks"})
    assert (new["sprints.yaml"] or "").endswith(
        "  - id: S-001\n    name: X\n    sprint_length: 2 weeks\n"
    )


def test_add_series_creates_sprints_yaml(assistant: Texts) -> None:
    assistant["sprints.yaml"] = None
    result = ok(assistant, {"op": "add_series", "name": "Jobs", "sprint_length": "1w"})
    assert result.writes == (
        ("sprints.yaml", "sprint_series:\n  - id: S-001\n    name: Jobs\n    sprint_length: 1w\n"),
    )


def test_add_series_place_after_and_first(sprints: Texts) -> None:
    first = after(
        sprints, {"op": "add_series", "name": "First", "sprint_length": "1w", "place_after": None}
    )
    text = first["sprints.yaml"] or ""
    assert text.index("name: First") < text.index("id: DEV")
    second = after(
        sprints, {"op": "add_series", "name": "Second", "sprint_length": "1w", "place_after": "DEV"}
    )
    text = second["sprints.yaml"] or ""
    assert text.index("id: DEV") < text.index("name: Second")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"sprint_length": "2"}, "INVALID_VALUE"),
        ({"sprint_length": "1.5w"}, "INVALID_VALUE"),
        ({"sprint_length": "2d"}, "INVALID_VALUE"),
        ({"focus_factor": 1.5}, "INVALID_VALUE"),
        ({"focus_factor": "0"}, "INVALID_VALUE"),
        ({"focus_factor": "high"}, "INVALID_VALUE"),
        ({"start": "2027-02-30"}, "INVALID_VALUE"),
        ({"name": "   "}, "INVALID_VALUE"),
        ({"parent": "T-WORKSHOP"}, "NOT_ALLOWED"),
        ({"parent": "G-NOPE"}, "NOT_FOUND"),
        ({"place_after": "NOPE"}, "NOT_FOUND"),
    ],
)
def test_add_series_refused(sprints: Texts, change: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "add_series", "name": "X", "sprint_length": "2w", **change}, code)


@pytest.mark.parametrize(
    "origin", [{"kind": "confirmed"}, {"kind": "source"}, {"kind": "proposed"}]
)
def test_add_series_with_a_bad_origin_is_invalid(sprints: Texts, origin: dict[str, str]) -> None:
    request = {"op": "add_series", "name": "X", "sprint_length": "2w", "origin": origin}
    assert run(sprints, request, schema=False).answer["problem"]["code"] == "INVALID_REQUEST"


# ----------------------------------------------------------------------------- set_series


def test_set_series_changes_only_that_key(sprints: Texts, tmp_path: Path) -> None:
    request = {
        "op": "set_series",
        "id": "DEV",
        "field": "focus_factor",
        "value": "0.75",
        "origin": {"kind": "owner"},
    }
    new = after(sprints, request)
    removed, added = diff(sprints["sprints.yaml"], new["sprints.yaml"])
    assert removed == [
        "    focus_factor: 0.8",
        "      focus_factor: {kind: proposed, by: planner-agent, "
        'note: "meetings and support take a fifth"}',
    ]
    assert added == [
        "    focus_factor: 0.75",
        "      focus_factor: {kind: owner, by: owner, date: 2026-12-13}",
    ]
    assert problems_of(new, tmp_path) == []


def test_set_series_without_origin_drops_the_old_entry(sprints: Texts) -> None:
    new = after(sprints, {"op": "set_series", "id": "DEV", "field": "sprint_length", "value": "3w"})
    text = new["sprints.yaml"] or ""
    assert "sprint_length: 3w" in text
    assert "sprint_length: {kind: confirmed" not in text
    assert "focus_factor: {kind: proposed" in text


def test_set_series_clears_and_inserts_keys_in_order(sprints: Texts, tmp_path: Path) -> None:
    new = after(sprints, {"op": "set_series", "id": "DEV", "field": "focus_factor", "value": None})
    assert "focus_factor: 0.8" not in (new["sprints.yaml"] or "")
    request = {
        "op": "set_series",
        "id": "DEV",
        "field": "description",
        "value": "Two teams\nin parallel",
    }
    new = after(new, request)
    assert "    description: |-\n      Two teams\n      in parallel\n    parent: G-DEV" in (
        new["sprints.yaml"] or ""
    )
    new = after(new, {"op": "set_series", "id": "DEV", "field": "parent", "value": None})
    assert problems_of(new, tmp_path) == []


def test_set_series_start_with_predecessors_is_not_allowed(sprints: Texts) -> None:
    request = {"op": "set_series", "id": "DEV", "field": "start", "value": "2027-03-08"}
    refused(sprints, request, "NOT_ALLOWED")


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("name", None, "NOT_ALLOWED"),
        ("sprint_length", None, "NOT_ALLOWED"),
        ("sprint_length", "weekly", "INVALID_VALUE"),
        ("focus_factor", "2", "INVALID_VALUE"),
        ("parent", "T-WORKSHOP", "NOT_ALLOWED"),
        ("parent", "NOPE", "NOT_FOUND"),
    ],
)
def test_set_series_refused(sprints: Texts, field: str, value: str | None, code: str) -> None:
    refused(sprints, {"op": "set_series", "id": "DEV", "field": field, "value": value}, code)


def test_set_series_unknown_and_wrong_kind(sprints: Texts) -> None:
    for other in ("NOPE", "A", "T-WORKSHOP"):
        refused(
            sprints, {"op": "set_series", "id": other, "field": "name", "value": "x"}, "NOT_FOUND"
        )


def test_set_series_conflict(sprints: Texts) -> None:
    request = {
        "op": "set_series",
        "id": "DEV",
        "field": "focus_factor",
        "value": "0.5",
        "fingerprint": "0" * 12,
    }
    body = conflict(sprints, request)
    assert body == {"item": {"kind": "sprint_series", "id": "DEV"}, "yours": "0.5", "theirs": "0.8"}
    gone = conflict(sprints, {**request, "id": "NOPE"})
    assert gone["theirs"] is None


def test_set_series_with_the_current_fingerprint(sprints: Texts) -> None:
    fp = fingerprints(sprints)["DEV"]
    ok(
        sprints,
        {"op": "set_series", "id": "DEV", "field": "name", "value": "Dev", "fingerprint": fp},
    )


# ----------------------------------------------------------------------------- tracks


def test_add_track_with_team_and_origin(sprints: Texts, tmp_path: Path) -> None:
    result = ok(
        sprints,
        {
            "op": "add_track",
            "series": "DEV",
            "name": "Mobile team",
            "members": [{"person": "P-QA", "percent": 50}, {"person": "P-PO"}],
            "origin": {"kind": "owner"},
        },
    )
    assert result.answer["created_id"] == "C"
    removed, added = diff(sprints["sprints.yaml"], (result.texts or {})["sprints.yaml"])
    assert removed == []
    assert added == [
        "      - id: C",
        "        name: Mobile team",
        "        members:",
        "          - {person: P-QA, percent: 50}",
        "          - {person: P-PO}",
        "        provenance:",
        "          item: {kind: owner, by: owner, date: 2026-12-13}",
    ]
    assert problems_of(result.texts or {}, tmp_path) == []


def test_add_track_place_after_and_first(sprints: Texts) -> None:
    new = after(sprints, {"op": "add_track", "series": "DEV", "name": "Mid", "place_after": "A"})
    text = new["sprints.yaml"] or ""
    assert text.index("id: A") < text.index("name: Mid") < text.index("id: B")
    new = after(sprints, {"op": "add_track", "series": "DEV", "name": "Top", "place_after": None})
    text = new["sprints.yaml"] or ""
    assert text.index("name: Top") < text.index("id: A")


def test_add_track_to_a_series_without_tracks(assistant: Texts, tmp_path: Path) -> None:
    new = after(assistant, {"op": "add_series", "name": "New", "sprint_length": "2w"})
    new = after(new, {"op": "add_track", "series": "S-001", "name": "Team"})
    assert "    tracks:\n      - id: A\n        name: Team\n" in (new["sprints.yaml"] or "")
    assert problems_of(new, tmp_path) == []


def test_new_track_id_is_the_first_free_letter(sprints: Texts) -> None:
    sprints["plan.yaml"] = (sprints["plan.yaml"] or "") + "retired_ids: [C]\n"
    assert (
        ok(sprints, {"op": "add_track", "series": "DEV", "name": "T"}).answer["created_id"] == "D"
    )


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"members": [{"person": "P-NOPE"}]}, "NOT_FOUND"),
        ({"members": [{"person": "P-QA", "percent": 120}]}, "INVALID_VALUE"),
        ({"members": [{"person": "P-QA", "percent": 0}]}, "INVALID_VALUE"),
        ({"members": [{"person": "P-QA"}, {"person": "P-QA"}]}, "INVALID_VALUE"),
        ({"place_after": "NOPE"}, "NOT_FOUND"),
        ({"series": "NOPE"}, "NOT_FOUND"),
    ],
)
def test_add_track_refused(sprints: Texts, change: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "add_track", "series": "DEV", "name": "T", **change}, code)


def test_add_track_conflict_and_foreign_sibling(sprints: Texts) -> None:
    conflict(sprints, {"op": "add_track", "series": "DEV", "name": "T", "fingerprint": "f" * 12})
    sprints["sprints.yaml"] = (sprints["sprints.yaml"] or "") + (
        "  - id: S-2\n    name: Two\n    sprint_length: 1w\n"
        "    tracks:\n      - {id: Z, name: Zed}\n"
    )
    refused(
        sprints,
        {"op": "add_track", "series": "DEV", "name": "T", "place_after": "Z"},
        "NOT_ALLOWED",
    )


def test_set_track_name_members_description(sprints: Texts, tmp_path: Path) -> None:
    request = {
        "op": "set_track",
        "id": "B",
        "name": "Back office",
        "description": "Runs the admin",
        "members": [{"person": "P-B1", "percent": "50"}],
        "origin": {"kind": "proposed", "note": "half time"},
    }
    new = after(sprints, request, author="owner-chat")
    text = new["sprints.yaml"] or ""
    assert (
        "        name: Back office\n        description: Runs the admin\n        members:\n" in text
    )
    assert "          - {person: P-B1, percent: 50}" in text
    assert "members: {kind: proposed, by: assistant, date: 2026-12-13, note: half time}" in text
    assert problems_of(new, tmp_path) == []
    cleared = after(new, {"op": "set_track", "id": "B", "description": None})
    assert "description: Runs the admin" not in (cleared["sprints.yaml"] or "")


def test_set_track_refused_and_conflict(sprints: Texts) -> None:
    refused(sprints, {"op": "set_track", "id": "A"}, "INVALID_REQUEST")
    refused(sprints, {"op": "set_track", "id": "NOPE", "name": "x"}, "NOT_FOUND")
    refused(sprints, {"op": "set_track", "id": "A", "members": [{"person": "P-X"}]}, "NOT_FOUND")
    conflict(sprints, {"op": "set_track", "id": "A", "name": "x", "fingerprint": "e" * 12})


def test_set_track_empty_team_is_written(sprints: Texts) -> None:
    new = after(sprints, {"op": "set_track", "id": "B", "members": []})
    assert "        members: []\n" in (new["sprints.yaml"] or "")


def test_remove_track_two_steps(sprints: Texts, tmp_path: Path) -> None:
    problem = refused(sprints, {"op": "remove_track", "id": "A"}, "NEEDS_CONFIRMATION")
    assert problem["item"] == {"id": "A", "name": "Portal team"}
    assert {d["id"] for d in problem["dependents"]} >= {"SF-A01", "SF-A06", "E-PORTAL"}
    assert problem["dependents"][0]["how"] == "placed in sprint A1"
    result = ok(sprints, {"op": "remove_track", "id": "A", "confirmed": True})
    texts = result.texts or {}
    sprints_text = texts["sprints.yaml"] or ""
    assert "id: A\n" not in sprints_text and "placements" not in sprints_text
    assert "track: A" not in (texts["backlog.yaml"] or "")
    assert "retired_ids: [A]" in (texts["plan.yaml"] or "")
    kinds = {(i["kind"], i["id"], i["change"]) for i in result.answer["items"]}
    assert ("track", "A", "deleted") in kinds
    assert ("backlog_item", "E-PORTAL", "changed") in kinds
    assert ("sprint_series", "DEV", "changed") in kinds
    assert problems_of(texts, tmp_path) == []


def test_remove_track_without_dependents_needs_no_confirmation(assistant: Texts) -> None:
    new = after(assistant, {"op": "add_track", "series": "S-JOBS", "name": "Second"})
    after(new, {"op": "remove_track", "id": "D"})


def test_remove_track_last_gone_and_conflict(assistant: Texts, sprints: Texts) -> None:
    refused(assistant, {"op": "remove_track", "id": "C", "confirmed": True}, "NOT_ALLOWED")
    assert ok(sprints, {"op": "remove_track", "id": "NOPE"}).writes == ()
    conflict(sprints, {"op": "remove_track", "id": "A", "fingerprint": "1" * 12})


# ----------------------------------------------------------------------------- remove_series


def test_remove_series_two_steps(sprints: Texts, tmp_path: Path) -> None:
    problem = refused(sprints, {"op": "remove_series", "id": "DEV"}, "NEEDS_CONFIRMATION")
    hows = {d["id"]: d["how"] for d in problem["dependents"]}
    assert hows["T-INTEGRATION"] == "starts after DEV"
    assert hows["SF-A01"] == "placed in sprint A1"
    assert hows["E-OPS"] == "forecast in track B"
    result = ok(sprints, {"op": "remove_series", "id": "DEV", "confirmed": True})
    texts = result.texts or {}
    assert (texts["sprints.yaml"] or "").strip() == "sprint_series: []"
    assert "after: [DEV]" not in (texts["wbs/30-release.yaml"] or "")
    assert "retired_ids: [DEV, A, B]" in (texts["plan.yaml"] or "")
    assert "track:" not in (texts["backlog.yaml"] or "")
    items = {(i["kind"], i["id"], i["change"]) for i in result.answer["items"]}
    assert {
        ("sprint_series", "DEV", "deleted"),
        ("track", "A", "deleted"),
        ("task", "T-INTEGRATION", "changed"),
    } <= items
    assert problems_of(texts, tmp_path) == []


def test_remove_series_gone_conflict_and_without_dependents(
    sprints: Texts, assistant: Texts
) -> None:
    assert ok(sprints, {"op": "remove_series", "id": "NOPE"}).writes == ()
    conflict(sprints, {"op": "remove_series", "id": "DEV", "fingerprint": "2" * 12})
    refused(assistant, {"op": "remove_series", "id": "S-JOBS"}, "NEEDS_CONFIRMATION")
    ok(assistant, {"op": "remove_series", "id": "S-JOBS", "confirmed": True})


def test_remove_series_keeps_other_dependencies(sprints: Texts) -> None:
    wbs = sprints["wbs/30-release.yaml"] or ""
    sprints["wbs/30-release.yaml"] = wbs.replace("after: [DEV]", "after: [DEV, M-BACKLOG]")
    new = after(sprints, {"op": "remove_series", "id": "DEV", "confirmed": True})
    assert "after: [M-BACKLOG]" in (new["wbs/30-release.yaml"] or "")
