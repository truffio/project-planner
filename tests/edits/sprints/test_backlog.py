"""Backlog and placement operations: valid, refused, conflict (M05, #327)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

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


def ids_in(text: str | None) -> list[str]:
    """The IDs of the backlog entries in file order."""
    found: list[str] = []

    def walk(items: list[dict[str, Any]]) -> None:
        for item in items:
            found.append(item["id"])
            walk(item.get("items") or [])

    walk(yaml.safe_load(text or "")["backlog"] or [])
    return found


# ----------------------------------------------------------------------------- add


def test_add_backlog_item_epic_feature_and_sub_feature(sprints: Texts, tmp_path: Path) -> None:
    epic = ok(sprints, {"op": "add_backlog_item", "name": "Reports hub"})
    assert epic.answer["created_id"] == "E-001"
    new = epic.texts or {}
    assert (new["backlog.yaml"] or "").endswith("  - id: E-001\n    name: Reports hub\n")
    feature = ok(
        new, {"op": "add_backlog_item", "parent": "E-001", "name": "Exports", "track": "B"}
    )
    assert feature.answer["created_id"] == "F-001"
    text = (feature.texts or {})["backlog.yaml"] or ""
    assert "    items:\n      - id: F-001\n        name: Exports\n        track: B\n" in text
    request = {
        "op": "add_backlog_item",
        "parent": "F-001",
        "name": "CSV export",
        "estimate": "84h",
        "origin": {"kind": "source", "ref": "rfp.md §4", "quote": "export to CSV"},
    }
    sub = ok(feature.texts or {}, request, author="assistant")
    assert sub.answer["created_id"] == "SF-B15"  # prefix of the nearest one above, highest + 1
    text = (sub.texts or {})["backlog.yaml"] or ""
    assert "estimate: 84h" in text
    assert (
        "item: {kind: source, ref: rfp.md §4, quote: export to CSV, "
        "by: assistant, date: 2026-12-13}" in text
    )
    assert problems_of(sub.texts or {}, tmp_path) == []


def test_new_ids_follow_the_neighbours(sprints: Texts) -> None:
    request = {
        "op": "add_backlog_item",
        "parent": "F-PAYMENT",
        "name": "Gift cards",
        "estimate": "5pd",
    }
    assert ok(sprints, request).answer["created_id"] == "SF-A19"
    first = ok(
        sprints, {"op": "add_backlog_item", "parent": "F-SCHED", "name": "X", "place_after": None}
    )
    assert first.answer["created_id"] == "SF-A19"  # the nearest one above is SF-A18
    text = (first.texts or {})["backlog.yaml"] or ""
    assert text.index("name: X") < text.index("SF-B01")


def test_new_ids_never_reuse_retired_ones(sprints: Texts) -> None:
    sprints["plan.yaml"] = (sprints["plan.yaml"] or "") + "retired_ids: [SF-A19, SF-A25]\n"
    request = {"op": "add_backlog_item", "parent": "F-PAYMENT", "name": "Gift cards"}
    assert ok(sprints, request).answer["created_id"] == "SF-A26"


def test_a_new_item_is_written_in_the_style_of_its_neighbours(sprints: Texts) -> None:
    request = {
        "op": "add_backlog_item",
        "parent": "F-ADMIN",
        "name": "Audit log",
        "estimate": "4pd",
    }
    new = after(sprints, request)
    added = [x for x in (new["backlog.yaml"] or "").splitlines() if "Audit log" in x]
    assert added[0].lstrip().startswith("- {id: SF-B")


def test_add_under_a_leaf_written_on_one_line(assistant: Texts, tmp_path: Path) -> None:
    new = after(
        assistant,
        {"op": "set_backlog_item", "id": "F-SKIRTING", "field": "estimate", "value": None},
    )
    new = after(
        new, {"op": "add_backlog_item", "parent": "F-SKIRTING", "name": "Cut", "estimate": "1d"}
    )
    text = new["backlog.yaml"] or ""
    assert "      - id: F-SKIRTING\n        name: Fit the skirting boards\n        items:\n" in text
    assert problems_of(new, tmp_path) == []


def test_add_backlog_item_creates_backlog_yaml(assistant: Texts) -> None:
    assistant["backlog.yaml"] = None
    result = ok(assistant, {"op": "add_backlog_item", "name": "First"})
    assert result.writes == (("backlog.yaml", "backlog:\n  - id: E-001\n    name: First\n"),)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"parent": "SF-A01"}, "NOT_ALLOWED"),
        ({"parent": "NOPE"}, "NOT_FOUND"),
        ({"parent": "G-DEV"}, "NOT_FOUND"),
        ({"estimate": "16"}, "INVALID_VALUE"),
        ({"estimate": "3 weeks"}, "INVALID_VALUE"),
        ({"estimate": "-1pd"}, "INVALID_VALUE"),
        ({"track": "Z"}, "NOT_FOUND"),
        ({"parent": "F-ACCOUNT", "place_after": "E-OPS"}, "NOT_ALLOWED"),
        ({"place_after": "NOPE"}, "NOT_FOUND"),
    ],
)
def test_add_backlog_item_refused(sprints: Texts, change: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "add_backlog_item", "name": "X", **change}, code)


def test_add_under_a_parent_with_an_estimate_is_refused(assistant: Texts) -> None:
    refused(
        assistant, {"op": "add_backlog_item", "parent": "F-DOORS", "name": "Sub"}, "NOT_ALLOWED"
    )


# ----------------------------------------------------------------------------- set


def test_set_backlog_item(sprints: Texts, tmp_path: Path) -> None:
    request = {
        "op": "set_backlog_item",
        "id": "SF-A02",
        "field": "estimate",
        "value": "20pd",
        "origin": {"kind": "owner"},
    }
    new = after(sprints, request)
    removed, added = diff(sprints["backlog.yaml"], new["backlog.yaml"])
    assert len(removed) == len(added) == 1
    assert "estimate: 20pd" in added[0] and "estimate: {kind: owner, by: owner" in added[0]
    assert "tech-lead-agent" not in added[0]
    new = after(new, {"op": "set_backlog_item", "id": "SF-A02", "field": "track", "value": "B"})
    new = after(
        new,
        {"op": "set_backlog_item", "id": "SF-A02", "field": "name", "value": "Sign in: sessions"},
    )
    assert '"Sign in: sessions"' in (new["backlog.yaml"] or "")
    new = after(new, {"op": "set_backlog_item", "id": "SF-A02", "field": "estimate", "value": None})
    assert problems_of(new, tmp_path) == [] or all(
        "unestimated" in p for p in problems_of(new, tmp_path)
    )


def test_set_block_item_keys_are_inserted_in_order(assistant: Texts) -> None:
    new = after(
        assistant,
        {"op": "set_backlog_item", "id": "E-JOBS", "field": "description", "value": "All jobs"},
    )
    assert "    name: Carpentry jobs\n    description: All jobs\n    track: C\n" in (
        new["backlog.yaml"] or ""
    )


@pytest.mark.parametrize(
    ("op", "code"),
    [
        ({"id": "SF-A02", "field": "name", "value": None}, "NOT_ALLOWED"),
        ({"id": "SF-A02", "field": "estimate", "value": "x"}, "INVALID_VALUE"),
        ({"id": "SF-A02", "field": "track", "value": "Z"}, "NOT_FOUND"),
        ({"id": "F-ACCOUNT", "field": "estimate", "value": "5pd"}, "NOT_ALLOWED"),
        ({"id": "NOPE", "field": "name", "value": "x"}, "NOT_FOUND"),
        ({"id": "DEV", "field": "name", "value": "x"}, "NOT_FOUND"),
    ],
)
def test_set_backlog_item_refused(sprints: Texts, op: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "set_backlog_item", **op}, code)


def test_set_backlog_item_conflict(sprints: Texts) -> None:
    request = {
        "op": "set_backlog_item",
        "id": "SF-A02",
        "field": "estimate",
        "value": "1pd",
        "fingerprint": "9" * 12,
    }
    body = conflict(sprints, request)
    assert body["theirs"] == "16pd" and body["yours"] == "1pd"
    assert body["item"] == {"kind": "backlog_item", "id": "SF-A02"}
    assert conflict(sprints, {**request, "id": "NOPE"})["theirs"] is None


# ----------------------------------------------------------------------------- move


def test_move_within_and_across_parents(sprints: Texts, tmp_path: Path) -> None:
    new = after(
        sprints,
        {"op": "move_backlog_item", "id": "SF-A03", "parent": "F-ACCOUNT", "place_after": None},
    )
    assert ids_in(new["backlog.yaml"])[1:4] == ["F-ACCOUNT", "SF-A03", "SF-A01"]
    assert problems_of(new, tmp_path) == []
    request = {
        "op": "move_backlog_item",
        "id": "SF-A12",
        "parent": "F-PAYMENT",
        "place_after": "SF-A13",
    }
    moved = after(sprints, request)
    ids = ids_in(moved["backlog.yaml"])
    assert ids[ids.index("SF-A13") : ids.index("SF-A13") + 2] == ["SF-A13", "SF-A12"]
    assert "SF-A12" not in ids[: ids.index("F-PAYMENT")]
    assert problems_of(moved, tmp_path / "m") == []


def test_move_a_feature_to_another_epic_and_to_the_top(sprints: Texts, tmp_path: Path) -> None:
    new = after(sprints, {"op": "move_backlog_item", "id": "F-ADMIN", "parent": "E-PORTAL"})
    ids = ids_in(new["backlog.yaml"])
    assert ids.index("F-ADMIN") < ids.index("E-OPS")
    assert problems_of(new, tmp_path) == []
    top = after(sprints, {"op": "move_backlog_item", "id": "F-ADMIN", "parent": None})
    assert "  - id: F-ADMIN\n" in (top["backlog.yaml"] or "")
    assert problems_of(top, tmp_path / "t") == []


def test_move_keeps_placements(sprints: Texts) -> None:
    new = after(sprints, {"op": "move_backlog_item", "id": "SF-A01", "parent": "F-BOOKING"})
    assert new["sprints.yaml"] == sprints["sprints.yaml"]


def test_move_in_place_changes_nothing(sprints: Texts) -> None:
    request = {
        "op": "move_backlog_item",
        "id": "SF-A02",
        "parent": "F-ACCOUNT",
        "place_after": "SF-A01",
    }
    assert ok(sprints, request).writes == ()


@pytest.mark.parametrize(
    ("op", "code"),
    [
        ({"id": "E-PORTAL", "parent": "F-ACCOUNT"}, "NOT_ALLOWED"),
        ({"id": "F-ACCOUNT", "parent": "F-ACCOUNT"}, "NOT_ALLOWED"),
        ({"id": "F-ACCOUNT", "parent": "F-BOOKING"}, "NOT_ALLOWED"),
        ({"id": "SF-A01", "parent": "SF-A02"}, "NOT_ALLOWED"),
        ({"id": "SF-A01", "parent": "E-OPS", "place_after": "SF-A02"}, "NOT_ALLOWED"),
        ({"id": "SF-A01", "parent": "F-ACCOUNT", "place_after": "SF-A01"}, "NOT_ALLOWED"),
        ({"id": "NOPE", "parent": None}, "NOT_FOUND"),
        ({"id": "SF-A01", "parent": "NOPE"}, "NOT_FOUND"),
    ],
)
def test_move_refused(sprints: Texts, op: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "move_backlog_item", **op}, code)


def test_move_conflict(sprints: Texts) -> None:
    conflict(
        sprints,
        {"op": "move_backlog_item", "id": "SF-A01", "parent": None, "fingerprint": "3" * 12},
    )


# ----------------------------------------------------------------------------- delete


def test_delete_backlog_item_two_steps(sprints: Texts, tmp_path: Path) -> None:
    problem = refused(
        sprints, {"op": "delete_backlog_item", "id": "F-ACCOUNT"}, "NEEDS_CONFIRMATION"
    )
    hows = {d["id"]: d["how"] for d in problem["dependents"]}
    assert hows["SF-A01"] == "under F-ACCOUNT, deleted with it"
    assert "SF-A01 placed in sprint A1" in [d["how"] for d in problem["dependents"]]
    assert problem["item"] == {"id": "F-ACCOUNT", "name": "Accounts"}
    result = ok(sprints, {"op": "delete_backlog_item", "id": "F-ACCOUNT", "confirmed": True})
    texts = result.texts or {}
    assert "SF-A0" not in (texts["sprints.yaml"] or "")
    assert "placements" not in (texts["sprints.yaml"] or "")
    assert "retired_ids: [F-ACCOUNT, SF-A01" in (texts["plan.yaml"] or "")
    assert "F-BOOKING" in ids_in(texts["backlog.yaml"])
    assert problems_of(texts, tmp_path) == []
    deleted = [i["id"] for i in result.answer["items"] if i["change"] == "deleted"]
    assert deleted[0] == "F-ACCOUNT" and "SF-A06" in deleted


def test_delete_an_unplaced_leaf_needs_no_confirmation(sprints: Texts) -> None:
    result = ok(sprints, {"op": "delete_backlog_item", "id": "SF-A10"})
    texts = result.texts or {}
    assert "SF-A10" not in (texts["backlog.yaml"] or "")
    assert "retired_ids: [SF-A10]" in (texts["plan.yaml"] or "")
    assert ok(sprints, {"op": "delete_backlog_item", "id": "NOPE"}).writes == ()
    conflict(sprints, {"op": "delete_backlog_item", "id": "SF-A10", "fingerprint": "4" * 12})


def test_a_retired_id_is_added_to_an_existing_list(sprints: Texts) -> None:
    sprints["plan.yaml"] = (sprints["plan.yaml"] or "") + "retired_ids: [T-OLD]  # gone\n"
    new = after(sprints, {"op": "delete_backlog_item", "id": "SF-A10"})
    assert "retired_ids: [T-OLD, SF-A10]  # gone\n" in (new["plan.yaml"] or "")


def test_delete_the_last_item_leaves_an_empty_list(assistant: Texts) -> None:
    assistant["backlog.yaml"] = "backlog:\n  - {id: E-1, name: Only}\n"
    assistant["sprints.yaml"] = None
    new = after(assistant, {"op": "delete_backlog_item", "id": "E-1"})
    assert new["backlog.yaml"] == "backlog: []\n"


# ----------------------------------------------------------------------------- placements


def test_place_item_moves_an_existing_placement(sprints: Texts, tmp_path: Path) -> None:
    result = ok(sprints, {"op": "place_item", "item": "SF-A01", "sprint": "A3"})
    removed, added = diff(sprints["sprints.yaml"], (result.texts or {})["sprints.yaml"])
    assert removed == ["      A1: [SF-A01, SF-A02]", "      A3: [SF-A05, SF-A06]"]
    assert added == ["      A1: [SF-A02]", "      A3: [SF-A05, SF-A06, SF-A01]"]
    assert result.answer["items"][0]["id"] == "DEV"
    assert problems_of(result.texts or {}, tmp_path) == []


def test_place_item_new_sprint_key_in_order(sprints: Texts) -> None:
    new = after(sprints, {"op": "place_item", "item": "SF-B01", "sprint": "B2"})
    new = after(new, {"op": "place_item", "item": "SF-A09", "sprint": "A4"})
    text = new["sprints.yaml"] or ""
    assert text.index("A3:") < text.index("A4:") < text.index("B2:")
    unplaced = after(new, {"op": "unplace_item", "item": "SF-B01"})
    assert "B2:" not in (unplaced["sprints.yaml"] or "")


def test_place_item_in_a_series_without_placements(assistant: Texts, tmp_path: Path) -> None:
    new = after(assistant, {"op": "unplace_item", "item": "F-DOORS"})
    assert "placements" not in (new["sprints.yaml"] or "")
    new = after(new, {"op": "place_item", "item": "F-SHELVES", "sprint": "C2"})
    assert "    placements:\n      C2: [F-SHELVES]\n" in (new["sprints.yaml"] or "")
    assert problems_of(new, tmp_path) == []


def test_place_item_already_there_changes_nothing(sprints: Texts) -> None:
    assert ok(sprints, {"op": "place_item", "item": "SF-A01", "sprint": "A1"}).writes == ()


@pytest.mark.parametrize(
    ("op", "code"),
    [
        ({"item": "F-ACCOUNT", "sprint": "A1"}, "NOT_ALLOWED"),
        ({"item": "SF-A01", "sprint": "Q3"}, "NOT_FOUND"),
        ({"item": "SF-A01", "sprint": "A0"}, "NOT_FOUND"),
        ({"item": "SF-A01", "sprint": "A01"}, "NOT_FOUND"),
        ({"item": "NOPE", "sprint": "A1"}, "NOT_FOUND"),
        ({"item": "DEV", "sprint": "A1"}, "NOT_FOUND"),
    ],
)
def test_place_item_refused(sprints: Texts, op: dict[str, Any], code: str) -> None:
    refused(sprints, {"op": "place_item", **op}, code)


def test_place_and_unplace_conflict_use_the_series_fingerprint(sprints: Texts) -> None:
    body = conflict(
        sprints, {"op": "place_item", "item": "SF-A01", "sprint": "A2", "fingerprint": "5" * 12}
    )
    assert body["item"] == {"kind": "sprint_series", "id": "DEV"}
    conflict(sprints, {"op": "unplace_item", "item": "SF-A01", "fingerprint": "5" * 12})
    fp = fingerprints(sprints)["DEV"]
    ok(sprints, {"op": "unplace_item", "item": "SF-A01", "fingerprint": fp})
    ok(sprints, {"op": "place_item", "item": "SF-A01", "sprint": "A2", "fingerprint": fp})


def test_unplace_item(sprints: Texts, tmp_path: Path) -> None:
    new = after(sprints, {"op": "unplace_item", "item": "SF-A04"})
    assert "      A2: [SF-A03]" in (new["sprints.yaml"] or "")
    assert ok(new, {"op": "unplace_item", "item": "SF-A04"}).writes == ()
    refused(sprints, {"op": "unplace_item", "item": "NOPE"}, "NOT_FOUND")
    for item in ("SF-A01", "SF-A02", "SF-A03", "SF-A05", "SF-A06"):
        new = after(new, {"op": "unplace_item", "item": item})
    assert "placements" not in (new["sprints.yaml"] or "")
    assert problems_of(new, tmp_path) == []


# ----------------------------------------------------------------------------- layouts


def test_other_layouts_of_placements_and_series(assistant: Texts) -> None:
    assistant["sprints.yaml"] = (
        "sprint_series:\n"
        "  - {id: S-JOBS, name: Jobs, sprint_length: 1w, tracks: [], placements: {C1: [F-DOORS]}}\n"
        "  - id: S-2\n"
        "    name: Two\n"
        "    sprint_length: 2w\n"
        "    placements:\n"
        "      D1:\n"
        "        - F-SHELVES\n"
        "    tracks:\n"
        "      - {id: D, name: Dee}\n"
    )
    new = after(assistant, {"op": "place_item", "item": "F-SKIRTING", "sprint": "D1"})
    assert "      D1:\n        - F-SHELVES\n        - F-SKIRTING\n" in (new["sprints.yaml"] or "")
    new = after(new, {"op": "unplace_item", "item": "F-SHELVES"})
    assert "      D1:\n        - F-SKIRTING\n" in (new["sprints.yaml"] or "")
    request = {
        "op": "set_series",
        "id": "S-JOBS",
        "field": "focus_factor",
        "value": "0.5",
        "origin": {"kind": "owner"},
    }
    flow = after(assistant, request)
    assert (flow["sprints.yaml"] or "").splitlines()[1] == (
        "  - {id: S-JOBS, name: Jobs, sprint_length: 1w, focus_factor: 0.5, tracks: [], "
        "placements: {C1: [F-DOORS]}, "
        "provenance: {focus_factor: {kind: owner, by: owner, date: 2026-12-13}}}"
    )


def test_entries_in_a_flow_list_are_refused(assistant: Texts) -> None:
    assistant["sprints.yaml"] = (
        "sprint_series: [{id: S-A, name: A, sprint_length: 1w, tracks: [{id: A, name: A}]}]\n"
    )
    refused(
        assistant, {"op": "set_series", "id": "S-A", "field": "name", "value": "B"}, "NOT_ALLOWED"
    )
    refused(assistant, {"op": "add_series", "name": "X", "sprint_length": "1w"}, "NOT_ALLOWED")


def test_request_and_file_problems(sprints: Texts) -> None:
    assert run(sprints, {"op": "add_series", "name": "x"}, schema=False).status == 400
    extra = {"op": "add_series", "name": "x", "sprint_length": "2w", "extra": 1}
    assert run(sprints, extra, schema=False).answer["problem"]["code"] == "INVALID_REQUEST"
    sprints["sprints.yaml"] = "sprint_series: [\n"
    refused(sprints, {"op": "add_series", "name": "x", "sprint_length": "2w"}, "FILE_NOT_READABLE")
    refused(
        {"sprints.yaml": ""},
        {"op": "add_series", "name": "x", "sprint_length": "2w"},
        "FILE_NOT_READABLE",
    )
