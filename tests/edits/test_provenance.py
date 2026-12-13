"""Origins as provenance entries (M01, #323): ``project_planner.edits._provenance``.

An origin of each kind becomes its entry with ``by`` and ``date`` added; the entry is
written as one flow mapping that the plan loader reads back as the same provenance.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from project_planner.edits._provenance import (
    ASSISTANT,
    AUTHORS,
    ORIGIN_KINDS,
    OWNER,
    PROVENANCE_KEYS,
    OriginError,
    by_for,
    check_origin,
    confirmed_entry,
    flow_text,
    provenance_entry,
)
from project_planner.planfiles.loader import Loader
from project_planner.planfiles.model import ProvenanceKind

pytestmark = pytest.mark.unit

TODAY = dt.date(2026, 12, 12)
CONTRACT = Path(__file__).resolve().parents[2] / "contract" / "edit.schema.json"


# --------------------------------------------------------------------------- origin -> entry


def test_owner_origin_is_written_by_the_owner() -> None:
    entry = provenance_entry({"kind": "owner"}, by=ASSISTANT, on=TODAY)
    assert entry == {"kind": "owner", "by": "owner", "date": TODAY}
    assert list(entry) == ["kind", "by", "date"]


def test_owner_origin_keeps_its_note() -> None:
    entry = provenance_entry({"kind": "owner", "note": "said in the chat"}, by=OWNER, on=TODAY)
    assert list(entry) == ["kind", "by", "date", "note"]
    assert entry["note"] == "said in the chat"


def test_source_origin_adds_by_and_date_after_ref_and_quote() -> None:
    origin = {"kind": "source", "quote": "five days on site", "ref": "brief.md §4"}
    entry = provenance_entry(origin, by=ASSISTANT, on=TODAY)
    assert list(entry) == ["kind", "ref", "quote", "by", "date"]
    assert entry == {
        "kind": "source",
        "ref": "brief.md §4",
        "quote": "five days on site",
        "by": "assistant",
        "date": TODAY,
    }
    assert provenance_entry({"kind": "source", "ref": "rfp.md §2"}, by=OWNER, on=TODAY) == {
        "kind": "source",
        "ref": "rfp.md §2",
        "by": "owner",
        "date": TODAY,
    }


def test_proposed_origin_keeps_the_reasoning_last() -> None:
    entry = provenance_entry(
        {"kind": "proposed", "note": "two days per room"}, by=ASSISTANT, on=TODAY
    )
    assert entry == {
        "kind": "proposed",
        "by": "assistant",
        "date": TODAY,
        "note": "two days per room",
    }
    assert list(entry) == ["kind", "by", "date", "note"]


@pytest.mark.parametrize(
    ("origin", "words"),
    [
        ({"kind": "confirmed"}, "only the owner confirms"),
        ({"kind": "guess"}, "owner, source or proposed"),
        ({}, "owner, source or proposed"),
        ("owner", "an object"),
        ({"kind": "source"}, "needs ref"),
        ({"kind": "proposed"}, "needs note"),
        ({"kind": "proposed", "note": "   "}, "not empty"),
        ({"kind": "source", "ref": 4}, "not empty"),
        ({"kind": "owner", "ref": "brief.md"}, "does not take ref"),
        ({"kind": "proposed", "note": "x", "by": "me"}, "does not take by"),
    ],
)
def test_bad_origins_are_refused_in_plain_words(origin: Any, words: str) -> None:
    with pytest.raises(OriginError, match=words):
        provenance_entry(origin, by=ASSISTANT, on=TODAY)


def test_date_and_by_are_checked() -> None:
    with pytest.raises(TypeError):
        provenance_entry({"kind": "owner"}, by=OWNER, on=dt.datetime(2026, 12, 12, 10, 0))
    with pytest.raises(ValueError, match="by"):
        provenance_entry({"kind": "source", "ref": "x"}, by=" ", on=TODAY)


def test_check_origin_returns_a_plain_copy() -> None:
    origin = {"kind": "source", "ref": "brief.md §1"}
    checked = check_origin(origin)
    assert checked == origin and checked is not origin


@pytest.mark.parametrize(
    ("kind", "author", "by"),
    [
        ("owner", "assistant", "owner"),
        ("owner", "owner-chat", "owner"),
        ("owner", "owner-viewer", "owner"),
        ("source", "assistant", "assistant"),
        ("source", "owner-chat", "assistant"),
        ("source", "owner-viewer", "owner"),
        ("proposed", "assistant", "assistant"),
        ("proposed", "owner-viewer", "owner"),
    ],
)
def test_by_follows_the_author(kind: str, author: str, by: str) -> None:
    assert by_for(kind, author) == by


def test_by_for_refuses_an_unknown_author() -> None:
    with pytest.raises(ValueError, match="author"):
        by_for("owner", "file")


def test_the_contract_lists_the_same_kinds_and_authors() -> None:
    defs = json.loads(CONTRACT.read_text(encoding="utf-8"))["$defs"]
    kinds = [defs[ref["$ref"].split("/")[-1]]["properties"]["kind"]["const"]
             for ref in defs["Origin"]["anyOf"]]  # fmt: skip
    assert sorted(kinds) == sorted(ORIGIN_KINDS)
    snapshot = json.loads((CONTRACT.parent / "snapshot.schema.json").read_text(encoding="utf-8"))
    assert [*AUTHORS, "file"] == snapshot["$defs"]["ChangeAuthor"]["enum"]
    assert set(ORIGIN_KINDS) <= {k.value for k in ProvenanceKind}
    assert "confirmed" not in ORIGIN_KINDS


# --------------------------------------------------------------------------- confirming


def test_confirming_keeps_the_note_and_names_the_owner() -> None:
    origin = {"kind": "proposed", "note": "typical rate"}
    proposed = provenance_entry(origin, by=ASSISTANT, on=TODAY)
    later = dt.date(2026, 12, 20)
    assert confirmed_entry(proposed, on=later) == {
        "kind": "confirmed",
        "by": "owner",
        "date": later,
        "note": "typical rate",
    }
    assert confirmed_entry({"kind": "proposed", "by": "estimator-agent"}, on=later) == {
        "kind": "confirmed",
        "by": "owner",
        "date": later,
    }


@pytest.mark.parametrize("kind", ["owner", "source", "confirmed", None])
def test_only_proposed_values_are_confirmed(kind: str | None) -> None:
    with pytest.raises(ValueError, match="only a proposed value"):
        confirmed_entry({"kind": kind, "by": "x"} if kind else {}, on=TODAY)


# --------------------------------------------------------------------------- as YAML


def test_flow_text_is_one_line_in_canonical_order() -> None:
    entry = provenance_entry(
        {"kind": "source", "ref": "brief.md §4", "quote": "it takes: five days"},
        by=ASSISTANT,
        on=TODAY,
    )
    assert flow_text(entry) == (
        '{kind: source, ref: brief.md §4, quote: "it takes: five days", by: assistant, '
        "date: 2026-12-12}"
    )
    assert flow_text(provenance_entry({"kind": "owner"}, by=OWNER, on=TODAY)) == (
        "{kind: owner, by: owner, date: 2026-12-12}"
    )


def test_flow_text_reads_back_with_a_real_date() -> None:
    entry = provenance_entry({"kind": "proposed", "note": "yes"}, by=ASSISTANT, on=TODAY)
    assert yaml.safe_load(flow_text(entry)) == {**entry, "note": "yes"}
    assert isinstance(yaml.safe_load(flow_text(entry))["date"], dt.date)


def test_flow_text_refuses_what_is_not_an_entry() -> None:
    with pytest.raises(ValueError, match="not provenance keys"):
        flow_text({"kind": "owner", "who": "me"})
    with pytest.raises(TypeError):
        flow_text({"kind": "owner", "date": "2026-12-12"})
    with pytest.raises(TypeError):
        flow_text({"kind": 3})


@settings(max_examples=200, deadline=None)
@given(
    note=st.text(min_size=1).filter(lambda s: s.strip() != ""),
    ref=st.text(min_size=1).filter(lambda s: s.strip() != ""),
)
def test_any_text_reads_back_as_written(note: str, ref: str) -> None:
    for origin in (
        {"kind": "proposed", "note": note},
        {"kind": "source", "ref": ref, "quote": note},
        {"kind": "owner", "note": note},
    ):
        entry = provenance_entry(origin, by=ASSISTANT, on=TODAY)
        text = flow_text(entry)
        assert "\n" not in text
        assert yaml.safe_load(f"k: {text}")["k"] == entry


def test_the_loader_reads_the_entries_back(tmp_path: Path) -> None:
    """Every kind written by the helper loads as the same provenance, without problems."""
    owner = provenance_entry({"kind": "owner"}, by=OWNER, on=TODAY)
    source = provenance_entry(
        {"kind": "source", "ref": "brief.md §2", "quote": "five days"}, by=ASSISTANT, on=TODAY
    )
    proposed = provenance_entry({"kind": "proposed", "note": "per room"}, by=ASSISTANT, on=TODAY)
    confirmed = confirmed_entry(proposed, on=TODAY)
    (tmp_path / "plan.yaml").write_text(
        "\n".join(
            [
                'format: "0.2"',
                "project: {id: P, name: P, start: 2027-03-01}",
                "people:",
                "  - id: P-ANA",
                "    name: Ana",
                "    hourly_rate: 55",
                f"    provenance: {{hourly_rate: {flow_text(confirmed)}}}",
                "wbs:",
                "  - id: T-A",
                "    name: A",
                "    duration: 5d",
                f"    provenance: {{duration: {flow_text(owner)}, item: {flow_text(source)}}}",
                "  - id: T-B",
                "    name: B",
                "    effort: 2d",
                "    people: [P-ANA]",
                f"    after: [{{item: T-A, provenance: {flow_text(proposed)}}}]",
                "",
            ]
        ),
        encoding="utf-8",
    )
    plan = Loader().load(tmp_path)
    assert plan.problems == ()
    a = plan.wbs["T-A"].provenance
    assert a["duration"].kind is ProvenanceKind.OWNER
    assert (a["duration"].by, a["duration"].date) == ("owner", TODAY)
    assert (a["item"].kind, a["item"].ref, a["item"].quote) == (
        ProvenanceKind.SOURCE,
        "brief.md §2",
        "five days",
    )
    dep = plan.dependencies["T-A->T-B"].provenance
    assert dep is not None and (dep.kind, dep.note, dep.by) == (
        ProvenanceKind.PROPOSED,
        "per room",
        "assistant",
    )
    rate = plan.people["P-ANA"].provenance["hourly_rate"]
    assert (rate.kind, rate.by, rate.note) == (ProvenanceKind.CONFIRMED, "owner", "per room")
    assert list(PROVENANCE_KEYS) == ["kind", "ref", "quote", "by", "date", "note"]
