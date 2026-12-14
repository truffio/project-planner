"""add_dependency, set_dependency and remove_dependency (M03, #325)."""

from __future__ import annotations

import pytest

from .helpers import Plan, changed_lines

pytestmark = pytest.mark.unit


def dep(plan: Plan, pred: str, succ: str) -> tuple[str, str] | None:
    found = [(t, lag) for p, s, t, lag in plan.deps() if (p, s) == (pred, succ)]
    return found[0] if found else None


def test_a_plain_dependency_joins_the_flow_list_on_its_line() -> None:
    plan = Plan()
    old = plan.text("wbs/30-finishing.yaml")
    fp = plan.prints()["T-INSTALL"]
    result = plan.edit(
        {
            "op": "add_dependency",
            "predecessor": "T-TILES",
            "successor": "T-INSTALL",
            "fingerprint": fp,
        }
    )
    removed, added = changed_lines(old, plan.text("wbs/30-finishing.yaml"))
    assert (removed, added) == (["    after: [T-PAINT]\r\n"], ["    after: [T-PAINT, T-TILES]\r\n"])
    assert dep(plan, "T-TILES", "T-INSTALL") is not None
    assert result.answer["items"][0]["id"] == "T-INSTALL"


@pytest.mark.parametrize(
    ("dep_type", "lag", "entry"),
    [
        ("SS", "2d", "{item: T-DEMO, type: SS, lag: 2d}"),
        ("FF", None, "{item: T-DEMO, type: FF}"),
        ("SF", "+4h", "{item: T-DEMO, type: SF, lag: +4h}"),
        ("FS", "-1d", "{item: T-DEMO, lag: -1d}"),
    ],
)
def test_four_types_with_lag_and_lead(dep_type: str, lag: str | None, entry: str) -> None:
    plan = Plan()
    request = {
        "op": "add_dependency",
        "predecessor": "T-DEMO",
        "successor": "T-WIFI",
        "type": dep_type,
    }
    if lag is not None:
        request["lag"] = lag
    plan.edit(request)
    text = plan.text("wbs/40-it.yaml").replace("\r\n", "\n")
    assert f"    after:\n      - T-CABLING\n      - {entry}\n" in text
    found = dep(plan, "T-DEMO", "T-WIFI")
    assert found is not None and found[0] == dep_type


def test_a_block_list_gets_one_more_entry_with_its_provenance() -> None:
    plan = Plan()
    old = plan.text("wbs/20-works.yaml")
    plan.edit(
        {
            "op": "add_dependency",
            "predecessor": "M-PERMIT",
            "successor": "T-REWIRE",
            "origin": {"kind": "owner", "note": "permit first"},
        }
    )
    removed, added = changed_lines(old, plan.text("wbs/20-works.yaml"))
    assert removed == []
    assert added == [
        "      - {item: M-PERMIT, provenance: {kind: owner, by: owner, "
        "date: 2026-12-13, note: permit first}}\r\n"
    ]


def test_a_task_without_dependencies_gets_an_after_key() -> None:
    plan = Plan()
    plan.edit({"op": "add_item", "kind": "task", "parent": "G-IT", "name": "X"})
    plan.edit({"op": "add_dependency", "predecessor": "T-WIFI", "successor": "T-001", "type": "SS"})
    found = dep(plan, "T-WIFI", "T-001")
    assert found is not None and found[0] == "SS"
    text = plan.text("wbs/40-it.yaml").replace("\r\n", "\n")
    assert text.endswith("    name: X\n    after:\n      - {item: T-WIFI, type: SS}\n")


def test_a_sprint_series_can_wait_for_a_task() -> None:
    plan = Plan()
    old = plan.text("sprints.yaml")
    plan.edit({"op": "add_dependency", "predecessor": "T-PLUMB", "successor": "S-JOBS"})
    removed, added = changed_lines(old, plan.text("sprints.yaml"))
    assert (removed, added) == (["    after: [T-DEMO]\r\n"], ["    after: [T-DEMO, T-PLUMB]\r\n"])
    assert dep(plan, "T-PLUMB", "S-JOBS") is not None


def test_loops_unknown_items_groups_and_duplicates_are_refused() -> None:
    plan = Plan()
    base = {"op": "add_dependency"}
    self_loop = plan.refused(
        {**base, "predecessor": "T-DEMO", "successor": "T-DEMO"}, "DEPENDENCY_LOOP"
    )
    assert self_loop["items"] == ["T-DEMO"]
    loop = plan.refused(
        {**base, "predecessor": "T-PLASTER", "successor": "T-DEMO"}, "DEPENDENCY_LOOP"
    )
    assert loop["items"][0] == "T-DEMO" and loop["items"][-1] == "T-PLASTER"
    assert "T-PLASTER" in loop["message"] and "T-DEMO" in loop["message"]
    nope = plan.refused({**base, "predecessor": "T-NOPE", "successor": "T-DEMO"}, "NOT_FOUND")
    assert nope["items"] == ["T-NOPE"]
    plan.refused({**base, "predecessor": "T-DEMO", "successor": "T-NOPE"}, "NOT_FOUND")
    plan.refused({**base, "predecessor": "G-PREP", "successor": "T-DEMO"}, "NOT_ALLOWED")
    plan.refused({**base, "predecessor": "T-DEMO", "successor": "G-IT"}, "NOT_ALLOWED")
    plan.refused({**base, "predecessor": "C", "successor": "T-WIFI"}, "NOT_ALLOWED")
    plan.refused({**base, "predecessor": "M-PERMIT", "successor": "T-DEMO"}, "NOT_ALLOWED")
    bad = plan.refused(
        {**base, "predecessor": "T-DEMO", "successor": "T-WIFI", "lag": "2 weeks"}, "INVALID_VALUE"
    )
    assert "h, hour, hours, d, day or days" in bad["message"]
    conflict = plan.conflict(
        {
            **base,
            "predecessor": "T-DEMO",
            "successor": "T-WIFI",
            "lag": "1d",
            "fingerprint": "000000000000",
        }
    )
    assert conflict["item"] == {"kind": "task", "id": "T-WIFI"}


def test_set_dependency_changes_type_and_lag_and_replaces_its_provenance() -> None:
    plan = Plan()
    old = plan.text("wbs/20-works.yaml")
    plan.edit(
        {"op": "set_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB", "type": "FS"}
    )
    removed, added = changed_lines(old, plan.text("wbs/20-works.yaml"))
    assert len(removed) == 1 and "type: SS" in removed[0]
    assert added == ["      - {item: T-DEMO, lag: 1d}\r\n"]
    assert dep(plan, "T-DEMO", "T-PLUMB") == ("FS", "1d")
    plan.edit(
        {"op": "set_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB", "lag": None}
    )
    assert "      - T-DEMO\r\n" in plan.text("wbs/20-works.yaml")
    old = plan.text("wbs/30-finishing.yaml")
    plan.edit(
        {
            "op": "set_dependency",
            "predecessor": "T-REWIRE",
            "successor": "T-INSPECT",
            "lag": "-0.5d",
            "origin": {"kind": "owner"},
        }
    )
    removed, added = changed_lines(old, plan.text("wbs/30-finishing.yaml"))
    assert len(removed) == 1 and "quote:" in removed[0]
    assert added == [
        "      - {item: T-REWIRE, lag: -0.5d, provenance: {kind: owner, by: owner, "
        "date: 2026-12-13}}\r\n"
    ]
    found = dep(plan, "T-REWIRE", "T-INSPECT")
    assert found is not None and found[0] == "FS"


def test_set_dependency_refusals() -> None:
    plan = Plan()
    plan.refused(
        {"op": "set_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB"}, "INVALID_REQUEST"
    )
    plan.refused(
        {"op": "set_dependency", "predecessor": "T-PAINT", "successor": "T-PLUMB", "type": "SS"},
        "NOT_FOUND",
    )
    plan.refused(
        {"op": "set_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB", "lag": "soon"},
        "INVALID_VALUE",
    )


def test_remove_dependency_and_the_list_it_empties() -> None:
    plan = Plan()
    old = plan.text("wbs/40-it.yaml")
    plan.edit({"op": "remove_dependency", "predecessor": "T-CABLING", "successor": "T-WIFI"})
    removed, added = changed_lines(old, plan.text("wbs/40-it.yaml"))
    assert (removed, added) == (["    after: [T-CABLING]\r\n"], [])
    assert dep(plan, "T-CABLING", "T-WIFI") is None
    # removing the block entry of T-REWIRE removes its entry with its provenance
    plan.edit(
        {
            "op": "remove_dependency",
            "predecessor": "T-DEMO",
            "successor": "T-REWIRE",
            "confirmed": True,
        }
    )
    assert "    after:\r\n" not in plan.text("wbs/20-works.yaml").split("T-PLUMB")[0]
    # a pair without a dependency: done already
    again = plan.apply(
        {"op": "remove_dependency", "predecessor": "T-CABLING", "successor": "T-WIFI"}
    )
    assert again.status == 200 and again.writes == ()
    plan.refused(
        {"op": "remove_dependency", "predecessor": "T-NOPE", "successor": "T-WIFI"}, "NOT_FOUND"
    )


@pytest.mark.parametrize(
    "request_",
    [
        {"op": "set_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB", "lag": "3d"},
        {"op": "remove_dependency", "predecessor": "T-DEMO", "successor": "T-PLUMB"},
        {"op": "clear_sizing", "id": "T-PLUMB"},
    ],
)
def test_a_stale_fingerprint_of_the_successor_is_a_conflict(request_: dict[str, str]) -> None:
    plan = Plan()
    conflict = plan.conflict({**request_, "fingerprint": "000000000000"})
    assert conflict["item"] == {"kind": "task", "id": "T-PLUMB"}
    if request_["op"] == "set_dependency":
        assert (conflict["yours"], conflict["theirs"]) == ("3d", "1d")
    current = plan.prints()["T-PLUMB"]
    assert plan.apply({**request_, "fingerprint": current}).status == 200
