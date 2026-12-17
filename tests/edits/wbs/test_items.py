"""add_item, set_item and delete_item on the assistant fixture (M03, #325)."""

from __future__ import annotations

import pytest

from .helpers import Plan, changed_lines

pytestmark = pytest.mark.unit


# ----------------------------------------------------------------------------- add_item


def test_add_task_last_in_its_group_adds_only_its_lines() -> None:
    plan = Plan()
    old = plan.text("wbs/40-it.yaml")
    result = plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "Thermostat"})
    assert result.answer["created_id"] == "T-001"
    assert result.answer["created"] == [{"index": 0, "id": "T-001"}]
    assert [n for n, _ in result.writes] == ["wbs/40-it.yaml"]
    removed, added = changed_lines(old, plan.text("wbs/40-it.yaml"))
    assert removed == []
    assert added == ["\r\n", "  - id: T-001\r\n", "    name: Thermostat\r\n"]
    assert plan.children("G-IT") == ["T-CABLING", "T-WIFI", "T-001"]
    [item] = result.answer["items"]
    assert item["kind"] == "task" and item["change"] == "added"
    assert plan.prints()["T-001"] == item["fingerprint"]


def test_add_first_with_values_and_origin() -> None:
    plan = Plan()
    result = plan.edit(
        {
            "op": "add_item",
            "kind": "milestone",
            "parent": "G-PREP",
            "place_after": None,
            "name": "Kick-off: site handed over",
            "objective": "Keys handed over",
            "description": "Line one\nline two",
            "origin": {"kind": "source", "ref": "brief.md \u00a71"},
        },
        author="assistant",
    )
    assert result.answer["created_id"] == "M-001"
    assert plan.children("G-PREP")[0] == "M-001"
    text = plan.text("wbs/10-preparation.yaml").replace("\r\n", "\n")
    assert '  - id: M-001\n    name: "Kick-off: site handed over"\n    type: milestone\n' in text
    assert "    description: |-\n      Line one\n      line two\n" in text
    assert (
        "      item: {kind: source, ref: brief.md \u00a71, by: assistant, date: 2026-12-13}\n"
        in text
    )
    info = plan.model().wbs["M-001"]
    assert info.objective == "Keys handed over"
    assert info.description == "Line one\nline two"


def test_a_new_group_says_type_group_until_it_has_items() -> None:
    plan = Plan()
    result = plan.edit(
        {
            "op": "batch",
            "ops": [
                {
                    "op": "add_item",
                    "kind": "group",
                    "parent": "G-FINISH",
                    "name": "Garden",
                    "label": "garden",
                },
                {
                    "op": "add_item",
                    "kind": "task",
                    "parent": "@garden",
                    "name": "Lawn",
                    "label": "lawn",
                },
            ],
        }
    )
    created = {c["label"]: c["id"] for c in result.answer["created"]}
    assert created == {"garden": "G-001", "lawn": "T-001"}
    text = plan.text("wbs/30-finishing.yaml").replace("\r\n", "\n")
    assert "  - id: G-001\n    name: Garden\n    items:\n      - id: T-001\n" in text
    assert "type: group" not in text
    assert plan.children("G-001") == ["T-001"]


def test_numbers_follow_the_nearest_numbered_item_and_never_reuse_an_id() -> None:
    plan = Plan()
    first = plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "A"})
    second = plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "B"})
    assert (first.answer["created_id"], second.answer["created_id"]) == ("T-001", "T-002")
    plan.edit({"op": "delete_item", "id": "T-002"})
    assert "retired_ids: [T-002]" in plan.text("plan.yaml")
    third = plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "C"})
    assert third.answer["created_id"] == "T-003"


@pytest.mark.parametrize(
    ("after", "first", "path"),
    [
        ("G-FINISH", False, "wbs/35-garden.yaml"),
        (None, True, "wbs/05-garden.yaml"),
        ("G-IT", False, "wbs/50-garden.yaml"),
    ],
)
def test_a_new_top_level_item_gets_a_file_that_sorts_in_place(
    after: str | None, first: bool, path: str
) -> None:
    plan = Plan()
    request = {"op": "add_item", "kind": "group", "parent": None, "name": "Garden"}
    if first or after is not None:
        request["place_after"] = after
    result = plan.edit(request)
    assert [n for n, _ in result.writes] == [path]
    assert plan.text(path) == "id: G-001\r\nname: Garden\r\ntype: group\r\n"
    tops = plan.children(None)
    expected = ["G-PREP", "G-WORKS", "G-FINISH", "G-IT"]
    expected.insert(0 if first else expected.index(after) + 1, "G-001")  # type: ignore[arg-type]
    assert [t for t in tops if t.startswith("G-")] == expected


def test_add_refusals_write_nothing() -> None:
    plan = Plan()
    base = {"op": "add_item", "kind": "task", "name": "X"}
    assert plan.refused({**base, "parent": "T-PAINT"}, "NOT_ALLOWED")["items"] == ["T-PAINT"]
    assert plan.refused({**base, "parent": "G-NOPE"}, "NOT_FOUND")["items"] == ["G-NOPE"]
    plan.refused({**base, "parent": "G-IT", "place_after": "T-PAINT"}, "NOT_ALLOWED")
    plan.refused({**base, "parent": "P-ANA"}, "NOT_ALLOWED")
    plan.refused({**base, "parent": "G-IT", "name": "   "}, "INVALID_VALUE")
    plan.refused({**base, "parent": "G-IT", "name": ""}, "INVALID_REQUEST")


# ----------------------------------------------------------------------------- set_item


def test_set_name_changes_one_line() -> None:
    plan = Plan()
    old = plan.text("wbs/30-finishing.yaml")
    fp = plan.prints()["T-PAINT"]
    result = plan.edit({"op": "set_item", "id": "T-PAINT", "fingerprint": fp, "name": "Paint"})
    removed, added = changed_lines(old, plan.text("wbs/30-finishing.yaml"))
    assert (removed, added) == (["    name: Painting\r\n"], ["    name: Paint\r\n"])
    assert plan.node("T-PAINT").name == "Paint"
    [item] = result.answer["items"]
    assert item == {
        "kind": "task",
        "id": "T-PAINT",
        "change": "changed",
        "fingerprint": plan.prints()["T-PAINT"],
    }


def test_set_description_and_objective_with_and_without_origin() -> None:
    plan = Plan()
    plan.edit(
        {
            "op": "set_item",
            "id": "T-REWIRE",
            "objective": "All new wiring",
            "description": "Whole house",
            "origin": {"kind": "proposed", "note": "from the call"},
        },
        author="assistant",
    )
    info = plan.model().wbs["T-REWIRE"]
    assert (info.objective, info.description) == ("All new wiring", "Whole house")
    assert info.provenance["objective"].kind == "proposed"
    assert info.provenance["objective"].by == "assistant"
    # without an origin the entry, which described the old value, goes
    plan.edit({"op": "set_item", "id": "T-REWIRE", "objective": "Rewire"})
    info = plan.model().wbs["T-REWIRE"]
    assert "objective" not in info.provenance
    assert info.provenance["description"].kind == "proposed"
    plan.edit({"op": "set_item", "id": "T-REWIRE", "description": None, "objective": None})
    info = plan.model().wbs["T-REWIRE"]
    assert (info.objective, info.description) == (None, None)
    assert "description" not in info.provenance and "effort" in info.provenance


def test_set_item_refusals_and_conflicts() -> None:
    plan = Plan()
    plan.refused({"op": "set_item", "id": "T-PAINT"}, "INVALID_REQUEST")
    plan.refused({"op": "set_item", "id": "T-PAINT", "name": " "}, "INVALID_VALUE")
    assert plan.refused({"op": "set_item", "id": "T-NOPE", "name": "x"}, "NOT_FOUND") == {
        "code": "NOT_FOUND",
        "message": "There is no item T-NOPE in the plan.",
        "items": ["T-NOPE"],
    }
    plan.refused({"op": "set_item", "id": "S-JOBS", "name": "x"}, "NOT_ALLOWED")
    conflict = plan.conflict(
        {"op": "set_item", "id": "T-PAINT", "fingerprint": "000000000000", "name": "Paint"}
    )
    assert conflict == {
        "item": {"kind": "task", "id": "T-PAINT"},
        "yours": "Paint",
        "theirs": "Painting",
    }
    gone = plan.conflict(
        {"op": "set_item", "id": "T-GONE", "fingerprint": "000000000000", "name": "Paint"}
    )
    assert gone["theirs"] is None and gone["item"]["id"] == "T-GONE"


# ----------------------------------------------------------------------------- delete_item


def test_delete_asks_first_when_others_depend_on_it() -> None:
    plan = Plan()
    problem = plan.refused({"op": "delete_item", "id": "T-TILES"}, "NEEDS_CONFIRMATION")
    assert problem["dependents"] == [
        {"id": "T-CLEAN", "name": "Final cleaning", "how": "starts after T-TILES"}
    ]
    assert problem["item"] == {"id": "T-TILES", "name": "Bathroom tiling"}
    result = plan.edit({"op": "delete_item", "id": "T-TILES", "confirmed": True})
    assert "T-TILES" not in plan.children("G-FINISH")
    assert not [d for d in plan.deps() if "T-TILES" in d[:2]]
    assert "    after: [T-INSTALL]\r\n" in plan.text("wbs/30-finishing.yaml")
    assert "retired_ids: [T-TILES]" in plan.text("plan.yaml")
    kinds = {(i["id"], i["change"]) for i in result.answer["items"]}
    assert ("T-TILES", "deleted") in kinds and ("T-CLEAN", "changed") in kinds
    # already gone: 200, nothing written
    again = plan.apply({"op": "delete_item", "id": "T-TILES"})
    assert again.status == 200 and again.writes == ()


def test_delete_a_group_of_its_own_file_removes_the_file() -> None:
    plan = Plan()
    problem = plan.refused({"op": "delete_item", "id": "G-IT"}, "NEEDS_CONFIRMATION")
    assert [d["id"] for d in problem["dependents"]] == ["T-CABLING", "T-WIFI"]
    result = plan.edit({"op": "delete_item", "id": "G-IT", "confirmed": True})
    assert dict(result.writes)["wbs/40-it.yaml"] is None
    assert [n for n, _ in result.writes][-1] == "wbs/40-it.yaml"
    assert "retired_ids: [G-IT, T-CABLING, T-WIFI]" in plan.text("plan.yaml")


def test_delete_a_group_takes_the_series_in_it() -> None:
    plan = Plan()
    problem = plan.refused({"op": "delete_item", "id": "G-WORKS"}, "NEEDS_CONFIRMATION")
    hows = {(d["id"], d["how"]) for d in problem["dependents"]}
    assert ("S-JOBS", "under G-WORKS, deleted with it") in hows
    assert ("F-DOORS", "placed in sprint C1") in hows
    assert ("E-JOBS", "forecast in track C") in hows
    plan.edit({"op": "delete_item", "id": "G-WORKS", "confirmed": True})
    assert "sprint_series: []" in plan.text("sprints.yaml")
    assert "track:" not in plan.text("backlog.yaml")
    retired = plan.model().retired_ids
    assert {"G-WORKS", "T-DEMO", "S-JOBS", "C"} <= set(retired)


def test_delete_refusals() -> None:
    plan = Plan()
    plan.refused({"op": "delete_item", "id": "T-NOPE"}, "NOT_FOUND")
    plan.refused({"op": "delete_item", "id": "P-ANA"}, "NOT_ALLOWED")
    plan.conflict({"op": "delete_item", "id": "T-WIFI", "fingerprint": "000000000000"})
    # an item already gone with the fingerprint the caller had: done already
    gone = plan.apply({"op": "delete_item", "id": "T-GONE", "fingerprint": "000000000000"})
    assert gone.status == 200 and gone.writes == ()


def test_a_series_whose_parent_is_deleted_loses_its_parent() -> None:
    texts = Plan().texts
    texts["sprints.yaml"] = str(texts["sprints.yaml"]).replace("parent: G-WORKS", "parent: T-DEMO")
    plan = Plan(texts)
    plan.edit({"op": "delete_item", "id": "T-DEMO", "confirmed": True})
    sprints = plan.text("sprints.yaml")
    assert "parent:" not in sprints and "  - id: S-JOBS\r\n" in sprints
    assert "S-JOBS" not in plan.model().retired_ids
