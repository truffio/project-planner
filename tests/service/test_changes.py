"""Items and summary of the ``changed`` event (M09, ``contract/events.md``, "Changes and their
authors"): phrases, counts, order, singular and plural, and items derived for the operations
whose answers carry none yet. Every event built here is checked against ``ChangedEvent``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from project_planner.service.changes import (
    describe_files,
    describe_write,
    is_plan_file,
    operations_of,
)

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_SCHEMA = json.loads((ROOT / "contract" / "snapshot.schema.json").read_text("utf-8"))
EVENT = jsonschema.Draft202012Validator(
    {"$ref": "#/$defs/ChangedEvent", "$defs": SNAPSHOT_SCHEMA["$defs"]}
)

SNAPSHOT: dict[str, Any] = {
    "project": {"id": "RENO"},
    "rows": [
        {"id": "G-PREP", "wbs": "1", "parent": None, "kind": "group", "name": "Preparation"},
        {"id": "T-SURVEY", "wbs": "1.1", "parent": "G-PREP", "kind": "task", "name": "Survey"},
        {"id": "G-WORKS", "wbs": "2", "parent": None, "kind": "group", "name": "Building works"},
        {"id": "T-DEMO", "wbs": "2.1", "parent": "G-WORKS", "kind": "task", "name": "Strip-out"},
        {"id": "T-PLUMB", "wbs": "2.2", "parent": "G-WORKS", "kind": "task", "name": "Plumbing"},
    ],
    "requirements": {
        "records": [
            {"id": "REQ-001", "kind": "requirement"},
            {"id": "ASM-001", "kind": "assumption"},
        ]
    },
}


def summary(request: dict[str, Any], answer: dict[str, Any] | None = None) -> str:
    items, text = describe_write(request, answer or {"ok": True}, SNAPSHOT)
    EVENT.validate({"author": "assistant", "items": items, "summary": text, "files": []})
    return text


def batch(*ops: dict[str, Any]) -> dict[str, Any]:
    return {"op": "batch", "ops": list(ops)}


def test_first_wbs_in_one_batch_names_parents_with_their_numbers() -> None:
    request = batch(
        {"op": "add_item", "kind": "group", "parent": "G-WORKS", "name": "Handover", "label": "h"},
        {"op": "add_item", "kind": "task", "parent": "@h", "name": "Clean"},
        {"op": "add_item", "kind": "task", "parent": "@h", "name": "Keys"},
        {"op": "set_sizing", "id": "@h", "duration": "1d"},
        {"op": "add_dependency", "predecessor": "T-DEMO", "successor": "@h"},
        {"op": "set_assignment", "task": "T-DEMO", "person": "P-ANA", "percent": 50},
    )
    answer = {"ok": True, "created": [{"index": 0, "label": "h", "id": "G-001"}]}
    assert summary(request, answer) == (
        "1 group added under 2 Building works · 2 tasks added under 2.3 Handover · "
        "1 sizing changed · 1 dependency added · 1 assignment changed"
    )


@pytest.mark.parametrize(
    ("op", "expected"),
    [
        (
            {"op": "add_item", "kind": "milestone", "parent": None, "name": "M"},
            "1 milestone added at the top level",
        ),
        (
            {
                "op": "add_item",
                "kind": "task",
                "parent": "G-PREP",
                "place_after": None,
                "name": "x",
            },
            "1 task added under 1 Preparation",
        ),
        ({"op": "set_item", "id": "T-DEMO", "name": "Demolition"}, "1 item renamed"),
        ({"op": "set_item", "id": "T-DEMO", "description": "d"}, "1 item changed"),
        ({"op": "move_item", "id": "T-DEMO", "parent": "G-PREP"}, "1 item moved"),
        ({"op": "delete_item", "id": "G-WORKS", "confirmed": True}, "1 item deleted"),
        ({"op": "clear_sizing", "id": "T-DEMO"}, "1 sizing cleared"),
        ({"op": "remove_dependency", "predecessor": "a", "successor": "b"}, "1 dependency removed"),
        ({"op": "set_need", "task": "T-DEMO", "role": "r", "count": 1}, "1 staffing need changed"),
        ({"op": "remove_assignment", "task": "T", "person": "P"}, "1 assignment removed"),
        ({"op": "add_series", "name": "S"}, "1 sprint series added"),
        ({"op": "remove_track", "id": "C"}, "1 track removed"),
        ({"op": "move_backlog_item", "id": "F"}, "1 backlog item moved"),
        ({"op": "delete_backlog_item", "id": "F"}, "1 backlog item removed"),
        ({"op": "place_item", "item": "F", "sprint": "C1"}, "1 placement changed"),
        ({"op": "set_setting", "key": "name", "value": "x"}, "settings changed"),
        ({"op": "set_calendar", "key": "hours_per_day", "value": "7"}, "calendar changed"),
        ({"op": "add_person", "name": "Fay"}, "1 person added"),
        ({"op": "delete_person", "id": "P-ANA", "fingerprint": "f"}, "1 person removed"),
        (
            {"op": "confirm_values", "values": [{"item": "a", "field": "b"}] * 3},
            "3 values confirmed",
        ),
        (
            {
                "op": "add_requirement",
                "kind": "assumption",
                "after": None,
                "indent": 0,
                "statement": "s",
            },
            "1 assumption added",
        ),
        (
            {
                "op": "set_field",
                "id": "ASM-001",
                "fingerprint": "f",
                "field": "status",
                "value": "x",
            },
            "1 assumption changed",
        ),
        (
            {"op": "delete_requirement", "id": "REQ-001", "fingerprint": "f"},
            "1 requirement deleted",
        ),
        ({"op": "move_rows", "rows": [], "after": None}, "register rearranged"),
        ({"op": "rename_column", "id": "c", "name": "n"}, "1 column changed"),
    ],
)
def test_one_phrase_per_operation(op: dict[str, Any], expected: str) -> None:
    assert summary(op) == expected


def test_counts_are_plural_and_kinds_keep_their_first_order() -> None:
    request = batch(
        {"op": "add_dependency", "predecessor": "a", "successor": "b"},
        {"op": "add_person", "name": "A"},
        {"op": "add_dependency", "predecessor": "c", "successor": "d"},
        {"op": "add_person", "name": "B"},
        {"op": "set_tag", "row": {"id": "REQ-001"}, "column": "c", "value": "v"},
        {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "t"},
    )
    assert summary(request) == "2 dependencies added · 2 people added · register rearranged"


def test_items_come_from_the_answer_when_given() -> None:
    answer = {
        "ok": True,
        "items": [
            {"kind": "task", "id": "T-001", "change": "added", "fingerprint": "abc"},
            {"kind": "group", "id": "G-WORKS", "change": "changed"},
        ],
    }
    items, _ = describe_write(
        {"op": "add_item", "kind": "task", "parent": "G-WORKS", "name": "x"}, answer, SNAPSHOT
    )
    assert items == [
        {"kind": "task", "id": "T-001", "change": "added"},
        {"kind": "group", "id": "G-WORKS", "change": "changed"},
    ]


def test_items_are_derived_for_the_register_calendar_and_people_operations() -> None:
    def items(request: dict[str, Any], answer: dict[str, Any]) -> list[dict[str, Any]]:
        return describe_write(request, {"ok": True, **answer}, SNAPSHOT)[0]

    assert items(
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": None,
            "indent": 0,
            "statement": "s",
        },
        {"created_id": "REQ-040", "rows": [{"index": 0, "fingerprint": "f1", "id": "REQ-040"}]},
    ) == [{"kind": "requirement", "id": "REQ-040", "change": "added"}]
    assert items(
        {"op": "set_row_text", "row": {"index": 0, "fingerprint": "old"}, "text": "t"},
        {"rows": [{"index": 0, "fingerprint": "new"}]},
    ) == [{"kind": "register_row", "id": "new", "change": "changed"}]
    assert items({"op": "delete_rows", "rows": [{"index": 3, "fingerprint": "gone"}]}, {}) == [
        {"kind": "register_row", "id": "gone", "change": "deleted"}
    ]
    assert items({"op": "add_column", "name": "Due"}, {"created_id": "due"}) == [
        {"kind": "column", "id": "due", "change": "added"}
    ]
    assert items({"op": "set_calendar", "key": "hours_per_day", "value": "7"}, {}) == [
        {"kind": "calendar", "id": "RENO", "change": "changed"}
    ]
    assert items(
        {"op": "set_person", "id": "P-ANA", "fingerprint": "f", "field": "name", "value": "A"}, {}
    ) == [{"kind": "person", "id": "P-ANA", "change": "changed"}]
    assert items({"op": "unknown_op"}, {}) == []


def test_without_a_snapshot_the_summary_still_reads() -> None:
    items, text = describe_write(
        {"op": "add_item", "kind": "task", "parent": "G-X", "name": "x"}, {"ok": True}, None
    )
    assert text == "1 task added under G-X" and items == []


def test_file_summaries_and_plan_files() -> None:
    assert describe_files(["wbs/30-fitout.yaml"]) == "wbs/30-fitout.yaml changed"
    assert describe_files(["plan.yaml", "register.yaml"]) == "2 files changed"
    for rel in (
        "plan.yaml",
        "wbs/10-a.yaml",
        "requirements.yaml",
        "register.yaml",
        "backlog.yaml",
        "sprints.yaml",
        "requirements/L1.md",
    ):
        assert is_plan_file(rel), rel
    for rel in (
        "brief.md",
        "wbs/notes.txt",
        "wbs/sub/x.yaml",
        ".planner/service.json",
        "AGENTS.md",
    ):
        assert not is_plan_file(rel), rel
    assert operations_of({"op": "batch", "ops": [{"op": "a"}, 3]}) == [{"op": "a"}]
