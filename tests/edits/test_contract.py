"""The edit layer against contract/edit.schema.json (R02) (R05, #213)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_planner.edits import PlanTexts, apply
from project_planner.edits._ops import LISTS_WRITTEN, OPERATIONS
from project_planner.edits._validate import OPERATION_NAMES, InvalidRequest, validate_request
from project_planner.edits.confirm import CONFIRM_OPERATIONS
from project_planner.edits.plan_settings import PLAN_OPS
from project_planner.edits.settings import SETTING_OPS
from project_planner.edits.sprints import SPRINT_OPS  # M05
from project_planner.edits.staffing import STAFFING_OPS
from project_planner.edits.wbs import WBS_OPS  # M03

from .conftest import ANSWER_SCHEMA, CONTRACT, Plan, fixture_files

jsonschema = pytest.importorskip("jsonschema")

EXAMPLES = Path(CONTRACT).parent / "examples"
SCHEMA: dict[str, Any] = json.loads(Path(CONTRACT).read_text(encoding="utf-8"))
REQUESTS: dict[str, dict[str, Any]] = json.loads(
    (EXAMPLES / "edit-requests.json").read_text(encoding="utf-8")
)
ANSWERS: dict[str, dict[str, Any]] = json.loads(
    (EXAMPLES / "edit-answers.json").read_text(encoding="utf-8")
)
REQUEST_VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


@pytest.mark.unit
def test_every_operation_of_the_contract_is_implemented() -> None:
    names = SCHEMA["$defs"]["EditOp"]["enum"]
    plan_names = SCHEMA["$defs"]["PlanEditOp"]["enum"]
    assert sorted(OPERATIONS) == sorted(names)
    assert sorted(LISTS_WRITTEN) == sorted(names)
    assert sorted(PLAN_OPS) == sorted(plan_names)
    # ChangeOp stays one family (contract/README.md); the edit layer implements it
    # task by task, so only what is implemented is validated. All of it by M16.
    change_names = SCHEMA["$defs"]["ChangeOp"]["enum"]
    implemented_changes = STAFFING_OPS | SETTING_OPS | set(CONFIRM_OPERATIONS) | {"batch"}
    implemented_changes |= WBS_OPS  # M03
    implemented_changes |= SPRINT_OPS  # M05
    assert implemented_changes <= set(change_names)
    # batch is checked by edits.api.apply_change, its operations by the table (M07)
    validated = sorted(implemented_changes - {"batch"})
    assert sorted(OPERATION_NAMES) == sorted(names + plan_names + validated)
    # every operation goes through the dispatcher of apply_change (M07)
    from project_planner.edits.batch import operation_names

    dispatched = [*operation_names(), "batch"]
    assert sorted(dispatched) == sorted(names + plan_names + sorted(implemented_changes))


@pytest.mark.unit
def test_every_problem_code_used_is_in_the_contract() -> None:
    codes = set(SCHEMA["$defs"]["EditProblemCode"]["enum"])
    source = (Path(__file__).parents[2] / "src" / "project_planner" / "edits").glob("*.py")
    import re

    used = {
        code
        for path in source
        for code in re.findall(r'"([A-Z][A-Z_]+)"', path.read_text(encoding="utf-8"))
        if code.endswith(
            ("_REQUEST", "_LOCKED", "_VALUE", "_ALLOWED", "_TAKEN", "_LAYOUT", "_READABLE")
        )
    }
    assert used <= codes, used - codes


@pytest.mark.unit
@pytest.mark.parametrize("name", sorted(REQUESTS))
def test_the_contract_examples_are_valid_requests(name: str) -> None:
    assert validate_request(REQUESTS[name]) == REQUESTS[name]["op"]
    without_token = {k: v for k, v in REQUESTS[name].items() if k != "token"}
    assert validate_request(without_token) == REQUESTS[name]["op"]


@pytest.mark.unit
@pytest.mark.parametrize("name", sorted(ANSWERS))
def test_the_contract_example_requests_in_answers_are_valid(name: str) -> None:
    request = ANSWERS[name].get("request")
    if request is not None:
        validate_request(request)


def _schema_says(request: Any) -> bool:
    return REQUEST_VALIDATOR.is_valid(request)


def _validator_says(request: Any) -> bool:
    try:
        validate_request(request)
    except InvalidRequest:
        return False
    return True


JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-3, 300)
    | st.text(max_size=8)
    | st.sampled_from(["", "0123456789ab", "0123456789AB", "x", "title", "note", "requirement"]),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(st.sampled_from(["index", "fingerprint", "id", "x"]), inner, max_size=3)
    ),
    max_leaves=6,
)


@st.composite
def mutated_requests(draw: st.DrawFn) -> Any:
    request = copy.deepcopy(REQUESTS[draw(st.sampled_from(sorted(REQUESTS)))])
    for _ in range(draw(st.integers(0, 2))):
        action = draw(st.sampled_from(["drop", "add", "replace", "replace_nested"]))
        keys = sorted(request)
        if action == "drop" and keys:
            key = draw(st.sampled_from(keys))
            if key != "token":
                del request[key]
        elif action == "add":
            request[draw(st.sampled_from(["extra", "at", "to", "value", "rows"]))] = draw(JSON)
        elif action == "replace" and keys:
            request[draw(st.sampled_from(keys))] = draw(JSON)
        elif action == "replace_nested":
            nested = [k for k in keys if isinstance(request[k], (dict, list)) and request[k]]
            if nested:
                key = draw(st.sampled_from(nested))
                target = request[key][0] if isinstance(request[key], list) else request[key]
                if isinstance(target, dict) and target:
                    target[draw(st.sampled_from(sorted(target)))] = draw(JSON)
    return request


@pytest.mark.property
@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(mutated_requests())
def test_the_request_validator_agrees_with_the_schema(request: Any) -> None:
    assert _validator_says(request) == _schema_says(request), request


@pytest.mark.unit
@pytest.mark.parametrize("name", sorted(REQUESTS))
def test_every_answer_matches_the_contract(name: str) -> None:
    """Each example operation, on the register fixture, answers as the schema says."""
    plan = Plan(fixture_files("\n"))
    request = {k: v for k, v in REQUESTS[name].items() if k != "token"}
    first, second = plan.view.rows[1], plan.view.rows[3]  # COM-001 and the note
    at = {"index": first.index, "fingerprint": first.fingerprint}
    note = {"index": second.index, "fingerprint": second.fingerprint}
    for key in ("after", "row"):
        if isinstance(request.get(key), dict):
            request[key] = note if name in ("set_row_text", "add_row") else at
    if "rows" in request:
        request["rows"] = [note] if name == "delete_rows" else [at]
    if "id" in request and name in ("set_field", "delete_requirement"):
        request["id"] = "COM-001"
        request["fingerprint"] = plan.rec("COM-001")
    if "column" in request:
        request["column"] = "origin"
    if name in ("rename_column", "move_column", "remove_column"):
        request["id"] = "category"
    result = apply(plan.files, request)
    assert result.status in (200, 400, 409)
    ANSWER_SCHEMA.validate(result.answer)
    for bad in ({"op": "nope"}, {**request, "op": "set_tag"}):
        ANSWER_SCHEMA.validate(apply(plan.files, bad).answer)
    ANSWER_SCHEMA.validate(apply(PlanTexts("requirements: [", None), request).answer)
    ANSWER_SCHEMA.validate(apply(PlanTexts(None, None, legacy=True), request).answer)
