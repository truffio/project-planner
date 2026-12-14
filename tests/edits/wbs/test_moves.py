"""move_item (M03, #325): within a file, across files, to and from the top level."""

from __future__ import annotations

import pytest

from .helpers import Plan

pytestmark = pytest.mark.unit


def test_a_move_across_files_changes_both_files_only_by_the_moved_lines() -> None:
    plan = Plan()
    src, dst = plan.text("wbs/30-finishing.yaml"), plan.text("wbs/40-it.yaml")
    fp = plan.prints()["T-TILES"]
    result = plan.edit({"op": "move_item", "id": "T-TILES", "parent": "G-IT", "fingerprint": fp})
    assert [n for n, _ in result.writes] == ["wbs/40-it.yaml", "wbs/30-finishing.yaml"]
    first = src.index("  - id: T-TILES")
    stop = src.index("\r\n  - id: T-INSTALL")
    entry = src[first:stop]  # its lines, each with its CRLF
    # the source loses the entry and the blank line above it, the target gains both
    assert plan.text("wbs/30-finishing.yaml") == src[: first - 2] + src[stop:]
    assert plan.text("wbs/40-it.yaml") == dst + "\r\n" + entry
    assert plan.children("G-IT") == ["T-CABLING", "T-WIFI", "T-TILES"]
    assert plan.children("G-FINISH") == ["T-PAINT", "T-INSTALL", "T-INSPECT", "T-CLEAN",
                                         "M-HANDOVER"]
    [item] = [i for i in result.answer["items"] if i["id"] == "T-TILES"]
    assert item["change"] == "changed" and item["fingerprint"] == plan.prints()["T-TILES"]


def test_a_move_inside_a_group_and_deeper_reindents_the_lines() -> None:
    plan = Plan()
    plan.edit({"op": "move_item", "id": "T-CLEAN", "parent": "G-FINISH", "place_after": None})
    assert plan.children("G-FINISH")[0] == "T-CLEAN"
    plan.edit({"op": "move_item", "id": "T-SURVEY", "parent": "G-DESIGN"})
    assert plan.children("G-DESIGN") == ["T-DESIGN", "T-SURVEY"]
    text = plan.text("wbs/10-preparation.yaml").replace("\r\n", "\n")
    assert "\n      - id: T-SURVEY\n        name: Site survey\n" in text
    assert plan.model().wbs["T-SURVEY"].sizing_text == "2d"


def test_a_group_moved_to_the_top_level_gets_its_own_file() -> None:
    plan = Plan()
    result = plan.edit({"op": "move_item", "id": "G-DESIGN", "parent": None})
    assert dict(result.writes)["wbs/50-design.yaml"].startswith("id: G-DESIGN\r\nname: Design\r\n")
    assert plan.children(None)[:5] == ["G-PREP", "G-WORKS", "G-FINISH", "G-IT", "G-DESIGN"]
    assert plan.children("G-DESIGN") == ["T-DESIGN"]


def test_a_file_item_moved_under_a_group_removes_its_file() -> None:
    plan = Plan()
    result = plan.edit({"op": "move_item", "id": "G-IT", "parent": "G-FINISH",
                        "place_after": "T-INSPECT"})
    writes = dict(result.writes)
    assert writes["wbs/40-it.yaml"] is None
    assert [n for n, _ in result.writes][-1] == "wbs/40-it.yaml"
    assert plan.children("G-FINISH")[3:5] == ["T-INSPECT", "G-IT"]
    assert plan.children("G-IT") == ["T-CABLING", "T-WIFI"]
    text = plan.text("wbs/30-finishing.yaml").replace("\r\n", "\n")
    assert "\n  - id: G-IT\n    name: IT and home network\n    items:\n      - id: T-CABLING\n" in text


def test_a_file_item_moved_along_the_top_level_renames_its_file() -> None:
    plan = Plan()
    text = plan.text("wbs/40-it.yaml")
    result = plan.edit({"op": "move_item", "id": "G-IT", "parent": None, "place_after": None})
    assert dict(result.writes) == {"wbs/05-it-and-home-network.yaml": text,
                                   "wbs/40-it.yaml": None}
    assert plan.children(None)[0] == "G-IT"


def test_the_last_item_leaving_a_group_leaves_an_empty_group() -> None:
    plan = Plan()
    plan.edit({"op": "move_item", "id": "T-DESIGN", "parent": "G-PREP"})
    text = plan.text("wbs/10-preparation.yaml").replace("\r\n", "\n")
    assert "  - id: G-DESIGN\n    name: Design\n    type: group\n" in text
    assert plan.model().wbs["G-DESIGN"].kind.value == "group"
    plan.edit({"op": "move_item", "id": "T-DESIGN", "parent": "G-DESIGN"})
    assert plan.children("G-DESIGN") == ["T-DESIGN"]


def test_move_refusals() -> None:
    plan = Plan()
    plan.refused({"op": "move_item", "id": "G-PREP", "parent": "G-DESIGN"}, "NOT_ALLOWED")
    plan.refused({"op": "move_item", "id": "G-DESIGN", "parent": "G-DESIGN"}, "NOT_ALLOWED")
    plan.refused({"op": "move_item", "id": "T-PAINT", "parent": "T-TILES"}, "NOT_ALLOWED")
    plan.refused({"op": "move_item", "id": "T-PAINT", "parent": "G-IT",
                  "place_after": "T-TILES"}, "NOT_ALLOWED")
    plan.refused({"op": "move_item", "id": "S-JOBS", "parent": None}, "NOT_ALLOWED")
    plan.refused({"op": "move_item", "id": "T-NOPE", "parent": None}, "NOT_FOUND")
    plan.conflict({"op": "move_item", "id": "T-PAINT", "parent": None,
                   "fingerprint": "000000000000"})
    same = plan.apply({"op": "move_item", "id": "T-TILES", "parent": "G-FINISH",
                       "place_after": "T-PAINT"})
    assert same.status == 200 and same.writes == ()
