"""Batches (M07, #329, D63): all or nothing, the refused operation's index, labels, one write
per file in a safe order, and the registry other operation modules plug into."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Mapping
from typing import Any

import pytest

from project_planner.edits import PlanFiles, PlanTexts, apply, apply_change
from project_planner.edits import batch as batch_module
from project_planner.edits._records import Records
from project_planner.edits._yaml import parse_doc
from project_planner.edits.batch import Operation, Step, item_nodes, register_operation, safe_order
from project_planner.edits.dependents import wbs_item_dependents
from project_planner.edits.plan_settings import person_fingerprints

from .conftest import ANSWER_SCHEMA, fixture_files
from .test_dependents import fixture_files as assistant_files

_STATUS_OF = {"ok": 200, "problem": 400, "conflict": 409}


def run(files: PlanFiles, request: dict[str, Any]) -> Any:
    result = apply_change(files, request)
    ANSWER_SCHEMA.validate(result.answer)
    assert result.status == _STATUS_OF[next(iter(result.answer))], result.answer
    if result.status != 200:
        assert result.writes == () and result.files is files
    names = [n for n, _ in result.writes]
    assert len(names) == len(set(names))  # one write per file
    for name, text in result.writes:
        assert text != files.text(name)
        assert result.files.text(name) == text
    return result


@pytest.fixture
def plan() -> PlanFiles:
    return assistant_files()


def record_print(files: PlanFiles, record_id: str) -> str:
    records = Records(parse_doc("requirements.yaml", files.text("requirements.yaml") or ""))
    return records.by_id[record_id].entry.fingerprint


def rows(files: PlanFiles) -> list[tuple[str, str]]:
    part = parse_doc("register.yaml", files.text("register.yaml") or "").list_part("rows")
    doc = parse_doc("register.yaml", files.text("register.yaml") or "")
    return [(doc.tf.lines[e.first - 1].strip(), e.fingerprint) for e in part.entries]


def row_ref(files: PlanFiles, line: str) -> dict[str, Any]:
    for index, (text, fp) in enumerate(rows(files)):
        if text == line:
            return {"index": index, "fingerprint": fp}
    raise KeyError(line)


def status_draft(files: PlanFiles, record_id: str, value: str = "Draft") -> dict[str, Any]:
    return {
        "op": "set_field",
        "id": record_id,
        "fingerprint": record_print(files, record_id),
        "field": "status",
        "value": value,
    }


# ------------------------------------------------------------------ all or nothing


def test_a_refused_operation_writes_nothing_and_gives_its_index(plan: PlanFiles) -> None:
    ops = [
        status_draft(plan, "REQ-001"),
        {"op": "add_person", "name": "Zoe"},
        {
            "op": "set_field",
            "id": "REQ-002",
            "fingerprint": record_print(plan, "REQ-002"),
            "field": "statement",
            "value": "  ",
        },
        status_draft(plan, "REQ-005"),
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    problem = result.answer["problem"]
    assert (result.status, problem["code"], problem["index"]) == (400, "INVALID_VALUE", 2)
    assert problem["message"].startswith("Change 3 of 4 (set_field): ")
    assert problem["message"].endswith("Nothing was saved.")


def test_a_conflict_writes_nothing_and_gives_its_index(plan: PlanFiles) -> None:
    ops = [
        status_draft(plan, "REQ-001"),
        {**status_draft(plan, "REQ-002"), "fingerprint": "0" * 12},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 409
    assert result.answer["conflict"]["index"] == 1
    assert result.answer["conflict"]["item"] == {"kind": "requirement", "id": "REQ-002"}


def test_needs_confirmation_inside_a_batch_gives_its_index(plan: PlanFiles) -> None:
    fp = person_fingerprints(plan.text("plan.yaml") or "")["P-BEN"]
    ops = [status_draft(plan, "REQ-001"), {"op": "delete_person", "id": "P-BEN", "fingerprint": fp}]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.answer["problem"]["code"] == "NEEDS_CONFIRMATION"
    assert result.answer["problem"]["index"] == 1


@pytest.mark.parametrize(
    ("request_", "index", "words"),
    [
        ({"op": "batch", "ops": []}, None, "non-empty list"),
        ({"op": "batch", "ops": [{"op": "add_person", "name": "A"}], "x": 1}, None, "unknown key"),
        (
            {"op": "batch", "ops": [{"op": "add_person", "name": "A"}, {"op": "batch", "ops": []}]},
            1,
            "cannot hold another batch",
        ),
        ({"op": "batch", "ops": [{"op": "add_person", "name": "A"}, {"op": "fly"}]}, 1, "op:"),
        (
            {
                "op": "batch",
                "ops": [{"op": "set_person", "id": "@z", "field": "role", "value": "x"}],
            },
            0,
            '"@z" names no earlier change',
        ),
        (
            {
                "op": "batch",
                "ops": [
                    {"op": "add_person", "name": "A", "label": "z"},
                    {"op": "add_person", "name": "B", "label": "z"},
                ],
            },
            1,
            "used twice",
        ),
        (
            {
                "op": "batch",
                "ops": [
                    {"op": "set_person", "id": "@z", "field": "role", "value": "x"},
                    {"op": "add_person", "name": "A", "label": "z"},
                ],
            },
            0,
            "names no earlier change",
        ),
        (
            {
                "op": "batch",
                "ops": [
                    {
                        "op": "add_row",
                        "kind": "title",
                        "after": None,
                        "indent": 0,
                        "text": "T",
                        "label": "t",
                    },
                    {"op": "set_person", "id": "@t", "field": "role", "value": "x"},
                ],
            },
            1,
            "is a title",
        ),
        (
            {"op": "batch", "ops": [{"op": "add_person", "name": "A", "label": "no spaces"}]},
            0,
            "label",
        ),
    ],
)
def test_bad_batches_are_invalid_requests(
    plan: PlanFiles, request_: dict[str, Any], index: int | None, words: str
) -> None:
    result = run(plan, request_)
    problem = result.answer["problem"]
    assert problem["code"] == "INVALID_REQUEST"
    assert problem.get("index") == index
    assert words in problem["message"]


# ------------------------------------------------------------------ later operations see earlier


def test_labels_name_what_earlier_operations_created(plan: PlanFiles) -> None:
    ops = [
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": {"id": "REQ-020"},
            "indent": 2,
            "statement": "Protect the floors.",
            "label": "floors",
        },
        {"op": "set_field", "id": "@floors", "field": "status", "value": "Draft"},
        {
            "op": "add_row",
            "kind": "note",
            "after": {"id": "@floors"},
            "indent": 2,
            "text": "From rfp.md 2.3",
            "label": "n",
        },
        {"op": "set_row_text", "row": {"id": "@n"}, "text": "From rfp.md section 2.3"},
        {"op": "add_person", "name": "Zoe", "label": "zoe"},
        {"op": "set_person", "id": "@zoe", "field": "role", "value": "Helper"},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 200, result.answer
    created = result.answer["created"]
    assert [(c["index"], c["label"]) for c in created] == [(0, "floors"), (2, "n"), (4, "zoe")]
    assert created[0]["id"] == "REQ-032" and created[2]["id"] == "P-ZOE"
    after = result.files
    req = after.text("requirements.yaml") or ""
    assert "  - id: REQ-032\n    statement: Protect the floors.\n    status: Draft\n" in req
    lines = [line for line, _ in rows(after)]
    assert lines[10:12] == [
        "- {req: REQ-032, indent: 2}",
        "- {note: From rfp.md section 2.3, indent: 2}",
    ]
    assert "  - id: P-ZOE\n    name: Zoe\n    role: Helper\n" in (after.text("plan.yaml") or "")
    items = {(i["kind"], i["id"], i["change"]) for i in result.answer["items"]}
    assert {("requirement", "REQ-032", "added"), ("person", "P-ZOE", "added")} <= items
    notes = [i for i in result.answer["items"] if i["kind"] == "register_row"]
    assert [(i["change"], i["id"]) for i in notes] == [("added", rows(after)[11][1])]
    assert result.answer["requirements"] == [
        {"id": "REQ-032", "fingerprint": record_print(after, "REQ-032")}
    ]


def test_a_fingerprint_read_before_the_batch_still_matches(plan: PlanFiles) -> None:
    first = status_draft(plan, "REQ-001")
    second = {**status_draft(plan, "REQ-001"), "field": "rationale", "value": "Unsafe."}
    note = row_ref(plan, '- {note: "Ask the contractor how the inspection is booked.", indent: 1}')
    ops = [
        first,
        second,  # same fingerprint as read before the batch
        {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "Top"},
        {"op": "set_row_text", "row": note, "text": "Ask how the inspection is booked."},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 200, result.answer
    req = result.files.text("requirements.yaml") or ""
    assert "    rationale: Unsafe.\n    status: Draft\n" in req
    assert rows(result.files)[0][0] == "- {title: Top}"
    assert rows(result.files)[-1][0] == "- {note: Ask how the inspection is booked., indent: 1}"


def test_a_stale_fingerprint_is_still_a_conflict_in_a_batch(plan: PlanFiles) -> None:
    ops = [
        status_draft(plan, "REQ-001"),
        {**status_draft(plan, "REQ-001"), "fingerprint": "f" * 12},
    ]
    assert run(plan, {"op": "batch", "ops": ops}).status == 409


def test_a_batch_gives_the_same_files_as_its_operations_one_by_one(plan: PlanFiles) -> None:
    ops = [
        status_draft(plan, "REQ-001"),
        {"op": "add_column", "name": "Phase", "label": "phase"},
        {"op": "set_calendar", "key": "hours_per_day", "value": "7.5", "fingerprint": None},
        {"op": "add_person", "name": "Ugo", "role": "Labourer"},
    ]
    from project_planner.edits.plan_settings import calendar_fingerprint

    ops[2]["fingerprint"] = calendar_fingerprint(plan.text("plan.yaml") or "")
    together = run(plan, {"op": "batch", "ops": ops})
    assert together.status == 200, together.answer
    state = plan
    for op in ops:
        one = run(state, {k: v for k, v in op.items() if k != "label"})
        assert one.status == 200, one.answer
        state = one.files
    assert dict(together.files.texts) == dict(state.texts)
    assert sorted(n for n, _ in together.writes) == [
        "plan.yaml",
        "register.yaml",
        "requirements.yaml",
    ]


def test_a_requirement_added_then_deleted_leaves_nothing_but_its_retired_id(
    plan: PlanFiles,
) -> None:
    ops = [
        {
            "op": "add_requirement",
            "kind": "assumption",
            "after": None,
            "indent": 0,
            "statement": "Temporary.",
            "label": "tmp",
        },
        {"op": "delete_requirement", "id": "@tmp", "confirmed": True},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 200, result.answer
    assert result.files.text("requirements.yaml") == plan.text("requirements.yaml")
    assert (result.files.text("register.yaml") or "").endswith("retired_ids: [ASM-002]\n")
    assert [n for n, _ in result.writes] == ["register.yaml"]
    assert "items" not in result.answer or all(i["id"] != "ASM-002" for i in result.answer["items"])


def test_staffing_joins_a_batch_and_sees_a_person_added_before(plan: PlanFiles) -> None:
    from project_planner.edits.confirm import PlanFiles as ItemFiles

    task_print = ItemFiles(dict(plan.texts)).items["T-WIFI"].fingerprint
    ops = [
        {"op": "add_person", "name": "Zoe", "label": "zoe"},
        {
            "op": "set_assignment",
            "task": "T-WIFI",
            "person": "@zoe",
            "percent": "50",
            "fingerprint": task_print,
            "origin": {"kind": "proposed", "note": "a half day"},
        },
        # the same fingerprint, read before the batch, still names the task
        {
            "op": "set_need",
            "task": "T-WIFI",
            "role": "Network installer",
            "fingerprint": task_print,
        },
    ]
    result = apply_change(
        plan, {"op": "batch", "ops": ops}, author="assistant", today=dt.date(2026, 12, 13)
    )
    ANSWER_SCHEMA.validate(result.answer)
    assert result.status == 200, result.answer
    # the person is written before the task that names them
    assert [n for n, _ in result.writes] == ["plan.yaml", "wbs/40-it.yaml"]
    it = result.files.text("wbs/40-it.yaml") or ""
    assert "P-ZOE" in it and "by: assistant" in it and "2026-12-13" in it
    assert "Network installer" in it
    loaded = result.files.plan()
    assert "T-WIFI/P-ZOE" in loaded.assignments
    items = {(i["kind"], i["id"], i["change"]) for i in result.answer["items"]}
    assert {("person", "P-ZOE", "added"), ("task", "T-WIFI", "changed")} <= items


def test_a_staffing_refusal_in_a_batch_writes_nothing(plan: PlanFiles) -> None:
    ops = [
        {"op": "add_person", "name": "Zoe"},
        {"op": "set_assignment", "task": "T-NOPE", "person": "P-ANA", "percent": "50"},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.answer["problem"]["index"] == 1
    assert result.answer["problem"]["code"] == "NOT_FOUND"


# ------------------------------------------------------------------ single operations


@pytest.mark.parametrize(
    "request_",
    [
        {"op": "add_row", "kind": "title", "after": None, "indent": 0, "text": "New"},
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": None,
            "indent": 0,
            "statement": "S",
        },
        {"op": "add_column", "name": "Phase"},
        {"op": "remove_column", "id": "nope"},
    ],
)
def test_a_single_operation_writes_what_apply_writes(request_: dict[str, Any]) -> None:
    texts = fixture_files()
    old = apply(texts, request_)
    files = PlanFiles({"requirements.yaml": texts.requirements, "register.yaml": texts.register})
    new = run(files, request_)
    assert new.status == old.status
    assert dict(new.writes) == dict(old.writes)
    assert [n for n, _ in new.writes] == [n for n, _ in old.writes]
    assert {k: v for k, v in new.answer.items() if k not in ("items", "created")} == old.answer


def test_a_single_operation_echoes_its_label_in_created(plan: PlanFiles) -> None:
    result = run(plan, {"op": "add_person", "name": "Zoe", "label": "z"})
    assert result.answer["created_id"] == "P-ZOE"
    assert result.answer["created"] == [{"index": 0, "id": "P-ZOE", "label": "z"}]


def test_the_old_entry_point_is_unchanged_for_plan_operations() -> None:
    result = apply(PlanTexts(None, None), {"op": "add_person", "name": "Zoe"})
    assert result.status == 400 and "apply_plan_edit" in result.answer["problem"]["message"]


# ------------------------------------------------------------------ the plug-in point


def _find(files: PlanFiles, item_id: str) -> tuple[str, int] | None:
    import yaml

    for name in files.names:
        root = yaml.compose((files.text(name) or "").lstrip("﻿"))
        for found, _, node in item_nodes(name, root):
            if found == item_id:
                return name, int(node.start_mark.line) + 1
    return None


def _delete_test_item(files: PlanFiles, request: Mapping[str, Any], context: Any) -> Step:
    """A stand-in for M03's delete_item: the item's lines, or its wbs/ file, go."""
    found = _find(files, str(request["id"]))
    if found is None:
        return Step.done()
    name, line = found
    if line == 1:
        return Step.done(changes={name: None})
    lines = (files.text(name) or "").split("\n")
    first = line - 1  # 0-based index of "  - id: X"
    last = first + 1
    while last < len(lines) and not lines[last].startswith("  - "):
        last += 1
    while lines[last - 1] == "" and last - 1 > first:
        last -= 1
    del lines[first - 1 if lines[first - 1] == "" else first : last]
    return Step.done(changes={name: "\n".join(lines)}, order=(name,))


def _add_test_item(files: PlanFiles, request: Mapping[str, Any], context: Any) -> Step:
    """A stand-in for M03's add_item: a task at the end of a wbs/ file's items."""
    used = files.used_ids()
    number = 1
    while f"T-{number:03d}" in used:
        number += 1
    new_id = f"T-{number:03d}"
    name = "wbs/40-it.yaml"
    text = (files.text(name) or "") + f"\n  - id: {new_id}\n    name: {request['name']}\n"
    return Step.done({"ok": True, "created_id": new_id}, {name: text}, (name,))


@pytest.fixture
def test_ops() -> Iterator[None]:
    added = [
        register_operation(
            Operation(
                "delete_test_item",
                _delete_test_item,
                validate=lambda r: None,
                dependents=wbs_item_dependents,
            )
        ),
        register_operation(Operation("add_test_item", _add_test_item, validate=lambda r: None)),
    ]
    yield
    for op in added:
        batch_module._REGISTRY.pop(op.name, None)


@pytest.mark.usefixtures("test_ops")
def test_a_module_operation_asks_before_deleting_what_others_depend_on(plan: PlanFiles) -> None:
    result = run(plan, {"op": "delete_test_item", "id": "G-IT"})
    problem = result.answer["problem"]
    assert problem["code"] == "NEEDS_CONFIRMATION"
    assert [d["id"] for d in problem["dependents"]] == ["T-CABLING", "T-WIFI"]


@pytest.mark.usefixtures("test_ops")
def test_a_confirmed_module_deletion_retires_ids_and_removes_its_file(plan: PlanFiles) -> None:
    result = run(plan, {"op": "delete_test_item", "id": "G-IT", "confirmed": True})
    assert result.status == 200, result.answer
    # retire first, then the file goes: the IDs are never free while the items exist
    assert result.writes == (
        (
            "plan.yaml",
            (plan.text("plan.yaml") or "") + "\nretired_ids: [G-IT, T-CABLING, T-WIFI]\n",
        ),
        ("wbs/40-it.yaml", None),
    )
    deleted = [i["id"] for i in result.answer["items"] if i["change"] == "deleted"]
    assert deleted == ["G-IT", "T-CABLING", "T-WIFI"]


@pytest.mark.usefixtures("test_ops")
def test_a_confirmed_module_deletion_removes_the_references(plan: PlanFiles) -> None:
    result = run(plan, {"op": "delete_test_item", "id": "T-TILES", "confirmed": True})
    assert result.status == 200, result.answer
    finishing = result.files.text("wbs/30-finishing.yaml") or ""
    assert "T-TILES" not in finishing
    assert "    after: [T-INSTALL]\n" in finishing  # T-CLEAN's dependency on it went
    # the file that stops naming it and loses it is one file; plan.yaml retires first
    assert [n for n, _ in result.writes] == ["plan.yaml", "wbs/30-finishing.yaml"]
    loaded = result.files.plan()
    assert "T-TILES" not in loaded.wbs and loaded.retired_ids == ("T-TILES",)
    assert not [p for p in loaded.problems if p.severity == "error"]


@pytest.mark.usefixtures("test_ops")
def test_module_operations_join_a_batch_with_labels(plan: PlanFiles) -> None:
    ops = [
        {"op": "add_test_item", "name": "Patch panel", "label": "panel"},
        {"op": "add_test_item", "name": "Access point"},
        {"op": "delete_test_item", "id": "@panel"},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 200, result.answer
    assert [c["id"] for c in result.answer["created"]] == ["T-001", "T-002"]
    it = result.files.text("wbs/40-it.yaml") or ""
    assert "T-001" not in it and "  - id: T-002\n    name: Access point\n" in it
    assert (result.files.text("plan.yaml") or "").endswith("retired_ids: [T-001]\n")
    items = {(i["id"], i["change"]) for i in result.answer["items"]}
    assert ("T-002", "added") in items and all(i != "T-001" for i, _ in items)


@pytest.mark.usefixtures("test_ops")
def test_later_operations_see_a_deletion_without_dependents(plan: PlanFiles) -> None:
    alone = run(plan, {"op": "delete_test_item", "id": "T-CLEAN"})
    assert alone.answer["problem"]["dependents"] == [
        {"id": "M-HANDOVER", "name": "Handover", "how": "starts after T-CLEAN"}
    ]
    # once M-HANDOVER is gone, T-CLEAN has no dependent; once T-CLEAN is gone, T-TILES has none
    ops = [
        {"op": "delete_test_item", "id": "M-HANDOVER", "confirmed": True},
        {"op": "delete_test_item", "id": "T-CLEAN"},
        {"op": "delete_test_item", "id": "T-TILES"},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    assert result.status == 200, result.answer
    assert (result.files.text("plan.yaml") or "").endswith(
        "retired_ids: [M-HANDOVER, T-CLEAN, T-TILES]\n"
    )
    assert "milestone: M-HANDOVER" not in (result.files.text("plan.yaml") or "")


# ------------------------------------------------------------------ write order


def test_a_new_item_is_written_before_the_file_that_names_it() -> None:
    before = PlanFiles({"plan.yaml": "format: '0.2'\n", "wbs/10-a.yaml": "id: T-A\nname: A\n"})
    after = before.changed(
        {
            "plan.yaml": "format: '0.2'\npeople:\n  - {id: P-NEW, name: N}\n",
            "wbs/10-a.yaml": "id: T-A\nname: A\npeople: [P-NEW]\n",
        }
    )
    assert safe_order(before, after, ["wbs/10-a.yaml", "plan.yaml"], ["wbs/10-a.yaml"]) == [
        "plan.yaml",
        "wbs/10-a.yaml",
    ]
    # and the reverse for a deletion: the reference goes first
    assert safe_order(after, before, ["plan.yaml", "wbs/10-a.yaml"], ["plan.yaml"]) == [
        "wbs/10-a.yaml",
        "plan.yaml",
    ]


def test_a_moved_item_is_written_in_its_new_file_first() -> None:
    before = PlanFiles(
        {
            "wbs/10-a.yaml": "id: G-A\nname: A\nitems:\n  - {id: T-X, name: X}\n",
            "wbs/20-b.yaml": "id: G-B\nname: B\nitems: []\n",
        }
    )
    after = before.changed(
        {
            "wbs/10-a.yaml": "id: G-A\nname: A\nitems: []\n",
            "wbs/20-b.yaml": "id: G-B\nname: B\nitems:\n  - {id: T-X, name: X}\n",
        }
    )
    assert safe_order(before, after, ["wbs/10-a.yaml", "wbs/20-b.yaml"]) == [
        "wbs/20-b.yaml",
        "wbs/10-a.yaml",
    ]


def test_an_item_with_items_is_a_group_whatever_its_type_as_the_loader_reads_it() -> None:
    import yaml

    text = (
        "id: G-A\nname: A\ntype: task\nitems:\n  - id: T-B\n    name: B\n"
        "  - id: M-C\n    name: C\n    type: milestone\n"
    )
    found = {i: kind for i, kind, _ in item_nodes("wbs/10-a.yaml", yaml.compose(text))}
    assert found == {"G-A": "group", "T-B": "task", "M-C": "milestone"}
    plan = PlanFiles(
        {
            "plan.yaml": 'format: "0.2"\nproject:\n  id: P\n  name: P\n  start: 2027-01-04\n',
            "wbs/10-a.yaml": text,
        }
    ).plan()
    assert {i: str(info.kind.value) for i, info in plan.wbs.items()} == found


def test_set_tag_names_a_column_added_earlier_in_the_batch_by_its_label(plan: PlanFiles) -> None:
    ops = [
        {"op": "add_column", "name": "Who decides", "label": "who"},
        {"op": "set_tag", "row": {"id": "REQ-020"}, "column": "@who", "value": "Ana"},
    ]
    result = run(plan, {"op": "batch", "ops": ops})
    made = result.answer["created"][0]
    assert made["label"] == "who"
    reg = result.files.text("register.yaml") or ""
    assert f"{{id: {made['id']}, name: Who decides}}" in reg
    assert f"{made['id']}: Ana" in reg
    nope = run(plan, {"op": "batch", "ops": [{**ops[1], "column": "@nope"}]})
    assert nope.answer["problem"]["code"] == "INVALID_REQUEST"
