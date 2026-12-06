"""The docs, examples and fixtures state the new requirements model (R12, #220): TO #195, #197.

"The docs" are ``docs/format/guide.md`` and ``reference.md``, ``README.md``, ``AGENTS.md`` and
the notebooks of ``examples/``; "the example plans" are the folders of ``tests/fixtures/plans``,
except ``legacy-requirements`` (the one plan kept in the old layout on purpose). The decision
log and the earlier milestones' specifications are records of what was decided or built then,
and are not searched. What the viewer shows (the panel label, the task details) is Playwright's.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from .helpers import PLANS, ROOT, build, planner, read_yaml

DOC_FILES = [
    ROOT / "docs" / "format" / "guide.md",
    ROOT / "docs" / "format" / "reference.md",
    ROOT / "README.md",
    ROOT / "AGENTS.md",
    *sorted((ROOT / "examples").glob("*")),
]
DOC_FILES = [p for p in DOC_FILES if p.is_file()]
GUIDE = DOC_FILES[0]
REFERENCE = DOC_FILES[1]
PLAN_FOLDERS = sorted(p for p in PLANS.iterdir() if p.is_dir() and p.name != "legacy-requirements")
FENCE = re.compile(r"(?P<fence>`{3,4})yaml\n(?P<body>.*?)\n(?P=fence)\n", re.S)


def _text_files(folder: Path) -> Iterator[Path]:
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix in {".yaml", ".md"}:
            yield path


def _yaml_blocks(path: Path) -> list[Any]:
    return [yaml.safe_load(m["body"]) for m in FENCE.finditer(path.read_text(encoding="utf-8"))]


def _items_with_requirements(data: Any, depth: int = 0) -> Iterator[Any]:
    """Mappings below the top level that have a ``requirements`` key (a task naming records)."""
    if isinstance(data, dict):
        if depth > 0 and "requirements" in data:
            yield data
        for value in data.values():
            yield from _items_with_requirements(value, depth + 1)
    elif isinstance(data, list):
        for value in data:
            yield from _items_with_requirements(value, depth + 1)


# ------------------------------------------------------------------------------ TO #195


def test_the_requirement_type_has_its_own_plain_name() -> None:
    """TO #195: the docs and the example plans write `requirement_type` and never `Type:`; the
    reference says it is shown as "Requirement type". (The panel label itself is Playwright's.)"""
    guide = GUIDE.read_text(encoding="utf-8")
    reference = REFERENCE.read_text(encoding="utf-8")
    assert "requirement_type" in guide and "requirement_type" in reference
    assert '"Requirement type"' in reference

    # Step 1: search the docs and the examples for the field.
    for path in DOC_FILES:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\bType\s*:", text), f"{path.relative_to(ROOT)} writes `Type:`"
    # The YAML snippets of the guide and the reference name it `requirement_type`.
    for path in (GUIDE, REFERENCE):
        for block in _yaml_blocks(path):
            records = block.get("requirements") if isinstance(block, dict) else None
            for record in records or []:
                assert isinstance(record, dict)
                assert "type" not in record and "Type" not in record, record.get("id")
    # The example plans (fixtures) use requirement_type, in the records' own files.
    seen = 0
    for folder in PLAN_FOLDERS:
        for path in _text_files(folder):
            if path.suffix == ".md":
                assert not re.search(r"^\s*Type\s*:", path.read_text(encoding="utf-8"), re.M), path
        file = folder / "requirements.yaml"
        if not file.is_file():
            continue
        for record in read_yaml(file)["requirements"]:
            assert "type" not in record and "Type" not in record, (folder.name, record["id"])
            seen += "requirement_type" in record
    assert seen >= 40  # the register fixture alone has 41 requirements


# ------------------------------------------------------------------------------ TO #197


def test_the_docs_examples_and_fixtures_carry_no_links() -> None:
    """TO #197, step 1: no `Parent(s)` and no task `requirements:` in the docs, the examples or
    the fixtures (`legacy-requirements` excepted)."""
    for path in DOC_FILES:
        text = path.read_text(encoding="utf-8")
        assert "Parent(s)" not in text, f"{path.relative_to(ROOT)} names Parent(s)"
        assert not re.search(r"(?m)^\s*(?:-\s+)?Parent\(s\)\s*:", text)
    for path in (GUIDE, REFERENCE):
        for block in _yaml_blocks(path):
            assert not list(_items_with_requirements(block)), path.name
    for folder in PLAN_FOLDERS:
        for path in _text_files(folder):
            text = path.read_text(encoding="utf-8")
            assert "Parent(s)" not in text, f"{path.relative_to(ROOT)} names Parent(s)"
            if path.suffix == ".yaml":
                assert not list(_items_with_requirements(read_yaml(path))), (
                    f"{path.relative_to(ROOT)}: an item has a `requirements` list"
                )
    # The one old-layout fixture does have them (the test above is not vacuous).
    legacy = (PLANS / "legacy-requirements" / "requirements" / "L1.md").read_text(encoding="utf-8")
    assert "Parent(s)" in legacy
    assert list(
        _items_with_requirements(read_yaml(PLANS / "legacy-requirements/wbs/20-works.yaml"))
    )


@pytest.mark.parametrize("name", ["renovation", "sprints", "register"])
def test_check_and_the_snapshot_report_no_coverage(name: str) -> None:
    """TO #197, steps 2 and 3: no coverage line in the `check` output or in the gaps, and a task
    has no `requirements` for the details panel to show."""
    done = planner("check", PLANS / name)
    assert done.returncode == 0, done.stdout
    assert done.stdout.strip() == "No problems found."
    assert not re.search(r"coverage|uncovered|no task|without requirement", done.stdout, re.I)
    snap = build(name)
    assert snap["gaps"] == []
    assert not re.search(
        r"coverage|uncovered|without requirement|no requirement",
        " ".join(
            f"{g.get('code', '')} {g.get('text', '')}" for g in snap["gaps"] + snap["problems"]
        ),
        re.I,
    )
    for row in snap["rows"]:
        assert "requirements" not in row, row["id"]
