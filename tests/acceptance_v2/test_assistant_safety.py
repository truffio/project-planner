"""The assistant can't damage the plan: TO #299-#302 (M17, #339).

That the assistant passes the reason on and asks the owner (#299, #300) is checked in the
assistant runs (M19); what the viewer shows at a conflict (#301) is Playwright's (M18).
"""

from __future__ import annotations

import difflib
import re
from typing import Any

import pytest

from .mcp_client import OWNER, Assistant


def size(task: str, **value: str) -> dict[str, Any]:
    return {"op": "set_sizing", "id": task, **value, "origin": OWNER}


def depends(pred: str, succ: str) -> dict[str, Any]:
    return {"op": "add_dependency", "predecessor": pred, "successor": succ, "origin": OWNER}


def test_to299_an_invalid_change_is_refused_with_its_reason(assistant: Assistant) -> None:
    """TO #299: nothing is saved (``refusal`` compares the files), alone or in a batch of five."""
    cases = [
        ("set_sizing", size("T-NOPE", duration="2d"), "T-NOPE"),
        ("set_sizing", size("T-INSTALL", duration="5"), "unit"),
        ("set_staffing", {"op": "set_assignment", "task": "T-INSTALL", "person": "P-EVA",
                          "percent": 150, "origin": OWNER}, "150"),
        ("set_dependencies", depends("T-CLEAN", "T-DEMO"), "T-CLEAN"),
    ]  # fmt: skip
    for tool, change, named in cases:
        refused = assistant.refusal(tool, change)
        assert named in refused["reason"] and "Nothing was saved" in refused["reason"], refused
        # Plain words: no code, no trace of the program.
        assert not re.search(r"Traceback|Exception|Error\b|[A-Z]+_[A-Z]+", refused["reason"])

    batch = [size(t, duration="1d") for t in ("T-SURVEY", "T-DESIGN", "T-CABLING", "T-WIFI")]
    batch.insert(3, size("T-INSTALL", duration="5"))
    assert assistant.refusal("set_sizing", *batch)["index"] == 3


def test_to300_a_deletion_others_depend_on_is_asked_first(assistant: Assistant) -> None:
    """TO #300: the first call names the dependents and saves nothing; confirmed, it deletes."""
    delete = {"op": "delete_item", "id": "G-IT"}
    asked = assistant.asks("change_wbs", delete)
    assert asked["item"] == {"id": "G-IT", "name": "IT and home network"}
    assert {(d["id"], d["name"]) for d in asked["dependents"]} == {
        ("T-CABLING", "Network cabling"),
        ("T-WIFI", "Router and Wi-Fi set-up"),
    }
    assert "confirmed" in asked["reason"]

    assistant.change("change_wbs", {**delete, "confirmed": True})
    left = {r["id"] for r in assistant.snapshot()["rows"]}
    assert not left & {"G-IT", "T-CABLING", "T-WIFI"}


def test_to301_two_changes_to_the_same_item_never_overwrite_each_other(
    assistant: Assistant,
) -> None:
    """TO #301: whoever saves second, from an older state, is refused; the first change stays."""

    def duration() -> str:
        value: str = assistant.item("T-PLASTER")["values"]["duration"]["value"]
        return value

    # The assistant saves while the owner is typing.
    shown = assistant.item("T-PLASTER")["fingerprint"]
    assistant.change("set_sizing", size("T-PLASTER", duration="5d"))
    late = assistant.viewer_edit(**size("T-PLASTER", duration="6d"), fingerprint=shown)
    assert late.status_code == 409, late.text
    assert duration() == "5d"

    # The owner saves while the assistant is thinking.
    read = assistant.item("T-PLASTER")["fingerprint"]
    saved = assistant.viewer_edit(**size("T-PLASTER", duration="7d"), fingerprint=read)
    assert saved.status_code == 200, saved.text
    before = assistant.files()
    answer = assistant.send("set_sizing", {**size("T-PLASTER", duration="8d"), "fingerprint": read})
    assert answer["ok"] is False and "changed" in answer["conflict"]["reason"], answer
    assert assistant.files() == before and duration() == "7d"


TOUCHES = {
    "estimate": (
        "set_sizing", size("T-PAINT", effort="7d"),
        "wbs/30-finishing.yaml", "  - id: T-PAINT", "  - id: T-TILES",
    ),
    "requirement": (
        "change_requirements",
        {"op": "set_field", "id": "REQ-005", "field": "status", "value": "Approved"},
        "requirements.yaml", "  - id: REQ-005", "  - id: REQ-008",
    ),
    "person": (
        "change_people",
        {"op": "set_person", "id": "P-BEN", "field": "hourly_rate", "value": "52",
         "origin": OWNER},
        "plan.yaml", "  - id: P-BEN", "  - id: P-CARA",
    ),
    "register row": (
        "arrange_register", {"op": "indent_rows", "rows": [{"id": "REQ-008"}], "delta": 1},
        "register.yaml", "  - {req: REQ-008, indent: 1}", "  - {req: ASM-001, indent: 1}",
    ),
}  # fmt: skip


@pytest.mark.parametrize("what", TOUCHES)
def test_to302_a_change_touches_only_its_item(assistant: Assistant, what: str) -> None:
    """TO #302: no other file, and no line outside the lines of the item, differs."""
    tool, change, name, first, following = TOUCHES[what]
    before = assistant.files()
    assistant.change(tool, change)
    after = assistant.files()
    assert {n for n in after if after[n] != before.get(n)} == {name}
    old, new = (f[name].decode("utf-8").split("\n") for f in (before, after))
    start = next(n for n, line in enumerate(old) if line.rstrip("\r") == first)
    end = next(n for n, line in enumerate(old) if line.rstrip("\r") == following)
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    edits = [o for o in matcher.get_opcodes() if o[0] != "equal"]
    assert edits
    assert all(start <= first_line and last_line <= end for _, first_line, last_line, _, _ in edits)
