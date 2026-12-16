"""Edits of sprint series, tracks, the backlog and placements (``sprints.yaml``, ``backlog.yaml``).

:func:`apply_sprint_edit` takes the texts of the plan files and one request of
``contract/edit.schema.json`` whose ``op`` is in :data:`SPRINT_OPS`, and returns the status, the
answer and the files to write. Like :func:`project_planner.edits.plan_settings.apply_plan_edit` it
reads and writes nothing; the service reads the files, calls it under its lock and writes
:attr:`SprintEditResult.writes`.

Operations (M5 task M05, #327)
------------------------------
``add_series``, ``set_series``, ``remove_series``, ``add_track``, ``set_track``, ``remove_track``,
``add_backlog_item``, ``set_backlog_item``, ``move_backlog_item``, ``delete_backlog_item``,
``place_item``, ``unplace_item``.

Rules
-----
* **Only the lines concerned change** (comments, other items, spacing, line endings, BOM and the
  last line break stay as they were): a key's lines are replaced, inserted in the order of the
  format reference, or deleted; an entry written on one line is written again on one line.
* **Texts to give**: every plan file the folder has (``plan.yaml``, ``wbs/*.yaml``,
  ``backlog.yaml``, ``sprints.yaml``, and ``requirements.yaml`` / ``register.yaml`` for their IDs),
  by name; ``None`` for a file that does not exist (``sprints.yaml`` and ``backlog.yaml`` are
  created when an edit needs them). ``used_ids`` adds IDs the texts do not show.
* **Fingerprints** (:func:`fingerprints`) are those of the entry without its children's entries.
  A request whose fingerprint differs is a conflict (409); an absent one is not checked. For
  ``place_item`` and ``unplace_item`` it is the sprint series' fingerprint.
* **Origins**: an add writes the origin as the entry ``item`` of the new item's ``provenance``;
  a set writes it as the entry of the key set, and a value set (or removed) without an origin
  loses its entry. ``by`` is ``owner`` for kind ``owner`` and for ``author="owner-viewer"``,
  else ``assistant``.
* **Two-step deletion** (D65): ``remove_series``, ``remove_track`` and ``delete_backlog_item``
  of something others use are ``NEEDS_CONFIRMATION`` (with ``dependents``) unless
  ``confirmed: true``; with it, the references go too (dependencies on the series in ``after``
  lists of any file, ``track`` keys, placements) and the IDs go to ``retired_ids`` of ``plan.yaml``.
  The lookup is M07's ``edits.dependents.DEPENDENTS`` (the one the batch engine uses).
* **Over capacity is allowed**: ``place_item`` never refuses a full sprint; the snapshot flags it.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from project_planner.edits._provenance import OriginError
from project_planner.edits._yaml import NotReadable
from project_planner.edits.sprints._model import Model, fingerprints
from project_planner.edits.sprints._values import ValueProblem
from project_planner.edits.sprints._write import Session, Unwritable
from project_planner.edits.sprints.ops import HANDLERS, Conflict, Ctx, Refused
from project_planner.edits.sprints.schema import SPRINT_OPERATIONS, SPRINT_OPS
from project_planner.planfiles.model import BACKLOG_FILE, PLAN_FILE, SPRINTS_FILE

__all__ = [
    "SPRINT_OPERATIONS",
    "SPRINT_OPS",
    "SprintEditResult",
    "apply_sprint_edit",
    "fingerprint_of",
    "fingerprints",
    "register",
]


@dataclass(frozen=True)
class SprintEditResult:
    """Status and ``EditAnswer`` body, the files to write, and every text after the edit.

    ``writes`` is ``(file, new text)`` in write order (empty unless 200 and something changed);
    ``texts`` is the input with the writes applied (a batch applies the next operation on it).
    """

    status: int
    answer: dict[str, Any]
    writes: tuple[tuple[str, str], ...] = ()
    texts: Mapping[str, str | None] | None = None


def _problem(code: str, message: str, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    body.update({k: v for k, v in extra.items() if v is not None})
    return {"problem": body}


def apply_sprint_edit(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str = "owner-viewer",
    today: dt.date | None = None,
    used_ids: frozenset[str] = frozenset(),
    max_percent: Decimal = Decimal(100),
) -> SprintEditResult:
    """Apply one sprint or backlog edit (``request`` is checked against the schema here).

    Args:
        texts: The plan files by name (see the module docstring).
        request: The request; ``op`` is one of :data:`SPRINT_OPS`; ``token`` is not checked.
        author: ``owner-viewer``, ``owner-chat`` or ``assistant``: decides ``by`` of an origin.
        today: The date written in provenance entries (default: today).
        used_ids: IDs that must not be given to a new item, besides those in ``texts``.
        max_percent: The highest percent of a track member (100 unless the plan raises it).
    """
    # imported here: edits._validate registers this package's requests and imports it first
    from project_planner.edits._validate import InvalidRequest, validate_request

    unchanged = dict(texts)
    try:
        op = validate_request(request)
    except InvalidRequest as exc:
        return SprintEditResult(400, _problem("INVALID_REQUEST", str(exc)), (), unchanged)
    if op not in SPRINT_OPS:
        return SprintEditResult(
            400,
            _problem("INVALID_REQUEST", f"{op} is not a sprint or backlog operation"),
            (),
            unchanged,
        )
    if texts.get(PLAN_FILE) is None:
        return SprintEditResult(
            400,
            _problem("FILE_NOT_READABLE", "plan.yaml cannot be read. Fix the file first."),
            (),
            unchanged,
        )
    model = Model(texts)
    try:
        model.require_readable(PLAN_FILE, SPRINTS_FILE, BACKLOG_FILE)
    except NotReadable as exc:
        return SprintEditResult(
            400, _problem("FILE_NOT_READABLE", f"{exc}. Fix the file first."), (), unchanged
        )
    when = today or dt.date.today()
    session = Session(model, by=author, today=when)
    ctx = Ctx(model, session, request, author, when, frozenset(used_ids), max_percent)
    try:
        HANDLERS[op](ctx)
        changed = session.flush()
    except Refused as exc:
        return SprintEditResult(
            400,
            _problem(
                exc.code,
                exc.message,
                items=exc.items or None,
                dependents=exc.dependents,
                item=exc.item,
            ),
            (),
            unchanged,
        )
    except Conflict as exc:
        return SprintEditResult(409, {"conflict": exc.body}, (), unchanged)
    except ValueProblem as exc:
        return SprintEditResult(400, _problem("INVALID_VALUE", str(exc)), (), unchanged)
    except OriginError as exc:
        return SprintEditResult(400, _problem("INVALID_REQUEST", str(exc)), (), unchanged)
    except Unwritable as exc:
        return SprintEditResult(400, _problem("NOT_ALLOWED", str(exc)), (), unchanged)
    order = [name for name in texts if name in changed] + sorted(
        n for n in changed if n not in texts
    )
    writes = tuple((name, changed[name]) for name in order)
    new_texts: dict[str, str | None] = {**unchanged, **changed}
    return SprintEditResult(200, _ok(ctx, new_texts), writes, new_texts)


def _ok(ctx: Ctx, new_texts: Mapping[str, str | None]) -> dict[str, Any]:
    before = fingerprints(ctx.model.texts)
    after = fingerprints(new_texts)
    after_model = Model(new_texts)
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, item_id: str, change: str) -> None:
        if (kind, item_id) in seen:
            return
        seen.add((kind, item_id))
        entry: dict[str, Any] = {"kind": kind, "id": item_id, "change": change}
        fingerprint = after.get(item_id)
        if change != "deleted" and fingerprint is not None:
            entry["fingerprint"] = fingerprint
        items.append(entry)

    for kind, item_id, change in ctx.written:
        add(kind, item_id, change)
    for kind, item_id in ctx.maybe:
        if after.get(item_id) != before.get(item_id) and item_id in after_model.by_id:
            add(kind, item_id, "changed")
    answer: dict[str, Any] = {"ok": True}
    if ctx.created:
        answer["created_id"] = ctx.created[0]
        entry = {"index": 0, "id": ctx.created[0]}
        label = ctx.request.get("label")
        if label:
            entry["label"] = label
        answer["created"] = [entry]
    if items:
        answer["items"] = items
    return answer


# ----------------------------------------------------------------------------- the registry


def fingerprint_of(files: Any, request: Mapping[str, Any]) -> str | None:
    """The current fingerprint of the item a request is checked against (``None``: none).

    The item the request names (``id``), the series of ``add_track``, the series that holds the
    sprint of ``place_item`` or the item of ``unplace_item``. A batch uses it to carry a
    fingerprint read before the batch through the operations before.
    """
    model = Model(files.texts)
    op = request.get("op")
    ref: str | None = None
    if op == "add_track":
        ref = request.get("series")
    elif op == "place_item":
        owner = model.sprint_owner(str(request.get("sprint")))
        ref = None if owner is None else model.series_of(owner[0]).id
    elif op == "unplace_item":
        for series in model.series:
            if any(request.get("item") in held for held in model.placements(series).values()):
                ref = series.id
                break
    else:
        ref = request.get("id")
    item = model.by_id.get(ref) if isinstance(ref, str) else None
    return None if item is None or item.frozen else item.fingerprint


def register() -> None:
    """Register the operations in the registry of ``edits.batch`` (done once, on import)."""
    from project_planner.edits.batch import plan_edit_operation, register_operation

    for name in sorted(SPRINT_OPS):
        register_operation(
            plan_edit_operation(name, apply_sprint_edit, fingerprint_of=fingerprint_of),
            replace=True,
        )
