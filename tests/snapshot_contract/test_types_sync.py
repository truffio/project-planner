"""Type-sync tests: the checked-in Python and TypeScript types match the schema."""

from __future__ import annotations

import copy
import typing
from typing import Any

import pytest

from project_planner.snapshot import types as snapshot_types

from .conftest import CONTRACT, load_script

pytestmark = pytest.mark.unit

gen = load_script(CONTRACT / "gen_types.py", "_pp_gen_types")


def test_regenerating_gives_no_diff() -> None:
    for path, text in gen.outputs().items():
        current = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        assert current == text, f"{path.name} is out of date: run python contract/gen_types.py"


def test_check_mode_passes() -> None:
    assert gen.main(["--check"]) == 0


def test_python_typeddicts_mirror_the_schema(schema: dict[str, Any]) -> None:
    defs = {**schema["$defs"], schema["title"]: schema}
    structs = {name: node for name, node in defs.items() if "properties" in node}
    assert structs, "no object types found"
    for name, node in structs.items():
        cls = getattr(snapshot_types, name)
        assert typing.is_typeddict(cls), name
        assert set(cls.__required_keys__) == set(node.get("required", [])), name
        assert set(cls.__required_keys__) | set(cls.__optional_keys__) == set(node["properties"])


def test_typescript_declares_every_type(schema: dict[str, Any]) -> None:
    text = gen.TS_OUT.read_text(encoding="utf-8")
    for name, node in [*schema["$defs"].items(), (schema["title"], schema)]:
        keyword = "interface" if "properties" in node else "type"
        assert f"export {keyword} {name} " in text, name


def test_generator_refuses_unsupported_schema(schema: dict[str, Any]) -> None:
    bad = copy.deepcopy(schema)
    bad["$defs"]["TimeQty"]["properties"]["value"] = {"oneOf": [{"type": "string"}]}
    with pytest.raises(gen.SchemaError):
        gen.render_python(bad)
    bad = copy.deepcopy(schema)
    bad["$defs"]["Dependency"]["properties"]["from"] = {"type": "string"}
    with pytest.raises(gen.SchemaError, match="Python field name"):
        gen.render_python(bad)
    bad = copy.deepcopy(schema)
    bad["$defs"]["Row"]["properties"]["kind"] = {"$ref": "#/$defs/Missing"}
    with pytest.raises(gen.SchemaError, match="unknown"):
        gen.render_typescript(bad)
