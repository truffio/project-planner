"""The format guide's YAML snippets stay valid.

Every ``yaml`` block preceded by ``<!-- file: PATH -->`` or ``<!-- complete: PATH -->`` is a
complete plan file and must validate against the plan-file JSON Schema; the complete example
and the quick-start plan must load with no problems from ``check_folder``. Every other
``yaml`` block must at least be readable YAML.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from project_planner.planfiles import check_folder
from project_planner.planfiles.schema import kind_of, load_yaml_as_json, schema_for

jsonschema = pytest.importorskip("jsonschema")

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
GUIDE = (REPO / "docs" / "format" / "guide.md").read_text(encoding="utf-8")
FENCE = r"(?P<fence>`{3,4})(\w*)\n(.*?)\n(?P=fence)\n"
COMPLETE = re.findall(rf"<!-- (file|complete): (\S+) -->\n\n{FENCE}", GUIDE, flags=re.S)
ALL_YAML = [m[2] for m in re.findall(FENCE, GUIDE, flags=re.S) if m[1] == "yaml"]


def _errors(path: str, text: str) -> list[str]:
    kind = kind_of(path)
    assert kind is not None, f"{path}: not a plan-file path"
    validator = jsonschema.Draft202012Validator(schema_for(kind))
    return [
        f"{'/'.join(map(str, e.absolute_path))}: {e.message}"
        for e in validator.iter_errors(load_yaml_as_json(text))
    ]


def _write(folder: Path, files: list[tuple[str, str]]) -> None:
    for path, body in files:
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body + "\n", encoding="utf-8")


def test_the_guide_has_complete_files():
    assert [m[1] for m in COMPLETE if m[0] == "file"][:1] == ["plan.yaml"]
    assert any(m[0] == "complete" for m in COMPLETE)


@pytest.mark.parametrize(
    ("path", "body"),
    [(m[1], m[4]) for m in COMPLETE if m[1].endswith(".yaml")],
    ids=[f"{m[0]}:{m[1]}" for m in COMPLETE if m[1].endswith(".yaml")],
)
def test_complete_yaml_files_validate_against_the_schema(path: str, body: str):
    assert _errors(path, body) == []


@pytest.mark.parametrize("body", ALL_YAML)
def test_every_yaml_snippet_is_readable(body: str):
    yaml.safe_load(body)


def test_the_guide_example_loads_with_no_problems(tmp_path: Path):
    _write(tmp_path, [(m[1], m[4]) for m in COMPLETE if m[0] == "file"])
    assert check_folder(tmp_path) == []


def test_the_quick_start_plan_loads_with_no_problems(tmp_path: Path):
    _write(tmp_path, [(m[1], m[4]) for m in COMPLETE if m[0] == "complete"])
    assert (tmp_path / "plan.yaml").exists()
    assert check_folder(tmp_path) == []
