"""The ``assistant`` fixture and its 10,000-task variant (M01, #323; implementation plan §3.4).

The fixture's README is the oracle of the procedures for talking to the plan
(``docs/test-procedures-assistant.md``); these tests keep it true.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from project_planner.planfiles.loader import Loader, check_folder
from project_planner.snapshot.build import build_snapshot

from .conftest import PLANS, folder_errors

pytestmark = pytest.mark.unit

FIXTURE = PLANS / "assistant"
ORIGIN_KINDS = {"owner", "source", "proposed", "confirmed"}


def _load_generator() -> Any:
    spec = importlib.util.spec_from_file_location("assistant_make_large", FIXTURE / "make_large.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


make_large = _load_generator()


def _yaml(name: str) -> Any:
    return yaml.safe_load((FIXTURE / name).read_text(encoding="utf-8"))


def _plan_files() -> Iterator[tuple[str, Any]]:
    for name in ("plan.yaml", "sprints.yaml", "backlog.yaml", "requirements.yaml"):
        yield name, _yaml(name)
    for path in sorted((FIXTURE / "wbs").glob("*.yaml")):
        yield f"wbs/{path.name}", yaml.safe_load(path.read_text(encoding="utf-8"))


def _records(data: Any, owner: str | None = None) -> Iterator[tuple[str | None, dict[str, Any]]]:
    """Every provenance record, with the ID of the item it belongs to."""
    if isinstance(data, dict):
        if data.get("kind") in ORIGIN_KINDS and "statement" not in data:
            yield owner, data
            return
        here = data.get("id", owner) if "name" in data or "statement" in data else owner
        if "statement" in data and isinstance(data.get("provenance"), dict):
            yield data["id"], data["provenance"]
            return
        for value in data.values():
            yield from _records(value, here)
    elif isinstance(data, list):
        for value in data:
            yield from _records(value, owner)


def _all_records() -> list[tuple[str | None, dict[str, Any]]]:
    return [rec for _, data in _plan_files() for rec in _records(data)]


def _rows(folder: Path = FIXTURE) -> dict[str, dict[str, Any]]:
    return {row["id"]: row for row in build_snapshot(folder)["rows"]}


# --- loads clean ----------------------------------------------------------------------


def test_the_fixture_has_no_problem_and_passes_the_schema() -> None:
    assert check_folder(FIXTURE) == []
    assert folder_errors(FIXTURE) == {}


def test_the_fixture_is_complete_and_its_figures_match_the_readme() -> None:
    snap = build_snapshot(FIXTURE)
    totals = snap["totals"]
    assert (totals["finish"], totals["finish_complete"]) == ("2027-05-05T16:00", True)
    assert (totals["cost"], totals["cost_complete"]) == ("20280", True)
    assert (totals["effort_days"], totals["working_span_days"]) == ("50.5", "48")
    assert totals["counts"]["tasks"] == make_large.FIXTURE_TASKS == 15
    assert snap["gaps"] == [] and snap["problems"] == []
    assert not any(p["overloaded"] for p in snap["loading"]["people"])
    rows = {r["id"]: r for r in snap["rows"]}
    assert rows["G-DESIGN"]["wbs"] == "1.2" and rows["G-DESIGN"]["kind"] == "group"
    dates = {
        "T-DEMO": ("2027-03-31T08:00", "2027-04-02T16:00"),
        "T-REWIRE": ("2027-04-06T08:00", "2027-04-20T16:00"),
        "T-PLUMB": ("2027-04-01T08:00", "2027-04-09T16:00"),
        "T-PLASTER": ("2027-04-21T08:00", "2027-04-26T16:00"),
        "T-TILES": ("2027-04-10T08:00", "2027-04-13T16:00"),
        "T-INSTALL": ("2027-05-03T08:00", "2027-05-04T16:00"),
        "S-JOBS": ("2027-04-06T08:00", "2027-04-19T16:00"),
    }
    for item, (start, finish) in dates.items():
        assert (rows[item]["results"]["start"], rows[item]["results"]["finish"]) == (start, finish)
    sprints = {s["id"]: s for s in snap["sprints"]["series"][0]["sprints"]}
    assert (sprints["C1"]["capacity"], sprints["C1"]["load"]) == ("4.8", "3")
    assert (sprints["C2"]["capacity"], sprints["C2"]["load"], sprints["C2"]["state"]) == (
        "4",
        "4",
        "full",
    )


def _finish_after(tmp_path: Path, file: str, old: str, new: str) -> str:
    copy = tmp_path / "plan"
    shutil.copytree(FIXTURE, copy)
    path = copy / file
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")
    return build_snapshot(copy)["totals"]["finish"]


def test_the_critical_chain_runs_through_t_rewire_and_t_plumb_has_slack(tmp_path: Path) -> None:
    longer_rewire = _finish_after(tmp_path / "a", "wbs/20-works.yaml", "effort: 12d", "effort: 14d")
    assert longer_rewire == "2027-05-07T16:00"
    longer_plumb = _finish_after(tmp_path / "b", "wbs/20-works.yaml", "effort: 6d", "effort: 7d")
    assert longer_plumb == "2027-05-05T16:00"


# --- what the procedures name ------------------------------------------------------------


def test_every_origin_kind_is_present_and_t_rewire_has_four() -> None:
    records = _all_records()
    assert {rec["kind"] for _, rec in records} == {"owner", "source", "proposed", "confirmed"}
    rewire = {rec["kind"] for item, rec in records if item == "T-REWIRE"}
    assert rewire == {"owner", "source", "proposed", "confirmed"}
    for _, rec in records:
        if rec["kind"] == "owner":
            assert rec.get("by", "owner") == "owner"
        if rec["kind"] == "proposed":
            assert rec["by"] == "assistant" and rec["note"]
        if rec["kind"] == "source":
            assert re.fullmatch(r"(brief|rfp)\.md §[0-9.]+", rec["ref"])


def test_exactly_seven_proposed_values_of_four_item_kinds() -> None:
    proposed = [item for item, rec in _all_records() if rec["kind"] == "proposed"]
    assert proposed == [
        "P-CARA",  # plan.yaml
        "F-SHELVES",  # backlog.yaml
        "REQ-008",  # requirements.yaml
        "ASM-001",
        "T-DEMO",  # wbs/20-works.yaml
        "T-REWIRE",
        "T-PLASTER",
    ]
    kinds = {"P": "person", "F": "backlog_item", "R": "requirement", "A": "requirement"}
    assert Counter(kinds.get(item[0], "row") for item in proposed) == {
        "row": 3,
        "person": 1,
        "backlog_item": 1,
        "requirement": 2,
    }


def _wbs_items() -> dict[str, tuple[str | None, dict[str, Any]]]:
    """Every WBS item of the wbs/ files: ID -> (parent ID, the item as read)."""
    found: dict[str, tuple[str | None, dict[str, Any]]] = {}

    def walk(item: dict[str, Any], parent: str | None) -> None:
        found[item["id"]] = (parent, item)
        for child in item.get("items", []):
            walk(child, item["id"])

    for name, data in _plan_files():
        if name.startswith("wbs/"):
            walk(data, None)
    return found


def _after(item: dict[str, Any]) -> set[str]:
    return {d if isinstance(d, str) else d["item"] for d in item.get("after", [])}


def _people(item: dict[str, Any]) -> set[str]:
    return {p if isinstance(p, str) else p["person"] for p in item.get("people", [])}


def test_people_dependents_and_deletable_groups() -> None:
    items = _wbs_items()
    assert [i for i, (_, item) in items.items() if "P-BEN" in _people(item)] == [
        "T-PLUMB",
        "T-TILES",
    ]
    assert "P-ANA" not in _people(items["T-DESIGN"][1])
    in_it = [i for i, (parent, _) in items.items() if parent == "G-IT"]
    assert in_it == ["T-CABLING", "T-WIFI"]
    for i, (parent, item) in items.items():
        if i != "G-IT" and parent != "G-IT":
            assert not _after(item) & set(in_it), i
    deliverables = _yaml("plan.yaml")["deliverables"]
    assert not any(set(d["produced_by"]) & set(in_it) for d in deliverables)
    assert [i for i, (_, item) in items.items() if "T-TILES" in _after(item)] == ["T-CLEAN"]
    assert items["G-DESIGN"][0] == "G-PREP"
    assert Loader().load(FIXTURE).retired_ids == ()


def test_requirements_documents_and_register() -> None:
    text = (FIXTURE / "requirements.yaml").read_text(encoding="utf-8")
    ids = [r["id"] for r in _yaml("requirements.yaml")["requirements"]]
    assert ids == [
        "REQ-001",
        "REQ-002",
        "REQ-005",
        "REQ-008",
        "REQ-012",
        "REQ-020",
        "REQ-021",
        "REQ-031",
        "ASM-001",
    ]
    for folded in ("REQ-012", "REQ-021"):
        assert re.search(rf"- id: {folded}\n(?:    .*\n)*?    statement: >-\n", text), folded
    rows = _yaml("register.yaml")["rows"]
    arranged = [row["req"] for row in rows if "req" in row]
    assert set(ids) - set(arranged) == {"REQ-021"}
    rfp = (FIXTURE / "rfp.md").read_text(encoding="utf-8")
    assert re.findall(r"^### (2\.\d) ", rfp, flags=re.M) == ["2.1", "2.2", "2.3", "2.4", "2.5"]
    brief = (FIXTURE / "brief.md").read_text(encoding="utf-8")
    assert "these figures are confirmed" in brief
    for ref in {rec["ref"] for _, rec in _all_records() if rec["kind"] == "source"}:
        doc, section = ref.split(" §")
        body = brief if doc == "brief.md" else rfp
        assert re.search(rf"^##+ {re.escape(section)}\.? ", body, flags=re.M), ref
    for _, rec in _all_records():
        if rec.get("quote"):
            source = brief if rec["ref"].startswith("brief") else rfp
            assert rec["quote"] in " ".join(source.split()), rec["quote"]


# --- the 10,000-task variant ------------------------------------------------------------


def test_the_generator_keeps_the_fixture_and_adds_exactly_the_tasks(tmp_path: Path) -> None:
    folder = make_large.make_large(tmp_path / "v", tasks=1_234, seed=3)
    assert check_folder(folder) == []
    plan = Loader().load(folder)
    tasks = [i for i, item in plan.wbs.items() if item.kind.value == "task"]
    assert len(tasks) == 1_234
    for name in make_large.PLAN_FILES:
        if name != "plan.yaml":
            assert (folder / name).read_bytes() == (FIXTURE / name).read_bytes()
    original = (FIXTURE / "plan.yaml").read_text(encoding="utf-8")
    written = (folder / "plan.yaml").read_text(encoding="utf-8")
    assert written.replace("".join(re.findall(r"  - \{id: P-B\d+.*\n", written)), "") == (
        original.replace("\r\n", "\n")
    )
    again = make_large.make_large(tmp_path / "w", tasks=1_234, seed=3)
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            assert (again / path.relative_to(folder)).read_bytes() == path.read_bytes()
    with pytest.raises(ValueError, match="not empty"):
        make_large.make_large(folder, tasks=20)
    with pytest.raises(ValueError, match="15 tasks"):
        make_large.make_large(tmp_path / "x", tasks=10)


@pytest.mark.slow
def test_the_10k_variant_is_a_valid_plan(tmp_path: Path) -> None:
    out = subprocess.run(
        [sys.executable, str(FIXTURE / "make_large.py"), str(tmp_path / "large")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "10000 tasks" in out.stdout
    folder = tmp_path / "large"
    assert check_folder(folder) == []
    snap = build_snapshot(folder)
    assert snap["meta"]["state"] == "ready"
    assert snap["totals"]["counts"]["tasks"] == 10_000
    assert snap["totals"]["finish_complete"] is True
    assert {"T-REWIRE", "G-WORKS", "T-B09985"} <= {r["id"] for r in snap["rows"]}
