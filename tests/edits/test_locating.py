"""Locating rows and records after other edits; conflicts (R05, #213)."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import Plan

pytestmark = pytest.mark.unit

NOTE = "Clarify the retention percentage with the city before bidding."


def rename(address: dict[str, Any], text: str) -> dict[str, Any]:
    return {"op": "set_row_text", "row": address, "text": text}


def test_a_row_is_found_after_rows_were_inserted_above_it(fixture_plan: Plan) -> None:
    address = fixture_plan.row("Schedule")  # index 9
    _, theirs = fixture_plan.edit(
        {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "Read me first."}
    )
    assert theirs.shown("Schedule").index == 10
    result, after = theirs.edit(rename(address, "Programme"))
    assert after.shown("Programme").index == 10
    assert result.answer["rows"] == [{"index": 10, "fingerprint": after.view.row_prints[10]}]


def test_a_row_is_found_after_it_was_moved(fixture_plan: Plan) -> None:
    address = fixture_plan.row(NOTE)
    _, theirs = fixture_plan.edit(
        {"op": "move_rows", "rows": [fixture_plan.row(NOTE)], "after": fixture_plan.row("PRJ-001")}
    )
    _, after = theirs.edit(rename(address, "Retention to be clarified."))
    assert after.shown("Retention to be clarified.").index == theirs.shown(NOTE).index


def test_a_row_whose_text_changed_is_a_conflict(fixture_plan: Plan) -> None:
    address = fixture_plan.row("Schedule")
    _, theirs = fixture_plan.edit(rename(address, "Timeline"))
    result, after = theirs.apply(rename(address, "Programme"))
    assert result.status == 409
    assert result.answer == {
        "conflict": {
            "item": {"kind": "row", "index": 9},
            "yours": "Programme",
            "theirs": "Timeline",
        }
    }
    assert result.writes == () and after.files == theirs.files


def test_a_row_that_is_gone_is_a_conflict_with_the_row_now_at_its_index(fixture_plan: Plan) -> None:
    address = fixture_plan.row(NOTE)
    _, theirs = fixture_plan.edit({"op": "delete_rows", "rows": [address]})
    result, _ = theirs.apply(rename(address, "x"))
    assert result.answer["conflict"] == {
        "item": {"kind": "row", "index": 3},
        "yours": "x",
        "theirs": None,  # index 3 now holds COM-003's row, which has no text of its own
    }
    result, _ = theirs.apply({"op": "delete_rows", "rows": [address]})
    assert result.status == 409 and result.answer["conflict"]["yours"] is None


def test_a_row_index_past_the_end_is_a_conflict_with_nothing_there(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(rename({"index": 99, "fingerprint": "0123456789ab"}, "x"))
    assert result.answer["conflict"] == {
        "item": {"kind": "row", "index": 99},
        "yours": "x",
        "theirs": None,
    }


def test_identical_rows_are_told_apart_by_index_only() -> None:
    plan = Plan.of(None, "rows:\n  - {note: Same}\n  - {title: T}\n  - {note: Same}\n")
    first, last = plan.view.rows[0], plan.view.rows[2]
    assert first.fingerprint == last.fingerprint
    _, after = plan.edit(rename({"index": 2, "fingerprint": last.fingerprint}, "Other"))
    assert [r.value for r in after.view.rows] == ["Same", "T", "Other"]
    # once a row is inserted above, index 2 is the title: two rows match, so it is a conflict
    _, moved = plan.edit({"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "X"})
    result, _ = moved.apply(rename({"index": 2, "fingerprint": last.fingerprint}, "Other"))
    assert result.status == 409


def test_an_unarranged_record_is_found_by_id_once_arranged(fixture_plan: Plan) -> None:
    address = fixture_plan.row("TEC-032")
    assert address == {"id": "TEC-032"}
    _, theirs = fixture_plan.edit(
        {"op": "move_rows", "rows": [address], "after": fixture_plan.row("TEC-013")}
    )
    assert theirs.shown("TEC-032").indent == 0  # a move keeps the row's indent
    result, after = theirs.edit({"op": "indent_rows", "rows": [address], "delta": 1})
    assert after.shown("TEC-032").indent == 1
    assert [r["id"] for r in result.answer["rows"]] == ["TEC-032"]


def test_an_unarranged_record_that_is_gone_is_a_conflict(fixture_plan: Plan) -> None:
    address = fixture_plan.row("TEC-031")
    _, theirs = fixture_plan.edit(
        {"op": "delete_requirement", "id": "TEC-031", "fingerprint": fixture_plan.rec("TEC-031")}
    )
    result, _ = theirs.apply({"op": "indent_rows", "rows": [address], "delta": 1})
    assert result.status == 409
    assert result.answer["conflict"] == {
        "item": {"kind": "row", "id": "TEC-031"},
        "yours": None,
        "theirs": None,
    }


def test_after_is_located_like_any_row(fixture_plan: Plan) -> None:
    after_address = fixture_plan.row(NOTE)
    _, theirs = fixture_plan.edit(rename(after_address, "Changed."))
    result, _ = theirs.apply(
        {"op": "add_row", "kind": "note", "after": after_address, "indent": 1, "text": "x"}
    )
    assert result.status == 409 and result.answer["conflict"]["item"] == {"kind": "row", "index": 3}


def test_a_requirement_is_located_by_id_even_after_it_moved_in_the_file(fixture_plan: Plan) -> None:
    fingerprint = fixture_plan.rec("PRJ-004")
    _, theirs = fixture_plan.edit(
        {"op": "delete_requirement", "id": "PRJ-001", "fingerprint": fixture_plan.rec("PRJ-001")}
    )
    assert theirs.rec("PRJ-004") == fingerprint  # its lines did not change
    _, after = theirs.edit(
        {
            "op": "set_field",
            "id": "PRJ-004",
            "fingerprint": fingerprint,
            "field": "status",
            "value": "Draft",
        }
    )
    assert next(r for r in after.view.records if r["id"] == "PRJ-004")["status"] == "Draft"


def test_chained_edits_using_the_answers_fingerprints(any_plan: Plan) -> None:
    """The viewer sends its next edit with the answer's fingerprints, before any snapshot."""
    plan = any_plan
    result, plan = plan.edit(
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": plan.row("COM-003"),
            "indent": 1,
            "statement": "New.",
        }
    )
    new_id = result.answer["created_id"]
    row = next(r for r in result.answer["rows"] if r.get("id") == new_id)
    record = next(r for r in result.answer["requirements"] if r["id"] == new_id)
    address = {"index": row["index"], "fingerprint": row["fingerprint"]}
    result, plan = plan.edit({"op": "set_tag", "row": address, "column": "origin", "value": "Bid"})
    address = {
        "index": result.answer["rows"][0]["index"],
        "fingerprint": result.answer["rows"][0]["fingerprint"],
    }
    result, plan = plan.edit({"op": "indent_rows", "rows": [address], "delta": 1})
    result, plan = plan.edit(
        {
            "op": "set_field",
            "id": new_id,
            "fingerprint": record["fingerprint"],
            "field": "status",
            "value": "Draft",
        }
    )
    fingerprint = result.answer["requirements"][0]["fingerprint"]
    result, plan = plan.edit(
        {
            "op": "set_field",
            "id": new_id,
            "fingerprint": fingerprint,
            "field": "statement",
            "value": "Newer.",
        }
    )
    fingerprint = result.answer["requirements"][0]["fingerprint"]
    _, plan = plan.edit({"op": "delete_requirement", "id": new_id, "fingerprint": fingerprint})
    assert new_id in plan.view.retired
    assert [r.value for r in plan.view.rows] == [r.value for r in any_plan.view.rows]
