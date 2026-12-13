"""confirm_values (project_planner.edits.confirm, M04 #326): TO #291, and the item locator.

Only the provenance entries named change, from proposed to ``{kind: confirmed, by: owner,
date}`` with the note kept; every other byte of every file stays.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from project_planner.edits.confirm import PlanFiles, apply_confirm_values, item_fingerprints
from project_planner.planfiles.model import ProvenanceKind

from .conftest import ANSWER_SCHEMA
from .test_staffing import TEXTS, TODAY, diff, load

pytestmark = pytest.mark.unit


def run(
    values: list[dict[str, Any]],
    texts: dict[str, str | None] | None = None,
    *,
    validate: bool = True,
    **kw: Any,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    kw.setdefault("today", TODAY)
    result = apply_confirm_values(texts or TEXTS, {"op": "confirm_values", "values": values}, **kw)
    if validate:
        ANSWER_SCHEMA.validate(result.answer)
    if result.status != 200:
        assert result.writes == ()
    return result.status, result.answer, dict(result.writes)


def changed_files(writes: dict[str, str], texts: dict[str, str | None] | None = None) -> set[str]:
    base = texts or TEXTS
    return {name for name, text in writes.items() if text != base[name]}


# ----------------------------------------------------------------------------- every kind


def test_proposed_values_of_four_kinds_are_confirmed(tmp_path: Path) -> None:
    status, answer, writes = run(
        [
            {"item": "T-DEMO", "field": "duration"},
            {"item": "P-CARA", "field": "hourly_rate"},
            {"item": "F-SHELVES", "field": "estimate"},
            {"item": "REQ-008", "field": "item"},
            {"item": "ASM-001", "field": "item"},
        ],
        author="assistant",
    )
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"]) == [
        '-      duration: {kind: proposed, by: assistant, date: 2026-12-02, note: "one day per '
        'floor and one for the bathroom"}',
        '+      duration: {kind: confirmed, by: owner, date: 2026-12-13, note: "one day per '
        'floor and one for the bathroom"}',
    ]
    assert diff("plan.yaml", writes["plan.yaml"]) == [
        '-      hourly_rate: {kind: proposed, by: assistant, date: 2026-12-02, note: "typical '
        'local rate for a carpenter"}',
        '+      hourly_rate: {kind: confirmed, by: owner, date: 2026-12-13, note: "typical '
        'local rate for a carpenter"}',
    ]
    assert diff("backlog.yaml", writes["backlog.yaml"]) == [
        '-      - {id: F-SHELVES, name: Build the shelves, estimate: 2pd, provenance: {estimate: '
        '{kind: proposed, by: assistant, date: 2026-12-02, note: "two walls of shelves, a day '
        'each"}}}',
        '+      - {id: F-SHELVES, name: Build the shelves, estimate: 2pd, provenance: {estimate: '
        '{kind: confirmed, by: owner, date: 2026-12-13, note: "two walls of shelves, a day '
        'each"}}}',
    ]
    req = diff("requirements.yaml", writes["requirements.yaml"])
    added = [x for x in req if x.startswith("+")]
    assert len(req) == 4 and len(added) == 2
    assert all("kind: confirmed, by: owner, date: 2026-12-13" in x for x in added)
    after = item_fingerprints({**TEXTS, **writes})
    assert [(i["kind"], i["id"]) for i in answer["items"]] == [
        ("task", "T-DEMO"),
        ("person", "P-CARA"),
        ("backlog_item", "F-SHELVES"),
        ("requirement", "REQ-008"),
        ("assumption", "ASM-001"),
    ]
    assert all(i["fingerprint"] == after[i["id"]] for i in answer["items"])
    assert answer["requirements"] == [
        {"id": "REQ-008", "fingerprint": after["REQ-008"]},
        {"id": "ASM-001", "fingerprint": after["ASM-001"]},
    ]
    plan = load(tmp_path, writes)
    assert not plan.problems
    prov = plan.wbs["T-DEMO"].provenance["duration"]
    assert prov.kind is ProvenanceKind.CONFIRMED and prov.by == "owner"
    assert prov.date == TODAY and prov.note == "one day per floor and one for the bathroom"
    assert plan.people["P-CARA"].provenance["hourly_rate"].kind is ProvenanceKind.CONFIRMED


def test_a_value_already_confirmed_is_left_as_it_is() -> None:
    assert run([{"item": "T-REWIRE", "field": "people:P-ANA"}]) == (200, {"ok": True}, {})
    status, answer, writes = run(
        [{"item": "T-PLUMB", "field": "effort"}, {"item": "T-PLASTER", "field": "duration"}]
    )
    assert status == 200
    assert changed_files(writes) == {"wbs/20-works.yaml"}
    assert [i["id"] for i in answer["items"]] == ["T-PLASTER"]


def test_the_same_value_named_twice_is_confirmed_once() -> None:
    status, answer, writes = run(
        [{"item": "T-DEMO", "field": "duration"}, {"item": "T-DEMO", "field": "duration"}]
    )
    assert status == 200
    assert len(diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"])) == 2
    assert len(answer["items"]) == 1


# ----------------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("value", "why"),
    [
        ({"item": "T-SURVEY", "field": "duration"}, "it is from brief.md §3"),
        ({"item": "T-PAINT", "field": "effort"}, "it is the owner's own value"),
        ({"item": "P-BEN", "field": "hourly_rate"}, "it is the owner's own value"),
        ({"item": "P-EVA", "field": "hourly_rate"}, "no origin is recorded"),
        ({"item": "T-INSTALL", "field": "duration"}, "no origin is recorded"),
        ({"item": "T-PLASTER", "field": "needs:Plasterer"}, "no origin is recorded"),
        ({"item": "T-SURVEY", "field": "people:P-DAN"}, "no origin is recorded"),
        ({"item": "REQ-001", "field": "item"}, "it is from"),
    ],
)
def test_a_value_that_is_not_proposed_is_refused_and_nothing_is_written(
    value: dict[str, str], why: str
) -> None:
    status, answer, writes = run([{"item": "T-DEMO", "field": "duration"}, value])
    assert status == 400
    problem = answer["problem"]
    assert problem["code"] == "NOT_PROPOSED"
    assert problem["index"] == 1
    assert problem["items"] == [value["item"]]
    assert why in problem["message"]
    assert "Nothing was confirmed" in problem["message"]
    assert writes == {}


@pytest.mark.parametrize(
    "value",
    [
        {"item": "T-DEMO", "field": "people:P-ANA"},  # not on the task
        {"item": "T-DEMO", "field": "colour:red"},  # not a list
        {"item": "T-DEMO", "field": "objective"},  # no such provenance
        {"item": "REQ-008", "field": "statement"},  # a record has one origin
    ],
)
def test_a_value_that_does_not_exist_is_not_proposed(value: dict[str, str]) -> None:
    status, answer, _ = run([value])
    assert (status, answer["problem"]["code"], answer["problem"]["index"]) == (
        400,
        "NOT_PROPOSED",
        0,
    )


def test_an_unknown_item_is_not_found_with_its_index() -> None:
    status, answer, _ = run(
        [{"item": "T-DEMO", "field": "duration"}, {"item": "T-NOPE", "field": "duration"}]
    )
    assert status == 400
    assert answer["problem"] == {
        "code": "NOT_FOUND",
        "message": "There is no item T-NOPE in the plan.",
        "index": 1,
        "items": ["T-NOPE"],
    }


def test_the_fingerprint_of_each_item_is_checked() -> None:
    prints = item_fingerprints(TEXTS)
    ok = [
        {"item": "T-DEMO", "field": "duration", "fingerprint": prints["T-DEMO"]},
        {"item": "F-SHELVES", "field": "estimate", "fingerprint": prints["F-SHELVES"]},
    ]
    assert run(ok)[0] == 200
    status, answer, writes = run(
        [ok[0], {"item": "F-SHELVES", "field": "estimate", "fingerprint": "0123456789ab"}]
    )
    assert status == 409
    assert answer["conflict"] == {
        "item": {"kind": "backlog_item", "id": "F-SHELVES"},
        "yours": None,
        "theirs": None,
    }
    assert writes == {}


def test_an_item_deleted_meanwhile_is_a_conflict_when_a_fingerprint_was_given() -> None:
    status, answer, _ = run([{"item": "T-GONE", "field": "effort", "fingerprint": "0123456789ab"}])
    assert status == 409
    assert answer["conflict"]["item"] == {"kind": "task", "id": "T-GONE"}


def test_a_deliverable_conflict_names_its_kind() -> None:
    """ConflictItemKind lacks ``deliverable`` (contract change requested), so not validated."""
    texts = dict(TEXTS)
    texts["plan.yaml"] = (texts["plan.yaml"] or "").replace(
        'item: {kind: source, ref: "brief.md §7"}',
        "item: {kind: proposed, by: assistant, note: x}",
    )
    assert run([{"item": "D-ELEC-CERT", "field": "item"}], texts)[0] == 200
    status, answer, _ = run(
        [{"item": "D-ELEC-CERT", "field": "item", "fingerprint": "0123456789ab"}],
        texts,
        validate=False,
    )
    assert status == 409
    assert answer["conflict"]["item"] == {"kind": "deliverable", "id": "D-ELEC-CERT"}


@pytest.mark.parametrize(
    "values",
    [
        [],
        [{"item": "T-DEMO"}],
        [{"item": "T-DEMO", "field": ""}],
        [{"item": "T-DEMO", "field": "duration", "x": 1}],
        [{"item": "T-DEMO", "field": "duration", "fingerprint": "abc"}],
    ],
)
def test_requests_off_the_schema_are_invalid(values: list[Any]) -> None:
    status, answer, _ = run(values)
    assert (status, answer["problem"]["code"]) == (400, "INVALID_REQUEST")


# ----------------------------------------------------------------------------- shapes


def _with(file: str, old: str, new: str) -> dict[str, str | None]:
    texts = dict(TEXTS)
    text = texts[file] or ""
    assert old in text
    texts[file] = text.replace(old, new, 1)
    return texts


@pytest.mark.parametrize(
    ("file", "old", "new", "field", "item"),
    [
        (
            "wbs/30-finishing.yaml",
            "      - {person: P-CARA, percent: 50}",
            "      - {person: P-CARA, percent: 50, provenance: {kind: proposed, by: a, note: n}}",
            "people:P-CARA",
            "T-PAINT",
        ),
        (
            "wbs/20-works.yaml",
            "      - {role: Plasterer, count: 2}",
            "      - {role: Plasterer, count: 2, provenance: {kind: proposed, by: a, note: n}}",
            "needs:Plasterer",
            "T-PLASTER",
        ),
        (
            "wbs/30-finishing.yaml",
            "    after: [T-PLUMB]",
            "    after:\n      - {item: T-PLUMB, provenance: {kind: proposed, by: a, note: n}}",
            "after:T-PLUMB",
            "T-TILES",
        ),
        (
            "sprints.yaml",
            "          - {person: P-CARA, percent: 100}",
            "          - {person: P-CARA, percent: 100, provenance: {kind: proposed, by: a, "
            "note: n}}",
            "members:P-CARA",
            "C",
        ),
        (
            "sprints.yaml",
            "      sprint_length: {kind: owner, by: owner, date: 2026-12-04}",
            "      sprint_length: {kind: owner, by: owner, date: 2026-12-04}\n"
            "      focus_factor: {kind: proposed, by: a, note: n}",
            "focus_factor",
            "S-JOBS",
        ),
    ],
)
def test_list_entries_and_series_values_are_confirmed_in_place(
    tmp_path: Path, file: str, old: str, new: str, field: str, item: str
) -> None:
    texts = _with(file, old, new)
    status, answer, writes = run([{"item": item, "field": field}], texts)
    assert status == 200, answer
    assert changed_files(writes, texts) == {file}
    lines = diff(file, writes[file], texts)
    assert len(lines) == 2
    assert lines[0][1:].replace("{kind: proposed, by: a, note: n}", "") == lines[1][1:].replace(
        "{kind: confirmed, by: owner, date: 2026-12-13, note: n}", ""
    )
    assert not load(tmp_path, writes, texts).problems


def test_a_record_written_over_several_lines_becomes_one_line() -> None:
    texts = _with(
        "wbs/20-works.yaml",
        '      duration: {kind: proposed, by: assistant, date: 2026-12-02, note: "one day per '
        'floor and one for the bathroom"}',
        "      duration:\n        kind: proposed\n        by: assistant\n"
        "        note: 'a day per floor'  # why",
    )
    status, _, writes = run([{"item": "T-DEMO", "field": "duration"}], texts)
    assert status == 200
    assert diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"], texts) == [
        "-      duration:",
        "-        kind: proposed",
        "-        by: assistant",
        "-        note: 'a day per floor'  # why",
        "+      duration: {kind: confirmed, by: owner, date: 2026-12-13, note: 'a day per floor'}",
    ]


def test_two_records_on_one_line_are_both_confirmed() -> None:
    texts = _with(
        "wbs/30-finishing.yaml",
        "    after: [T-PLUMB]",
        "    after: [{item: T-PLUMB, provenance: {kind: proposed, by: a, note: x}}, "
        "{item: T-PLASTER, provenance: {kind: proposed, by: b, ref: r, note: y}}]",
    )
    status, _, writes = run(
        [
            {"item": "T-TILES", "field": "after:T-PLASTER"},
            {"item": "T-TILES", "field": "after:T-PLUMB"},
        ],
        texts,
    )
    assert status == 200
    assert diff("wbs/30-finishing.yaml", writes["wbs/30-finishing.yaml"], texts)[1] == (
        "+    after: [{item: T-PLUMB, provenance: {kind: confirmed, by: owner, "
        "date: 2026-12-13, note: x}}, {item: T-PLASTER, provenance: {kind: confirmed, "
        "ref: r, by: owner, date: 2026-12-13, note: y}}]"
    )


def test_the_whole_list_record_is_its_own_field() -> None:
    texts = _with(
        "wbs/30-finishing.yaml",
        "      effort: {kind: owner, by: owner, date: 2026-12-04}\n\n  - id: T-TILES",
        "      effort: {kind: owner, by: owner, date: 2026-12-04}\n"
        "      people: {kind: proposed, by: a, note: n}\n\n  - id: T-TILES",
    )
    assert run([{"item": "T-PAINT", "field": "people:P-EVA"}], texts)[1]["problem"]["code"] == (
        "NOT_PROPOSED"
    )
    assert run([{"item": "T-PAINT", "field": "people"}], texts)[0] == 200


def test_crlf_is_kept() -> None:
    texts = {k: (v or "").replace("\n", "\r\n") for k, v in TEXTS.items()}
    _, _, writes = run([{"item": "T-PLASTER", "field": "duration"}], dict(texts))
    new = writes["wbs/20-works.yaml"]
    assert "\n" not in new.replace("\r\n", "")
    assert len(new.splitlines()) == len(texts["wbs/20-works.yaml"].splitlines())


# ----------------------------------------------------------------------------- TO #291


def _six_proposed() -> dict[str, str | None]:
    """TO #291's set-up: T-PAINT, T-TILES and T-INSTALL proposed too (phase 3)."""
    texts = dict(TEXTS)
    text = texts["wbs/30-finishing.yaml"] or ""
    text = text.replace(
        "      effort: {kind: owner, by: owner, date: 2026-12-04}",
        "      effort: {kind: proposed, by: assistant, date: 2026-12-12, note: p3}",
    )
    text = text.replace(
        "    structure: {technical: Electrical}\n\n  - id: T-INSPECT",
        "    structure: {technical: Electrical}\n    provenance:\n"
        "      duration: {kind: proposed, by: assistant, date: 2026-12-12, note: p3}\n\n"
        "  - id: T-INSPECT",
    )
    texts["wbs/30-finishing.yaml"] = text
    return texts


def test_to_291_keep_those_confirms_exactly_the_three_named(tmp_path: Path) -> None:
    texts = _six_proposed()
    before = load(tmp_path / "before", {}, texts)
    proposed = sorted(
        (item_id, field)
        for item_id, info in before.wbs.items()
        for field, prov in info.provenance.items()
        if prov.kind is ProvenanceKind.PROPOSED
    )
    assert proposed == [
        ("T-DEMO", "duration"),
        ("T-INSTALL", "duration"),
        ("T-PAINT", "effort"),
        ("T-PLASTER", "duration"),
        ("T-REWIRE", "effort"),
        ("T-TILES", "effort"),
    ]
    status, _, writes = run(
        [
            {"item": "T-DEMO", "field": "duration"},
            {"item": "T-REWIRE", "field": "effort"},
            {"item": "T-PLASTER", "field": "duration"},
        ],
        texts,
    )
    assert status == 200
    assert changed_files(writes, texts) == {"wbs/20-works.yaml"}
    lines = diff("wbs/20-works.yaml", writes["wbs/20-works.yaml"], texts)
    assert len(lines) == 6
    assert sum(x.startswith("-") for x in lines) == 3
    assert all("kind: confirmed, by: owner" in x for x in lines if x.startswith("+"))
    after = load(tmp_path / "after", writes, texts)
    kinds = {
        (item_id, field): prov.kind
        for item_id, info in after.wbs.items()
        for field, prov in info.provenance.items()
    }
    for key in [("T-DEMO", "duration"), ("T-REWIRE", "effort"), ("T-PLASTER", "duration")]:
        assert kinds[key] is ProvenanceKind.CONFIRMED
    for key in [("T-PAINT", "effort"), ("T-TILES", "effort"), ("T-INSTALL", "duration")]:
        assert kinds[key] is ProvenanceKind.PROPOSED
    assert not after.problems


def test_by_is_owner_whoever_sends_it() -> None:
    for author in ("assistant", "owner-chat", "owner-viewer"):
        _, _, writes = run([{"item": "T-DEMO", "field": "duration"}], author=author)
        assert "{kind: confirmed, by: owner, date: 2026-12-13" in writes["wbs/20-works.yaml"]


# ----------------------------------------------------------------------------- the locator


def test_every_item_of_the_fixture_is_located_with_its_kind() -> None:
    files = PlanFiles(TEXTS)
    kinds = {item_id: item.kind for item_id, item in files.items.items()}
    assert kinds["G-PREP"] == "group" and kinds["G-DESIGN"] == "group"
    assert kinds["T-DESIGN"] == "task" and kinds["M-PERMIT"] == "milestone"
    assert kinds["S-JOBS"] == "sprint_series" and kinds["C"] == "track"
    assert kinds["E-JOBS"] == "backlog_item" and kinds["F-DOORS"] == "backlog_item"
    assert kinds["P-ANA"] == "person" and kinds["D-PERMIT"] == "deliverable"
    assert kinds["REQ-001"] == "requirement" and kinds["ASM-001"] == "assumption"
    assert files.items["T-DESIGN"].file == "wbs/10-preparation.yaml"


def test_a_group_fingerprint_leaves_out_its_children() -> None:
    prints = item_fingerprints(TEXTS)
    texts = _with("wbs/10-preparation.yaml", "    duration: 2d\n", "    duration: 3d\n")
    after = item_fingerprints(texts)
    assert after["T-SURVEY"] != prints["T-SURVEY"]
    assert after["G-PREP"] == prints["G-PREP"]
    assert after["G-DESIGN"] == prints["G-DESIGN"]
    renamed = _with("wbs/10-preparation.yaml", "name: Preparation", "name: Prep")
    assert item_fingerprints(renamed)["G-PREP"] != prints["G-PREP"]


def test_people_and_records_fingerprints_match_the_existing_ones() -> None:
    from project_planner.edits.plan_settings import person_fingerprints
    from project_planner.planfiles import load_folder

    prints = item_fingerprints(TEXTS)
    for pid, fp in person_fingerprints(TEXTS["plan.yaml"] or "").items():
        assert prints[pid] == fp
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "plans" / "assistant"
    for record in load_folder(fixture).requirement_records:
        assert prints[record.id] == record.fingerprint


def test_a_requirement_fingerprint_given_is_checked() -> None:
    status, answer, _ = run(
        [{"item": "REQ-008", "field": "item", "fingerprint": "0123456789ab"}]
    )
    assert status == 409
    assert answer["conflict"]["item"] == {"kind": "requirement", "id": "REQ-008"}


def test_an_unreadable_file_is_named_for_an_unknown_id() -> None:
    texts = dict(TEXTS)
    texts["wbs/40-it.yaml"] = "id: G-IT\nitems: [\n"
    status, answer, _ = run([{"item": "T-WIFI", "field": "duration"}], texts)
    assert (status, answer["problem"]["code"]) == (400, "FILE_NOT_READABLE")
    assert run([{"item": "T-DEMO", "field": "duration"}], texts)[0] == 200


def test_dates_default_to_today() -> None:
    _, _, writes = run([{"item": "T-DEMO", "field": "duration"}], today=None)
    assert f"date: {dt.date.today().isoformat()}" in writes["wbs/20-works.yaml"]
