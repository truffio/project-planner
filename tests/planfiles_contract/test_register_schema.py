"""Schema and rule tests of requirements.yaml and register.yaml (format 0.2, R01 #209).

The JSON Schema checks shapes; :func:`rule_errors` checks what a JSON Schema cannot (IDs
unique, register indents, tag columns declared). Together they accept both example files
of the implementation plan (§3) and the fixtures, and refuse each invalid case at the
expected path.
"""

from __future__ import annotations

from typing import Any

import pytest

from project_planner.planfiles.schema import FileKind, RuleError, load_yaml_as_json, rule_errors

from .conftest import PLANS, schema_errors

pytestmark = pytest.mark.unit

REQ = FileKind.REQUIREMENTS
REG = FileKind.REGISTER

# The two example files of docs/implementation-plan-register.md §3, written out in full.
PLAN_REQUIREMENTS_EXAMPLE = """\
requirements:
  - id: PRJ-004                    # required, permanent, unique in the plan
    kind: requirement              # requirement (default) | assumption
    level: L0                      # optional, free text such as L0, L1
    requirement_type: Constraint   # optional (D46); shown as "Requirement type"
    statement: >-                  # required
      Phase A shall be complete within six weeks of contract award.
    rationale: The city needs the reading room back for the exams.
    status: Approved               # optional, free text
    provenance: {kind: source, ref: "RFT-2026-114 §4.2", quote: "six weeks"}
    verification: Inspection       # any other key is kept and shown as written
"""

PLAN_REGISTER_EXAMPLE = """\
columns:
  - {id: origin, name: Origin}           # id stable, name shown
  - {id: category, name: Category}
rows:                                    # one row per line, in display order
  - {title: Commercial, tags: {origin: RFT}}
  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}
  - {note: "Clarify the retention percentage with the city before bidding.", indent: 1}
retired_ids: [PRJ-010]
"""


def _errors(data: Any, kind: FileKind, known_ids: list[str] | None = None) -> list[str]:
    """Schema errors and rule errors, as 'path: message'."""
    rules = [str(e) for e in rule_errors(kind, data, known_ids=known_ids)]
    return schema_errors(data, kind) + rules


def _paths(data: Any, kind: FileKind, known_ids: list[str] | None = None) -> set[str]:
    return {e.split(": ", 1)[0] for e in _errors(data, kind, known_ids)}


def _record(rid: str = "R-1", **keys: object) -> dict[str, object]:
    return {"id": rid, "statement": "The thing shall work.", **keys}


def _reqs(*records: dict[str, object]) -> dict[str, object]:
    return {"requirements": list(records)}


# --------------------------------------------------------------------------- valid files


def test_plan_examples_validate():
    assert _errors(load_yaml_as_json(PLAN_REQUIREMENTS_EXAMPLE), REQ) == []
    register = load_yaml_as_json(PLAN_REGISTER_EXAMPLE)
    assert _errors(register, REG, known_ids=["COM-001"]) == []


@pytest.mark.parametrize("folder", ["register", "renovation", "sprints"])
def test_fixture_files_validate_with_their_rules(folder: str):
    root = PLANS / folder
    records = load_yaml_as_json((root / "requirements.yaml").read_text(encoding="utf-8"))
    register = load_yaml_as_json((root / "register.yaml").read_text(encoding="utf-8"))
    ids = [r["id"] for r in records["requirements"]]
    assert _errors(records, REQ) == []
    assert _errors(register, REG, known_ids=ids) == []


VALID_REQUIREMENTS = {
    "minimal record": _reqs(_record()),
    "empty list": _reqs(),
    "assumption": _reqs(_record(kind="assumption")),
    "numeric level": _reqs(_record(level=1)),
    "other keys of any value": _reqs(
        _record(verification="Test", priority=2, mandatory=True, note=None, tags=["a", "b"])
    ),
    "proposed provenance": _reqs(_record(provenance={"kind": "proposed", "by": "agent"})),
    "confirmed with ref": _reqs(
        _record(provenance={"kind": "confirmed", "by": "owner", "ref": "brief.md §2"})
    ),
}

VALID_REGISTERS = {
    "empty file": {},
    "rows only": {"rows": [{"req": "R-1"}]},
    "indent steps": {
        "rows": [
            {"title": "A"},
            {"title": "B", "indent": 1},
            {"req": "R-1", "indent": 2},
            {"note": "n", "indent": 0},
        ]
    },
    "null and numeric tags": {
        "columns": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        "rows": [{"req": "R-1", "tags": {"a": None, "b": 3}}],
    },
    "retired only": {"retired_ids": ["R-0"]},
}


@pytest.mark.parametrize("name", sorted(VALID_REQUIREMENTS))
def test_valid_requirements(name: str):
    assert _errors(VALID_REQUIREMENTS[name], REQ) == []


@pytest.mark.parametrize("name", sorted(VALID_REGISTERS))
def test_valid_register(name: str):
    assert _errors(VALID_REGISTERS[name], REG, known_ids=["R-1"]) == []


# --------------------------------------------------------------------------- invalid files

INVALID_REQUIREMENTS: dict[str, tuple[Any, set[str]]] = {
    "missing id": (_reqs(_record("R-1"), {"statement": "No ID."}), {"requirements/1"}),
    "duplicate id": (
        _reqs(_record("R-1"), _record("R-2"), _record("R-1")),
        {"requirements/2/id"},
    ),
    "missing statement": (_reqs({"id": "R-1"}), {"requirements/0"}),
    "empty statement": (_reqs(_record(statement="")), {"requirements/0/statement"}),
    "bad id": (_reqs(_record("-R")), {"requirements/0/id"}),
    "unknown kind": (_reqs(_record(kind="title")), {"requirements/0/kind"}),
    "old type key": (_reqs(_record(type="Functional")), {"requirements/0"}),
    "old parents key": (_reqs(_record(parents="R-0")), {"requirements/0"}),
    "old Parent(s) key": (_reqs(_record(**{"Parent(s)": "R-0"})), {"requirements/0"}),
    "provenance map instead of a record": (
        _reqs(_record(provenance={"statement": {"kind": "source", "ref": "x"}})),
        {"requirements/0/provenance"},
    ),
    "source without ref": (
        _reqs(_record(provenance={"kind": "source"})),
        {"requirements/0/provenance"},
    ),
    "not a list": ({"requirements": {"R-1": "x"}}, {"requirements"}),
    "unknown top-level key": ({"requirements": [], "register": []}, {""}),
    "no requirements key": ({}, {""}),
}

COLS = [{"id": "origin", "name": "Origin"}, {"id": "category", "name": "Category"}]

INVALID_REGISTERS: dict[str, tuple[Any, set[str]]] = {
    "indent jump": (
        {"rows": [{"title": "A"}, {"req": "R-1", "indent": 1}, {"req": "R-2", "indent": 3}]},
        {"rows/2/indent"},
    ),
    "first row indented": ({"rows": [{"req": "R-1", "indent": 1}]}, {"rows/0/indent"}),
    "unknown column": (
        {"columns": COLS, "rows": [{"req": "R-1"}, {"req": "R-2", "tags": {"phase": "A"}}]},
        {"rows/1/tags/phase"},
    ),
    "tag without any column": (
        {"rows": [{"title": "T", "tags": {"origin": "RFT"}}]},
        {"rows/0/tags/origin"},
    ),
    "duplicate column id": (
        {"columns": [*COLS, {"id": "origin", "name": "Source"}]},
        {"columns/2/id"},
    ),
    "requirement twice": ({"rows": [{"req": "R-1"}, {"req": "R-1"}]}, {"rows/1/req"}),
    "unknown requirement": ({"rows": [{"req": "R-1"}, {"req": "GONE-001"}]}, {"rows/1/req"}),
    "column without name": ({"columns": [{"id": "origin"}]}, {"columns/0"}),
    "column with bad id": ({"columns": [{"id": "my column", "name": "X"}]}, {"columns/0/id"}),
    "row with two kinds": ({"rows": [{"req": "R-1", "title": "T"}]}, {"rows/0"}),
    "row with no kind": ({"rows": [{"indent": 0}]}, {"rows/0"}),
    "empty title": ({"rows": [{"title": ""}]}, {"rows/0/title"}),
    "negative indent": ({"rows": [{"req": "R-1", "indent": -1}]}, {"rows/0/indent"}),
    "fractional indent": ({"rows": [{"req": "R-1", "indent": 0.5}]}, {"rows/0/indent"}),
    "unknown row key": ({"rows": [{"req": "R-1", "level": 1}]}, {"rows/0"}),
    "tag holding a list": (
        {"columns": COLS, "rows": [{"req": "R-1", "tags": {"origin": ["a"]}}]},
        {"rows/0/tags/origin"},
    ),
    "bad retired id": ({"retired_ids": ["PRJ 010"]}, {"retired_ids/0"}),
    "unknown top-level key": ({"rows": [], "titles": []}, {""}),
}


@pytest.mark.parametrize("name", sorted(INVALID_REQUIREMENTS))
def test_invalid_requirements_rejected_at_path(name: str):
    data, expected = INVALID_REQUIREMENTS[name]
    assert _paths(data, REQ) == expected


@pytest.mark.parametrize("name", sorted(INVALID_REGISTERS))
def test_invalid_register_rejected_at_path(name: str):
    data, expected = INVALID_REGISTERS[name]
    assert _paths(data, REG, known_ids=["R-1", "R-2"]) == expected


# --------------------------------------------------------------------------- the rules


def test_rule_errors_messages_and_type():
    errors = rule_errors(REQ, _reqs(_record("R-1"), _record("R-1")))
    assert errors == [RuleError("requirements/1/id", "ID 'R-1' is already used by record 0")]
    assert str(errors[0]) == "requirements/1/id: ID 'R-1' is already used by record 0"
    assert rule_errors(FileKind.PLAN, {"anything": 1}) == []
    assert rule_errors("registerFile", None) == []


def test_indent_rule_counts_the_clamped_indent():
    rows = [{"title": "A"}, {"req": "R-1", "indent": 3}, {"req": "R-2", "indent": 2}]
    # R-1 is too deep (at most 1) and counts as 1, so R-2 at 2 is allowed.
    assert [e.path for e in rule_errors(REG, {"rows": rows})] == ["rows/1/indent"]


def test_rows_left_out_take_no_part_in_the_indent_rule():
    rows = [
        {"title": "A"},
        {"req": "GONE", "indent": 1},
        {"req": "R-1", "indent": 2},
        {"title": "B", "note": "two kinds", "indent": 5},
    ]
    # Without the record IDs, GONE is a row like any other: R-1 at 2 is fine.
    assert rule_errors(REG, {"rows": rows}) == []
    # With them, GONE is left out (reported), so R-1 sits two levels below A.
    paths = [e.path for e in rule_errors(REG, {"rows": rows}, known_ids=["R-1"])]
    assert paths == ["rows/1/req", "rows/2/indent"]


def test_unknown_and_repeated_requirements_are_reported_once_each():
    rows = [{"req": "R-1"}, {"req": "R-1"}, {"req": "X"}, {"req": "X"}]
    errors = rule_errors(REG, {"rows": rows}, known_ids=["R-1"])
    assert [(e.path, e.message) for e in errors] == [
        ("rows/1/req", "'R-1' already has a row (0)"),
        ("rows/2/req", "no record has the ID 'X'"),
        ("rows/3/req", "no record has the ID 'X'"),
    ]
