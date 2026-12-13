"""The edit layer's entry point: :func:`apply`.

``apply(files, request)`` takes the current texts of ``requirements.yaml`` and
``register.yaml`` (:class:`PlanTexts`) and one request of
``contract/edit.schema.json``, and returns an :class:`EditResult`: the HTTP status
and answer body of the contract, the new texts, and the files to write in order.
It reads and writes nothing; see the package docstring for the rules.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._ops import (
    LISTS_WRITTEN,
    OPERATIONS,
    Conflict,
    Outcome,
    Refused,
    Session,
)
from project_planner.edits._records import record_block_lines
from project_planner.edits._text import LineEdits
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits._yaml import Doc, NotReadable, inline, last_line
from project_planner.edits.plan_settings import PLAN_OPS
from project_planner.edits.sprints.schema import SPRINT_OPS  # M05
from project_planner.planfiles.model import REGISTER_FILE, REQUIREMENTS_FILE

__all__ = ["EditResult", "PlanTexts", "apply", "decode", "encode"]


@dataclass(frozen=True, slots=True)
class PlanTexts:
    """What the edit layer needs from a plan folder.

    Attributes:
        requirements: Text of ``requirements.yaml``, or ``None`` when the folder
            has none. Decode the file with :func:`decode` (UTF-8, BOM kept).
        register: Text of ``register.yaml``, or ``None`` when the folder has none.
        legacy: True when the folder still has ``requirements/L*.md`` level files
            (the old layout): every edit is refused with ``LEGACY_LAYOUT``.
        other_ids: Every other ID of the plan folder (WBS items, people...), so a
            new record never takes one of them (IDs are unique across the folder).
            Optional: records and retired IDs are always counted.
    """

    requirements: str | None = None
    register: str | None = None
    legacy: bool = False
    other_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class EditResult:
    """The outcome of one edit.

    Attributes:
        status: HTTP status of the contract: 200 (done, or already done), 400
            (refused), 409 (conflict).
        answer: The answer body: ``EditOk``, ``EditProblemAnswer`` or
            ``EditConflictAnswer`` of ``contract/edit.schema.json``.
        texts: The texts after the edit (the input texts when nothing changes).
        writes: ``(file name, new text)`` of each file to write, in the order to
            write them: for a new requirement ``requirements.yaml`` first, for a
            deleted one ``register.yaml`` first, so a row never names a record
            that is not written yet. Empty when nothing changes.
    """

    status: int
    answer: dict[str, Any]
    texts: PlanTexts
    writes: tuple[tuple[str, str], ...] = ()

    @property
    def ok(self) -> bool:
        """True for a 200 answer."""
        return self.status == 200


def decode(data: bytes) -> str:
    """A plan file's bytes as text for :class:`PlanTexts` (UTF-8; a BOM is kept as U+FEFF).

    Raises:
        UnicodeDecodeError: if the file is not UTF-8.
    """
    return data.decode("utf-8")


def encode(text: str) -> bytes:
    """A text of :attr:`EditResult.writes` as the bytes to write (UTF-8, BOM kept)."""
    return text.encode("utf-8")


def _problem(files: PlanTexts, code: str, message: str) -> EditResult:
    return EditResult(400, {"problem": {"code": code, "message": message}}, files)


def apply(files: PlanTexts, request: Mapping[str, Any]) -> EditResult:
    """Apply one edit request to the texts of a plan's requirements and register.

    Args:
        files: The current texts (read just before, under the service's lock).
        request: One request of ``contract/edit.schema.json`` (``token`` is not
            checked here and may be left out).

    Returns:
        The status, the answer and the new texts. Never raises for a bad request
        or an unreadable file (those are 400 answers); an exception means a bug.
    """
    try:
        op = validate_request(request)
    except InvalidRequest as exc:
        return _problem(files, "INVALID_REQUEST", str(exc))
    if op in PLAN_OPS:
        return _problem(
            files,
            "INVALID_REQUEST",
            f"{op} edits the calendar or the people: apply it with "
            "project_planner.edits.plan_settings.apply_plan_edit",
        )
    if op in SPRINT_OPS:  # M05
        return _problem(
            files,
            "INVALID_REQUEST",
            f"{op} edits sprints or the backlog: apply it with "
            "project_planner.edits.sprints.apply_sprint_edit",
        )
    if files.legacy:
        return _problem(
            files,
            "LEGACY_LAYOUT",
            "The requirements are still in requirements/L*.md files: run planner migrate "
            "before editing them.",
        )
    try:
        session = Session(files.requirements, files.register, files.other_ids)
        session, request = _normalised(session, request, op)
    except NotReadable as exc:
        return _problem(files, "FILE_NOT_READABLE", f"{exc}. Fix the file first.")
    try:
        extra = OPERATIONS[op](session, request)
    except Refused as exc:
        return _problem(files, exc.code, exc.message)
    except Conflict as exc:
        body = {"item": exc.item, "yours": exc.yours, "theirs": exc.theirs}
        return EditResult(409, {"conflict": body}, files)
    if extra is None:
        return EditResult(200, {"ok": True}, files)
    outcome: Outcome = session.finish(extra)
    texts = PlanTexts(outcome.requirements, outcome.register, files.legacy, files.other_ids)
    return EditResult(200, outcome.answer, texts, outcome.writes)


# ----------------------------------------------------------------------------
# Lists written in flow style
# ----------------------------------------------------------------------------


def _normalised(
    session: Session, request: Mapping[str, Any], op: str
) -> tuple[Session, Mapping[str, Any]]:
    """Rewrite non-empty flow-style lists the operation writes into block style.

    Items of a list written as ``rows: [{req: A}, {req: B}]`` share one line, so
    they cannot be changed one line at a time. Such a list (``rows``, ``columns``
    or ``requirements``) is first written one entry per line, every entry in
    canonical style; the request's fingerprints are then carried over to the new
    lines (rows by position, records by ID) when they matched before.
    """
    wanted = LISTS_WRITTEN[op]
    req_text = _block_lists(session.req, [k for k in wanted if k == "requirements"])
    reg_text = _block_lists(session.reg, [k for k in wanted if k in ("rows", "columns")])
    if req_text is None and reg_text is None:
        return session, request
    new = Session(
        req_text if req_text is not None else session.requirements_text,
        reg_text if reg_text is not None else session.register_text,
        session.other_ids,
    )
    # the texts to compare with are still the original ones
    new.requirements_text = session.requirements_text
    new.register_text = session.register_text
    new.rewrote_records = req_text is not None
    new.rewrote_rows = reg_text is not None and _was_flow(session.reg, "rows")
    return new, _carry_fingerprints(session, new, request)


def _was_flow(doc: Doc, key: str) -> bool:
    part = doc.list_part(key)
    return part.is_flow and bool(part.entries)


def _block_lists(doc: Doc, keys: list[str]) -> str | None:
    edits = LineEdits(doc.tf)
    for key in keys:
        part = doc.list_part(key)
        if not (part.is_flow and part.entries):
            continue
        assert part.key_node is not None and part.value is not None
        key_column = int(part.key_node.start_mark.column)
        dash = key_column + 2
        lines = [" " * key_column + doc.slice(part.key_node) + ":"]
        for entry in part.entries:
            if key == "requirements" and isinstance(entry.node, yaml.MappingNode):
                lines += record_block_lines(doc, entry.node, dash, {})
            else:
                lines.append(" " * dash + "- " + inline(doc, entry.node))
        edits.replace(part.key_line, last_line(part.value), lines)
    if edits.empty:
        return None
    return edits.apply()[0].text


def _carry_fingerprints(old: Session, new: Session, request: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(request))

    def carry(ref: Any) -> Any:
        if not isinstance(ref, dict) or "index" not in ref:
            return ref
        row = old.register.at(ref["index"], ref["fingerprint"])
        if row is None:
            return ref
        position = old.register.original.index(row)
        entry = new.register.original[position].entry
        assert entry is not None
        return {"index": position, "fingerprint": entry.fingerprint}

    for key in ("row", "after"):
        if key in out:
            out[key] = carry(out[key])
    if isinstance(out.get("rows"), list):
        out["rows"] = [carry(ref) for ref in out["rows"]]
    if (
        "id" in out
        and "fingerprint" in out
        and out.get("op") in ("set_field", "delete_requirement")
    ):
        before = old.records.by_id.get(out["id"])
        after = new.records.by_id.get(out["id"])
        if (
            before is not None
            and after is not None
            and before.entry.fingerprint == out["fingerprint"]
        ):
            out["fingerprint"] = after.entry.fingerprint
    return out


REQUIREMENTS = REQUIREMENTS_FILE
REGISTER = REGISTER_FILE
