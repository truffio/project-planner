"""See what's missing in an incomplete plan (feature #11): TO #68."""

from __future__ import annotations

import json

from .helpers import build, check, codes, dates, oct26, person, person_loading, row


def test_every_gap_listed() -> None:
    """TO #68: each gap is shown on its task and in one complete list, saying what is missing;
    no default duration, person or rate appears anywhere in the results."""
    snap = build("gaps")
    assert check("gaps") == [] and snap["problems"] == []  # gaps are not format problems

    # 1. A task missing sizing: flagged on the task, no dates, nothing assumed.
    order = row(snap, "T-ORDER")
    assert codes(order["flags"]) == ["missing_sizing"] and order["flags"][0]["severity"] == "gap"
    assert "No duration or effort" in order["flags"][0]["text"]
    assert order["inputs"]["sizing"] is None and "assignments" not in order["inputs"]
    assert order["results"]["start"] is None and order["results"]["duration_days"] is None
    assert "sizing missing" in order["results"]["reason"]
    # 2. An effort task without people.
    fit = row(snap, "T-FIT")
    assert (
        codes(fit["flags"]) == ["missing_people"] and "no named people" in fit["flags"][0]["text"]
    )
    assert "assignments" not in fit["inputs"] and fit["results"]["start"] is None
    assert "people missing" in fit["results"]["reason"]
    assert "people" not in fit["results"]  # nobody is invented to schedule it
    # 3. A person without a rate: on the person, and on the task it makes incomplete.
    noor = person(snap, "P-NORATE")
    assert noor["hourly_rate"] is None and noor["rate"] is None
    assert (
        codes(noor["flags"]) == ["missing_rate"]
        and "Noor has no hourly rate" in noor["flags"][0]["text"]
    )
    tile = row(snap, "T-TILE")
    assert "no hourly rate for Noor" in tile["flags"][0]["text"]
    assert tile["results"]["cost"] is None and tile["results"]["people"][0]["cost"] is None
    assert tile["results"]["cost_complete"] is False

    # The complete list of gaps, in one place: three entries, each saying what is missing.
    assert [(g["item"], g["item_kind"], codes(g["missing"])) for g in snap["gaps"]] == [
        ("T-ORDER", "row", ["missing_sizing"]),
        ("T-FIT", "row", ["missing_people"]),
        ("P-NORATE", "person", ["missing_rate"]),
    ]
    assert all(g["file"] == "plan.yaml" and g["name"] for g in snap["gaps"])
    assert all(f["text"] and f["severity"] == "gap" for g in snap["gaps"] for f in g["missing"])
    assert snap["totals"]["counts"]["gaps"] == 3
    assert snap["totals"]["missing_rates"] == ["P-NORATE"]

    # Nothing is invented: what is known stays known, the rest stays empty.
    assert dates(snap, "T-MEASURE") == (oct26(5, "09:00"), oct26(5, "17:00"))
    assert row(snap, "T-MEASURE")["results"]["cost"] == "480"
    assert dates(snap, "T-TILE") == (oct26(6, "09:00"), oct26(7, "17:00"))
    assert snap["totals"]["cost"] == "480"  # only what is known
    assert [p["id"] for p in snap["people"]] == ["P-ALICE", "P-NORATE"]  # no extra person
    assert [p["person"] for p in snap["loading"]["people"]] == ["P-ALICE", "P-NORATE"]
    assert person_loading(snap, "P-ALICE")["tasks"] == ["T-MEASURE"]  # nothing assigned by default
    assert person_loading(snap, "P-NORATE")["tasks"] == ["T-TILE"]
    assert snap["loading"]["needs"] == []
    # No default duration or rate in the results: costs exist only where a real rate does.
    costed = {
        r["id"] for r in snap["rows"] if r["kind"] == "task" and r["results"]["cost"] is not None
    }
    assert costed == {"T-MEASURE"}
    text = json.dumps(snap)
    assert '"hourly_rate": "0"' not in text and '"rate": "0"' not in text

    # And the plan never looks complete.
    t = snap["totals"]
    assert snap["meta"]["state"] == "incomplete"
    assert not t["finish_complete"] and not t["cost_complete"] and not t["effort_complete"]
    assert "incomplete" in codes(row(snap, "G-KITCHEN")["flags"])
