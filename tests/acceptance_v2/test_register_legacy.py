"""Older plans keep opening (R12, #220): TO #196, #198, #200.

``legacy-requirements`` is the only fixture in the old layout (format 0.1: ``requirements/L*.md``
level files with ``Type`` and ``Parent(s)``, tasks with ``requirements:``). Tests work on a
temporary copy of it, never on the fixture.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .helpers import build, check, copy_fixture, edit_text, fixture, planner, read_yaml

LEGACY_CODES = {"FORMAT_OLDER", "REQ_LEGACY_LEVEL_FILES", "REQ_TYPE_RENAMED", "LINK_NOT_USED"}

OLD_IDS = [
    "L0-REN-001",
    "L0-REN-002",
    "L0-REN-003",
    "L0-ASM-001",
    "L1-ELEC-001",
    "L1-ELEC-002",
    "L1-BATH-001",
    "L1-HEAT-001",
    "L1-FIN-001",
]


# ------------------------------------------------------------------------------ TO #196


def test_a_record_still_using_type_keeps_working(tmp_path: Path) -> None:
    """TO #196: a record with `type: Functional` shows "Functional" as its requirement type and
    `check` reports REQ_TYPE_RENAMED with the file, line and ID; so do the level files."""
    folder = copy_fixture("register", tmp_path)
    edit_text(
        folder,
        "requirements.yaml",
        "  - id: PRJ-004\n    level: L0\n    requirement_type: Constraint\n",
        "  - id: PRJ-004\n    level: L0\n    type: Functional\n",
    )
    line = (folder / "requirements.yaml").read_text(encoding="utf-8").splitlines().index(
        "    type: Functional"
    ) + 1

    snap = build(folder)  # step 1
    record = next(r for r in snap["requirements"]["records"] if r["id"] == "PRJ-004")
    assert record["requirement_type"] == "Functional"
    assert "type" not in record and "type" not in record["fields"]

    problems = check(folder)
    assert [(p.code, p.file, p.line, p.item_id) for p in problems] == [
        ("REQ_TYPE_RENAMED", "requirements.yaml", line, "PRJ-004")
    ]
    assert [(p["code"], p["file"], p["line"], p["item"]) for p in snap["problems"]] == [
        ("REQ_TYPE_RENAMED", "requirements.yaml", line, "PRJ-004")
    ]
    out = planner("check", folder).stdout
    assert f"requirements.yaml:{line}" in out and "REQ_TYPE_RENAMED" in out and "PRJ-004" in out

    # The same in the legacy-requirements fixture: `Type: Functional` of the level files.
    legacy = copy_fixture("legacy-requirements", tmp_path)
    types = {r["id"]: r["requirement_type"] for r in build(legacy)["requirements"]["records"]}
    assert {t for i, t in types.items() if i.startswith("L1-")} == {"Functional"}
    renamed = [p for p in check(legacy) if p.code == "REQ_TYPE_RENAMED"]
    assert len(renamed) == 8
    assert {(p.file, p.item_id) for p in renamed} >= {
        ("requirements/L1.md", "L1-ELEC-001"),
        ("requirements/L0.md", "L0-REN-001"),
    }
    assert all(p.line is not None for p in renamed)


# ------------------------------------------------------------------------------ TO #198


def test_an_older_plan_with_links_still_opens(tmp_path: Path) -> None:
    """TO #198: the plan is built and scheduled; every task `requirements:` and every `Parent(s)`
    is reported once as LINK_NOT_USED with its file and item, and counted as not shown."""
    folder = copy_fixture("legacy-requirements", tmp_path)
    snap = build(folder)  # step 1
    assert snap["meta"]["plan_format"] == "0.1"

    # The plan is built and its tasks are scheduled, as in `renovation` (links change nothing).
    tasks = [r for r in snap["rows"] if r["kind"] == "task"]
    assert len(tasks) == 10
    assert all(r["results"]["start"] and r["results"]["finish"] for r in tasks)
    assert snap["totals"]["finish"] == "2027-04-28T16:00"
    assert snap["totals"]["cost"] == "12800"
    reference = build("renovation")
    assert {r["id"]: r["results"] for r in snap["rows"]} == {
        r["id"]: r["results"] for r in reference["rows"]
    }
    assert all("requirements" not in r for r in snap["rows"])

    # Each link is reported once as LINK_NOT_USED, with the file and the item.
    links = [p for p in check(folder) if p.code == "LINK_NOT_USED"]
    assert len(links) == 9
    got = sorted((p.file, p.item_id, p.field) for p in links)
    assert got == sorted(
        [
            ("requirements/L1.md", "L1-ELEC-001", "Parent(s)"),
            ("requirements/L1.md", "L1-ELEC-002", "Parent(s)"),
            ("requirements/L1.md", "L1-BATH-001", "Parent(s)"),
            ("requirements/L1.md", "L1-HEAT-001", "Parent(s)"),
            ("requirements/L1.md", "L1-FIN-001", "Parent(s)"),
            ("wbs/20-works.yaml", "T-REWIRE", "requirements"),
            ("wbs/20-works.yaml", "T-PLUMB", "requirements"),
            ("wbs/30-finishing.yaml", "T-PAINT", "requirements"),
            ("wbs/30-finishing.yaml", "T-INSPECT", "requirements"),
        ]
    )
    assert all(p.line is not None for p in links)
    in_snapshot = [p for p in snap["problems"] if p["code"] == "LINK_NOT_USED"]
    assert sorted((p["file"], p["item"], p["field"]) for p in in_snapshot) == got
    out = planner("check", folder).stdout
    for p in links:
        assert f"{p.file}:{p.line}" in out

    # The not-shown count includes them.
    assert snap["totals"]["counts"]["not_shown"] == 9
    assert all(p["fallback"] == "left_out" for p in in_snapshot)
    # Nothing is lost: the nine records are shown, unarranged, as the level files give them.
    assert [r["id"] for r in snap["requirements"]["records"]] == OLD_IDS
    assert all(r["arranged"] is False for r in snap["register"]["rows"])


# ------------------------------------------------------------------------------ TO #200


def test_a_plan_with_level_files_still_opens_and_migrates(tmp_path: Path) -> None:
    """TO #200: before `planner migrate` the requirements are shown and REQ_LEGACY_LEVEL_FILES
    is reported; after it requirements.yaml and register.yaml exist, the L*.md files are gone,
    every ID is unchanged, levels come from the file names, `Type` became `requirement_type`,
    and `check` reports no legacy problem."""
    folder = copy_fixture("legacy-requirements", tmp_path)

    # Step 1: build the snapshot and run planner check.
    before = build(folder)
    assert before["requirements"]["layout"] == "legacy"
    assert [r["id"] for r in before["requirements"]["records"]] == OLD_IDS
    levels = {r["id"]: r["level"] for r in before["requirements"]["records"]}
    assert before["register"]["counts"]["requirements"] == 8  # requirements are shown
    problems = check(folder)
    assert Counter(p.code for p in problems)["REQ_LEGACY_LEVEL_FILES"] == 2
    assert {p.file for p in problems if p.code == "REQ_LEGACY_LEVEL_FILES"} == {
        "requirements/L0.md",
        "requirements/L1.md",
    }
    assert planner("check", folder).stdout.count("REQ_LEGACY_LEVEL_FILES") == 2

    # Step 2: planner migrate.
    done = planner("migrate", folder)
    assert done.returncode == 0, done.stdout + done.stderr

    # Step 3: build again.
    assert (folder / "requirements.yaml").is_file() and (folder / "register.yaml").is_file()
    assert not list(folder.glob("requirements/L*.md"))  # the level files are removed
    after = build(folder)
    assert after["requirements"]["layout"] == "yaml"
    assert after["requirements"]["files"] == ["requirements.yaml"]
    records = after["requirements"]["records"]
    assert [r["id"] for r in records] == OLD_IDS  # every ID is unchanged
    assert {r["id"]: r["level"] for r in records} == levels  # levels from the old file names
    assert levels["L0-REN-001"] == "L0" and levels["L1-ELEC-001"] == "L1"
    assert {r["requirement_type"] for r in records if r["id"].startswith("L1-")} == {"Functional"}
    # `Type` became `requirement_type`: no key `Type` or `type` is left in the file.
    written = read_yaml(folder / "requirements.yaml")["requirements"]
    assert all("requirement_type" in r or r["kind"] == "assumption" for r in written)
    assert not [r for r in written if {"Type", "type", "Parent(s)", "parents"} & set(r)]
    assert [r["id"] for r in read_yaml(folder / "requirements.yaml")["requirements"]] == OLD_IDS
    assert read_yaml(folder / "register.yaml")["rows"]  # the register exists and is arranged
    assert all(r["arranged"] for r in after["register"]["rows"])
    # The converted records are those of the converted `renovation` fixture.
    assert [r["id"] for r in after["requirements"]["records"]] == [
        r["id"] for r in build("renovation")["requirements"]["records"]
    ]
    # `check` reports no legacy problem (here: no problem at all).
    assert not {p.code for p in check(folder)} & LEGACY_CODES
    assert planner("check", folder).stdout.strip() == "No problems found."
    assert after["problems"] == []
    assert after["meta"]["plan_format"] == "0.2"
    # The plan is still scheduled as before, and no task names a requirement any more.
    assert after["totals"]["finish"] == before["totals"]["finish"] == "2027-04-28T16:00"
    for wbs in sorted((folder / "wbs").glob("*.yaml")):
        assert "requirements:" not in wbs.read_text(encoding="utf-8")
    # The fixture itself is untouched.
    assert (fixture("legacy-requirements") / "requirements" / "L0.md").is_file()
