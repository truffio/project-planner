"""The outlines of register.yaml behave alike (#359, #363): the statement of work (kind sow,
sow_columns, sow_rows) and the industry standards (kind standard, std_columns, std_rows) are each
edited with ``register`` on the row and column operations, exactly as the requirements register,
and each shows only its own records."""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

import pytest
import yaml

from project_planner.edits import PlanTexts, apply
from project_planner.planfiles.loader import load_folder
from project_planner.snapshot.build import build_snapshot

pytestmark = pytest.mark.unit

REQUIREMENTS = """\
requirements:
  - id: REQ-001
    statement: The site has a fence.
"""
PLAN = 'format: "0.2"\nproject: {id: P, name: P, start: "2027-03-01"}\n'
REGISTER = """\
rows:
  - {req: REQ-001}
"""


class Kind(NamedTuple):
    kind: str
    register: str
    prefix: str
    columns: str
    rows: str
    section: str


SOW = Kind("sow", "sow", "SOW-", "sow_columns", "sow_rows", "sow_register")
STANDARD = Kind("standard", "standards", "STD-", "std_columns", "std_rows", "std_register")
KINDS = [pytest.param(SOW, id="sow"), pytest.param(STANDARD, id="standards")]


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

    def add(self, k: Kind, statement: str, after: dict[str, Any] | None = None) -> Any:
        return self.apply(
            {
                "op": "add_requirement",
                "kind": k.kind,
                "after": after,
                "indent": 0,
                "statement": statement,
            }
        )


@pytest.fixture
def state() -> State:
    return State()


@pytest.mark.parametrize("k", KINDS)
def test_a_record_gets_the_prefix_and_a_row_of_its_own_outline(state: State, k: Kind) -> None:
    result = state.add(k, "First.")
    assert result.status == 200, result.answer
    assert result.answer["created_id"] == f"{k.prefix}001"
    assert state.records()[-1] == {"id": f"{k.prefix}001", "kind": k.kind, "statement": "First."}
    assert state.reg()["rows"] == [{"req": "REQ-001"}]
    assert state.reg()[k.rows] == [{"req": f"{k.prefix}001"}]
    second = state.add(k, "Second.", {"id": f"{k.prefix}001"})
    assert second.answer["created_id"] == f"{k.prefix}002"


@pytest.mark.parametrize("k", KINDS)
def test_rows_and_columns_of_the_outline(state: State, k: Kind) -> None:
    state.add(k, "First.")
    rid = f"{k.prefix}001"
    title = {"op": "add_row", "register": k.register, "kind": "title", "after": None, "indent": 0}
    assert state.apply({**title, "text": "Group"}).status == 200
    column = {"op": "add_column", "register": k.register, "name": "Clause"}
    assert state.apply(column).answer["created_id"] == "clause"
    tag = {"op": "set_tag", "register": k.register, "row": {"id": rid}, "column": "clause"}
    assert state.apply({**tag, "value": "4.2"}).status == 200
    indent = {"op": "indent_rows", "register": k.register, "rows": [{"id": rid}], "delta": 1}
    assert state.apply(indent).status == 200
    reg = state.reg()
    assert reg[k.columns] == [{"id": "clause", "name": "Clause"}]
    assert reg[k.rows] == [{"title": "Group"}, {"req": rid, "indent": 1, "tags": {"clause": "4.2"}}]
    assert reg["rows"] == [{"req": "REQ-001"}]
    assert "columns" not in reg


@pytest.mark.parametrize("k", KINDS)
def test_a_requirement_is_not_a_row_of_another_outline(state: State, k: Kind) -> None:
    state.add(k, "First.")
    state.apply({"op": "add_column", "register": k.register, "name": "Clause"})
    result = state.apply(
        {
            "op": "set_tag",
            "register": k.register,
            "row": {"id": "REQ-001"},
            "column": "clause",
            "value": "x",
        }
    )
    assert result.status != 200


@pytest.mark.parametrize("k", KINDS)
def test_a_record_keeps_its_kind(state: State, k: Kind) -> None:
    added = state.add(k, "First.")
    fingerprint = added.answer["requirements"][0]["fingerprint"]
    request = {"op": "set_field", "id": f"{k.prefix}001", "fingerprint": fingerprint}
    result = state.apply({**request, "field": "kind", "value": "requirement"})
    assert result.status == 400, result.answer
    assert "kind cannot be changed" in result.answer["problem"]["message"]
    assert state.records()[-1]["kind"] == k.kind


@pytest.mark.parametrize("k", KINDS)
def test_deleting_a_record_removes_its_row_and_retires_its_id(state: State, k: Kind) -> None:
    added = state.add(k, "First.")
    fingerprint = added.answer["requirements"][0]["fingerprint"]
    rid = f"{k.prefix}001"
    result = state.apply({"op": "delete_requirement", "id": rid, "fingerprint": fingerprint})
    assert result.status == 200, result.answer
    assert [r["id"] for r in state.records()] == ["REQ-001"]
    assert state.reg()[k.rows] == []
    assert state.reg()["rows"] == [{"req": "REQ-001"}]
    assert rid in state.reg()["retired_ids"]
    assert state.add(k, "Again.").answer["created_id"] == f"{k.prefix}002"


def test_each_view_shows_only_its_own_records(state: State, tmp_path: Path) -> None:
    state.add(SOW, "Twenty games.")
    state.add(STANDARD, "Coaches hold a certificate.")
    state.apply({"op": "add_column", "register": "standards", "name": "Standard"})
    (tmp_path / "plan.yaml").write_text(PLAN, encoding="utf-8")
    (tmp_path / "requirements.yaml").write_text(state.requirements or "", encoding="utf-8")
    (tmp_path / "register.yaml").write_text(state.register or "", encoding="utf-8")
    plan = load_folder(tmp_path)
    assert [p.code for p in plan.problems] == []
    snap = build_snapshot(tmp_path)
    assert [r.get("id") for r in snap["register"]["rows"]] == ["REQ-001"]
    assert [r.get("id") for r in snap["sow_register"]["rows"]] == ["SOW-001"]
    assert [r.get("id") for r in snap["std_register"]["rows"]] == ["STD-001"]
    assert [c["id"] for c in snap["std_register"]["columns"]] == ["standard"]
    assert snap["sow_register"]["columns"] == []
    assert snap["std_register"]["counts"]["requirements"] == 1


@pytest.mark.parametrize(
    ("rows", "record"),
    [
        pytest.param("rows", "STD-001", id="standard-in-register"),
        pytest.param("std_rows", "REQ-001", id="requirement-in-standards"),
        pytest.param("std_rows", "SOW-001", id="sow-in-standards"),
        pytest.param("sow_rows", "STD-001", id="standard-in-sow"),
    ],
)
def test_a_row_in_the_wrong_outline_is_a_problem(tmp_path: Path, rows: str, record: str) -> None:
    (tmp_path / "plan.yaml").write_text(PLAN, encoding="utf-8")
    (tmp_path / "requirements.yaml").write_text(
        REQUIREMENTS
        + "  - id: SOW-001\n    kind: sow\n    statement: X.\n"
        + "  - id: STD-001\n    kind: standard\n    statement: Y.\n",
        encoding="utf-8",
    )
    (tmp_path / "register.yaml").write_text(f"{rows}:\n  - {{req: {record}}}\n", encoding="utf-8")
    plan = load_folder(tmp_path)
    problems = [p for p in plan.problems if p.code == "REGISTER_UNKNOWN_ID"]
    assert len(problems) == 1, plan.problems
    # The record is still shown once, unarranged, in its own outline.
    snap = build_snapshot(tmp_path)
    shown = [
        r.get("id")
        for section in ("register", "sow_register", "std_register")
        for r in snap[section]["rows"]
    ]
    assert sorted(shown) == ["REQ-001", "SOW-001", "STD-001"]
