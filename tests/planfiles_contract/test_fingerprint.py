"""Fingerprint tests (R01 #209): 12 hex characters, stable across line endings, sensitive to
every other character, and the item lines of requirement records and register rows."""

from __future__ import annotations

import hashlib
import re

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from project_planner.planfiles.fingerprint import (
    FINGERPRINT_LENGTH,
    entry_span,
    entry_spans,
    entry_start,
    fingerprint,
    fingerprint_lines,
    normalise_line_endings,
    span_text,
    split_lines,
)

from .conftest import PLANS

pytestmark = pytest.mark.unit

ROW = "  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}"
RECORD = """\
  - id: PRJ-004
    level: L0
    requirement_type: Constraint
    statement: >-
      Phase A shall be complete within six weeks of contract award.
    status: Approved
    provenance: {kind: source, ref: "RFT-2026-114 §4.2"}
"""


# --------------------------------------------------------------------------- fingerprint


def test_fingerprint_is_12_lower_case_hex_characters():
    for text in ("", ROW, RECORD, "é€😀\n"):
        value = fingerprint(text)
        assert len(value) == FINGERPRINT_LENGTH == 12
        assert re.fullmatch(r"[0-9a-f]{12}", value), value


def test_fingerprint_is_sha1_of_the_lines_with_lf_endings():
    expected = hashlib.sha1((ROW + "\n").encode("utf-8")).hexdigest()[:12]
    assert fingerprint(ROW + "\n") == expected
    assert fingerprint(RECORD) == hashlib.sha1(RECORD.encode("utf-8")).hexdigest()[:12]


@pytest.mark.parametrize("ending", ["\r\n", "\r", "\x85", " ", " "])
def test_fingerprint_is_stable_across_line_endings(ending: str):
    assert fingerprint(RECORD.replace("\n", ending)) == fingerprint(RECORD)
    assert fingerprint(ROW + ending) == fingerprint(ROW + "\n")


def test_missing_final_line_ending_counts_as_one():
    assert fingerprint(ROW) == fingerprint(ROW + "\n") == fingerprint(ROW + "\r\n")
    assert fingerprint(RECORD.rstrip("\n")) == fingerprint(RECORD)
    # An extra empty line is a different text.
    assert fingerprint(ROW + "\n\n") != fingerprint(ROW + "\n")


@pytest.mark.parametrize("text", [ROW, RECORD])
def test_fingerprint_changes_with_any_character(text: str):
    base = fingerprint(text)
    for i, char in enumerate(text):
        if char == "\n":
            continue
        replacement = "x" if char != "x" else "y"
        changed = text[:i] + replacement + text[i + 1 :]
        assert fingerprint(changed) != base, (i, char)
        assert fingerprint(text[:i] + text[i + 1 :]) != base, ("deleted", i)
        assert fingerprint(text[:i] + " " + text[i:]) != base, ("inserted", i)


def test_fingerprint_counts_spaces_comments_and_case():
    assert fingerprint(ROW) != fingerprint(ROW.replace("  - ", "  -  "))
    assert fingerprint(ROW) != fingerprint(ROW + "  # a comment")
    assert fingerprint(ROW) != fingerprint(ROW.replace("RFT", "rft"))
    assert fingerprint(ROW) != fingerprint(ROW + " ")


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=200))
def test_line_endings_never_matter(text: str):
    lf = normalise_line_endings(text)
    assert fingerprint(lf.replace("\n", "\r\n")) == fingerprint(lf) == fingerprint(text)


# --------------------------------------------------------------------------- lines


def test_split_lines_cuts_where_yaml_counts_lines():
    text = "a: 1\r\nb: 2\rc: 3\nd: 4\x85e: 5 f: 6 g: 7\n"
    lines = split_lines(text)
    assert lines == ["a: 1", "b: 2", "c: 3", "d: 4", "e: 5", "f: 6", "g: 7"]
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    key_lines = [k.start_mark.line + 1 for k, _ in node.value]
    assert [lines[n - 1][0] for n in key_lines] == list("abcdefg")


def test_split_lines_edges():
    assert split_lines("") == []
    assert split_lines("\n") == [""]
    assert split_lines("a") == split_lines("a\n") == split_lines("a\r\n") == ["a"]
    assert split_lines("a\n\nb") == ["a", "", "b"]


def test_span_text_and_fingerprint_lines():
    lines = split_lines("x\r\ny\r\nz")
    assert span_text(lines, (2, 3)) == "y\nz\n"
    assert fingerprint_lines(lines, (2, 3)) == fingerprint("y\nz")


# --------------------------------------------------------------------------- entries

LIST = """\
requirements:
  # Level 0
  - id: A
    statement: a

  - id: B
    statement: >-
      b
      # not a comment: part of the statement
    # a comment inside B, deeper than its dash

  # Level 1: belongs to no item
  - {id: C, statement: c}
  -
    id: D
    statement: d


# end of file
"""


def _starts(text: str) -> tuple[list[str], list[int]]:
    lines = split_lines(text)
    seq = yaml.compose(text, Loader=yaml.SafeLoader).value[0][1]
    return lines, [entry_start(lines, item.start_mark.line + 1) for item in seq.value]


def test_entry_spans_of_a_list():
    lines, starts = _starts(LIST)
    assert starts == [3, 6, 13, 14]
    spans = entry_spans(lines, starts, len(lines) + 1)
    assert spans == [(3, 4), (6, 10), (13, 13), (14, 16)]
    assert span_text(lines, spans[0]) == "  - id: A\n    statement: a\n"
    assert span_text(lines, spans[3]) == "  -\n    id: D\n    statement: d\n"


def test_entry_span_stops_before_the_next_top_level_key():
    text = "rows:\n  - {req: A}\n  - {req: B}\n# retired below\nretired_ids: [X]\n"
    lines = split_lines(text)
    assert entry_spans(lines, [2, 3], 5) == [(2, 2), (3, 3)]


def test_entry_span_with_the_list_at_column_zero():
    text = "requirements:\n- id: A\n  statement: a\n# next\n- id: B\n  statement: b\n"
    lines = split_lines(text)
    assert entry_spans(lines, [2, 5], len(lines) + 1) == [(2, 3), (5, 6)]


def test_entry_span_always_holds_its_first_line():
    lines = ["  - {req: A}", "", "  # c"]
    assert entry_span(lines, 1, 1) == (1, 1)
    assert entry_span(lines, 1, 99) == (1, 1)
    with pytest.raises(ValueError):
        entry_span(lines, 4, 5)
    with pytest.raises(ValueError):
        entry_start(lines, 0)


def test_entry_start_finds_a_dash_on_an_earlier_line():
    lines = ["  -  # a record", "", "    id: X", "  - id: Y", "key: 1"]
    assert entry_start(lines, 3) == 1
    assert entry_start(lines, 4) == 4
    assert entry_start(lines, 5) == 5


def test_register_fixture_rows_are_one_line_each():
    text = (PLANS / "register" / "register.yaml").read_text(encoding="utf-8")
    lines = split_lines(text)
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    keys = {k.value: k.start_mark.line + 1 for k, _ in root.value}
    rows = dict((k.value, v) for k, v in root.value)["rows"]
    starts = [entry_start(lines, item.start_mark.line + 1) for item in rows.value]
    spans = entry_spans(lines, starts, keys["retired_ids"])
    assert len(spans) == 47
    assert all(first == last for first, last in spans)
    assert spans[0] == (9, 9) and spans[3] == (12, 12) and spans[-1] == (59, 59)
    prints = [fingerprint_lines(lines, s) for s in spans]
    assert len(set(prints)) == 47


def test_requirement_fingerprints_survive_crlf_and_change_only_for_the_edited_record():
    text = (PLANS / "register" / "requirements.yaml").read_text(encoding="utf-8")

    def prints(src: str) -> dict[str, str]:
        lines = split_lines(src)
        seq = dict((k.value, v) for k, v in yaml.compose(src, Loader=yaml.SafeLoader).value)
        items = seq["requirements"].value
        starts = [entry_start(lines, item.start_mark.line + 1) for item in items]
        spans = entry_spans(lines, starts, len(lines) + 1)
        ids = [dict((k.value, v.value) for k, v in item.value)["id"] for item in items]
        return {rid: fingerprint_lines(lines, s) for rid, s in zip(ids, spans, strict=True)}

    base = prints(text)
    assert len(base) == 43 and len(set(base.values())) == 43
    assert prints(text.replace("\n", "\r\n")) == base
    edited = prints(text.replace("Every study desk shall have a power outlet.", "Two outlets."))
    assert {rid for rid in base if edited[rid] != base[rid]} == {"TEC-013"}
