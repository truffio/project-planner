"""The statement of work (#359): SOW items (kind sow) arranged in their own outline of register.yaml
(sow_columns, sow_rows), edited with ``register: "sow"`` on the row and column operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from project_planner.edits import PlanTexts, apply
from project_planner.planfiles.loader import load_folder
from project_planner.snapshot.build import build_snapshot

pytestmark = pytest.mark.unit

REQUIREMENTS = """\
format: "0.2"
requirements:
  - id: REQ-001
    statement: The site has a fence.
"""
REGISTER = """\
format: "0.2"
rows:
  - {req: REQ-001}
"""


class State:
    def __init__(self) -> None:
        self.requirements: str | None = REQUIREMENTS
        self.register: str | None = REGISTER

    def apply(self, request: dict[str, Any]) -> Any:
        result = apply(PlanTexts(self.requirements, self.register), request)
        for name, text in result.writes:
            if name == "requirements.yaml":
                self.requirements = text
            else:
                self.register = text
        return result

    def reg(self) -> dict[str, Any]:
        return yaml.safe_load(self.register or "")

    def records(self) -> list[dict[str, Any]]:
        return yaml.safe_load(self.requirements or "")["requirements"]


@pytest.fixture
def state() -> State:
    return State()


def add_sow(state: State, statement: str, after: dict[str, Any] | None = None) -> Any:
    return state.apply(
        {
            "op": "add_requirement",
            "kind": "sow",
            "after": after,
            "indent": 0,
            "statement": statement,
        }
    )


def test_a_sow_item_gets_a_sow_id_and_a_row_of_its_own_outline(state: State) -> None:
    result = add_sow(state, "The staff plan the season.")
    assert result.status == 200, result.answer
    assert result.answer["created_id"] == "SOW-001"
    record = state.records()[-1]
    assert record == {"id": "SOW-001", "kind": "sow", "statement": "The staff plan the season."}
    reg = state.reg()
    assert reg["rows"] == [{"req": "REQ-001"}]
    assert reg["sow_rows"] == [{"req": "SOW-001"}]
    assert add_sow(state, "Teams meet the regulation.", {"id": "SOW-001"}).answer["created_id"] == (
        "SOW-002"
    )
    assert state.reg()["sow_rows"] == [{"req": "SOW-001"}, {"req": "SOW-002"}]


def test_rows_and_columns_of_the_sow_outline(state: State) -> None:
    add_sow(state, "The staff plan the season.")
    title = {"op": "add_row", "register": "sow", "kind": "title", "after": None, "indent": 0}
    assert state.apply({**title, "text": "Customer"}).status == 200
    column = {"op": "add_column", "register": "sow", "name": "Clause"}
    assert state.apply(column).answer["created_id"] == "clause"
    tag = {"op": "set_tag", "register": "sow", "row": {"id": "SOW-001"}, "column": "clause"}
    assert state.apply({**tag, "value": "4.2"}).status == 200
    indent = {"op": "indent_rows", "register": "sow", "rows": [{"id": "SOW-001"}], "delta": 1}
    assert state.apply(indent).status == 200
    reg = state.reg()
    assert reg["sow_columns"] == [{"id": "clause", "name": "Clause"}]
    assert reg["sow_rows"] == [
        {"title": "Customer"},
        {"req": "SOW-001", "indent": 1, "tags": {"clause": "4.2"}},
    ]
    assert reg["rows"] == [{"req": "REQ-001"}]
    assert "columns" not in reg


def test_a_requirement_is_not_a_row_of_the_sow_outline(state: State) -> None:
    add_sow(state, "The staff plan the season.")
    tag = {"op": "add_column", "register": "sow", "name": "Clause"}
    state.apply(tag)
    result = state.apply(
        {
            "op": "set_tag",
            "register": "sow",
            "row": {"id": "REQ-001"},
            "column": "clause",
            "value": "x",
        }
    )
    assert result.status != 200


def test_a_sow_item_keeps_its_kind(state: State) -> None:
    added = add_sow(state, "The staff plan the season.")
    fingerprint = added.answer["requirements"][0]["fingerprint"]
    request = {"op": "set_field", "id": "SOW-001", "fingerprint": fingerprint}
    result = state.apply({**request, "field": "kind", "value": "requirement"})
    assert result.status == 400, result.answer
    assert state.records()[-1]["kind"] == "sow"


def test_deleting_a_sow_item_removes_its_row(state: State) -> None:
    added = add_sow(state, "The staff plan the season.")
    fingerprint = added.answer["requirements"][0]["fingerprint"]
    result = state.apply({"op": "delete_requirement", "id": "SOW-001", "fingerprint": fingerprint})
    assert result.status == 200, result.answer
    assert [r["id"] for r in state.records()] == ["REQ-001"]
    assert state.reg()["sow_rows"] == []
    assert state.reg()["rows"] == [{"req": "REQ-001"}]
    assert "SOW-001" in state.reg()["retired_ids"]


def test_the_loader_and_the_snapshot_keep_the_outlines_apart(state: State, tmp_path: Path) -> None:
    add_sow(state, "The staff plan the season.")
    state.apply({"op": "add_column", "register": "sow", "name": "Clause"})
    (tmp_path / "plan.yaml").write_text(
        'format: "0.2"\nproject:\n  id: P\n  name: P\n  start: 2027-01-04\n', encoding="utf-8"
    )
    (tmp_path / "requirements.yaml").write_text(state.requirements or "", encoding="utf-8")
    (tmp_path / "register.yaml").write_text(state.register or "", encoding="utf-8")
    plan = load_folder(tmp_path)
    assert [p.code for p in plan.problems] == []
    snap = build_snapshot(tmp_path)
    assert [r.get("id") for r in snap["register"]["rows"]] == ["REQ-001"]
    assert [r.get("id") for r in snap["sow_register"]["rows"]] == ["SOW-001"]
    assert [c["id"] for c in snap["sow_register"]["columns"]] == ["clause"]
    assert snap["sow_register"]["counts"]["requirements"] == 1


def test_a_row_in_the_wrong_outline_is_a_problem(tmp_path: Path) -> None:
    (tmp_path / "plan.yaml").write_text(
        'format: "0.2"\nproject:\n  id: P\n  name: P\n  start: 2027-01-04\n', encoding="utf-8"
    )
    (tmp_path / "requirements.yaml").write_text(
        REQUIREMENTS + "  - id: SOW-001\n    kind: sow\n    statement: X.\n", encoding="utf-8"
    )
    (tmp_path / "register.yaml").write_text(
        'format: "0.2"\nrows:\n  - {req: REQ-001}\n  - {req: SOW-001}\n', encoding="utf-8"
    )
    plan = load_folder(tmp_path)
    assert "REGISTER_UNKNOWN_ID" in [p.code for p in plan.problems]
