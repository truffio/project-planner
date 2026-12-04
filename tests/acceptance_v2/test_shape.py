"""Shape the work (feature #7): TO #59, #70, #71."""

from __future__ import annotations

from pathlib import Path

from .helpers import (
    build,
    calculated,
    check,
    codes,
    copy_fixture,
    edit_yaml,
    find_item,
    keys,
    read_yaml,
    row,
    strip_keys,
    write_yaml,
)

# ------------------------------------------------------------------------------ TO #59

STRUCTURE = [
    # id, wbs, parent, depth, kind
    ("G-DESIGN", "1", None, 0, "group"),
    ("T-BRIEF", "1.1", "G-DESIGN", 1, "task"),
    ("T-DRAWINGS", "1.2", "G-DESIGN", 1, "task"),
    ("M-DESIGN-OK", "1.3", "G-DESIGN", 1, "milestone"),
    ("G-BUILD", "2", None, 0, "group"),
    ("G-SHELL", "2.1", "G-BUILD", 1, "group"),
    ("T-BASE", "2.1.1", "G-SHELL", 2, "task"),
    ("T-FRAME", "2.1.2", "G-SHELL", 2, "task"),
    ("G-FITOUT", "2.2", "G-BUILD", 1, "group"),
    ("T-POWER", "2.2.1", "G-FITOUT", 2, "task"),
    ("T-INSULATE", "2.2.2", "G-FITOUT", 2, "task"),
    ("M-READY", "3", None, 0, "milestone"),
]


def test_structure_only_plan() -> None:
    """TO #59: a plan of groups, tasks and milestones without estimates or people is valid and
    shown with the right hierarchy and order; each task is flagged as missing sizing and nothing
    is flagged as an error."""
    assert check("structure-only") == []
    snap = build("structure-only")
    assert [
        (r["id"], r["wbs"], r["parent"], r["depth"], r["kind"]) for r in snap["rows"]
    ] == STRUCTURE
    # Objectives and descriptions are shown.
    assert row(snap, "T-BRIEF")["objective"].startswith("Agree what the office")
    assert row(snap, "T-BRIEF")["description"].startswith("One page")
    assert row(snap, "T-BASE")["description"].startswith("Includes the ducts")
    assert "description" not in row(snap, "T-DRAWINGS")
    assert row(snap, "T-DRAWINGS")["objective"].startswith("Drawings a builder")
    # No estimates, no people anywhere.
    assert snap["people"] == [] and snap["loading"]["people"] == []
    tasks = [r for r in snap["rows"] if r["kind"] == "task"]
    assert len(tasks) == 6
    for t in tasks:
        assert t["inputs"]["sizing"] is None and "assignments" not in t["inputs"]
        assert codes(t["flags"]) == ["missing_sizing"]
        flag = t["flags"][0]
        assert flag["severity"] == "gap" and "duration or effort" in flag["text"]
        assert t["results"]["start"] is None and t["results"]["finish"] is None
        assert t["results"]["cost"] is None
    # Milestones are not flagged; groups only say they include tasks with missing inputs.
    for r in snap["rows"]:
        if r["kind"] == "milestone":
            assert "flags" not in r
        if r["kind"] == "group":
            assert codes(r["flags"]) == ["incomplete"] and r["flags"][0]["severity"] == "info"
    # Nothing is an error: no problem, no warning-level flag, nothing left out.
    assert snap["problems"] == []
    severities = {f["severity"] for r in snap["rows"] for f in r.get("flags", [])}
    assert severities <= {"gap", "info"}
    assert {g["item"] for g in snap["gaps"]} == {t["id"] for t in tasks}
    assert snap["totals"]["counts"]["gaps"] == 6 and snap["totals"]["counts"]["not_shown"] == 0
    # The result is incomplete, never complete.
    assert snap["meta"]["state"] == "incomplete"
    assert snap["totals"]["finish_complete"] is False and snap["totals"]["cost_complete"] is False


# ------------------------------------------------------------------------------ TO #70


def _drop_structure_tags(folder: Path) -> None:
    for rel in ("wbs/10-preparation.yaml", "wbs/20-works.yaml", "wbs/30-finishing.yaml"):
        write_yaml(folder / rel, strip_keys(read_yaml(folder / rel), {"structure"}))


def test_structures_counted_once(tmp_path: Path) -> None:
    """TO #70: tasks tagged in three structures show their tags when a structure is chosen, and
    schedule, loading and cost totals are identical with or without the tags."""
    tagged = copy_fixture("renovation", tmp_path, "tagged")
    plain = copy_fixture("renovation", tmp_path, "plain")
    _drop_structure_tags(plain)
    assert "structure:" not in (plain / "wbs" / "20-works.yaml").read_text(encoding="utf-8")
    assert check(tagged) == [] and check(plain) == []
    a, b = build(tagged), build(plain)

    # Tags in three structures, as the Structure column shows them (inherited from groups).
    assert row(a, "T-REWIRE")["structures"] == {
        "technical": "Electrical",
        "contractual": "Lot 2",
        "management": "Site works",
    }
    assert row(a, "T-DEMO")["structures"]["management"] == "Site works"  # inherited from G-WORKS
    assert row(a, "G-PREP")["structures"] == {"management": "Permits"}
    used = {s for r in a["rows"] for s in r.get("structures", {})}
    assert used == {"technical", "contractual", "management"}
    assert all("structures" not in r for r in b["rows"] if r["id"] not in ("G-PREP", "G-WORKS"))

    # Schedule, loading and cost are the same with or without tags.
    def untagged(snap: dict) -> dict:
        data = calculated(snap, ignore_files=True)
        for r in data["rows"]:
            r.pop("structures", None)
        return data

    assert untagged(a) == untagged(b)
    assert a["totals"] == b["totals"]
    assert a["totals"]["cost"] == "12800" and a["totals"]["finish"] == "2027-04-28T16:00"
    assert a["loading"] == b["loading"] and a["team"] == b["team"]
    assert [r["results"] for r in a["rows"]] == [r["results"] for r in b["rows"]]
    # Counted once: the work of a task tagged in three structures is not tripled.
    assert a["totals"]["effort_days"] == "31.5"


# ------------------------------------------------------------------------------ TO #71


def test_deliverables(tmp_path: Path) -> None:
    """TO #71: a deliverable links to the work producing it and shows the milestone's date; a
    link to an unknown task is reported; a deliverable with no producing task is flagged."""
    snap = build("renovation")
    by_id = {d["id"]: d for d in snap["deliverables"]}
    permit = by_id["D-PERMIT"]  # two tasks and a milestone
    assert (
        permit["tasks"] == ["T-PERMIT-APP", "T-PERMIT-WAIT"] and permit["milestone"] == "M-PERMIT"
    )
    assert permit["date"] == "2027-03-25T16:00"
    assert permit["date"] == row(snap, "M-PERMIT")["results"]["finish"]
    cert = by_id["D-ELEC-CERT"]
    assert cert["tasks"] == ["T-REWIRE", "T-INSPECT"] and cert["date"] == "2027-04-28T16:00"
    assert cert["date"] == row(snap, "M-HANDOVER")["results"]["finish"]
    assert [d for d in snap["deliverables"] if "flags" in d] == []
    # The rows say which deliverable they produce.
    assert row(snap, "T-REWIRE")["deliverables"] == ["D-ELEC-CERT"]
    assert row(snap, "T-PERMIT-WAIT")["deliverables"] == ["D-PERMIT"]

    # Copy 1: a link to an unknown task.
    unknown = copy_fixture("renovation", tmp_path, "unknown-link")
    edit_yaml(unknown, "plan.yaml", lambda d: d["deliverables"][0]["produced_by"].append("T-NOPE"))
    u = build(unknown)
    assert [(p["code"], p["item"], p["field"]) for p in u["problems"]] == [
        ("UNKNOWN_REF", "D-PERMIT", "produced_by")
    ]
    assert "T-NOPE" in u["problems"][0]["message"]
    assert {d["id"]: d for d in u["deliverables"]}["D-PERMIT"]["tasks"] == [
        "T-PERMIT-APP",
        "T-PERMIT-WAIT",
    ]

    # Copy 2: a deliverable with no producing task.
    empty = copy_fixture("renovation", tmp_path, "no-producer")
    edit_yaml(
        empty,
        "plan.yaml",
        lambda d: d["deliverables"].append({"id": "D-EMPTY", "name": "Nothing yet"}),
    )
    e = build(empty)
    d_empty = {d["id"]: d for d in e["deliverables"]}["D-EMPTY"]
    assert d_empty["tasks"] == [] and d_empty["date"] is None
    assert codes(d_empty["flags"]) == ["no_producer"] and d_empty["flags"][0]["severity"] == "gap"
    assert [(g["item"], g["item_kind"]) for g in e["gaps"]] == [("D-EMPTY", "deliverable")]
    assert e["meta"]["state"] == "incomplete"
    assert find_item(
        read_yaml(unknown / "wbs" / "20-works.yaml")["items"], "T-REWIRE"
    )  # the work exists

    # Validation (check_folder) reports the unknown task of the deliverable.
    reported = [k for k in keys(check(unknown)) if k[0] == "UNKNOWN_REF"]
    assert reported == [("UNKNOWN_REF", "D-PERMIT", "produced_by")]
