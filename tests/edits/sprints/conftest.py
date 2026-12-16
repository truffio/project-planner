"""Helpers of the sprint and backlog edit tests (M05, #327)."""

from __future__ import annotations

import datetime as dt
import difflib
import json
from pathlib import Path
from typing import Any

import jsonschema

from project_planner.edits.sprints import SprintEditResult, apply_sprint_edit
from project_planner.planfiles import load_folder
from project_planner.planfiles.loader import plan_file_paths

from ..conftest import ANSWER_SCHEMA, CONTRACT, PLANS

TODAY = dt.date(2026, 12, 13)
_DEFS = json.loads(CONTRACT.read_text(encoding="utf-8"))["$defs"]
_REQUEST_DEF = {
    "add_series": "AddSeries",
    "set_series": "SetSeries",
    "remove_series": "RemoveSeries",
    "add_track": "AddTrack",
    "set_track": "SetTrack",
    "remove_track": "RemoveTrack",
    "add_backlog_item": "AddBacklogItem",
    "set_backlog_item": "SetBacklogItem",
    "move_backlog_item": "MoveBacklogItem",
    "delete_backlog_item": "DeleteBacklogItem",
    "place_item": "PlaceItem",
    "unplace_item": "UnplaceItem",
}
_SPRINT_SCHEMA = jsonschema.Draft202012Validator(
    {"oneOf": [{"$ref": f"#/$defs/{n}"} for n in _REQUEST_DEF.values()], "$defs": _DEFS}
)
_OWN = {
    op: jsonschema.Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": _DEFS})
    for op, name in _REQUEST_DEF.items()
}

Texts = dict[str, str | None]


def fixture_texts(name: str) -> Texts:
    """The ``.yaml`` files of a fixture plan folder, by name, as text."""
    root = PLANS / name
    return {
        rel: (root / rel).read_bytes().decode("utf-8").replace("\r\n", "\n")
        for rel in plan_file_paths(root)
        if rel.endswith(".yaml")
    }


def run(texts: Texts, request: dict[str, Any], **kw: Any) -> SprintEditResult:
    """Apply a request; the request must match the contract and the answer too."""
    if kw.pop("schema", True) and request.get("op") in _OWN:
        _OWN[request["op"]].validate(request)
    result = apply_sprint_edit(texts, request, today=kw.pop("today", TODAY), **kw)
    ANSWER_SCHEMA.validate(result.answer)
    return result


def ok(texts: Texts, request: dict[str, Any], **kw: Any) -> SprintEditResult:
    result = run(texts, request, **kw)
    assert result.status == 200, result.answer
    return result


def refused(texts: Texts, request: dict[str, Any], code: str, **kw: Any) -> dict[str, Any]:
    result = run(texts, request, **kw)
    assert result.status == 400, result.answer
    assert result.writes == ()
    assert result.answer["problem"]["code"] == code, result.answer
    return result.answer["problem"]


def conflict(texts: Texts, request: dict[str, Any], **kw: Any) -> dict[str, Any]:
    result = run(texts, request, **kw)
    assert result.status == 409, result.answer
    assert result.writes == ()
    return result.answer["conflict"]


def after(texts: Texts, request: dict[str, Any], **kw: Any) -> Texts:
    """The texts after a request that must succeed."""
    return ok(texts, request, **kw).texts or {}


def folder_of(texts: Texts, where: Path) -> Path:
    """Write the texts into a folder (for the loader and the snapshot builder)."""
    for name, text in texts.items():
        if text is None:
            continue
        path = where / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return where


def problems_of(texts: Texts, where: Path) -> list[str]:
    """What the loader reports about the texts (an edit must leave none that was not there)."""
    plan = load_folder(folder_of(texts, where))
    return [f"{p.code} {p.message}" for p in plan.problems]


def lines(text: str | None) -> list[str]:
    return (text or "").splitlines(keepends=True)


def diff(old: str | None, new: str | None) -> tuple[list[str], list[str]]:
    """``(lines removed, lines added)`` going from ``old`` to ``new``, in order."""
    a, b = lines(old), lines(new)
    removed: list[str] = []
    added: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += a[i1:i2]
            added += b[j1:j2]
    return [x.rstrip("\r\n") for x in removed], [x.rstrip("\r\n") for x in added]
