"""Shared helpers of the edit-layer tests (R05, #213)."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from project_planner.edits import EditResult, PlanTexts, apply
from project_planner.planfiles.fingerprint import entry_spans, entry_start, split_lines

from .oracle import View, view

CONTRACT = Path(__file__).resolve().parents[2] / "contract" / "edit.schema.json"
_DEFS = json.loads(CONTRACT.read_text(encoding="utf-8"))["$defs"]
ANSWER_SCHEMA = jsonschema.Draft202012Validator({"$ref": "#/$defs/EditAnswer", "$defs": _DEFS})
"""Every answer the edit layer gives must validate (checked in :meth:`Plan.apply`)."""
_STATUS_OF = {"ok": 200, "problem": 400, "conflict": 409}

PLANS = Path(__file__).resolve().parents[1] / "fixtures" / "plans"
REGISTER_PLAN = PLANS / "register"

_LINE = re.compile(r"[^\r\n\x85\u2028\u2029]*(?:\r\n|[\r\n\x85\u2028\u2029]|$)")
_ENDING = re.compile(r"\r\n|[\r\n\x85\u2028\u2029]")


def with_endings(text: str, newline: str) -> str:
    """``text`` with every line ending written as ``newline``."""
    return re.sub(r"\r\n|\r|\n", newline, text)


def fixture_files(newline: str = "\n") -> PlanTexts:
    """The ``register`` fixture's two files, with the given line endings."""
    req = (REGISTER_PLAN / "requirements.yaml").read_bytes().decode("utf-8")
    reg = (REGISTER_PLAN / "register.yaml").read_bytes().decode("utf-8")
    return PlanTexts(with_endings(req, newline), with_endings(reg, newline))


def lines_with_endings(text: str | None) -> list[str]:
    """The lines of ``text`` with their endings (the BOM left out)."""
    if not text:
        return []
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = [m for m in _LINE.findall(text) if m]
    if lines and _ENDING.search(lines[-1]) is None:
        # the last line without a line break: compare it as if it had the file's ending
        # (whether the file ends with a line break is checked by check_encoding)
        ending = _ENDING.search(text)
        lines[-1] += ending.group(0) if ending else "\n"
    return lines


class Plan:
    """Two plan texts and what the loader would show for them."""

    def __init__(self, files: PlanTexts) -> None:
        self.files = files
        self.view: View = view(files.requirements, files.register)

    @classmethod
    def of(cls, requirements: str | None, register: str | None) -> Plan:
        return cls(PlanTexts(requirements, register))

    def row(self, value: str) -> dict[str, Any]:
        """The address of the row showing ``value`` (an ID, a title or a note text)."""
        for row in self.view.rows:
            if row.value == value:
                if not row.arranged:
                    return {"id": value}
                return {"index": row.index, "fingerprint": row.fingerprint}
        raise KeyError(value)

    def shown(self, value: str) -> Any:
        for row in self.view.rows:
            if row.value == value:
                return row
        raise KeyError(value)

    def rec(self, record_id: str) -> str:
        """A record's fingerprint."""
        return self.view.record_prints[record_id]

    def apply(self, request: dict[str, Any]) -> tuple[EditResult, Plan]:
        result = apply(self.files, request)
        ANSWER_SCHEMA.validate(result.answer)
        assert result.status == _STATUS_OF[next(iter(result.answer))], result.answer
        if result.status != 200:
            assert result.writes == () and result.texts == self.files
        return result, Plan(result.texts)

    def edit(self, request: dict[str, Any], *, clean: bool = True) -> tuple[EditResult, Plan]:
        """Apply an edit that must succeed and keep the files exact.

        ``clean``: the result must also have no rule or schema problem (``False``
        for a step that leaves a reported warning, such as ``proposed`` before its
        ``by`` is set).
        """
        result, after = self.apply(request)
        assert result.status == 200, result.answer
        check_result(self, result, after, clean=clean)
        return result, after


def check_result(before: Plan, result: EditResult, after: Plan, *, clean: bool = True) -> None:
    """Every check that holds for a successful edit of clean files."""
    assert after.view.rule_problems == [], after.view.rule_problems
    if clean:
        assert after.view.schema_problems == [], after.view.schema_problems
    check_fingerprints(result, after)
    check_untouched(before.files, after.files, result.answer)
    check_encoding(before.files, after.files)
    names = [name for name, _ in result.writes]
    assert len(names) == len(set(names))
    for name, text in result.writes:
        old = before.files.requirements if name == "requirements.yaml" else before.files.register
        assert text != old
    expected = {
        "requirements.yaml": after.files.requirements,
        "register.yaml": after.files.register,
    }
    for name, text in result.writes:
        assert expected[name] == text


def check_fingerprints(result: EditResult, after: Plan) -> None:
    """The answer's fingerprints are those the loader computes on the new texts."""
    for row in result.answer.get("rows", []):
        assert after.view.row_prints[row["index"]] == row["fingerprint"]
        if "id" in row:
            shown = after.shown(row["id"])
            assert shown.index == row["index"]
    for record in result.answer.get("requirements", []):
        assert after.view.record_prints[record["id"]] == record["fingerprint"]
    indexes = [row["index"] for row in result.answer.get("rows", [])]
    assert indexes == sorted(indexes)


def _spans(text: str | None, keys: tuple[str, ...]) -> dict[str, list[tuple[int, int]]]:
    """Entry spans of the top-level lists, plus the lines of the named keys."""
    if not text:
        return {}
    body = text[1:] if text.startswith("\ufeff") else text
    lines = split_lines(body)
    root = yaml.compose(body, Loader=yaml.SafeLoader)
    if not isinstance(root, yaml.MappingNode):
        return {}
    out: dict[str, list[tuple[int, int]]] = {}
    items = [(k.value, k.start_mark.line + 1, v) for k, v in root.value]
    for i, (name, line, value) in enumerate(items):
        end = items[i + 1][1] if i + 1 < len(items) else len(lines) + 1
        if name not in keys:
            continue
        spans = [(line, line)]
        if isinstance(value, yaml.SequenceNode) and not value.flow_style:
            starts = [entry_start(lines, item.start_mark.line + 1) for item in value.value]
            spans += entry_spans(lines, starts, end)
        else:
            last = value.end_mark.line + 1 if value.end_mark.column else value.end_mark.line
            spans = [(line, max(line, last))]
        out[name] = spans
    return out


def _item_lines(text: str | None, keys: tuple[str, ...]) -> set[int]:
    covered: set[int] = set()
    for spans in _spans(text, keys).values():
        for first, last in spans:
            covered.update(range(first, last + 1))
    return covered


def _rest(text: str | None, keys: tuple[str, ...]) -> list[str]:
    covered = _item_lines(text, keys)
    return [line for n, line in enumerate(lines_with_endings(text), 1) if n not in covered]


def _is_subsequence_with_blanks(short: list[str], long: list[str]) -> bool:
    """``long`` is ``short`` with only blank lines added."""
    i = 0
    for line in long:
        if i < len(short) and line == short[i]:
            i += 1
        elif line.strip():
            return False
    return i == len(short)


def _entry_texts(text: str | None, key: str) -> list[str]:
    spans = _spans(text, (key,)).get(key, [])[1:]
    lines = lines_with_endings(text)
    return ["".join(lines[f - 1 : last]) for f, last in spans]


def check_untouched(old: PlanTexts, new: PlanTexts, answer: dict[str, Any]) -> None:
    """Every line the edit did not write is byte-identical (ending included)."""
    # comments, blank lines and other keys stay, in order (blank separators may be added/removed)
    for old_text, new_text, keys in (
        (old.requirements, new.requirements, ("requirements",)),
        (old.register, new.register, ("rows", "columns", "retired_ids")),
    ):
        before, after = _rest(old_text, keys), _rest(new_text, keys)
        assert _is_subsequence_with_blanks(after, before) or _is_subsequence_with_blanks(
            before, after
        ), (before, after)
        assert [ln for ln in before if ln.strip()] == [ln for ln in after if ln.strip()]
    # rows not reported as written are old rows, byte for byte
    written = {row["index"] for row in answer.get("rows", [])}
    old_rows = Counter(_entry_texts(old.register, "rows"))
    for index, entry in enumerate(_entry_texts(new.register, "rows")):
        if index not in written:
            assert old_rows[entry] > 0, f"row {index} changed but is not reported: {entry!r}"
            old_rows[entry] -= 1
    # records not reported as written are unchanged, byte for byte
    written_ids = {r["id"] for r in answer.get("requirements", [])}
    old_records = {_record_id(e): e for e in _entry_texts(old.requirements, "requirements")}
    for entry in _entry_texts(new.requirements, "requirements"):
        record_id = _record_id(entry)
        if record_id not in written_ids:
            assert old_records.get(record_id) == entry, record_id


def _record_id(entry: str) -> str | None:
    match = re.search(r"\bid:\s*([A-Za-z0-9][A-Za-z0-9_.-]*)", entry)
    return match.group(1) if match else None


def check_encoding(old: PlanTexts, new: PlanTexts) -> None:
    """BOM, line endings and the final line break are kept per file."""
    for before, after in ((old.requirements, new.requirements), (old.register, new.register)):
        if after is None:
            assert before is None
            continue
        if before is None:
            continue
        assert after.startswith("\ufeff") == before.startswith("\ufeff")
        endings_before = {m for m in re.findall(r"\r\n|\r|\n", before)}
        endings_after = {m for m in re.findall(r"\r\n|\r|\n", after)}
        if len(endings_before) == 1:
            assert endings_after <= endings_before, (endings_before, endings_after)
        if before.strip():
            assert before.endswith(("\n", "\r")) == after.endswith(("\n", "\r"))


@pytest.fixture
def fixture_plan() -> Plan:
    """The ``register`` fixture with LF line endings."""
    return Plan(fixture_files("\n"))


@pytest.fixture(params=["\n", "\r\n"], ids=["lf", "crlf"])
def any_plan(request: pytest.FixtureRequest) -> Plan:
    """The ``register`` fixture with LF and with CRLF line endings."""
    return Plan(fixture_files(request.param))
