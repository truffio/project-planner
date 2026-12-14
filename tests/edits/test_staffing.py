"""Staffing operations (project_planner.edits.staffing, M04 #326): assignments and needs.

Each test applies one request to the ``assistant`` fixture's texts, checks the exact lines
written, that nothing else changed, and that the loader reads the result as asked (TO #281-#283).
"""

from __future__ import annotations

import datetime as dt
import difflib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.confirm import item_fingerprints
from project_planner.edits.staffing import apply_staffing_edit, percent_text
from project_planner.planfiles import load_folder
from project_planner.planfiles.model import ProvenanceKind

from .conftest import ANSWER_SCHEMA

pytestmark = pytest.mark.unit

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "assistant"
TODAY = dt.date(2026, 12, 13)
PLAN_FILES = (
    "plan.yaml",
    "wbs/10-preparation.yaml",
    "wbs/20-works.yaml",
    "wbs/30-finishing.yaml",
    "wbs/40-it.yaml",
    "backlog.yaml",
    "sprints.yaml",
    "requirements.yaml",
)


def fixture_texts() -> dict[str, str | None]:
    return {
        name: (FIXTURE / name).read_bytes().decode("utf-8").replace("\r\n", "\n")
        for name in PLAN_FILES
    }


TEXTS = fixture_texts()


def run(
    request: dict[str, Any], texts: dict[str, str | None] | None = None, **kw: Any
) -> tuple[int, dict[str, Any], dict[str, str]]:
    kw.setdefault("author", "assistant")
    kw.setdefault("today", TODAY)
    result = apply_staffing_edit(texts or TEXTS, request, **kw)
    ANSWER_SCHEMA.validate(result.answer)
    if result.status != 200:
        assert result.writes == ()
    return result.status, result.answer, dict(result.writes)


def diff(file: str, new: str, old: dict[str, str | None] | None = None) -> list[str]:
    """The changed lines, ``-old`` and ``+new``, without context."""
    before = (old or TEXTS)[file] or ""
    return [
        line.rstrip("\n")
        for line in difflib.unified_diff(
            before.splitlines(True), new.splitlines(True), n=0, lineterm="\n"
        )
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]


def load(tmp_path: Path, writes: dict[str, str], texts: dict[str, str | None] | None = None):
    for name, text in {**(texts or TEXTS), **writes}.items():
        if text is None:
            continue
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return load_folder(tmp_path)


def percent_of(plan: Any, task: str, person: str) -> Decimal | None:
    for a in plan.project.assignments:
        if a.task_id == task and a.resource_id == person:
            return a.percent
    return None


# ----------------------------------------------------------------------------- set_assignment


def test_a_person_is_put_on_a_task_with_the_origin(tmp_path: Path) -> None:
    status, answer, writes = run(
        {
            "op": "set_assignment",
            "task": "T-DESIGN",
            "person": "P-ANA",
            "percent": 50,
            "origin": {"kind": "owner"},
        }
    )
    assert status == 200
    assert list(writes) == ["wbs/10-preparation.yaml"]
    assert diff("wbs/10-preparation.yaml", writes["wbs/10-preparation.yaml"]) == [
        "-        people: [P-DAN]",
        "+        people:",
        "+          - P-DAN",
        "+          - {person: P-ANA, percent: 50, provenance: {kind: owner, by: owner, "
        "date: 2026-12-13}}",
    ]
    new_print = item_fingerprints({**TEXTS, **writes})["T-DESIGN"]
    assert answer == {
        "ok": True,
        "items": [
            {"kind": "task", "id": "T-DESIGN", "change": "changed", "fingerprint": new_print}
        ],
    }
    plan = load(tmp_path, writes)
    assert not plan.problems
    assert percent_of(plan, "T-DESIGN", "P-ANA") == 50
    assert percent_of(plan, "T-DESIGN", "P-DAN") == 100
    prov = plan.assignments["T-DESIGN/P-ANA"].provenance
    assert prov is not None and prov.kind is ProvenanceKind.OWNER and prov.by == "owner"


def test_a_new_people_list_goes_after_the_sizing(tmp_path: Path) -> None:
    status, _, writes = run(
        {"op": "set_assignment", "task": "T-CABLING", "person": "P-ANA", "percent": "50"}
    )
    assert status == 200
    assert diff("wbs/40-it.yaml", writes["wbs/40-it.yaml"]) == [
        "+    people:",
        "+      - {person: P-ANA, percent: 50}",
    ]
    lines = writes["wbs/40-it.yaml"].splitlines()
    assert lines[lines.index("    duration: 1d") + 1] == "    people:"
    assert percent_of(load(tmp_path, writes), "T-CABLING", "P-ANA") == 50


def test_changing_a_percent_keeps_the_place_and_drops_the_old_origin(tmp_path: Path) -> None:
    status, _, writes = run(
        {"op": "set_assignment", "task": "T-REWIRE", "person": "P-ANA", "percent": 80}
    )
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        "-      - {person: P-ANA, percent: 100, provenance: {kind: confirmed, by: owner, "
        "date: 2026-12-03}}",
        "+      - {person: P-ANA, percent: 80}",
    ]
    plan = load(tmp_path, writes)
    assert percent_of(plan, "T-REWIRE", "P-ANA") == 80
    assert plan.assignments["T-REWIRE/P-ANA"].provenance is None


def test_a_proposed_assignment_records_the_assistant_and_the_note() -> None:
    status, _, writes = run(
        {
            "op": "set_assignment",
            "task": "T-PAINT",
            "person": "P-CARA",
            "percent": 33.5,
            "origin": {"kind": "proposed", "note": "a third of her week"},
        }
    )
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"]) == [
        "-      - {person: P-CARA, percent: 50}",
        "+      - {person: P-CARA, percent: 33.5, provenance: {kind: proposed, by: assistant, "
        "date: 2026-12-13, note: a third of her week}}",
    ]


def test_the_viewer_writes_by_owner_for_a_source() -> None:
    _, _, writes = run(
        {
            "op": "set_assignment",
            "task": "T-PAINT",
            "person": "P-CARA",
            "percent": 50,
            "origin": {"kind": "source", "ref": "brief.md §8"},
        },
        author="owner-viewer",
    )
    assert (
        "provenance: {kind: source, ref: brief.md §8, by: owner, date: 2026-12-13}"
        in (writes["wbs/30-finishing.yaml"])
    )


def test_a_bare_id_becomes_a_mapping_when_its_percent_changes() -> None:
    status, _, writes = run(
        {"op": "set_assignment", "task": "T-TILES", "person": "P-BEN", "percent": 50}
    )
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"]) == [
        "-    people: [P-BEN]",
        "+    people:",
        "+      - {person: P-BEN, percent: 50}",
    ]


def test_an_assignment_in_a_block_list_is_appended_after_the_last_entry() -> None:
    status, _, writes = run(
        {"op": "set_assignment", "task": "T-PAINT", "person": "P-ANA", "percent": 25}
    )
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"]) == [
        "+      - {person: P-ANA, percent: 25}",
    ]
    lines = writes["wbs/30-finishing.yaml"].splitlines()
    assert lines[lines.index("      - {person: P-ANA, percent: 25}") - 1] == (
        "      - {person: P-CARA, percent: 50}"
    )


def test_overloading_a_person_is_allowed(tmp_path: Path) -> None:
    """TO #283: P-BEN on a task that overlaps his other task is written; the engine flags it."""
    status, _, writes = run(
        {"op": "set_assignment", "task": "T-REWIRE", "person": "P-BEN", "percent": 100}
    )
    assert status == 200
    assert percent_of(load(tmp_path, writes), "T-REWIRE", "P-BEN") == 100


def test_the_maximum_can_be_raised() -> None:
    status, _, _ = run(
        {"op": "set_assignment", "task": "T-PAINT", "person": "P-ANA", "percent": 150},
        max_percent=Decimal(200),
    )
    assert status == 200


# ----------------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    "percent", [0, "0", -10, 150, "150", 100.5, "50%", "", "abc", "1e2", "050"]
)
def test_a_percent_out_of_range_or_not_a_number_is_refused(percent: Any) -> None:
    status, answer, _ = run(
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": percent}
    )
    assert status == 400
    assert answer["problem"]["code"] == "INVALID_VALUE"


def test_the_percent_message_gives_the_range() -> None:
    _, answer, _ = run(
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 150}
    )
    assert "more than 0 and at most 100" in answer["problem"]["message"]


@pytest.mark.parametrize(
    ("value", "text"), [(50, "50"), ("50", "50"), (" 12.5 ", "12.5"), (33.5, "33.5"), (100, "100")]
)
def test_percent_text_writes_the_number_as_given(value: Any, text: str) -> None:
    assert percent_text(value) == text


def test_an_unknown_person_is_refused_and_says_add_them_first() -> None:
    status, answer, _ = run(
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-NOBODY", "percent": 50}
    )
    assert status == 400
    problem = answer["problem"]
    assert problem["code"] == "NOT_FOUND"
    assert problem["items"] == ["P-NOBODY"]
    assert "Add them first" in problem["message"]


def test_an_item_that_is_not_a_person_is_not_a_person() -> None:
    status, answer, _ = run(
        {"op": "set_assignment", "task": "T-DESIGN", "person": "T-SURVEY", "percent": 50}
    )
    assert (status, answer["problem"]["code"]) == (400, "NOT_FOUND")
    assert "not a person" in answer["problem"]["message"]


def test_an_unknown_task_is_not_found() -> None:
    status, answer, _ = run(
        {"op": "set_assignment", "task": "T-NOPE", "person": "P-ANA", "percent": 50}
    )
    assert status == 400
    assert answer["problem"] == {
        "code": "NOT_FOUND",
        "message": "There is no item T-NOPE in the plan.",
        "items": ["T-NOPE"],
    }


@pytest.mark.parametrize(
    ("task", "kind"),
    [("G-DESIGN", "group"), ("M-PERMIT", "milestone"), ("S-JOBS", "sprint series")],
)
def test_only_tasks_take_people_and_needs(task: str, kind: str) -> None:
    for request in (
        {"op": "set_assignment", "task": task, "person": "P-ANA", "percent": 50},
        {"op": "set_need", "task": task, "role": "Electrician"},
    ):
        status, answer, _ = run(request)
        assert (status, answer["problem"]["code"]) == (400, "NOT_ALLOWED")
        assert f"is a {kind}" in answer["problem"]["message"]


def test_a_task_written_on_one_line_is_not_changed() -> None:
    texts = {
        "plan.yaml": TEXTS["plan.yaml"],
        "wbs/10-x.yaml": "id: G-X\nname: X\nitems:\n  - {id: T-X, name: X, duration: 1d}\n",
    }
    status, answer, _ = run(
        {"op": "set_assignment", "task": "T-X", "person": "P-ANA", "percent": 50}, texts
    )
    assert (status, answer["problem"]["code"]) == (400, "NOT_ALLOWED")


@pytest.mark.parametrize(
    "request_",
    [
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA"},
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": True},
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 5, "x": 1},
        {
            "op": "set_assignment",
            "task": "T-DESIGN",
            "person": "P-ANA",
            "percent": 5,
            "origin": {"kind": "confirmed"},
        },
        {
            "op": "set_assignment",
            "task": "T-DESIGN",
            "person": "P-ANA",
            "percent": 5,
            "origin": {"kind": "proposed"},
        },
        {"op": "set_need", "task": "T-DESIGN", "role": "X", "count": 0},
        {"op": "set_need", "task": "T-DESIGN", "role": ""},
        {"op": "remove_need", "task": "T-DESIGN", "role": "X", "confirmed": "yes"},
        {"op": "set_assignment", "task": "T DESIGN", "person": "P-ANA", "percent": 5},
    ],
)
def test_requests_off_the_schema_are_invalid(request_: dict[str, Any]) -> None:
    status, answer, _ = run(request_)
    assert (status, answer["problem"]["code"]) == (400, "INVALID_REQUEST")


# ----------------------------------------------------------------------------- fingerprints


def test_the_task_fingerprint_is_checked() -> None:
    fp = item_fingerprints(TEXTS)["T-DESIGN"]
    request = {
        "op": "set_assignment",
        "task": "T-DESIGN",
        "person": "P-DAN",
        "percent": 50,
        "fingerprint": fp,
    }
    assert run(request)[0] == 200
    status, answer, _ = run({**request, "fingerprint": "0123456789ab"})
    assert status == 409
    assert answer["conflict"] == {
        "item": {"kind": "task", "id": "T-DESIGN"},
        "yours": "50",
        "theirs": "100",
    }


def test_a_task_deleted_meanwhile_is_a_conflict_with_a_fingerprint() -> None:
    status, answer, _ = run(
        {
            "op": "remove_assignment",
            "task": "T-GONE",
            "person": "P-ANA",
            "fingerprint": "0123456789ab",
        }
    )
    assert status == 409
    assert answer["conflict"]["theirs"] is None


def test_the_answer_fingerprint_allows_the_next_edit() -> None:
    _, answer, writes = run(
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 50}
    )
    texts = {**TEXTS, **writes}
    status, _, _ = run(
        {
            "op": "set_assignment",
            "task": "T-DESIGN",
            "person": "P-ANA",
            "percent": 80,
            "fingerprint": answer["items"][0]["fingerprint"],
        },
        texts,
    )
    assert status == 200


def test_a_change_to_a_sibling_does_not_change_the_fingerprint() -> None:
    before = item_fingerprints(TEXTS)
    _, _, writes = run({"op": "set_assignment", "task": "T-DEMO", "person": "P-ANA", "percent": 5})
    after = item_fingerprints({**TEXTS, **writes})
    changed = {k for k in before if before[k] != after.get(k)}
    assert changed == {"T-DEMO"}


# ----------------------------------------------------------------------------- remove_assignment


def test_removing_from_a_block_list_removes_only_that_line(tmp_path: Path) -> None:
    status, _, writes = run({"op": "remove_assignment", "task": "T-PAINT", "person": "P-EVA"})
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"]) == [
        "-      - {person: P-EVA, percent: 100}",
    ]
    plan = load(tmp_path, writes)
    assert percent_of(plan, "T-PAINT", "P-EVA") is None
    assert percent_of(plan, "T-PAINT", "P-CARA") == 50


def test_removing_the_last_person_removes_the_key(tmp_path: Path) -> None:
    status, _, writes = run(
        {"op": "remove_assignment", "task": "T-REWIRE", "person": "P-ANA", "confirmed": True}
    )
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        "-    people:",
        "-      - {person: P-ANA, percent: 100, provenance: {kind: confirmed, by: owner, "
        "date: 2026-12-03}}",
    ]
    assert percent_of(load(tmp_path, writes), "T-REWIRE", "P-ANA") is None


def test_removing_from_a_flow_list_keeps_it_on_one_line() -> None:
    texts = {**TEXTS}
    texts["wbs/40-it.yaml"] = (texts["wbs/40-it.yaml"] or "").replace(
        "    duration: 1d\n", "    duration: 1d\n    people: [P-ANA, P-BEN]  # two\n", 1
    )
    status, _, writes = run(
        {"op": "remove_assignment", "task": "T-CABLING", "person": "P-ANA"}, texts
    )
    assert status == 200
    assert diff("wbs/40-it.yaml", writes["wbs/40-it.yaml"], texts) == [
        "-    people: [P-ANA, P-BEN]  # two",
        "+    people: [P-BEN]",
    ]


def test_removing_a_person_not_on_the_task_is_already_done() -> None:
    assert run({"op": "remove_assignment", "task": "T-DESIGN", "person": "P-ANA"}) == (
        200,
        {"ok": True},
        {},
    )


# ----------------------------------------------------------------------------- needs


def test_a_need_is_recorded_after_the_people(tmp_path: Path) -> None:
    status, _, writes = run(
        {
            "op": "set_need",
            "task": "T-INSTALL",
            "role": "Electrician",
            "count": 2,
            "origin": {"kind": "source", "ref": "brief.md §5", "quote": "two electricians"},
        }
    )
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"]) == [
        "+    needs:",
        "+      - {role: Electrician, count: 2, provenance: {kind: source, ref: brief.md §5, "
        "quote: two electricians, by: assistant, date: 2026-12-13}}",
    ]
    lines = writes["wbs/30-finishing.yaml"].splitlines()
    assert lines[lines.index("    needs:") - 1] == "    people: [P-ANA]"
    plan = load(tmp_path, writes)
    need = next(n for n in plan.needs if n.task_id == "T-INSTALL")
    assert (need.role, need.count, need.percent) == ("Electrician", 2, 100)
    assert need.provenance is not None and need.provenance.kind is ProvenanceKind.SOURCE


def test_a_need_never_counts_as_anyone_s_loading(tmp_path: Path) -> None:
    """TO #283: a need adds no assignment."""
    _, _, writes = run({"op": "set_need", "task": "T-REWIRE", "role": "Electrician"})
    before = load_folder(FIXTURE).project.assignments
    assert load(tmp_path, writes).project.assignments == before


def test_changing_a_need_rewrites_its_entry_with_the_values_given(tmp_path: Path) -> None:
    status, _, writes = run(
        {"op": "set_need", "task": "T-PLASTER", "role": "Plasterer", "percent": "80"}
    )
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        "-      - {role: Plasterer, count: 2}",
        "+      - {role: Plasterer, percent: 80}",
    ]
    need = next(n for n in load(tmp_path, writes).needs if n.task_id == "T-PLASTER")
    assert (need.count, need.percent) == (1, 80)


def test_a_second_role_is_appended() -> None:
    _, _, writes = run({"op": "set_need", "task": "T-PLASTER", "role": "Labourer", "count": 1})
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        "+      - {role: Labourer, count: 1}",
    ]


def test_a_role_that_needs_quotes_is_quoted(tmp_path: Path) -> None:
    _, _, writes = run({"op": "set_need", "task": "T-PLASTER", "role": "Site: helper"})
    assert '- {role: "Site: helper"}' in writes["wbs/20-works.yaml"]
    assert any(n.role == "Site: helper" for n in load(tmp_path, writes).needs)


@pytest.mark.parametrize("percent", [0, 101, "x"])
def test_a_need_percent_out_of_range_is_refused(percent: Any) -> None:
    status, answer, _ = run(
        {"op": "set_need", "task": "T-PLASTER", "role": "Plasterer", "percent": percent}
    )
    assert (status, answer["problem"]["code"]) == (400, "INVALID_VALUE")


def test_removing_the_only_need_removes_the_key(tmp_path: Path) -> None:
    status, _, writes = run({"op": "remove_need", "task": "T-PLASTER", "role": "Plasterer"})
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        "-    needs:",
        "-      - {role: Plasterer, count: 2}",
    ]
    assert not [n for n in load(tmp_path, writes).needs if n.task_id == "T-PLASTER"]


def test_removing_a_need_that_is_not_there_is_already_done() -> None:
    assert run({"op": "remove_need", "task": "T-PLASTER", "role": "Electrician"})[:2] == (
        200,
        {"ok": True},
    )


def test_a_need_conflict_gives_the_current_need() -> None:
    status, answer, _ = run(
        {
            "op": "set_need",
            "task": "T-PLASTER",
            "role": "Plasterer",
            "count": 3,
            "fingerprint": "0123456789ab",
        }
    )
    assert status == 409
    assert answer["conflict"]["yours"] == "Plasterer × 3"
    assert answer["conflict"]["theirs"] == "Plasterer × 2"


# ----------------------------------------------------------------------------- TO #281 as a run


def test_to_281_set_change_remove(tmp_path: Path) -> None:
    texts: dict[str, str | None] = dict(TEXTS)
    steps = [
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 50},
        {"op": "set_need", "task": "T-INSTALL", "role": "Electrician", "count": 2},
        {"op": "set_assignment", "task": "T-DESIGN", "person": "P-ANA", "percent": 80},
        {"op": "remove_assignment", "task": "T-DESIGN", "person": "P-ANA"},
        {"op": "remove_need", "task": "T-INSTALL", "role": "Electrician"},
    ]
    for step in steps:
        status, _, writes = run(step, texts)
        assert status == 200
        texts.update(writes)
    # back to the fixture, except that T-DESIGN's one-line list is now one entry per line
    assert {k for k in TEXTS if texts[k] != TEXTS[k]} == {"wbs/10-preparation.yaml"}
    assert diff("wbs/10-preparation.yaml", texts["wbs/10-preparation.yaml"] or "") == [
        "-        people: [P-DAN]",
        "+        people:",
        "+          - P-DAN",
    ]
    assert percent_of(load(tmp_path, {}, texts), "T-DESIGN", "P-DAN") == 100


def test_crlf_and_a_bom_are_kept() -> None:
    texts = {k: v.replace("\n", "\r\n") for k, v in TEXTS.items() if v is not None}
    texts["wbs/30-finishing.yaml"] = "﻿" + texts["wbs/30-finishing.yaml"]
    _, _, writes = run(
        {"op": "set_assignment", "task": "T-PAINT", "person": "P-ANA", "percent": 25}, dict(texts)
    )
    new = writes["wbs/30-finishing.yaml"]
    assert new.startswith("﻿")
    assert "\n" not in new.replace("\r\n", "")
    assert (
        new.replace("      - {person: P-ANA, percent: 25}\r\n", "", 1)
        == texts["wbs/30-finishing.yaml"]
    )
