"""Industry standards (#363): a standard file is imported as one batch (new STD- IDs, the file's
outline under a title naming the standard, every row tagged with it) and one standard is saved
back to a file that imports again."""

from __future__ import annotations

import pytest
import yaml

from project_planner.edits.api import apply_change
from project_planner.edits.batch import PlanFiles
from project_planner.planfiles.model import STANDARDS_OUTLINE
from project_planner.standards import (
    StandardFileError,
    export_standard,
    file_name_for,
    import_batch,
    read_standard,
    standard_names,
)

pytestmark = pytest.mark.unit

PLAN = 'format: "0.2"\nproject: {id: P, name: P, start: "2027-03-01"}\n'
REQUIREMENTS = "requirements:\n  - id: REQ-001\n    statement: The site has a fence.\n"
STANDARD = """\
columns:
  - {id: topic, name: Topic}
rows:
  - {title: Coaches}
  - {req: X-1, indent: 1, tags: {topic: Safety}}
  - {note: "Ask the league.", indent: 1}
  - {req: X-2, indent: 1}
requirements:
  - id: X-1
    statement: Every coach holds a first-aid certificate.
    level: L1
    status: Approved
  - id: X-2
    statement: A team has at most eighteen players.
  - id: X-3
    statement: A referee is named for every game.
"""


def files() -> PlanFiles:
    return PlanFiles({"plan.yaml": PLAN, "requirements.yaml": REQUIREMENTS})


def imported(state: PlanFiles, name: str, text: str = STANDARD) -> PlanFiles:
    result = apply_change(state, import_batch(state.plan(), name, text))
    assert result.status == 200, result.answer
    return result.files


def outline(state: PlanFiles) -> list[tuple[str, str, int, dict[str, str]]]:
    plan = state.plan()
    return [
        (r.kind.value, r.req_id or r.text or "", r.indent, dict(r.tags))
        for r in plan.outline_rows(STANDARDS_OUTLINE)
    ]


def test_an_import_adds_the_standard_under_its_title_with_new_ids_and_tags() -> None:
    state = imported(files(), "Provincial regulation")
    tag = {"standard": "Provincial regulation"}
    assert outline(state) == [
        ("title", "Provincial regulation", 0, {}),
        ("title", "Coaches", 1, tag),
        ("req", "STD-001", 2, {**tag, "topic": "Safety"}),
        ("note", "Ask the league.", 2, tag),
        ("req", "STD-002", 2, tag),
        ("req", "STD-003", 1, tag),  # a record no row names comes last
    ]
    records = {r.id: r for r in state.plan().requirement_records}
    first = records["STD-001"]
    assert first.kind.value == "standard"
    assert first.statement == "Every coach holds a first-aid certificate."
    assert (first.level, first.status) == ("L1", "Approved")
    assert first.provenance is not None and first.provenance.ref == "Provincial regulation"
    assert "X-1" not in records  # the file's IDs are not kept
    # The other views are untouched: the requirement stays in the register, alone.
    assert [r.req_id for r in state.plan().register_rows()] == ["REQ-001"]
    assert state.plan().problems == ()


def test_importing_the_same_standard_again_adds_a_copy_with_new_ids() -> None:
    state = imported(imported(files(), "Regulation"), "Regulation")
    names = standard_names(state.plan())
    assert names == ["Regulation", "Regulation (2)"]
    ids = [r.id for r in state.plan().requirement_records if r.kind.value == "standard"]
    assert ids == [f"STD-{n:03d}" for n in range(1, 7)]
    # The column is not added twice.
    assert [c.name for c in state.plan().register.std_columns] == ["Standard", "Topic"]


def test_a_deleted_id_is_never_given_again_by_an_import() -> None:
    state = imported(files(), "Regulation")
    record = next(r for r in state.plan().requirement_records if r.id == "STD-003")
    request = {"op": "delete_requirement", "id": "STD-003", "fingerprint": record.fingerprint}
    deleted = apply_change(state, request)
    assert deleted.status == 200, deleted.answer
    again = imported(deleted.files, "Other")
    ids = [r.id for r in again.plan().requirement_records if r.kind.value == "standard"]
    assert "STD-003" not in ids
    assert ids[-3:] == ["STD-004", "STD-005", "STD-006"]


def test_saving_a_standard_writes_only_its_rows_and_records_and_reads_back() -> None:
    state = imported(
        imported(files(), "Regulation"),
        "Safety code",
        "requirements:\n  - id: S-1\n    statement: Goals are anchored.\n",
    )
    plan = state.plan()
    text = export_standard(plan, "Regulation", state.text("requirements.yaml") or "")
    data = yaml.safe_load(text)
    assert data["columns"] == [{"id": "topic", "name": "Topic"}]
    assert [r.get("req") or r.get("title") or r.get("note") for r in data["rows"]] == [
        "Coaches",
        "STD-001",
        "Ask the league.",
        "STD-002",
        "STD-003",
    ]
    assert data["rows"][0].get("indent", 0) == 0  # moved left: the title of the plan is not saved
    assert [r["id"] for r in data["requirements"]] == ["STD-001", "STD-002", "STD-003"]
    assert all("standard" not in r.get("tags", {}) for r in data["rows"])
    # The saved file imports again, as a standard of its own.
    read = read_standard(text)
    assert len(read.records) == 3
    again = imported(state, "Regulation", text)
    assert "Regulation (2)" in standard_names(again.plan())


def test_a_standard_with_no_requirement_cannot_be_saved() -> None:
    with pytest.raises(StandardFileError, match="No requirement"):
        export_standard(files().plan(), "Nothing", REQUIREMENTS)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("rows: [", "not valid YAML"),
        ("- a\n- b\n", "requirements list"),
        ("requirements: []\n", "no requirements"),
        ("requirements:\n  - id: A\n", "Record A of the file has no statement"),
    ],
)
def test_a_file_that_is_not_a_standard_is_refused(text: str, message: str) -> None:
    with pytest.raises(StandardFileError, match=message):
        import_batch(files().plan(), "X", text)


def test_a_standard_needs_a_name() -> None:
    with pytest.raises(StandardFileError, match="name"):
        import_batch(files().plan(), "  ", STANDARD)


def test_the_file_name_is_the_standard_name() -> None:
    assert file_name_for("Provincial regulation") == "Provincial regulation.yaml"
    assert file_name_for('ISO 9001: "2015"') == "ISO 9001- -2015-.yaml"
