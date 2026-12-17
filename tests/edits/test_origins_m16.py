"""Origins on requirements and people (M16, #338, D59): ``add_requirement`` with level, type,
fields and origin; ``set_field`` with an origin; ``add_person`` and ``set_person`` with one."""

from __future__ import annotations

import datetime as dt
from typing import Any

import yaml

from project_planner.edits import PlanFiles, apply_change
from project_planner.edits._records import Records
from project_planner.edits._yaml import parse_doc
from project_planner.edits.plan_settings import person_fingerprints

from .conftest import ANSWER_SCHEMA
from .test_dependents import fixture_files

DAY = dt.date(2026, 12, 14)


def run(files: PlanFiles, request: dict[str, Any], author: str = "assistant") -> Any:
    result = apply_change(files, request, author=author, today=DAY)
    ANSWER_SCHEMA.validate(result.answer)
    return result


def record(files: PlanFiles, record_id: str) -> dict[str, Any]:
    data = yaml.safe_load(files.text("requirements.yaml") or "")
    return next(r for r in data["requirements"] if r["id"] == record_id)


def record_lines(files: PlanFiles, record_id: str) -> list[str]:
    doc = parse_doc("requirements.yaml", files.text("requirements.yaml") or "")
    entry = Records(doc).by_id[record_id].entry
    return doc.tf.lines[entry.first - 1 : entry.last]


def record_print(files: PlanFiles, record_id: str) -> str:
    doc = parse_doc("requirements.yaml", files.text("requirements.yaml") or "")
    return Records(doc).by_id[record_id].entry.fingerprint


def person(files: PlanFiles, pid: str) -> dict[str, Any]:
    data = yaml.safe_load(files.text("plan.yaml") or "")
    return next(p for p in data["people"] if p["id"] == pid)


def last_row(files: PlanFiles) -> dict[str, Any]:
    part = parse_doc("register.yaml", files.text("register.yaml") or "").list_part("rows")
    entry = part.entries[-1]
    return {"index": entry.index, "fingerprint": entry.fingerprint}


# ------------------------------------------------------------------ requirements


def test_add_requirement_writes_level_type_fields_and_origin_in_order() -> None:
    files = fixture_files()
    result = run(
        files,
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": last_row(files),
            "indent": 0,
            "statement": "The kitchen has two sockets per worktop.",
            "level": "L1",
            "requirement_type": "Functional",
            "fields": {"status": "Draft", "rationale": "Brief §3"},
            "origin": {"kind": "source", "ref": "brief.md §3", "quote": "two sockets"},
        },
    )
    assert result.status == 200, result.answer
    new_id = result.answer["created"][0]["id"] if "created" in result.answer else None
    new_id = new_id or result.answer["created_id"]
    rec = record(result.files, new_id)
    assert list(rec) == [
        "id",
        "level",
        "requirement_type",
        "statement",
        "status",
        "rationale",
        "provenance",
    ]
    assert rec["provenance"] == {
        "kind": "source",
        "ref": "brief.md §3",
        "quote": "two sockets",
        "by": "assistant",
        "date": DAY,
    }


def test_add_requirement_owner_origin_is_by_owner_whoever_sends_it() -> None:
    files = fixture_files()
    result = run(
        files,
        {
            "op": "add_requirement",
            "kind": "assumption",
            "after": last_row(files),
            "indent": 0,
            "statement": "The site is empty during the works.",
            "origin": {"kind": "owner"},
        },
    )
    assert result.status == 200, result.answer
    new_id = result.answer["created_id"]
    assert record(result.files, new_id)["provenance"] == {
        "kind": "owner",
        "by": "owner",
        "date": DAY,
    }


def test_add_requirement_refuses_a_reserved_field() -> None:
    files = fixture_files()
    result = run(
        files,
        {
            "op": "add_requirement",
            "kind": "requirement",
            "after": last_row(files),
            "indent": 0,
            "statement": "x",
            "fields": {"provenance": "x"},
        },
    )
    assert result.status == 400
    assert result.writes == ()


def test_set_field_with_origin_replaces_the_whole_provenance_record() -> None:
    files = fixture_files()
    rid = next(r["id"] for r in yaml.safe_load(files.text("requirements.yaml"))["requirements"])
    result = run(
        files,
        {
            "op": "set_field",
            "id": rid,
            "fingerprint": record_print(files, rid),
            "field": "status",
            "value": "Proposed",
            "origin": {"kind": "proposed", "note": "From the site visit"},
        },
    )
    assert result.status == 200, result.answer
    rec = record(result.files, rid)
    assert rec["status"] == "Proposed"
    assert rec["provenance"] == {
        "kind": "proposed",
        "by": "assistant",
        "date": DAY,
        "note": "From the site visit",
    }
    # the answer's fingerprint is the record's final one
    prints = {r["id"]: r["fingerprint"] for r in result.answer.get("requirements", [])}
    assert prints.get(rid) == record_print(result.files, rid)
    # only that record's lines changed
    before, after = (
        (files.text("requirements.yaml") or "").splitlines(),
        (result.files.text("requirements.yaml") or "").splitlines(),
    )
    assert len([line for line in after if line not in before]) <= 2


def test_set_field_without_origin_keeps_the_provenance() -> None:
    files = fixture_files()
    rid = next(
        r["id"]
        for r in yaml.safe_load(files.text("requirements.yaml"))["requirements"]
        if "provenance" in r
    )
    was = record(files, rid)["provenance"]
    result = run(
        files,
        {
            "op": "set_field",
            "id": rid,
            "fingerprint": record_print(files, rid),
            "field": "status",
            "value": "Proposed",
        },
    )
    assert result.status == 200, result.answer
    assert record(result.files, rid)["provenance"] == was


# ------------------------------------------------------------------ people


def test_add_person_with_origin_writes_its_item_entry() -> None:
    files = fixture_files()
    result = run(
        files,
        {
            "op": "add_person",
            "name": "Zoe",
            "hourly_rate": "60",
            "origin": {"kind": "source", "ref": "quote.md"},
        },
    )
    assert result.status == 200, result.answer
    pid = result.answer["created_id"]
    zoe = person(result.files, pid)
    assert zoe["hourly_rate"] == 60
    assert zoe["provenance"] == {
        "item": {"kind": "source", "ref": "quote.md", "by": "assistant", "date": DAY}
    }
    assert result.answer["fingerprint"] == person_fingerprints(result.files.text("plan.yaml"))[pid]


def test_set_person_with_origin_replaces_the_fields_entry() -> None:
    files = fixture_files()
    fp = person_fingerprints(files.text("plan.yaml"))["P-ANA"]
    result = run(
        files,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": fp,
            "field": "hourly_rate",
            "value": "58",
            "origin": {"kind": "owner"},
        },
        author="owner-chat",
    )
    assert result.status == 200, result.answer
    ana = person(result.files, "P-ANA")
    assert ana["hourly_rate"] == 58
    assert ana["provenance"] == {"hourly_rate": {"kind": "owner", "by": "owner", "date": DAY}}


def test_set_person_without_origin_drops_the_fields_entry_only() -> None:
    files = fixture_files()
    fp = person_fingerprints(files.text("plan.yaml"))["P-ANA"]
    first = run(
        files,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": fp,
            "field": "role",
            "value": "Lead electrician",
            "origin": {"kind": "owner"},
        },
    )
    assert first.status == 200, first.answer
    assert set(person(first.files, "P-ANA")["provenance"]) == {"hourly_rate", "role"}
    second = run(
        first.files,
        {
            "op": "set_person",
            "id": "P-ANA",
            "fingerprint": first.answer["fingerprint"],
            "field": "role",
            "value": "Electrician",
        },
    )
    assert second.status == 200, second.answer
    assert set(person(second.files, "P-ANA")["provenance"]) == {"hourly_rate"}
