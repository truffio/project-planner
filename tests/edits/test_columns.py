"""Tags and columns: set_tag, add_column, rename_column, move_column, remove_column (R05, #213)."""

from __future__ import annotations

import pytest

from project_planner.edits._ops import column_id_for

from .conftest import Plan, lines_with_endings

pytestmark = pytest.mark.unit

NOTE = "Clarify the retention percentage with the city before bidding."


def tag(plan: Plan, value: str, column: str, text: str | None) -> dict:
    return {"op": "set_tag", "row": plan.row(value), "column": column, "value": text}


# ----------------------------------------------------------------------------- set_tag


def test_set_a_tag_rewrites_only_that_row(any_plan: Plan) -> None:
    result, after = any_plan.edit(tag(any_plan, "ASM-001", "origin", "Bid team"))
    assert after.shown("ASM-001").tags == {"origin": "Bid team", "category": "Project"}
    old = lines_with_endings(any_plan.files.register)
    new = lines_with_endings(after.files.register)
    nl = "\r\n" if "\r\n" in old[0] else "\n"
    assert [(a, b) for a, b in zip(old, new, strict=True) if a != b] == [
        (
            f"  - {{req: ASM-001, indent: 1, tags: {{category: Project}}}}{nl}",
            f"  - {{req: ASM-001, indent: 1, tags: {{origin: Bid team, category: Project}}}}{nl}",
        )
    ]
    assert result.answer["rows"] == [
        {"index": 13, "fingerprint": after.view.row_prints[13], "id": "ASM-001"}
    ]


def test_change_and_clear_tags_on_titles_and_notes(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit(tag(fixture_plan, "Commercial", "origin", "Brief"))
    assert after.shown("Commercial").tags == {"origin": "Brief"}
    _, after = after.edit(tag(after, "Commercial", "origin", None))
    assert "  - {title: Commercial}\n" in lines_with_endings(after.files.register)
    _, after = after.edit(tag(after, NOTE, "category", "Commercial"))
    assert after.shown(NOTE).tags == {"category": "Commercial"}


def test_clearing_a_tag_that_is_not_set_writes_nothing(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply(tag(fixture_plan, NOTE, "origin", None))
    assert result.status == 200 and result.writes == ()


def test_tag_values_read_back_as_written(fixture_plan: Plan) -> None:
    for text in ["2027", "yes", "a, b", "x: y", "Tom's", "{x}"]:
        _, after = fixture_plan.edit(tag(fixture_plan, "COM-001", "origin", text))
        assert after.shown("COM-001").tags["origin"] == text


def test_tag_an_unarranged_record(fixture_plan: Plan) -> None:
    result, after = fixture_plan.edit(tag(fixture_plan, "TEC-032", "origin", "Brief"))
    assert after.shown("TEC-032").tags == {"origin": "Brief"}
    assert after.shown("TEC-031").arranged and after.shown("TEC-031").tags == {}
    assert [r["id"] for r in result.answer["rows"]] == ["TEC-031", "TEC-032"]


def test_tag_in_a_removed_column_is_a_conflict(fixture_plan: Plan) -> None:
    request = tag(fixture_plan, "COM-001", "origin", "Brief")
    _, theirs = fixture_plan.edit({"op": "remove_column", "id": "origin"})
    result, _ = theirs.apply(request)
    assert result.status == 409
    assert result.answer["conflict"]["item"] == {"kind": "row", "index": 1}
    result, _ = fixture_plan.apply(tag(fixture_plan, "COM-001", "owner", "Jo"))
    assert result.answer["conflict"] == {
        "item": {"kind": "column", "id": "owner"},
        "yours": "Jo",
        "theirs": None,
    }


def test_tag_on_a_row_changed_by_someone_else_is_a_conflict(fixture_plan: Plan) -> None:
    request = tag(fixture_plan, "COM-001", "origin", "Brief")
    _, theirs = fixture_plan.edit(tag(fixture_plan, "COM-001", "origin", "Tender"))
    result, _ = theirs.apply(request)
    assert result.answer["conflict"] == {
        "item": {"kind": "row", "index": 1},
        "yours": "Brief",
        "theirs": "Tender",
    }


# ----------------------------------------------------------------------------- add_column


def test_add_a_column_at_the_end(any_plan: Plan) -> None:
    result, after = any_plan.edit({"op": "add_column", "name": "Owner"})
    assert result.answer == {"ok": True, "created_id": "owner"}
    assert after.view.columns == [
        ("origin", "Origin"),
        ("category", "Category"),
        ("owner", "Owner"),
    ]
    nl = "\r\n" if "\r\n" in any_plan.files.register else "\n"
    lines = lines_with_endings(after.files.register)
    assert lines[3:6] == [
        f"  - {{id: origin, name: Origin}}{nl}",
        f"  - {{id: category, name: Category}}{nl}",
        f"  - {{id: owner, name: Owner}}{nl}",
    ]


@pytest.mark.parametrize(
    ("at", "order"),
    [
        (0, ["due_date", "origin", "category"]),
        (1, ["origin", "due_date", "category"]),
        (9, ["origin", "category", "due_date"]),
    ],
)
def test_add_a_column_at_a_position(fixture_plan: Plan, at: int, order: list[str]) -> None:
    _, after = fixture_plan.edit({"op": "add_column", "name": "Due date", "at": at})
    assert [c for c, _ in after.view.columns] == order


@pytest.mark.parametrize("name", ["Origin", "origin", "  ORIGIN ", "Category"])
def test_a_column_name_already_used_is_refused(fixture_plan: Plan, name: str) -> None:
    result, _ = fixture_plan.apply({"op": "add_column", "name": name})
    assert result.answer["problem"]["code"] == "COLUMN_NAME_TAKEN"
    assert result.writes == ()


def test_column_ids_from_names() -> None:
    assert column_id_for("Due date", set()) == "due_date"
    assert column_id_for("Coût (€)", set()) == "cout"
    assert column_id_for("Категория", set()) == "column"
    assert column_id_for("Origin!", {"origin"}) == "origin_2"
    assert column_id_for("Origin?", {"origin", "origin_2"}) == "origin_3"
    assert column_id_for("2027", set()) == "2027"


def test_a_new_column_id_avoids_stale_tag_keys() -> None:
    plan = Plan.of(None, "columns: []\nrows:\n  - {title: T}\n")
    # a tag in an undeclared column (reported by the loader) must not be adopted
    plan = Plan.of(None, "rows:\n  - {title: T, tags: {owner: Jo}}\n")
    result, after = plan.apply({"op": "add_column", "name": "Owner"})
    assert result.answer["created_id"] == "owner_2"
    assert after.view.columns == [("owner_2", "Owner")]


def test_add_a_column_quotes_a_name_that_needs_it(fixture_plan: Plan) -> None:
    _, after = fixture_plan.edit({"op": "add_column", "name": "Risk: level"})
    assert after.view.columns[-1] == ("risk_level", "Risk: level")


# ----------------------------------------------------------------------------- rename_column


def test_rename_a_column_changes_one_line_and_keeps_the_tags(any_plan: Plan) -> None:
    _, after = any_plan.edit({"op": "rename_column", "id": "category", "name": "Theme"})
    assert after.view.columns == [("origin", "Origin"), ("category", "Theme")]
    assert after.shown("COM-001").tags == any_plan.shown("COM-001").tags
    old = lines_with_endings(any_plan.files.register)
    new = lines_with_endings(after.files.register)
    assert sum(a != b for a, b in zip(old, new, strict=True)) == 1


def test_rename_to_another_columns_name_is_refused_but_case_changes_are_fine(
    fixture_plan: Plan,
) -> None:
    result, _ = fixture_plan.apply({"op": "rename_column", "id": "category", "name": "origin"})
    assert result.answer["problem"]["code"] == "COLUMN_NAME_TAKEN"
    _, after = fixture_plan.edit({"op": "rename_column", "id": "category", "name": "CATEGORY"})
    assert after.view.columns[1] == ("category", "CATEGORY")


def test_rename_a_removed_column_is_a_conflict(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply({"op": "rename_column", "id": "owner", "name": "Owner"})
    assert result.status == 409
    assert result.answer["conflict"] == {
        "item": {"kind": "column", "id": "owner"},
        "yours": "Owner",
        "theirs": None,
    }


# ----------------------------------------------------------------------------- move_column


@pytest.mark.parametrize(
    ("column", "to", "order"),
    [
        ("category", 0, ["category", "origin"]),
        ("origin", 1, ["category", "origin"]),
        ("origin", 7, ["category", "origin"]),
    ],
)
def test_move_a_column(fixture_plan: Plan, column: str, to: int, order: list[str]) -> None:
    _, after = fixture_plan.edit({"op": "move_column", "id": column, "to": to})
    assert [c for c, _ in after.view.columns] == order
    assert sorted(lines_with_endings(after.files.register)) == sorted(
        lines_with_endings(fixture_plan.files.register)
    )


def test_move_a_column_to_where_it_is_writes_nothing(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply({"op": "move_column", "id": "origin", "to": 0})
    assert result.status == 200 and result.writes == ()


# ----------------------------------------------------------------------------- remove_column


def test_remove_a_column_and_its_tags(any_plan: Plan) -> None:
    result, after = any_plan.edit({"op": "remove_column", "id": "origin"})
    assert after.view.columns == [("category", "Category")]
    assert all("origin" not in row.tags for row in after.view.rows)
    rewritten = {r["index"] for r in result.answer["rows"]}
    with_origin = {r.index for r in any_plan.view.rows if "origin" in r.tags}
    assert rewritten == with_origin
    assert after.shown("COM-001").tags == {"category": "Commercial"}
    assert "  - {title: Commercial}" in after.files.register


def test_remove_a_column_already_gone_answers_ok(fixture_plan: Plan) -> None:
    result, _ = fixture_plan.apply({"op": "remove_column", "id": "owner"})
    assert result.status == 200 and result.answer == {"ok": True} and result.writes == ()


def test_remove_the_last_column_leaves_an_empty_list() -> None:
    plan = Plan.of(
        None,
        "columns:\n  - {id: a, name: A}  # the only one\nrows:\n  - {title: T, tags: {a: x}}\n",
    )
    _, after = plan.edit({"op": "remove_column", "id": "a"})
    assert after.files.register == "columns: []\nrows:\n  - {title: T}\n"
