"""Generate the Python and TypeScript contract types from the JSON schemas.

Usage (from anywhere)::

    python contract/gen_types.py           # write all files
    python contract/gen_types.py --check   # exit 1 if any file is out of date

Inputs: ``contract/snapshot.schema.json`` (the snapshot and its events) and
``contract/edit.schema.json`` (``POST /api/edit`` requests and answers).

Outputs (all checked in, never edited by hand):

* ``src/project_planner/snapshot/types.py`` -- ``TypedDict`` classes and aliases of both
  schemas (snapshot types first, then the edit-API types)
* ``viewer/src/contract/snapshot.ts``       -- TypeScript types of the snapshot schema
* ``viewer/src/contract/edit.ts``           -- TypeScript types of the edit schema

Pure Python, standard library only. It supports exactly the JSON Schema subset the
contract uses and fails loudly on anything else, so a schema change that the
generator cannot express is noticed at once:

* ``$defs`` entries: an object with ``properties`` becomes a TypedDict / interface;
  anything else becomes a type alias (which may name object types, e.g. a union).
* ``$ref`` to ``#/$defs/Name``; ``anyOf``; ``type`` (string, integer, number,
  boolean, null, array, object, or a list of these); ``enum`` of strings or of
  integers; ``const`` of a string or a boolean; ``items``; ``additionalProperties``
  with a schema (a string-keyed map).
* ``required`` decides required keys; other keys are ``NotRequired`` / ``?:``.
* Validation-only keywords (pattern, minimum, minLength, format, ...) are ignored here.
"""

from __future__ import annotations

import argparse
import json
import keyword
import sys
import textwrap
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "contract" / "snapshot.schema.json"
EDIT_SCHEMA_PATH = ROOT / "contract" / "edit.schema.json"
PY_OUT = ROOT / "src" / "project_planner" / "snapshot" / "types.py"
TS_OUT = ROOT / "viewer" / "src" / "contract" / "snapshot.ts"
EDIT_TS_OUT = ROOT / "viewer" / "src" / "contract" / "edit.ts"

_IGNORED = {
    "$schema",
    "$id",
    "title",
    "description",
    "pattern",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
    "format",
    "not",  # validation only: e.g. set_sizing's "not both effort and duration"
    "additionalProperties",
    "required",
    "properties",
    "$defs",
    "items",
    "type",
    "enum",
    "const",
    "anyOf",
    "$ref",
}

Schema = dict[str, Any]
Literal_ = str | int | bool


class SchemaError(Exception):
    """The schema uses something this generator does not support."""


def _check_keys(node: Schema, where: str) -> None:
    unknown = set(node) - _IGNORED
    if unknown:
        raise SchemaError(f"{where}: unsupported keyword(s) {sorted(unknown)}")


def _ref_name(ref: str, where: str) -> str:
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise SchemaError(f"{where}: only local $defs refs are supported, got {ref!r}")
    return ref[len(prefix) :]


def _is_struct(node: Schema) -> bool:
    return "properties" in node


def _refs(node: Any) -> set[str]:
    """Names referenced anywhere inside ``node``."""
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                found.add(value.rsplit("/", 1)[-1])
            else:
                found |= _refs(value)
    elif isinstance(node, list):
        for value in node:
            found |= _refs(value)
    return found


# --------------------------------------------------------------------------- types


class _Lang:
    """Spelling of type expressions in one target language."""

    scalars: dict[str, str]
    null: str

    def literal(self, value: Literal_) -> str:
        raise NotImplementedError

    def union(self, parts: list[str]) -> str:
        raise NotImplementedError

    def array(self, inner: str, inner_is_union: bool) -> str:
        raise NotImplementedError

    def mapping(self, inner: str) -> str:
        raise NotImplementedError

    def expr(self, node: Schema, where: str) -> str:
        """Type expression for an inline schema node."""
        _check_keys(node, where)
        if "$ref" in node:
            return _ref_name(node["$ref"], where)
        if "anyOf" in node:
            return self.union([self.expr(n, f"{where}/anyOf") for n in node["anyOf"]])
        if "const" in node:
            if not isinstance(node["const"], (str, bool)):
                raise SchemaError(f"{where}: only string or boolean const is supported")
            return self.literal(node["const"])
        if "enum" in node:
            values = node["enum"]
            strings = all(isinstance(v, str) for v in values)
            ints = all(isinstance(v, int) and not isinstance(v, bool) for v in values)
            if not (strings or ints):
                raise SchemaError(f"{where}: only enums of strings or of integers are supported")
            return self.union([self.literal(v) for v in values])
        types = node.get("type")
        if types is None:
            raise SchemaError(f"{where}: no type")
        if isinstance(types, list):
            return self.union([self.expr({**node, "type": t}, where) for t in types])
        if types == "array":
            if "items" not in node:
                raise SchemaError(f"{where}: array without items")
            items = node["items"]
            inner = self.expr(items, f"{where}/items")
            return self.array(inner, "anyOf" in items or isinstance(items.get("type"), list))
        if types == "object":
            if _is_struct(node):
                raise SchemaError(f"{where}: inline object with properties; move it to $defs")
            extra = node.get("additionalProperties")
            if not isinstance(extra, dict):
                raise SchemaError(f"{where}: object needs properties or a value schema")
            return self.mapping(self.expr(extra, f"{where}/additionalProperties"))
        if types == "null":
            return self.null
        if types in self.scalars:
            return self.scalars[types]
        raise SchemaError(f"{where}: unsupported type {types!r}")


class _Py(_Lang):
    scalars = {"string": "str", "integer": "int", "number": "float", "boolean": "bool"}
    null = "None"

    def literal(self, value: Literal_) -> str:
        if isinstance(value, bool):
            return f"Literal[{value!r}]"
        return f"Literal[{json.dumps(value)}]"

    def union(self, parts: list[str]) -> str:
        literals = [p[len("Literal[") : -1] for p in parts if p.startswith("Literal[")]
        others = [p for p in parts if not p.startswith("Literal[")]
        merged = ([f"Literal[{', '.join(literals)}]"] if literals else []) + others
        return " | ".join(merged)

    def array(self, inner: str, inner_is_union: bool) -> str:
        return f"list[{inner}]"

    def mapping(self, inner: str) -> str:
        return f"dict[str, {inner}]"


class _Ts(_Lang):
    scalars = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean"}
    null = "null"

    def literal(self, value: Literal_) -> str:
        return json.dumps(value)

    def union(self, parts: list[str]) -> str:
        return " | ".join(parts)

    def array(self, inner: str, inner_is_union: bool) -> str:
        return f"({inner})[]" if " | " in inner else f"{inner}[]"

    def mapping(self, inner: str) -> str:
        return f"Record<string, {inner}>"


# --------------------------------------------------------------------------- order


def _load(path: Path = SCHEMA_PATH) -> Schema:
    data: Schema = json.loads(path.read_text(encoding="utf-8"))
    return data


def _definitions(schema: Schema) -> list[tuple[str, Schema]]:
    """All named types: the $defs in schema order, then the root (its title)."""
    defs: dict[str, Schema] = schema.get("$defs", {})
    root = {k: v for k, v in schema.items() if k not in ("$defs", "$schema", "$id")}
    name = schema.get("title")
    if not isinstance(name, str) or not name:
        raise SchemaError("root: a title is required (it names the root type)")
    if name in defs:
        raise SchemaError(f"root title {name!r} clashes with a $defs entry")
    return [*defs.items(), (name, root)]


def _uses_structs(items: list[tuple[str, Schema]]) -> set[str]:
    """Aliases that name an object type, directly or through other aliases."""
    nodes = dict(items)
    structs = {name for name, node in items if _is_struct(node)}
    found: set[str] = set()

    def uses(name: str, stack: tuple[str, ...]) -> bool:
        if name in stack:
            raise SchemaError(f"alias cycle: {' -> '.join((*stack, name))}")
        for dep in _refs(nodes[name]):
            if dep in structs or (dep in nodes and uses(dep, (*stack, name))):
                return True
        return False

    for name, node in items:
        if not _is_struct(node) and uses(name, ()):
            found.add(name)
    return found


def _alias_order(items: list[tuple[str, Schema]]) -> list[tuple[str, Schema]]:
    """Plain aliases (no object types inside), each after the aliases it uses.

    Python evaluates aliases, so these come first in the module; aliases that name
    object types are placed among the classes by :func:`_struct_order`.
    """
    late = _uses_structs(items)
    aliases = {name: node for name, node in items if not _is_struct(node) and name not in late}
    ordered: list[tuple[str, Schema]] = []
    done: set[str] = set()

    def visit(name: str, stack: tuple[str, ...]) -> None:
        if name in done:
            return
        if name in stack:
            raise SchemaError(f"alias cycle: {' -> '.join((*stack, name))}")
        for dep in sorted(_refs(aliases[name])):
            if dep not in aliases:
                raise SchemaError(f"alias {name}: unknown $ref {dep}")
            visit(dep, (*stack, name))
        done.add(name)
        ordered.append((name, aliases[name]))

    for name, _ in items:
        if name in aliases:
            visit(name, ())
    return ordered


def _struct_order(items: list[tuple[str, Schema]]) -> list[tuple[str, Schema]]:
    """Object types (and aliases naming them) sorted so each comes after the types it uses.

    The generated Python module does not postpone annotations (``NotRequired`` must be
    visible to ``TypedDict`` at runtime), so a class may only use classes defined above.
    """
    late = _uses_structs(items)
    nodes = {name: node for name, node in items if _is_struct(node) or name in late}
    ordered: list[tuple[str, Schema]] = []
    done: set[str] = set()

    def deps(name: str) -> set[str]:
        node = nodes[name]
        return _refs(node["properties"] if _is_struct(node) else node)

    def visit(name: str, stack: tuple[str, ...]) -> None:
        if name in done:
            return
        if name in stack:
            raise SchemaError(f"type cycle: {' -> '.join((*stack, name))}")
        for dep in sorted(deps(name)):
            if dep in nodes:
                visit(dep, (*stack, name))
        done.add(name)
        ordered.append((name, nodes[name]))

    for name, _ in items:
        if name in nodes:
            visit(name, ())
    return ordered


def _check_refs(items: list[tuple[str, Schema]]) -> None:
    names = {name for name, _ in items}
    for name, node in items:
        for dep in _refs(node):
            if dep not in names:
                raise SchemaError(f"{name}: unknown $ref {dep}")


# --------------------------------------------------------------------------- python


def _py_comment(text: str, indent: str) -> list[str]:
    width = 100 - len(indent) - 2
    return [f"{indent}# {line}" for line in textwrap.wrap(text, width)]


def _py_docstring(text: str, indent: str) -> list[str]:
    width = 100 - len(indent)
    lines = textwrap.wrap(text, width - 3)
    if len(lines) == 1 and len(lines[0]) + 6 <= width:
        return [f'{indent}"""{lines[0]}"""']
    if len(lines) == 1:  # too long for one line with both quotes: two lines, as ruff keeps them
        lines = textwrap.wrap(text, width - 9)
    return [f'{indent}"""{lines[0]}', *[f"{indent}{ln}" for ln in lines[1:]], f'{indent}"""']


def _py_alias(lang: _Py, name: str, node: Schema) -> list[str]:
    out = _py_comment(node["description"], "") if node.get("description") else []
    line = f"{name}: TypeAlias = {lang.expr(node, name)}"
    if len(line) > 100 and "enum" in node:
        values = [f"    {json.dumps(v)}," for v in node["enum"]]
        line = "\n".join([f"{name}: TypeAlias = Literal[", *values, "]"])
    elif len(line) > 100 and "anyOf" in node:
        parts = [lang.expr(n, f"{name}/anyOf") for n in node["anyOf"]]
        body = "\n    | ".join(parts)
        line = f"{name}: TypeAlias = (\n    {body}\n)"
    elif len(line) > 100:
        raise SchemaError(f"{name}: generated alias too long")
    out.append(line)
    return out


def _py_class(lang: _Py, name: str, node: Schema) -> list[str]:
    _check_keys(node, name)
    if node.get("type") != "object":
        raise SchemaError(f"{name}: properties without type object")
    if node.get("additionalProperties", True) is not False:
        raise SchemaError(f"{name}: object types must set additionalProperties: false")
    required = set(node.get("required", []))
    props: dict[str, Schema] = node["properties"]
    missing = required - set(props)
    if missing:
        raise SchemaError(f"{name}: required but not defined: {sorted(missing)}")
    out = [f"class {name}(TypedDict):"]
    out += _py_docstring(node.get("description") or f"{name}.", "    ")
    if props:
        out.append("")
    for key, prop in props.items():
        if keyword.iskeyword(key) or not key.isidentifier():
            raise SchemaError(f"{name}.{key}: not usable as a Python field name")
        expr = lang.expr(prop, f"{name}.{key}")
        if key not in required:
            expr = f"NotRequired[{expr}]"
        if prop.get("description"):
            out += _py_comment(prop["description"], "    ")
        line = f"    {key}: {expr}"
        if len(line) > 100:
            raise SchemaError(f"{name}.{key}: generated line too long")
        out.append(line)
    return out


def _py_section(schema: Schema) -> tuple[list[str], list[str]]:
    """(names, lines) of one schema's types."""
    lang = _Py()
    items = _definitions(schema)
    _check_refs(items)
    out: list[str] = []
    for name, node in _alias_order(items):
        out.append("")
        out += _py_alias(lang, name, node)
    for name, node in _struct_order(items):
        out += ["", ""]
        out += _py_class(lang, name, node) if _is_struct(node) else _py_alias(lang, name, node)
    return [name for name, _ in items], out


def render_python(schema: Schema, *more: Schema) -> str:
    """The text of ``snapshot/types.py``: the types of every schema given, in order."""
    names: list[str] = []
    sections: list[list[str]] = []
    for each in (schema, *more):
        section_names, lines = _py_section(each)
        clash = set(names) & set(section_names)
        if clash:
            raise SchemaError(f"type names defined in two schemas: {sorted(clash)}")
        names += section_names
        sections.append(lines)
    out = [
        '"""Contract types: the snapshot and the edit API.',
        "",
        "GENERATED by contract/gen_types.py from contract/snapshot.schema.json and",
        "contract/edit.schema.json -- do not edit.",
        "Run ``python contract/gen_types.py`` after changing a schema.",
        '"""',
        "",
        "from typing import Literal, NotRequired, TypeAlias, TypedDict",
        "",
        "__all__ = [",
        *[f'    "{name}",' for name in sorted(names)],
        "]",
    ]
    for index, lines in enumerate(sections):
        if index:  # a heading before each later schema's types, named by its root type
            out += ["", "", f"# {'-' * 75} {more[index - 1]['title']}"]
        out += lines
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- typescript


def _ts_doc(text: str, indent: str) -> list[str]:
    width = 100 - len(indent) - 3
    lines = textwrap.wrap(text, width)
    if len(lines) == 1:
        return [f"{indent}/** {lines[0]} */"]
    return [f"{indent}/**", *[f"{indent} * {ln}" for ln in lines], f"{indent} */"]


def render_typescript(schema: Schema, source: str = "contract/snapshot.schema.json") -> str:
    """The text of a TypeScript types file (``viewer/src/contract/*.ts``) for one schema."""
    lang = _Ts()
    items = _definitions(schema)
    _check_refs(items)
    label = "Snapshot" if source.endswith("snapshot.schema.json") else "Edit-API"
    out = [
        f"// {label} contract types.",
        f"// GENERATED by contract/gen_types.py from {source} -- do not edit.",
        "// Run `python contract/gen_types.py` after changing the schema.",
    ]
    for name, node in items:
        out.append("")
        if node.get("description"):
            out += _ts_doc(node["description"], "")
        if not _is_struct(node):
            out.append(f"export type {name} = {lang.expr(node, name)};")
            continue
        required = set(node.get("required", []))
        out.append(f"export interface {name} {{")
        for key, prop in node["properties"].items():
            if prop.get("description"):
                out += _ts_doc(prop["description"], "  ")
            optional = "" if key in required else "?"
            out.append(f"  {key}{optional}: {lang.expr(prop, f'{name}.{key}')};")
        out.append("}")
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- main


def outputs(schema: Schema | None = None, edit_schema: Schema | None = None) -> dict[Path, str]:
    """Generated text per output path."""
    schema = _load() if schema is None else schema
    edit_schema = _load(EDIT_SCHEMA_PATH) if edit_schema is None else edit_schema
    return {
        PY_OUT: render_python(schema, edit_schema),
        TS_OUT: render_typescript(schema),
        EDIT_TS_OUT: render_typescript(edit_schema, "contract/edit.schema.json"),
    }


def _read(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--check", action="store_true", help="fail if outputs are out of date")
    args = parser.parse_args(argv)
    stale = []
    for path, text in outputs().items():
        if _read(path) == text:
            continue
        if args.check:
            stale.append(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)}")
    for path in stale:
        print(f"out of date: {path.relative_to(ROOT)}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
