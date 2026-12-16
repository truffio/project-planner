"""#343: a nested list ends before its parent's next key and next sibling, so the fingerprint
of its last child does not change when they do."""

from __future__ import annotations

from project_planner.snapshot._fingerprints import file_prints

TEXT = """\
backlog:
  - id: E-1
    name: Epic
    items:
      - id: F-1
        name: First
      - id: F-2
        name: Last child
    track: A
  - id: E-2
    name: Next sibling
"""


def test_last_child_print_ignores_the_parents_next_key_and_sibling() -> None:
    before = file_prints("backlog.yaml", TEXT)
    after = file_prints(
        "backlog.yaml",
        TEXT.replace("    track: A\n", "    track: B\n").replace("  - id: E-2", "  - id: E-9"),
    )
    assert before["F-2"] == after["F-2"]
    assert before["F-1"] == after["F-1"]
    assert before["E-1"] != after["E-1"]  # its own key changed


def test_last_child_of_the_last_entry_ignores_the_next_sibling() -> None:
    text = TEXT.replace("    track: A\n", "")
    before = file_prints("backlog.yaml", text)
    after = file_prints("backlog.yaml", text.replace("  - id: E-2", "  - id: E-9"))
    assert before["F-2"] == after["F-2"]
