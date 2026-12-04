"""Contract tests: every example snapshot validates against the schema and is consistent.

The examples stand in for the real builder until T09 lands, so besides schema
validity they are checked for the cross-references the viewer relies on.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from .conftest import CONTRACT, EXAMPLE_NAMES, EXAMPLES_DIR, load_script

jsonschema = pytest.importorskip("jsonschema", reason="dev dependency jsonschema not installed")

pytestmark = pytest.mark.unit


def test_schema_is_valid_draft_2020_12(schema: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_every_example_file_is_listed() -> None:
    found = {p.stem for p in EXAMPLES_DIR.glob("*.json")}
    assert found == set(EXAMPLE_NAMES)


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_example_validates(name: str, schema: dict[str, Any], examples: dict[str, Any]) -> None:
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(examples[name]), key=lambda e: list(e.absolute_path))
    assert not errors, "\n".join(f"{list(e.absolute_path)}: {e.message}" for e in errors[:10])


def test_schema_rejects_a_broken_snapshot(schema: dict[str, Any], examples: dict[str, Any]) -> None:
    validator = jsonschema.Draft202012Validator(schema)
    bad = {**examples["renovation"], "unknown_key": 1}
    assert list(validator.iter_errors(bad))
    row = {**examples["renovation"]["rows"][2], "kind": "phase"}
    bad = {**examples["renovation"], "rows": [row]}
    assert list(validator.iter_errors(bad))


def test_examples_are_up_to_date() -> None:
    """The checked-in examples are exactly what make_examples.py produces."""
    script = load_script(CONTRACT / "examples" / "make_examples.py", "_pp_make_examples")
    for name in EXAMPLE_NAMES:
        current = (EXAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8")
        current = current.replace("\r\n", "\n")  # Git may check out CRLF
        assert current == script.render(f"{name}.json"), f"{name}.json is stale"


# --------------------------------------------------------------------------- consistency


def _axis(snap: dict[str, Any]) -> list[date]:
    cal = snap["calendar"]
    if cal["start"] is None:
        return []
    a, b = date.fromisoformat(cal["start"]), date.fromisoformat(cal["end"])
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def _non_working(snap: dict[str, Any]) -> set[date]:
    out: set[date] = set()
    for span in snap["calendar"]["non_working"]:
        a, b = date.fromisoformat(span["start"]), date.fromisoformat(span["end"])
        out |= {a + timedelta(days=i) for i in range((b - a).days + 1)}
    return out


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_rows_form_a_tree_in_display_order(name: str, examples: dict[str, Any]) -> None:
    rows = examples[name]["rows"]
    seen: dict[str, dict[str, Any]] = {}
    for row in rows:
        assert row["id"] not in seen, f"duplicate row id {row['id']}"
        if row["parent"] is None:
            assert row["depth"] == 0
        else:
            parent = seen[row["parent"]]  # parents come first
            assert row["depth"] == parent["depth"] + 1
            assert parent["kind"] in ("group", "sprint_series")
            assert row["wbs"].startswith(parent["wbs"] + ".")
        if row["kind"] == "track":
            assert row["parent"] is not None
            assert seen[row["parent"]]["kind"] == "sprint_series"
        seen[row["id"]] = row


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_references_resolve(name: str, examples: dict[str, Any]) -> None:
    snap = examples[name]
    rows = {r["id"]: r for r in snap["rows"]}
    people = {p["id"] for p in snap["people"]}
    reqs = {r["id"] for r in snap["requirements"]["records"]}
    deliverables = {d["id"] for d in snap["deliverables"]}
    sprints = {s["id"]: s for ser in snap["sprints"]["series"] for s in ser["sprints"]}
    backlog = {b["id"] for b in snap["sprints"]["backlog"]}
    for dep in snap["dependencies"]:
        assert rows[dep["pred"]]["kind"] in ("task", "milestone", "sprint_series")
        assert rows[dep["succ"]]["kind"] in ("task", "milestone", "sprint_series")
    for row in snap["rows"]:
        inputs = row.get("inputs", {})
        assert {a["person"] for a in inputs.get("assignments", [])} <= people
        assert [p["person"] for p in row["results"].get("people", [])] == [
            a["person"] for a in inputs.get("assignments", [])
        ] or row["kind"] == "track"
        assert set(row.get("requirements", [])) <= reqs
        assert set(row.get("deliverables", [])) <= deliverables
    for bar in snap["bars"]:
        assert rows[bar["row"]]["kind"] == "track"
        assert bar["sprint"] in sprints
    for rec in snap["requirements"]["records"]:
        assert set(rec["parents"]) <= reqs and set(rec["children"]) <= reqs
        assert all(rows[t]["kind"] == "task" for t in rec["tasks"])
        for t in rec["tasks"]:
            assert rec["id"] in rows[t].get("requirements", [])
    for t in snap["requirements"]["tasks_without_requirement"]:
        assert not rows[t].get("requirements")
    for item in snap["sprints"]["backlog"]:
        assert item["sprint"] is None or item["sprint"] in sprints
        assert item["parent"] is None or item["parent"] in backlog
    for sprint in sprints.values():
        assert rows[sprint["track"]]["kind"] == "track"
        assert {c["item"] for c in sprint["cards"]} <= backlog
    for lp in snap["loading"]["people"]:
        assert lp["person"] in people
        assert set(lp["tasks"]) <= set(rows)
    for gap in snap["gaps"]:
        assert gap["item"] in set(rows) | people | backlog | deliverables


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_daily_series_follow_the_axis(name: str, examples: dict[str, Any]) -> None:
    snap = examples[name]
    axis = _axis(snap)
    off = _non_working(snap)
    series = [snap["team"]["named"], snap["team"]["needs"]]
    for lp in snap["loading"]["people"]:
        series.append(lp["avg"])
        if "peak" in lp:
            series.append(lp["peak"])
    for values in series:
        assert len(values) == len(axis)
        assert [d for d, v in zip(axis, values, strict=True) if v is None] == [
            d for d in axis if d in off
        ]


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_counts_and_state_agree(name: str, examples: dict[str, Any]) -> None:
    snap = examples[name]
    counts = snap["totals"]["counts"]
    rows = snap["rows"]
    assert counts["tasks"] == sum(r["kind"] == "task" for r in rows)
    assert counts["milestones"] == sum(r["kind"] == "milestone" for r in rows)
    assert counts["gaps"] == sum(len(g["missing"]) for g in snap["gaps"])
    assert counts["not_shown"] == len(snap["problems"])
    state = snap["meta"]["state"]
    if not rows:
        assert state == "empty" and snap["project"] is None
    elif counts["gaps"] or counts["not_shown"]:
        assert state == "incomplete"
        assert not snap["totals"]["finish_complete"]
    else:
        assert state == "ready"


def test_renovation_matches_the_wireframe_story(examples: dict[str, Any]) -> None:
    snap = examples["renovation"]
    rows = {r["id"]: r for r in snap["rows"]}
    rewire = rows["T-REWIRE"]
    assert rewire["results"]["start"] is None
    assert [f["code"] for f in rewire["flags"]] == ["missing_people"]
    assert rewire["inputs"]["needs"][0]["role"] == "Electrician"
    wait = rows["T-PERMIT-WAIT"]
    assert "flags" not in wait and "assignments" not in wait["inputs"]
    assert wait["results"]["cost_complete"] is True
    okafor = next(p for p in snap["loading"]["people"] if p["person"] == "P-OKAFOR")
    assert okafor["peak_percent"] == "130" and okafor["overloaded"]
    assert {t["task"] for t in okafor["overloads"][0]["tasks"]} == {"T-FURNITURE", "T-CATALOGUE"}
    uncovered = [r["id"] for r in snap["requirements"]["records"] if r["uncovered"]]
    assert uncovered == ["L1-LIB-011"]
    assert "T-PERMIT-WAIT" in snap["requirements"]["tasks_without_requirement"]
    assert snap["totals"]["cost_complete"] is False


def test_sprints_shows_b11_load_states(examples: dict[str, Any]) -> None:
    series = examples["sprints"]["sprints"]["series"][0]
    by_label = {s["label"]: s for s in series["sprints"]}
    assert [(by_label[x]["load"], by_label[x]["capacity"], by_label[x]["state"]) for x in
            ("A1", "A2", "A3")] == [("22", "24", "room"), ("24", "24", "full"),
                                    ("26.5", "24", "over")]  # fmt: skip
    assert by_label["A5"]["forecast"] and not by_label["A4"]["forecast"]
    assert {t["id"]: t["sprints_needed"] for t in series["tracks"]} == {"TR-A": 7, "TR-B": 4}
    bars = [b for b in examples["sprints"]["bars"] if b["row"] == "TR-A"]
    assert [b["label"] for b in bars] == [f"A{i}" for i in range(1, 8)]
    unestimated = [b for b in examples["sprints"]["sprints"]["backlog"] if b.get("flags")]
    assert [b["id"] for b in unestimated] == ["SF-313"]
    assert unestimated[0]["placement"] == "none"


def test_bad_entries_lists_two_entries_not_used(examples: dict[str, Any]) -> None:
    snap = examples["bad-entries"]
    assert snap["meta"]["state"] == "incomplete"
    assert [p["fallback"] for p in snap["problems"]] == ["left_out", "default_used"]
    assert snap["project"]["settings"]["hours_per_day"] == {
        "value": "8",
        "default": True,
        "file": "plan.yaml",
    }


def test_large_example_has_1000_rows(examples: dict[str, Any]) -> None:
    assert len(examples["large-1k"]["rows"]) == 1000
