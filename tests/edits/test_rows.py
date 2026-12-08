"""Row operations: add_row, set_row_text, delete_rows, move_rows, indent_rows (R05, #213)."""

from __future__ import annotations

import pytest

from .conftest import Plan, lines_with_endings

pytestmark = pytest.mark.unit

READING_ROOM = ["Reading room"] + [f"TEC-{n:03d}" for n in range(6, 12)]


def values(plan: Plan) -> list[str]:
    return [row.value for row in plan.view.rows]


def indents(plan: Plan, names: list[str]) -> list[int]:
    return [plan.shown(name).indent for name in names]


def changed_lines(before: str | None, after: str | None) -> tuple[list[str], list[str]]:
    old, new = lines_with_endings(before), lines_with_endings(after)
    return [ln for ln in old if ln not in new], [ln for ln in new if ln not in old]


# ----------------------------------------------------------------------------- add_row


def test_add_title_at_the_top_is_one_new_line_after_the_rows_key(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "General"}
    )
    assert values(after)[:2] == ["General", "Commercial"]
    nl = "\r\n" if "\r\n" in any_plan.files.register else "\n"
    removed, added = changed_lines(any_plan.files.register, after.files.register)
    assert removed == [] and added == [f"  - {{title: General}}{nl}"]
    lines = lines_with_endings(after.files.register)
    assert lines[lines.index(f"rows:{nl}") + 1] == f"  - {{title: General}}{nl}"
    assert result.answer["rows"] == [{"index": 0, "fingerprint": after.view.row_prints[0]}]
    assert [name for name, _ in result.writes] == ["register.yaml"]


def test_add_note_below_the_last_row(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        {
            "op": "add_row",
            "kind": "note",
            "after": any_plan.row("ASM-002"),
            "indent": 2,
            "text": "Survey booked for March.",
        }
    )
    assert values(after)[-4:] == ["ASM-002", "Survey booked for March.", "TEC-031", "TEC-032"]
    assert after.shown("Survey booked for March.").indent == 2
    assert result.answer["rows"][0]["index"] == 47


def test_add_row_below_an_unarranged_record_writes_the_unarranged_rows_first(
    fixture_plan: Plan,
) -> None:
    result, after = fixture_plan.edit(
        {
            "op": "add_row",
            "kind": "note",
            "after": {"id": "TEC-032"},
            "indent": 1,
            "text": "Check with the fire officer.",
        }
    )
    assert values(after) == values(fixture_plan) + ["Check with the fire officer."]
    assert all(row.arranged for row in after.view.rows)
    assert [r.get("id") for r in result.answer["rows"]] == ["TEC-031", "TEC-032", None]
    _, added = changed_lines(fixture_plan.files.register, after.files.register)
    assert added == [
        "  - {req: TEC-031}\n",
        "  - {req: TEC-032}\n",
        "  - {note: Check with the fire officer., indent: 1}\n",
    ]


def test_add_row_deeper_than_allowed_is_refused_and_nothing_written(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(
        {
            "op": "add_row",
            "kind": "title",
            "after": fixture_plan.row("COM-001"),
            "indent": 3,
            "text": "X",
        }
    )
    assert result.status == 400
    assert result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"
    assert result.writes == () and result.texts == fixture_plan.files
    result, _ = fixture_plan.apply(
        {"op": "add_row", "kind": "title", "after": None, "indent": 1, "text": "X"}
    )
    assert result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"


def test_add_row_shallower_than_the_next_row_reduces_the_rows_below(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(
        {
            "op": "add_row",
            "kind": "title",
            "after": fixture_plan.row("Reading room"),
            "indent": 0,
            "text": "Interior",
        }
    )
    assert indents(after, ["Reading room", "Interior"]) == [1, 0]
    # TEC-006..TEC-011 were at 2 under Reading room; below an indent-0 title they can be 1 at most
    assert indents(after, READING_ROOM[1:]) == [1] * 6
    assert len(result.answer["rows"]) == 7
    assert indents(after, ["TEC-012"]) == [1]


def test_add_row_text_is_quoted_only_where_needed(fixture_plan: Plan) -> None:
    for text, line in [
        ("Plain words, with a comma", '"Plain words, with a comma"'),
        ("Note: ask the city", '"Note: ask the city"'),
        ("2027", '"2027"'),
        ("yes", '"yes"'),
        ("Phase A", "Phase A"),
        ("Two\nlines", '"Two\\nlines"'),
    ]:
        _, after = fixture_plan.edit(
            {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": text}
        )
        assert after.view.rows[0].value == text
        assert f"  - {{note: {line}}}\n" in lines_with_endings(after.files.register)


def test_add_row_with_blank_text_is_refused(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(
        {"op": "add_row", "kind": "note", "after": None, "indent": 0, "text": "   "}
    )
    assert result.answer["problem"]["code"] == "INVALID_VALUE"


# ----------------------------------------------------------------------------- set_row_text


def test_set_title_text_changes_one_line(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        {"op": "set_row_text", "row": any_plan.row("Reading room"), "text": "Reading rooms"}
    )
    removed, added = changed_lines(any_plan.files.register, after.files.register)
    nl = "\r\n" if "\r\n" in any_plan.files.register else "\n"
    assert removed == [f"  - {{title: Reading room, indent: 1}}{nl}"]
    assert added == [f"  - {{title: Reading rooms, indent: 1}}{nl}"]
    assert result.answer["rows"] == [{"index": 20, "fingerprint": after.view.row_prints[20]}]


def test_set_note_text_keeps_its_tags_and_indent(fixture_plan: Plan) -> None:
    note = "Clarify the retention percentage with the city before bidding."
    _, tagged = fixture_plan.edit(
        {"op": "set_tag", "row": fixture_plan.row(note), "column": "origin", "value": "Bid team"}
    )
    _, after = tagged.edit(
        {"op": "set_row_text", "row": tagged.row(note), "text": "Retention: 5%?"}
    )
    row = after.shown("Retention: 5%?")
    assert (row.indent, row.tags) == (1, {"origin": "Bid team"})


def test_set_row_text_on_a_requirement_row_is_not_allowed(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(
        {"op": "set_row_text", "row": fixture_plan.row("TEC-013"), "text": "x"}
    )
    assert result.status == 400 and result.answer["problem"]["code"] == "NOT_ALLOWED"


# ----------------------------------------------------------------------------- delete_rows


def test_delete_a_note(any_plan: Plan) -> None:
    note = "Clarify the retention percentage with the city before bidding."
    result, after = any_plan.edit({"op": "delete_rows", "rows": [any_plan.row(note)]})
    assert note not in values(after)
    assert (
        len(lines_with_endings(after.files.register))
        == len(lines_with_endings(any_plan.files.register)) - 1
    )
    assert "rows" not in result.answer  # nothing written, only a line removed


def test_delete_a_collapsed_title_moves_its_rows_up_one_level(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(
        {"op": "delete_rows", "rows": [fixture_plan.row("Reading room")]}
    )
    assert "Reading room" not in values(after)
    assert indents(after, READING_ROOM[1:]) == [1] * 6
    assert [r["id"] for r in result.answer["rows"]] == READING_ROOM[1:]


def test_delete_the_first_row(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit({"op": "delete_rows", "rows": [fixture_plan.row("Commercial")]})
    assert values(after)[0] == "COM-001"
    assert indents(after, ["COM-001", "COM-002", "COM-003"]) == [0, 0, 0]


def test_delete_nested_titles_moves_rows_up_once_per_deleted_title(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        {"op": "delete_rows", "rows": [fixture_plan.row("Project"), fixture_plan.row("Schedule")]}
    )
    assert indents(after, ["PRJ-001", "PRJ-004", "PRJ-005", "PRJ-010"]) == [0, 0, 0, 0]


def test_delete_rows_with_a_requirement_row_deletes_nothing(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(
        {
            "op": "delete_rows",
            "rows": [fixture_plan.row("Commercial"), fixture_plan.row("COM-001")],
        }
    )
    assert result.status == 400 and result.answer["problem"]["code"] == "NOT_ALLOWED"
    assert result.writes == ()


def test_delete_the_only_row_writes_an_empty_list() -> None:
    plan = Plan.of(None, "rows:\n  - {title: Only}\n")
    _, after = plan.edit({"op": "delete_rows", "rows": [plan.row("Only")]})
    assert after.files.register == "rows: []\n"


# ----------------------------------------------------------------------------- move_rows


def test_move_a_collapsed_title_with_its_rows_to_the_top(any_plan: Plan) -> None:
    rows = [any_plan.row(name) for name in READING_ROOM]
    result, after = any_plan.edit({"op": "move_rows", "rows": rows, "after": None})
    assert values(after)[:7] == READING_ROOM
    # the first row has indent 0: the title goes to 0 and its rows to 1
    assert indents(after, READING_ROOM) == [0, 1, 1, 1, 1, 1, 1]
    assert [r.get("id") for r in result.answer["rows"]] == [None, *READING_ROOM[1:]]


def test_rows_that_only_move_keep_their_line(any_plan: Plan) -> None:
    rows = [any_plan.row(name) for name in READING_ROOM]
    result, after = any_plan.edit(
        {"op": "move_rows", "rows": rows, "after": any_plan.row("COM-003")}
    )
    assert values(after)[5:12] == READING_ROOM
    assert indents(after, READING_ROOM) == [1, 2, 2, 2, 2, 2, 2]
    assert "rows" not in result.answer
    old = sorted(lines_with_endings(any_plan.files.register))
    assert sorted(lines_with_endings(after.files.register)) == old
    # the moved rows keep their fingerprints
    assert {any_plan.shown(n).fingerprint for n in READING_ROOM} == {
        after.shown(n).fingerprint for n in READING_ROOM
    }


def test_move_rows_in_the_order_shown_whatever_the_request_order(fixture_plan: Plan) -> None:
    rows = [fixture_plan.row("COM-003"), fixture_plan.row("COM-001")]
    _, after = fixture_plan.edit(
        {"op": "move_rows", "rows": rows, "after": fixture_plan.row("PRJ-010")}
    )
    position = values(after).index("PRJ-010")
    assert values(after)[position + 1 : position + 3] == ["COM-001", "COM-003"]


def test_move_the_last_row_to_the_top_and_the_first_to_the_end(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        {"op": "move_rows", "rows": [fixture_plan.row("ASM-002")], "after": None}
    )
    assert values(after)[0] == "ASM-002" and after.shown("ASM-002").indent == 0
    _, after = after.edit(
        {"op": "move_rows", "rows": [after.row("Commercial")], "after": after.row("TEC-030")}
    )
    shown = values(after)
    assert shown[shown.index("TEC-030") + 1] == "Commercial"
    # Commercial's rows stayed: they are now under ASM-002 (indent 0), so at most 1
    assert indents(after, ["COM-001", "COM-002"]) == [1, 1]


def test_move_below_one_of_the_moved_rows_is_not_allowed(fixture_plan: Plan) -> None:
    rows = [fixture_plan.row("COM-001"), fixture_plan.row("COM-002")]
    result, _ = fixture_plan.apply({"op": "move_rows", "rows": rows, "after": rows[1]})
    assert result.answer["problem"]["code"] == "NOT_ALLOWED"


def test_move_an_unarranged_record_writes_the_unarranged_rows_up_to_it(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(
        {"op": "move_rows", "rows": [{"id": "TEC-032"}], "after": fixture_plan.row("TEC-013")}
    )
    shown = values(after)
    assert shown[shown.index("TEC-013") + 1] == "TEC-032"
    assert shown[-1] == "TEC-031"
    assert all(row.arranged for row in after.view.rows)
    # indents are kept: an unarranged record is shown at 0 and stays there
    assert after.shown("TEC-032").indent == 0
    assert after.shown("TEC-014").indent == 1
    assert {r["id"] for r in result.answer["rows"]} == {"TEC-031", "TEC-032"}


def test_move_rows_reduces_rows_left_too_deep(fixture_plan: Plan) -> None:
    # moving only the title leaves its rows below PRJ-003, at most one deeper than it
    _, after = fixture_plan.edit(
        {"op": "move_rows", "rows": [fixture_plan.row("Reading room")], "after": None}
    )
    assert after.shown("Reading room").indent == 0
    assert indents(after, READING_ROOM[1:]) == [2] * 6  # below TEC-005 (indent 1)


# ----------------------------------------------------------------------------- indent_rows


def test_indent_a_row_one_level(any_plan: Plan) -> None:
    result, after = any_plan.edit(
        {"op": "indent_rows", "rows": [any_plan.row("TEC-012")], "delta": 1}
    )
    assert after.shown("TEC-012").indent == 2
    assert result.answer["rows"][0]["id"] == "TEC-012"
    removed, added = changed_lines(any_plan.files.register, after.files.register)
    assert len(removed) == len(added) == 1


def test_outdent_a_title_with_its_rows(fixture_plan: Plan) -> None:
    rows = [fixture_plan.row(name) for name in READING_ROOM]
    _, after = fixture_plan.edit({"op": "indent_rows", "rows": rows, "delta": -1})
    assert indents(after, READING_ROOM) == [0, 1, 1, 1, 1, 1, 1]


def test_outdent_to_zero_drops_the_indent_key(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(
        {"op": "indent_rows", "rows": [fixture_plan.row("PRJ-010")], "delta": -1}
    )
    assert "  - {req: PRJ-010, tags: {origin: RFT, category: Project}}\n" in lines_with_endings(
        after.files.register
    )


@pytest.mark.parametrize(
    ("name", "delta"),
    [("Commercial", 1), ("Commercial", -1), ("COM-001", 1), ("TEC-006", 1)],
)
def test_indent_not_allowed(fixture_plan: Plan, name: str, delta: int) -> None:
    result, _ = fixture_plan.apply(
        {"op": "indent_rows", "rows": [fixture_plan.row(name)], "delta": delta}
    )
    assert result.status == 400 and result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"
    assert result.writes == ()


def test_outdent_a_title_without_its_rows_is_refused(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(
        {"op": "indent_rows", "rows": [fixture_plan.row("Reading room")], "delta": -1}
    )
    assert result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"


def test_indent_refuses_the_whole_request_when_one_row_breaks_the_rule(fixture_plan: Plan) -> None:
    rows = [fixture_plan.row("TEC-012"), fixture_plan.row("Commercial")]
    result, _ = fixture_plan.apply({"op": "indent_rows", "rows": rows, "delta": 1})
    assert result.answer["problem"]["code"] == "INDENT_NOT_ALLOWED"
    assert result.writes == ()


def test_indent_an_unarranged_record(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(
        {"op": "indent_rows", "rows": [{"id": "TEC-031"}], "delta": 1}
    )
    assert after.shown("TEC-031").indent == 1 and after.shown("TEC-031").arranged
    assert not after.shown("TEC-032").arranged
    assert [r["id"] for r in result.answer["rows"]] == ["TEC-031"]
