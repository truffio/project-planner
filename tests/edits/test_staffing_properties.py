"""Property tests of the M04 operations (#326): exact rewrites and edit-then-load.

For random staffing changes, settings and confirmations on the ``assistant`` fixture:

* every file but the one holding the item is unchanged, byte for byte;
* in that file, every line outside the item's own lines (the task; the project block; the
  provenance records named) is unchanged, in order;
* the loader reads the result as asked, with no new problem;
* a refusal writes nothing.
"""

from __future__ import annotations

import datetime as dt
import difflib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_planner.edits.confirm import PlanFiles, apply_confirm_values
from project_planner.edits.settings import apply_setting_edit
from project_planner.edits.staffing import apply_staffing_edit
from project_planner.planfiles import load_folder

from .conftest import ANSWER_SCHEMA
from .test_staffing import TEXTS, TODAY

pytestmark = [pytest.mark.unit, pytest.mark.property]

FILES = PlanFiles(TEXTS)
TASKS = sorted(i for i, item in FILES.items.items() if item.kind == "task")
PEOPLE = sorted(i for i, item in FILES.items.items() if item.kind == "person")
ROLES = ["Electrician", "Plasterer", "Labourer", "Site: helper"]
ORIGINS = st.one_of(
    st.none(),
    st.just({"kind": "owner"}),
    st.just({"kind": "source", "ref": "brief.md §5", "quote": "two people"}),
    st.just({"kind": "proposed", "note": 'my guess, "roughly"'}),
)
PERCENTS = st.one_of(
    st.integers(-5, 130),
    st.sampled_from(["50", "12.5", "100", "0", "abc", "150"]),
    st.decimals(Decimal("0.5"), Decimal("120"), places=1).map(float),
)


@st.composite
def staffing_requests(draw: st.DrawFn) -> dict[str, Any]:
    op = draw(st.sampled_from(["set_assignment", "remove_assignment", "set_need", "remove_need"]))
    request: dict[str, Any] = {"op": op, "task": draw(st.sampled_from(TASKS))}
    if op.endswith("assignment"):
        request["person"] = draw(st.sampled_from(PEOPLE))
    else:
        request["role"] = draw(st.sampled_from(ROLES))
    if op == "set_assignment":
        request["percent"] = draw(PERCENTS)
    if op == "set_need":
        if draw(st.booleans()):
            request["count"] = draw(st.integers(1, 4))
        if draw(st.booleans()):
            request["percent"] = draw(PERCENTS)
    if op.startswith("set_"):
        origin = draw(ORIGINS)
        if origin is not None:
            request["origin"] = origin
    return request


def _outside_unchanged(old: str, new: str, first: int, last: int) -> None:
    """Lines of ``old`` outside ``first``..``last`` appear in ``new`` unchanged, in order."""
    old_lines = old.splitlines(True)
    new_lines = new.splitlines(True)
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    for tag, i1, i2, _, _ in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i1 == i2:  # an insertion: right after a line of the item (or of its last line)
            assert first - 1 <= i1 <= last, (tag, i1, first, last)
        else:
            assert first <= i1 + 1 and i2 <= last, (tag, i1 + 1, i2, first, last)


def _load(tmp: Path, texts: dict[str, str | None]) -> Any:
    for name, text in texts.items():
        if text is None:
            continue
        path = tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return load_folder(tmp)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(request=staffing_requests(), author=st.sampled_from(["assistant", "owner-viewer"]))
def test_staffing_changes_only_the_task(request: dict[str, Any], author: str) -> None:
    result = apply_staffing_edit(TEXTS, request, author=author, today=TODAY)
    ANSWER_SCHEMA.validate(result.answer)
    if result.status != 200:
        assert result.writes == ()
        return
    item = FILES.items[request["task"]]
    for name, text in result.writes:
        assert name == item.file
        _outside_unchanged(TEXTS[name] or "", text, item.first, item.last)


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(request=staffing_requests())
def test_staffing_then_load_gives_the_change(
    tmp_path_factory: pytest.TempPathFactory, request: dict[str, Any]
) -> None:
    result = apply_staffing_edit(TEXTS, request, author="assistant", today=TODAY)
    if result.status != 200:
        return
    plan = _load(tmp_path_factory.mktemp("plan"), {**TEXTS, **dict(result.writes)})
    assert not plan.problems
    task, op = request["task"], request["op"]
    if op.endswith("assignment"):
        found = [
            a
            for a in plan.project.assignments
            if a.task_id == task and a.resource_id == request["person"]
        ]
        if op == "remove_assignment":
            assert not found
        else:
            assert len(found) == 1
            assert found[0].percent == Decimal(str(request["percent"]).strip())
    else:
        role = request["role"]
        needs = [n for n in plan.needs if n.task_id == task and n.role == role]
        if op == "remove_need":
            assert not needs
        else:
            assert len(needs) == 1
            assert needs[0].count == request.get("count", 1)
            expected = Decimal(str(request.get("percent", 100)).strip())
            assert needs[0].percent == expected
            prov = needs[0].provenance
            origin = request.get("origin")
            assert (prov is None) == (origin is None)
            if origin is not None and prov is not None:
                assert prov.kind.value == origin["kind"] and prov.date == TODAY


@settings(max_examples=60, deadline=None)
@given(
    key=st.sampled_from(["name", "start", "currency", "cost_report_unit"]),
    value=st.one_of(
        st.none(),
        st.sampled_from(
            ["GBP", "usd", "2027-04-05", "2027-02-30", "person_hours", "furlongs", "Reno: 2", ""]
        ),
        st.text(min_size=1, max_size=12),
    ),
)
def test_a_setting_changes_only_its_line(key: str, value: str | None) -> None:
    plan = TEXTS["plan.yaml"] or ""
    result = apply_setting_edit(TEXTS, {"op": "set_setting", "key": key, "value": value})
    ANSWER_SCHEMA.validate(result.answer)
    if result.status != 200 or not result.writes:
        assert result.writes == ()
        return
    ((name, text),) = result.writes
    assert name == "plan.yaml"
    old = plan.splitlines(True)
    new = text.splitlines(True)
    assert abs(len(old) - len(new)) <= 1
    changed = [line for line in difflib.ndiff(old, new) if line[:1] in "+-"]
    assert all(f"  {key}:" in line for line in changed), changed


PROPOSED = [
    ("T-DEMO", "duration"),
    ("T-REWIRE", "effort"),
    ("T-PLASTER", "duration"),
    ("P-CARA", "hourly_rate"),
    ("F-SHELVES", "estimate"),
    ("REQ-008", "item"),
    ("ASM-001", "item"),
]
OTHERS = [("T-SURVEY", "duration"), ("T-PAINT", "effort"), ("P-EVA", "hourly_rate")]


@settings(max_examples=60, deadline=None)
@given(
    named=st.lists(st.sampled_from(PROPOSED + OTHERS), min_size=1, max_size=6),
)
def test_confirm_changes_only_the_records_named(named: list[tuple[str, str]]) -> None:
    values = [{"item": i, "field": f} for i, f in named]
    result = apply_confirm_values(TEXTS, {"op": "confirm_values", "values": values}, today=TODAY)
    ANSWER_SCHEMA.validate(result.answer)
    if any(v in OTHERS for v in named):
        assert result.status == 400 and result.writes == ()
        first = next(i for i, v in enumerate(named) if v in OTHERS)
        assert result.answer["problem"]["index"] == first
        return
    assert result.status == 200
    files = {FILES.items[i].file for i, _ in named}
    assert {name for name, _ in result.writes} == files
    for name, text in result.writes:
        old = (TEXTS[name] or "").splitlines(True)
        new = text.splitlines(True)
        assert len(old) == len(new)
        changed = [n for n, (a, b) in enumerate(zip(old, new, strict=True)) if a != b]
        expected = {i for i, _ in named if FILES.items[i].file == name}
        assert len(changed) == len(expected)
        for n in changed:
            assert (
                old[n].replace("kind: proposed", "kind: confirmed").split("by:")[0]
                == (new[n].split("by:")[0])
            )
            assert "by: owner, date: 2026-12-13" in new[n]


def test_dates_in_the_properties_are_fixed() -> None:
    assert dt.date(2026, 12, 13) == TODAY
