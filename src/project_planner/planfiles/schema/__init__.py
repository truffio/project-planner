"""JSON Schema of the plan files (format 0.2) and helpers to apply it to YAML.

The schema document is ``planfiles.schema.json`` (draft 2020-12). Its root
validates ``plan.yaml``; :func:`schema_for` gives the schema of any plan file
kind. YAML must be checked as its JSON data model, where dates and times are
strings: read it with :func:`load_yaml_as_json`.

A JSON Schema checks one value at a time. The rules that compare entries of a
file (IDs unique, register indents, tag columns declared) are in
:func:`rule_errors` (module :mod:`.rules`), which reports them with the same JSON
paths; the loader applies the same rules tolerantly.

This module needs PyYAML for :func:`load_yaml_as_json` only and never imports a
JSON Schema validator: pick one where the schema is applied (tests use
``jsonschema``).
"""

from __future__ import annotations

import json
from enum import StrEnum
from functools import cache
from importlib import resources
from pathlib import PurePosixPath
from typing import Any

from project_planner.planfiles.schema.rules import RuleError, rule_errors

__all__ = [
    "SCHEMA_FILE",
    "FileKind",
    "RuleError",
    "kind_of",
    "load_schema",
    "load_yaml_as_json",
    "rule_errors",
    "schema_for",
]

SCHEMA_FILE = "planfiles.schema.json"
"""Name of the schema document in this package."""


class FileKind(StrEnum):
    """Kind of plan file; the value is the schema's ``$defs`` entry."""

    PLAN = "planFile"
    """``plan.yaml``."""
    WBS = "wbsFile"
    """``wbs/*.yaml``: one top-level WBS item."""
    BACKLOG = "backlogFile"
    """``backlog.yaml``."""
    SPRINTS = "sprintsFile"
    """``sprints.yaml``."""
    REQUIREMENTS = "requirementsFile"
    """``requirements.yaml``: requirement and assumption records (format 0.2)."""
    REGISTER = "registerFile"
    """``register.yaml``: columns, rows and retired IDs of the register (format 0.2)."""


def kind_of(relative_path: str) -> FileKind | None:
    """Kind of a file from its path relative to the plan folder, or ``None`` if not a plan file.

    ``"plan.yaml"`` -> PLAN, ``"wbs/20-works.yaml"`` -> WBS, ``"backlog.yaml"`` ->
    BACKLOG, ``"sprints.yaml"`` -> SPRINTS, ``"requirements.yaml"`` -> REQUIREMENTS,
    ``"register.yaml"`` -> REGISTER. Everything else (old requirements Markdown
    ``requirements/L*.md``, ``README.md``, ``wbs/sub/x.yaml``, ``wbs/x.yml``...) is
    not a YAML plan file.
    """
    parts = PurePosixPath(relative_path.replace("\\", "/")).parts
    if parts == ("plan.yaml",):
        return FileKind.PLAN
    if parts == ("backlog.yaml",):
        return FileKind.BACKLOG
    if parts == ("sprints.yaml",):
        return FileKind.SPRINTS
    if parts == ("requirements.yaml",):
        return FileKind.REQUIREMENTS
    if parts == ("register.yaml",):
        return FileKind.REGISTER
    if len(parts) == 2 and parts[0] == "wbs" and parts[1].endswith(".yaml"):
        return FileKind.WBS
    return None


@cache
def _schema_text() -> str:
    return resources.files(__package__).joinpath(SCHEMA_FILE).read_text(encoding="utf-8")


def load_schema() -> dict[str, Any]:
    """The whole schema document (a fresh copy on every call)."""
    data: dict[str, Any] = json.loads(_schema_text())
    return data


def schema_for(kind: FileKind | str) -> dict[str, Any]:
    """A self-contained schema validating one kind of plan file.

    Same ``$defs`` as the document; the root refers to the kind's definition.
    """
    kind = FileKind(kind)
    doc = load_schema()
    return {
        "$schema": doc["$schema"],
        "$id": doc["$id"].replace(SCHEMA_FILE, f"{kind.value}.schema.json"),
        "$ref": f"#/$defs/{kind.value}",
        "$defs": doc["$defs"],
    }


def load_yaml_as_json(text: str) -> Any:
    """Parse YAML text into JSON-compatible data: timestamps stay strings.

    Uses PyYAML's safe loader (C version when available) without the implicit
    timestamp resolver, so ``2027-03-01`` gives ``"2027-03-01"`` as in JSON.
    Raises ``yaml.YAMLError`` for unreadable YAML.
    """
    import yaml

    base: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(text, Loader=_json_loader(base))  # noqa: S506 - safe loader subclass


@cache
def _json_loader(base: Any) -> Any:
    class JsonCompatibleLoader(base):  # type: ignore[misc]
        """Safe loader whose implicit resolvers never produce dates or datetimes."""

    resolvers = {
        first: [(tag, regexp) for tag, regexp in entries if tag != "tag:yaml.org,2002:timestamp"]
        for first, entries in base.yaml_implicit_resolvers.items()
    }
    JsonCompatibleLoader.yaml_implicit_resolvers = resolvers
    return JsonCompatibleLoader
