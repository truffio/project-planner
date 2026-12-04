"""Generate the Python and TypeScript snapshot types from ``snapshot.schema.json``.

Usage (from anywhere)::

    python contract/gen_types.py           # write both files
    python contract/gen_types.py --check   # exit 1 if either file is out of date

Outputs (both checked in, never edited by hand):

* ``src/project_planner/snapshot/types.py`` -- ``TypedDict`` classes and aliases
* ``viewer/src/contract/snapshot.ts``       -- TypeScript interfaces and aliases

Pure Python, standard library only. It supports exactly the JSON Schema subset the
contract uses and fails loudly on anything else, so a schema change that the
generator cannot express is noticed at once:

* ``$defs`` entries: an object with ``properties`` becomes a TypedDict / interface;
  anything else becomes a type alias.
* ``$ref`` to ``#/$defs/Name``; ``anyOf``; ``type`` (string, integer, number,
  boolean, null, array, object, or a list of these); ``enum`` and ``const`` of
  strings; ``items``; ``additionalProperties`` with a schema (a string-keyed map).
* ``required`` decides required keys; other keys are ``NotRequired`` / ``?:``.
* Validation-only keywords (pattern, minimum, format, ...) are ignored here.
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
PY_OUT = ROOT / "src" / "project_planner" / "snapshot" / "types.py"
TS_OUT = ROOT / "viewer" / "src" / "contract" / "snapshot.ts"

_IGNORED = {
    "$schema",
    "$id",
    "title",
    "description",
    "pattern",
    "minimum",
    "maximum",
    "format",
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

    def literal(self, value: str) -> str:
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
            if not isinstance(node["const"], str):
                raise SchemaError(f"{where}: only string const is supported")
            return self.literal(node["const"])
        if "enum" in node:
            values = node["enum"]
            if not all(isinstance(v, str) for v in values):
                raise SchemaError(f"{where}: only string enums are supported")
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

    def literal(self, value: str) -> str:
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

    def literal(self, value: str) -> str:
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


def _alias_order(items: list[tuple[str, Schema]]) -> list[tuple[str, Schema]]:
    """Aliases sorted so each comes after the aliases it uses (Python evaluates them)."""
    aliases = {name: node for name, node in items if not _is_struct(node)}
    structs = {name for name, node in items if _is_struct(node)}
    ordered: list[tuple[str, Schema]] = []
    done: set[str] = set()

    def visit(name: str, stack: tuple[str, ...]) -> None:
        if name in done:
            return
        if name in stack:
            raise SchemaError(f"alias cycle: {' -> '.join((*stack, name))}")
        for dep in sorted(_refs(aliases[name])):
            if dep in structs:
                raise SchemaError(f"alias {name} refers to object type {dep}; not supported")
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
    """Object types sorted so each comes after the types it uses.

    The generated Python module does not postpone annotations (``NotRequired`` must be
    visible to ``TypedDict`` at runtime), so a class may only use classes defined above.
    """
    structs = {name: node for name, node in items if _is_struct(node)}
    ordered: list[tuple[str, Schema]] = []
    done: set[str] = set()

    def visit(name: str, stack: tuple[str, ...]) -> None:
        if name in done:
            return
        if name in stack:
            raise SchemaError(f"type cycle: {' -> '.join((*stack, name))}")
        for dep in sorted(_refs(structs[name]["properties"])):
            if dep in structs:
                visit(dep, (*stack, name))
        done.add(name)
        ordered.append((name, structs[name]))

    for name, _ in items:
        if name in structs:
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
    return [f'{indent}"""{lines[0]}', *[f"{indent}{ln}" for ln in lines[1:]], f'{indent}"""']


def render_python(schema: Schema) -> str:
    """The text of ``snapshot/types.py``."""
    lang = _Py()
    items = _definitions(schema)
    _check_refs(items)
    out = [
        '"""Snapshot contract types.',
        "",
        "GENERATED by contract/gen_types.py from contract/snapshot.schema.json -- do not edit.",
        "Run ``python contract/gen_types.py`` after changing the schema.",
        '"""',
        "",
        "from typing import Literal, NotRequired, TypeAlias, TypedDict",
        "",
        "__all__ = [",
        *[f'    "{name}",' for name, _ in sorted(items)],
        "]",
    ]
    for name, node in _alias_order(items):
        out.append("")
        if node.get("description"):
            out += _py_comment(node["description"], "")
        line = f"{name}: TypeAlias = {lang.expr(node, name)}"
        if len(line) > 100 and "enum" in node:
            values = [f"    {json.dumps(v)}," for v in node["enum"]]
            line = "\n".join([f"{name}: TypeAlias = Literal[", *values, "]"])
        elif len(line) > 100:
            raise SchemaError(f"{name}: generated alias too long")
        out.append(line)
    for name, node in _struct_order(items):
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
        out += ["", "", f"class {name}(TypedDict):"]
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
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- typescript


def _ts_doc(text: str, indent: str) -> list[str]:
    width = 100 - len(indent) - 3
    lines = textwrap.wrap(text, width)
    if len(lines) == 1:
        return [f"{indent}/** {lines[0]} */"]
    return [f"{indent}/**", *[f"{indent} * {ln}" for ln in lines], f"{indent} */"]


def render_typescript(schema: Schema) -> str:
    """The text of ``viewer/src/contract/snapshot.ts``."""
    lang = _Ts()
    items = _definitions(schema)
    _check_refs(items)
    out = [
        "// Snapshot contract types.",
        "// GENERATED by contract/gen_types.py from contract/snapshot.schema.json -- do not edit.",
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


def outputs(schema: Schema | None = None) -> dict[Path, str]:
    """Generated text per output path."""
    schema = _load() if schema is None else schema
    return {PY_OUT: render_python(schema), TS_OUT: render_typescript(schema)}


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
