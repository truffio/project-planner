"""change_kind (#344): a register row becomes another kind in place, keeping its position, indent
and tags; only that row (and that record) change in the files."""

from __future__ import annotations

import difflib
from typing import Any

import pytest
import yaml

from project_planner.edits import PlanTexts, apply
from project_planner.edits.api import apply_change
from project_planner.edits.batch import PlanFiles

pytestmark = pytest.mark.unit

REQUIREMENTS = """\
requirements:
  - id: REQ-001
    statement: The site has a fence.
    status: Draft
    provenance: {kind: source, ref: brief.md §2, quote: a fence}

  - id: ASM-001
    kind: assumption
    statement: The gate stays open by day.

  - id: SOW-001
    kind: sow
    statement: The customer wants a fence.
"""
REGISTER = """\
columns:
  - {id: area, name: Area}
rows:
  - {title: Site, tags: {area: Outside}}
  - {req: REQ-001, indent: 1, tags: {area: North}}
  - {note: Check the gate width., indent: 1}
  - {req: ASM-001, indent: 1}
sow_rows:
  - {title: Customer}
  - {req: SOW-001, indent: 1}
"""


class State:
    def __init__(self) -> None:
        self.requirements = REQUIREMENTS
        self.register = REGISTER

    def apply(self, request: dict[str, Any]) -> Any:
        result = apply(PlanTexts(self.requirements, self.register), request)
        for name, text in result.writes:
            if name == "requirements.yaml":
                self.requirements = text
            else:
                self.register = text
        return result

    def rows(self, key: str = "rows") -> list[dict[str, Any]]:
        return yaml.safe_load(self.register)[key]

    def records(self) -> dict[str, dict[str, Any]]:
        return {r["id"]: r for r in yaml.safe_load(self.requirements)["requirements"]}

    def retired(self) -> list[str]:
        return yaml.safe_load(self.register).get("retired_ids") or []


def row_at(state: State, index: int, key: str = "rows") -> dict[str, Any]:
    """A RowAt of the row at ``index`` (fingerprint from a snapshot-like read)."""
    from project_planner.edits._ops import Session

    outline = {"rows": "requirements", "sow_rows": "sow"}[key]
    s = Session(state.requirements, state.register, outline=outline)
    entry = s.register.original[index].entry
    assert entry is not None
    return {"index": index, "fingerprint": entry.fingerprint}


def changed_lines(old: str, new: str) -> list[str]:
    return [
        line
        for line in difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm="")
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]


def test_title_becomes_note_and_back_changing_only_the_row() -> None:
    state = State()
    result = state.apply({"op": "change_kind", "row": row_at(state, 0), "kind": "note"})
    assert result.status == 200, result.answer
    assert state.rows()[0] == {"note": "Site", "tags": {"area": "Outside"}}
    assert state.requirements == REQUIREMENTS
    assert changed_lines(REGISTER, state.register) == [
        "-  - {title: Site, tags: {area: Outside}}",
        "+  - {note: Site, tags: {area: Outside}}",
    ]
    state.apply({"op": "change_kind", "row": row_at(state, 0), "kind": "title"})
    assert state.register == REGISTER


def test_note_becomes_requirement_with_a_new_id_its_text_and_the_origin() -> None:
    state = State()
    result = state.apply(
        {
            "op": "change_kind",
            "row": row_at(state, 2),
            "kind": "requirement",
            "origin": {"kind": "owner"},
        }
    )
    assert result.status == 200, result.answer
    new_id = result.answer["created_id"]
    assert new_id == "REQ-002"
    record = state.records()[new_id]
    assert record["statement"] == "Check the gate width."
    assert set(record) == {"id", "statement", "provenance"}  # no other field
    assert record["provenance"]["kind"] == "owner"
    assert state.rows()[2] == {"req": new_id, "indent": 1}  # same place and indent
    # only the row changed in register.yaml
    assert changed_lines(REGISTER, state.register) == [
        "-  - {note: Check the gate width., indent: 1}",
        "+  - {req: REQ-002, indent: 1}",
    ]


def test_title_becomes_assumption_keeping_its_tags() -> None:
    state = State()
    result = state.apply({"op": "change_kind", "row": row_at(state, 0), "kind": "assumption"})
    assert result.status == 200, result.answer
    new_id = result.answer["created_id"]
    assert state.records()[new_id]["kind"] == "assumption"
    assert state.rows()[0] == {"req": new_id, "tags": {"area": "Outside"}}


def test_requirement_becomes_title_its_id_retired_and_fields_gone() -> None:
    state = State()
    result = state.apply({"op": "change_kind", "row": {"id": "REQ-001"}, "kind": "title"})
    assert result.status == 200, result.answer
    assert "REQ-001" not in state.records()
    assert state.rows()[1] == {
        "title": "The site has a fence.",
        "indent": 1,
        "tags": {"area": "North"},
    }
    assert state.retired() == ["REQ-001"]
    # the retired ID is never given again
    again = state.apply(
        {
            "op": "change_kind",
            "row": row_at(state, 1),
            "kind": "requirement",
            "origin": {"kind": "owner"},
        }
    )
    assert again.answer["created_id"] == "REQ-002"


def test_requirement_becomes_assumption_and_back_keeping_id_fields_and_provenance() -> None:
    state = State()
    before = state.records()["REQ-001"]
    result = state.apply({"op": "change_kind", "row": {"id": "REQ-001"}, "kind": "assumption"})
    assert result.status == 200, result.answer
    after = state.records()["REQ-001"]
    assert after == {**before, "kind": "assumption"}
    assert changed_lines(REQUIREMENTS, state.requirements) == ["+    kind: assumption"]
    assert state.register == REGISTER
    state.apply({"op": "change_kind", "row": {"id": "REQ-001"}, "kind": "requirement"})
    assert state.requirements == REQUIREMENTS  # a requirement writes no kind


def test_the_same_kind_writes_nothing() -> None:
    state = State()
    result = state.apply({"op": "change_kind", "row": {"id": "ASM-001"}, "kind": "assumption"})
    assert result.status == 200
    assert result.writes == ()


@pytest.mark.parametrize(
    ("row", "kind", "register"),
    [
        ({"id": "REQ-001"}, "sow", None),
        ({"id": "SOW-001"}, "requirement", None),
        ({"id": "REQ-001"}, "standard", None),
    ],
)
def test_a_kind_of_another_outline_is_refused(
    row: dict[str, Any], kind: str, register: str | None
) -> None:
    state = State()
    request: dict[str, Any] = {"op": "change_kind", "row": row, "kind": kind}
    if register:
        request["register"] = register
    result = state.apply(request)
    assert result.status == 400
    assert result.answer["problem"]["code"] == "INVALID_VALUE"
    assert result.writes == ()


def test_in_the_statement_of_work_a_title_becomes_a_sow_item_and_an_item_a_note() -> None:
    state = State()
    result = state.apply(
        {
            "op": "change_kind",
            "row": row_at(state, 0, "sow_rows"),
            "kind": "sow",
            "register": "sow",
            "origin": {"kind": "owner"},
        }
    )
    assert result.status == 200, result.answer
    assert result.answer["created_id"] == "SOW-002"
    assert state.rows("sow_rows")[0] == {"req": "SOW-002"}
    result = state.apply({"op": "change_kind", "row": {"id": "SOW-001"}, "kind": "note"})
    assert result.status == 200, result.answer
    assert state.rows("sow_rows")[1] == {"note": "The customer wants a fence.", "indent": 1}
    assert (
        state.rows() == yaml.safe_load(REGISTER)["rows"]
    )  # the requirements register is untouched


def test_a_stale_record_fingerprint_is_a_conflict() -> None:
    state = State()
    result = state.apply(
        {"op": "change_kind", "row": {"id": "REQ-001"}, "kind": "note", "fingerprint": "0" * 12}
    )
    assert result.status == 409
    assert result.writes == ()


def test_an_unarranged_requirement_becomes_a_note_where_it_is_shown() -> None:
    state = State()
    state.requirements += "\n  - id: REQ-009\n    statement: Lights on the path.\n"
    result = state.apply({"op": "change_kind", "row": {"id": "REQ-009"}, "kind": "note"})
    assert result.status == 200, result.answer
    assert state.rows()[-1] == {"note": "Lights on the path."}
    assert "REQ-009" not in state.records()


def test_in_a_batch_a_record_made_from_a_title_is_named_by_its_label() -> None:
    state = State()
    files = PlanFiles({"requirements.yaml": state.requirements, "register.yaml": state.register})
    result = apply_change(
        files,
        {
            "op": "batch",
            "ops": [
                {
                    "op": "change_kind",
                    "row": row_at(state, 0),
                    "kind": "requirement",
                    "origin": {"kind": "proposed", "note": "The heading states a need."},
                    "label": "site",
                },
                {"op": "change_kind", "row": {"id": "@site"}, "kind": "assumption"},
            ],
        },
        author="assistant",
    )
    assert result.status == 200, result.answer
    assert result.answer["created"] == [{"index": 0, "id": "REQ-002", "label": "site"}]
    records = {
        r["id"]: r for r in yaml.safe_load(result.files.text("requirements.yaml"))["requirements"]
    }
    assert records["REQ-002"]["kind"] == "assumption"
    assert records["REQ-002"]["provenance"]["kind"] == "proposed"
