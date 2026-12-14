"""Helpers of the WBS edit tests (M03, #325): fixture texts, applying, reading back."""

from __future__ import annotations

import datetime as dt
import difflib
from collections import Counter
from pathlib import Path
from typing import Any

from project_planner.edits import PlanFiles, apply_change
from project_planner.edits.api import ChangeResult
from project_planner.edits.wbs import item_fingerprints

from ..conftest import ANSWER_SCHEMA, PLANS

TODAY = dt.date(2026, 12, 13)
ASSISTANT = PLANS / "assistant"


def folder_texts(folder: Path) -> dict[str, str | None]:
    """Every plan file of a folder by relative path, with Windows line endings (CRLF).

    The tests check that an edit keeps a file's CRLF endings; the checkout has LF on Linux and
    CRLF on Windows, so the texts are given CRLF on every platform.
    """
    out: dict[str, str | None] = {}
    for path in sorted(folder.rglob("*.yaml")):
        name = path.relative_to(folder).as_posix()
        if name.count("/") <= 1:
            text = path.read_bytes().decode("utf-8")
            out[name] = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return out


def fixture() -> dict[str, str | None]:
    return folder_texts(ASSISTANT)


class Plan:
    """Plan texts in memory, edited through ``apply_change``."""

    def __init__(self, texts: dict[str, str | None] | None = None) -> None:
        self.texts = dict(texts if texts is not None else fixture())

    def prints(self) -> dict[str, str]:
        return {k[1]: v for k, v in item_fingerprints(self.texts).items()}

    def apply(self, request: dict[str, Any], author: str = "owner-viewer") -> ChangeResult:
        result = apply_change(PlanFiles(self.texts), request, author=author, today=TODAY)
        errors = [e.message for e in ANSWER_SCHEMA.iter_errors(result.answer)]
        assert not errors, (errors, result.answer)
        status = {"ok": 200, "problem": 400, "conflict": 409}[next(iter(result.answer))]
        assert status == result.status
        if result.status != 200:
            assert result.writes == ()
        return result

    def edit(self, request: dict[str, Any], author: str = "owner-viewer") -> ChangeResult:
        """Apply a request that must succeed; keep its texts."""
        result = self.apply(request, author)
        assert result.status == 200, result.answer
        before = self.texts
        self.texts = {**self.texts, **dict(result.writes)}
        for name, text in result.writes:
            assert text != before.get(name)
        problems_grew(before, self.texts)
        return result

    def refused(self, request: dict[str, Any], code: str) -> dict[str, Any]:
        result = self.apply(request)
        assert result.status == 400, result.answer
        problem: dict[str, Any] = result.answer["problem"]
        assert problem["code"] == code, problem
        return problem

    def conflict(self, request: dict[str, Any]) -> dict[str, Any]:
        result = self.apply(request)
        assert result.status == 409, result.answer
        conflict: dict[str, Any] = result.answer["conflict"]
        return conflict

    def model(self) -> Any:
        return PlanFiles(self.texts).plan()

    def node(self, item_id: str) -> Any:
        return next(n for n in self.model().project.nodes if n.id == item_id)

    def children(self, parent: str | None) -> list[str]:
        nodes = [n for n in self.model().project.nodes if n.parent_id == parent]
        return [n.id for n in sorted(nodes, key=lambda n: (n.order, n.id))]

    def deps(self) -> set[tuple[str, str, str, str]]:
        plan = self.model()
        out = set()
        for d in [*plan.project.dependencies, *plan.series_dependencies]:
            out.add((d.pred_id, d.succ_id, str(d.type), str(d.lag)))
        return out

    def text(self, name: str) -> str:
        text = self.texts[name]
        assert text is not None
        return text


def problem_codes(texts: dict[str, str | None]) -> Counter[str]:
    plan = PlanFiles(texts).plan()
    return Counter(f"{p.code}:{p.item_id}" for p in plan.problems)


def problems_grew(before: dict[str, str | None], after: dict[str, str | None]) -> None:
    """No problem appears that the plan did not have before."""
    old, new = problem_codes(before), problem_codes(after)
    grown = new - old
    assert not grown, grown


def changed_lines(old: str | None, new: str | None) -> tuple[list[str], list[str]]:
    """``(removed, added)`` lines of a file (each with its ending)."""
    a = (old or "").splitlines(keepends=True)
    b = (new or "").splitlines(keepends=True)
    removed: list[str] = []
    added: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += a[i1:i2]
        if tag in ("replace", "insert"):
            added += b[j1:j2]
    return removed, added
