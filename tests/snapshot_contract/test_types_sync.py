"""Type-sync tests: the checked-in Python and TypeScript types match both schemas, and the
examples round-trip through the Python types (the TypeScript side is proven by the viewer's
typecheck of ``viewer/src/contract/examples.ts`` and by ``contract.test.ts``)."""

from __future__ import annotations

import copy
import json
import re
import types
import typing
from typing import Any

import pytest

from project_planner.snapshot import types as contract_types

from .conftest import (
    CONTRACT,
    EDIT_EXAMPLE_NAMES,
    EVENT_EXAMPLE_NAMES,
    EXAMPLE_NAMES,
    EXAMPLES_DIR,
    load_json,
    load_script,
)

pytestmark = pytest.mark.unit

gen = load_script(CONTRACT / "gen_types.py", "_pp_gen_types")


def _structs(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    defs = {**schema["$defs"], schema["title"]: schema}
    return {name: node for name, node in defs.items() if "properties" in node}


def _all_names(schema: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [*schema["$defs"].items(), (schema["title"], schema)]


def test_regenerating_gives_no_diff() -> None:
    outputs = gen.outputs()
    assert {p.name for p in outputs} == {"types.py", "snapshot.ts", "edit.ts"}
    for path, text in outputs.items():
        current = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        assert current == text, f"{path.name} is out of date: run python contract/gen_types.py"


def test_check_mode_passes() -> None:
    assert gen.main(["--check"]) == 0


@pytest.mark.parametrize("which", ["snapshot", "edit"])
def test_python_typeddicts_mirror_the_schema(
    which: str, schema: dict[str, Any], edit_schema: dict[str, Any]
) -> None:
    structs = _structs(schema if which == "snapshot" else edit_schema)
    assert structs, "no object types found"
    for name, node in structs.items():
        cls = getattr(contract_types, name)
        assert typing.is_typeddict(cls), name
        assert set(cls.__required_keys__) == set(node.get("required", [])), name
        assert set(cls.__required_keys__) | set(cls.__optional_keys__) == set(node["properties"])


def _ts_interfaces(text: str) -> dict[str, dict[str, bool]]:
    """interface name -> {key: required} parsed from a generated .ts file."""
    found: dict[str, dict[str, bool]] = {}
    for match in re.finditer(r"^export interface (\w+) \{\n(.*?)^\}", text, re.M | re.S):
        keys = re.findall(r"^  (\w+)(\??): ", match.group(2), re.M)
        found[match.group(1)] = {key: not optional for key, optional in keys}
    return found


@pytest.mark.parametrize("which", ["snapshot", "edit"])
def test_typescript_mirrors_the_schema(
    which: str, schema: dict[str, Any], edit_schema: dict[str, Any]
) -> None:
    source = schema if which == "snapshot" else edit_schema
    path = gen.TS_OUT if which == "snapshot" else gen.EDIT_TS_OUT
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    for name, node in _all_names(source):
        keyword = "interface" if "properties" in node else "type"
        assert f"export {keyword} {name} " in text, name
    interfaces = _ts_interfaces(text)
    for name, node in _structs(source).items():
        required = set(node.get("required", []))
        assert interfaces[name] == {k: k in required for k in node["properties"]}, name


# --------------------------------------------------------------------------- round trip


def _check(value: Any, tp: Any, path: str) -> None:
    """Raise AssertionError unless ``value`` (parsed JSON) is a valid ``tp``."""
    origin = typing.get_origin(tp)
    if typing.is_typeddict(tp):
        assert isinstance(value, dict), f"{path}: object expected"
        hints = typing.get_type_hints(tp)
        assert set(tp.__required_keys__) <= set(value), f"{path}: missing keys"
        assert set(value) <= set(hints), f"{path}: unknown keys {set(value) - set(hints)}"
        for key, item in value.items():
            _check(item, hints[key], f"{path}.{key}")
    elif origin is typing.Literal:
        assert any(type(value) is type(a) and value == a for a in typing.get_args(tp)), (
            f"{path}: {value!r} not in {typing.get_args(tp)}"
        )
    elif origin in (typing.Union, types.UnionType):
        errors = []
        for option in typing.get_args(tp):
            try:
                _check(value, option, path)
                return
            except AssertionError as exc:
                errors.append(str(exc))
        raise AssertionError(f"{path}: no option of {tp} matches: {errors}")
    elif origin is list:
        assert isinstance(value, list), f"{path}: list expected"
        (inner,) = typing.get_args(tp)
        for i, item in enumerate(value):
            _check(item, inner, f"{path}[{i}]")
    elif origin is dict:
        assert isinstance(value, dict), f"{path}: map expected"
        _, inner = typing.get_args(tp)
        for key, item in value.items():
            _check(item, inner, f"{path}.{key}")
    elif tp is type(None):
        assert value is None, f"{path}: null expected"
    elif tp in (str, bool):
        assert type(value) is tp, f"{path}: {tp.__name__} expected, got {value!r}"
    elif tp is int:
        assert type(value) is int, f"{path}: integer expected, got {value!r}"
    elif tp is float:
        assert type(value) in (int, float), f"{path}: number expected, got {value!r}"
    else:  # pragma: no cover - a generator change the checker does not know
        raise AssertionError(f"{path}: unsupported type {tp!r}")


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_example_snapshots_round_trip_through_the_python_types(name: str) -> None:
    text = (EXAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8")
    data = json.loads(text)
    _check(data, contract_types.Snapshot, name)
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_edit_examples_round_trip_through_the_python_types() -> None:
    assert EDIT_EXAMPLE_NAMES == (
        "edit-requests",
        "edit-answers",
        "plan-edit-requests",
        "change-requests",
        "change-answers",
    )
    requests = load_json(EXAMPLES_DIR / "edit-requests.json")
    requests.update(load_json(EXAMPLES_DIR / "plan-edit-requests.json"))
    requests.update(load_json(EXAMPLES_DIR / "change-requests.json"))
    assert len(requests) == 13 + 5 + 28
    for op, body in requests.items():
        _check(body, contract_types.EditRequest, op)
    for name in ("edit-answers", "change-answers"):
        for key, example in load_json(EXAMPLES_DIR / f"{name}.json").items():
            _check(example["request"], contract_types.EditRequest, f"{key}.request")
            _check(example["body"], contract_types.EditAnswer, f"{key}.body")


def test_event_examples_round_trip_through_the_python_types() -> None:
    assert EVENT_EXAMPLE_NAMES == ("changed-events",)
    events = load_json(EXAMPLES_DIR / "changed-events.json")
    for name, event in events.items():
        _check(event, contract_types.ChangedEvent, name)
    assert {e["author"] for e in events.values()} == set(
        typing.get_args(contract_types.ChangeAuthor)
    )


def test_the_checker_refuses_a_wrong_example() -> None:
    requests = load_json(EXAMPLES_DIR / "edit-requests.json")
    with pytest.raises(AssertionError):
        _check({**requests["indent_rows"], "delta": 2}, contract_types.EditRequest, "x")
    with pytest.raises(AssertionError):
        _check({"ok": 1}, contract_types.EditAnswer, "x")  # 1 is not True


# --------------------------------------------------------------------------- generator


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
    bad = copy.deepcopy(schema)
    bad["$defs"]["RowKind"]["enum"] = ["group", 1]
    with pytest.raises(gen.SchemaError, match="enums"):
        gen.render_typescript(bad)


def test_generator_refuses_a_name_in_both_schemas(
    schema: dict[str, Any], edit_schema: dict[str, Any]
) -> None:
    bad = copy.deepcopy(edit_schema)
    bad["$defs"]["Provenance"] = {"type": "string"}
    with pytest.raises(gen.SchemaError, match="two schemas"):
        gen.render_python(schema, bad)


def test_aliases_of_object_types_follow_them() -> None:
    """A union of TypedDicts is defined after its members and before its users."""
    tiny = {
        "title": "Root",
        "type": "object",
        "additionalProperties": False,
        "properties": {"pick": {"$ref": "#/$defs/Either"}, "n": {"enum": [1, -1]}},
        "$defs": {
            "Either": {"anyOf": [{"$ref": "#/$defs/A"}, {"$ref": "#/$defs/B"}]},
            "A": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"ok": {"const": True}},
            },
            "B": {"type": "object", "additionalProperties": False, "properties": {}},
        },
    }
    text = gen.render_python(tiny)
    assert text.index("class A(") < text.index("Either: TypeAlias") < text.index("class Root(")
    assert "ok: NotRequired[Literal[True]]" in text
    assert "n: NotRequired[Literal[1, -1]]" in text
    namespace: dict[str, Any] = {}
    exec(text, namespace)  # the module imports cleanly
    ts = gen.render_typescript(tiny)
    assert "export type Either = A | B;" in ts and "ok?: true;" in ts and "n?: 1 | -1;" in ts
