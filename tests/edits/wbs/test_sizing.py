"""set_sizing and clear_sizing (M03, #325)."""

from __future__ import annotations

import pytest

from .helpers import Plan, changed_lines

pytestmark = pytest.mark.unit

OWNER = {"kind": "owner"}


def test_set_effort_rewrites_the_value_and_its_entry() -> None:
    plan = Plan()
    old = plan.text("wbs/30-finishing.yaml")
    fp = plan.prints()["T-PAINT"]
    plan.edit(
        {"op": "set_sizing", "id": "T-PAINT", "fingerprint": fp, "effort": "8d", "origin": OWNER}
    )
    removed, added = changed_lines(old, plan.text("wbs/30-finishing.yaml"))
    assert removed == [
        "    effort: 6d\r\n",
        "      effort: {kind: owner, by: owner, date: 2026-12-04}\r\n",
    ]
    assert added == [
        "    effort: 8d\r\n",
        "      effort: {kind: owner, by: owner, date: 2026-12-13}\r\n",
    ]
    assert plan.model().wbs["T-PAINT"].sizing_text == "8d"


def test_switching_to_duration_takes_the_line_of_the_effort() -> None:
    plan = Plan()
    old = plan.text("wbs/20-works.yaml")
    plan.edit(
        {
            "op": "set_sizing",
            "id": "T-REWIRE",
            "duration": "2.5 days",
            "origin": {"kind": "proposed", "note": "two crews"},
        },
        author="assistant",
    )
    removed, added = changed_lines(old, plan.text("wbs/20-works.yaml"))
    assert "    effort: 12d\r\n" in removed
    assert added[0] == "    duration: 2.5 days\r\n"
    assert any("note: two crews" in line and "by: assistant" in line for line in added)
    info = plan.model().wbs["T-REWIRE"]
    assert info.sizing_text == "2.5 days"
    assert "effort" not in info.provenance and info.provenance["duration"].kind == "proposed"
    text = plan.text("wbs/20-works.yaml")
    assert text.index("duration: 2.5 days") < text.index("    people:\r\n      - {person: P-ANA")


def test_sizing_a_task_without_one_adds_the_key_and_provenance() -> None:
    plan = Plan()
    plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "X"})
    plan.edit({"op": "set_sizing", "id": "T-001", "duration": "40h", "origin": OWNER})
    text = plan.text("wbs/40-it.yaml").replace("\r\n", "\n")
    assert text.endswith(
        "  - id: T-001\n    name: X\n    duration: 40h\n    provenance:\n"
        "      duration: {kind: owner, by: owner, date: 2026-12-13}\n"
    )


@pytest.mark.parametrize("value", ["5", "5 parsecs", "-1d", "3w", "two days"])
def test_a_size_without_a_unit_is_refused_naming_the_units(value: str) -> None:
    plan = Plan()
    problem = plan.refused(
        {"op": "set_sizing", "id": "T-PAINT", "effort": value, "origin": OWNER}, "INVALID_VALUE"
    )
    assert "h, hour, hours, d, day or days" in problem["message"]
    assert problem["items"] == ["T-PAINT"]


def test_sizing_refusals_and_conflicts() -> None:
    plan = Plan()
    plan.refused({"op": "set_sizing", "id": "T-PAINT", "origin": OWNER}, "INVALID_REQUEST")
    plan.refused(
        {"op": "set_sizing", "id": "T-PAINT", "effort": "1d", "duration": "1d", "origin": OWNER},
        "INVALID_REQUEST",
    )
    plan.refused({"op": "set_sizing", "id": "T-PAINT", "effort": "1d"}, "INVALID_REQUEST")
    plan.refused({"op": "set_sizing", "id": "G-IT", "effort": "1d", "origin": OWNER}, "NOT_ALLOWED")
    plan.refused(
        {"op": "set_sizing", "id": "M-PERMIT", "effort": "1d", "origin": OWNER}, "NOT_ALLOWED"
    )
    plan.refused({"op": "clear_sizing", "id": "M-PERMIT"}, "NOT_ALLOWED")
    plan.refused({"op": "set_sizing", "id": "T-NOPE", "effort": "1d", "origin": OWNER}, "NOT_FOUND")
    conflict = plan.conflict(
        {
            "op": "set_sizing",
            "id": "T-PAINT",
            "effort": "4d",
            "fingerprint": "000000000000",
            "origin": OWNER,
        }
    )
    assert conflict == {"item": {"kind": "task", "id": "T-PAINT"}, "yours": "4d", "theirs": "6d"}


def test_clear_sizing_removes_the_value_and_its_entry() -> None:
    plan = Plan()
    old = plan.text("wbs/40-it.yaml")
    plan.edit({"op": "clear_sizing", "id": "T-WIFI"})
    removed, added = changed_lines(old, plan.text("wbs/40-it.yaml"))
    assert added == []
    assert removed == [
        "    duration: 4h\r\n",
        "    provenance:\r\n",
        "      duration: {kind: owner, by: owner, date: 2026-12-04}\r\n",
    ]
    assert plan.model().wbs["T-WIFI"].sizing_text is None
    again = plan.apply({"op": "clear_sizing", "id": "T-WIFI"})
    assert again.status == 200 and again.writes == ()
