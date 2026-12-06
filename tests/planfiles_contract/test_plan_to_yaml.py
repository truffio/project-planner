"""Generator test: tools/plan_to_yaml.py writes a schema-valid plan folder that holds the
generated project."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from project_planner.planfiles.schema import load_yaml_as_json

from .conftest import REPO, folder_errors

pytestmark = pytest.mark.unit


def _tool() -> ModuleType:
    tools = str(REPO / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    spec = importlib.util.spec_from_file_location(
        "plan_to_yaml", REPO / "tools" / "plan_to_yaml.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _walk(item: dict, parent: str | None, out: dict) -> None:
    out[item["id"]] = (item, parent)
    for child in item.get("items", []):
        _walk(child, item["id"], out)


def test_1000_tasks_folder_validates_and_holds_the_project(tmp_path: Path):
    tool = _tool()
    out = tmp_path / "plan-1k"
    assert tool.main(["1000", str(out)]) == 0
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert files[0] == "plan.yaml" and all(f.startswith("wbs/") for f in files[1:])
    assert folder_errors(out) == {}

    project = tool.generate(1000, 0)
    plan = load_yaml_as_json((out / "plan.yaml").read_text(encoding="utf-8"))
    assert plan["format"] == "0.2"
    assert plan["project"]["start"] == project.start.isoformat()
    assert len(plan["calendar"]["holidays"]) == len(project.calendar.holidays)
    assert {p["id"] for p in plan["people"]} == {r.id for r in project.resources}

    items: dict = {}
    tops = [load_yaml_as_json((out / f).read_text(encoding="utf-8")) for f in files[1:]]
    for top in tops:
        _walk(top, None, items)
    assert [t["id"] for t in tops] == [n.id for n in project.children(None)]
    assert set(items) == {n.id for n in project.nodes}
    leaves = sum(1 for item, _ in items.values() if "items" not in item)
    assert leaves == 1000

    for node in project.nodes:
        item, parent = items[node.id]
        assert parent == node.parent_id
        assert item.get("type", "group" if "items" in item else "task") == node.kind.value
        if node.sizing is not None:
            key = "duration" if node.sizing_mode.value == "duration" else "effort"
            assert item[key] == str(node.sizing)
    deps = set()
    people = set()
    for item_id, (item, _) in items.items():
        for entry in item.get("after", []):
            if isinstance(entry, str):
                entry = {"item": entry}
            deps.add((entry["item"], item_id, entry.get("type", "FS"), entry.get("lag", "0h")))
        for entry in item.get("people", []):
            if isinstance(entry, str):
                entry = {"person": entry}
            people.add((item_id, entry["person"], str(entry.get("percent", 100))))
    expected_deps = set()
    for d in project.dependencies:
        lag = str(d.lag) if (d.type.value != "FS" or d.lag.value != 0) else "0h"
        expected_deps.add((d.pred_id, d.succ_id, d.type.value, lag))
    assert deps == expected_deps
    assert people == {(a.task_id, a.resource_id, str(a.percent)) for a in project.assignments}


def test_refuses_a_non_empty_folder_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    tool = _tool()
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    assert tool.main(["10", str(tmp_path)]) == 2
    assert "not empty" in capsys.readouterr().err
    assert tool.main(["10", str(tmp_path), "--force"]) == 0
    assert (tmp_path / "keep.txt").exists() and (tmp_path / "plan.yaml").exists()
    first = sorted(p.name for p in (tmp_path / "wbs").iterdir())
    assert tool.main(["30", str(tmp_path), "--force"]) == 0
    assert sorted(p.name for p in (tmp_path / "wbs").iterdir()) == first  # one phase each


def test_output_is_deterministic(tmp_path: Path):
    tool = _tool()
    a, b = tmp_path / "a", tmp_path / "b"
    tool.main(["200", str(a)])
    tool.main(["200", str(b)])
    for path in sorted(a.rglob("*.yaml")):
        assert path.read_bytes() == (b / path.relative_to(a)).read_bytes()
