"""Who each value comes from, and accepting proposals: TO #290, #291, #293, #294, #315 (M17, #339).

TO #292 is with the first WBS it is about (``test_assistant_wbs.py``); what the viewer shows of
the proposed values (#315) is Playwright's (M18).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from .helpers import build, write_plan
from .mcp_client import OWNER, Assistant, proposed, source


def size(task: str, origin: dict[str, Any], **value: str) -> dict[str, Any]:
    return {"op": "set_sizing", "id": task, **value, "origin": origin}


def test_to290_every_value_says_who_it_comes_from(assistant: Assistant) -> None:
    """TO #290: each kind of origin is read back with who wrote it and when; none is missing."""
    today = dt.date.today().isoformat()
    cited = source("brief.md §7", "the inspection takes half a day")
    guess = proposed("a day for two rooms")
    assistant.change(
        "set_sizing",
        size("T-INSTALL", OWNER, duration="3d"),
        size("T-INSPECT", cited, duration="4h"),
        size("T-CLEAN", guess, duration="2d"),
    )
    expected = {
        "T-INSTALL": {"kind": "owner", "by": "owner", "date": today},
        "T-INSPECT": {**cited, "by": "assistant", "date": today},
        "T-CLEAN": {**guess, "by": "assistant", "date": today},
    }
    for task, origin in expected.items():
        assert assistant.item(task)["values"]["duration"]["origin"] == origin
    # A value sent without its origin is refused.
    nameless = {"op": "set_sizing", "id": "T-CLEAN", "duration": "1d"}
    assert "origin" in assistant.refusal("set_sizing", nameless)["reason"]


def test_to291_keep_those_confirms_exactly_the_values_named(assistant: Assistant) -> None:
    """TO #291: of six proposed estimates, the three of phase 2; no other line changes."""
    guess = proposed("from similar jobs")
    assistant.change(
        "set_sizing",
        size("T-PAINT", guess, effort="6d"),
        size("T-TILES", guess, effort="3d"),
        size("T-INSTALL", guess, duration="2d"),
    )

    def estimates(within: str) -> dict[str, str]:
        listed = assistant.call("list_proposed", within=within)["proposed"]
        return {p["item"]: p["field"] for p in listed if p["item_kind"] == "row"}

    works, finishing = estimates("G-WORKS"), estimates("G-FINISH")
    assert works == {"T-DEMO": "duration", "T-REWIRE": "effort", "T-PLASTER": "duration"}
    assert set(finishing) == {"T-PAINT", "T-TILES", "T-INSTALL"}

    before = assistant.files()
    assistant.change("confirm_values", *({"item": i, "field": f} for i, f in works.items()))
    after = assistant.files()
    assert {n for n in after if after[n] != before[n]} == {"wbs/20-works.yaml"}
    old, new = (f["wbs/20-works.yaml"].decode("utf-8").splitlines() for f in (before, after))
    changed = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    assert len(changed) == 3
    assert all("kind: proposed" in a and "kind: confirmed" in b for a, b in changed)
    for item, field in works.items():
        origin = assistant.item(item)["values"][field]["origin"]
        assert (origin["kind"], origin["by"]) == ("confirmed", "owner")
    assert estimates("G-WORKS") == {} and estimates("G-FINISH") == finishing


def test_to293_a_corrected_proposal_is_the_owners(assistant: Assistant) -> None:
    """TO #293: 12d proposed becomes 8d, the owner's; the assistant's note is gone."""
    before = assistant.item("T-REWIRE")["values"]["effort"]
    assert before["origin"]["kind"] == "proposed" and before["origin"]["note"]
    assistant.change("set_sizing", size("T-REWIRE", OWNER, effort="8d"))
    effort = assistant.item("T-REWIRE")["values"]["effort"]
    assert effort["value"] == "8d"
    assert effort["origin"]["kind"] == "owner" and "note" not in effort["origin"]
    assert before["origin"]["note"] not in assistant.files()["wbs/20-works.yaml"].decode("utf-8")


def test_to294_what_is_still_proposed_is_listed_as_in_the_viewer(assistant: Assistant) -> None:
    """TO #294: the tool's list and the viewer's have the same items, fields and values."""

    def same() -> int:
        told = assistant.call("list_proposed")["proposed"]
        shown = assistant.snapshot()["proposed"]
        keys = ("item", "field", "value", "note")
        assert [[p[k] for k in keys] for p in told] == [[p[k] for k in keys] for p in shown]
        return len(told)

    assert same() == 7
    assistant.change("confirm_values", {"item": "T-DEMO", "field": "duration"})
    assert same() == 6


def test_to315_the_proposed_values_are_counted(tmp_path: Path, assistant: Assistant) -> None:
    """TO #315: seven of four kinds in the fixture; none in a plan without proposals."""
    shown = assistant.snapshot()["proposed"]
    assert [(p["item"], p["item_kind"], p["field"]) for p in shown] == [
        ("T-DEMO", "row", "duration"),
        ("T-REWIRE", "row", "effort"),
        ("T-PLASTER", "row", "duration"),
        ("P-CARA", "person", "hourly_rate"),
        ("F-SHELVES", "backlog_item", "estimate"),
        ("REQ-008", "requirement", "item"),
        ("ASM-001", "requirement", "item"),
    ]
    assert assistant.call("plan_overview")["proposed"] == 7
    plain = write_plan(tmp_path / "plain", [{"id": "T-1", "name": "One", "duration": "1d"}])
    assert build(plain)["proposed"] == []
