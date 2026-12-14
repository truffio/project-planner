"""WBS items, sizing and dependencies (M03, #325): the edit operations of the WBS.

Operations (``contract/edit.schema.json``): ``add_item``, ``set_item``, ``move_item``,
``delete_item``, ``set_sizing``, ``clear_sizing``, ``add_dependency``, ``set_dependency`` and
``remove_dependency``. Each is a pure function of the plan files' texts,
:func:`apply_wbs_edit`, registered at import in the registry of :mod:`project_planner.edits.batch`
(so it works in a ``batch``, with ``"@label"``, fingerprints carried through a batch and the
two-step deletion of D65), and reached through :func:`project_planner.edits.apply_change`.

Rules (``docs/format/reference.md``):

* **Lines.** Only the lines of the items concerned change; every other line keeps its bytes
  (line endings, BOM, comments, blank lines). An item written as one flow mapping is written
  again on its line; an item inside a list written on one line, or a list of items written on
  one line, is ``NOT_ALLOWED`` (write it one per line first).
* **Fingerprints** are those of the snapshot (:mod:`project_planner.snapshot._fingerprints`):
  a different one is ``409``. The answer's ``items`` give the new fingerprints.
* **New items** take the new-ID rule of their kind (``T-``, ``G-``, ``M-`` and the nearest
  numbered item of the same kind above); a top-level item goes into ``plan.yaml`` when its
  neighbour is there, else into a new ``wbs/<number>-<name>.yaml`` (New WBS files).
* **Moves** move the item's lines with everything under it; a ``wbs/`` file whose item leaves
  it is removed, an item moved to the top level gets a file as a new one does.
* **Deleting** removes the item, the items under it and the sprint series in it; the engine
  (or this operation, when called directly) removes every reference left and retires the IDs
  (:func:`project_planner.edits.dependents.after_delete`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

from project_planner.edits.batch import PlanFiles, plan_edit_operation, register_operation
from project_planner.edits.plan_settings import PlanEditResult
from project_planner.edits.wbs._index import Index
from project_planner.edits.wbs._ops import OPERATIONS, run

__all__ = ["WBS_OPS", "apply_wbs_edit", "fingerprint_of", "item_fingerprints"]

WBS_OPS = frozenset(OPERATIONS)
"""The operations of this package."""


def apply_wbs_edit(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str = "owner-viewer",
    today: dt.date | None = None,
) -> PlanEditResult:
    """Apply one WBS operation to the plan files' texts.

    Args:
        texts: Every plan file by relative path (``plan.yaml``, ``wbs/20-works.yaml``,
            ``sprints.yaml``, ``backlog.yaml``, ``requirements.yaml``, ``register.yaml``);
            ``None`` for a file that does not exist.
        request: One request of the contract, already checked (``validate_request``) and with
            its ``"@label"`` resolved (the engine does both).
        author: ``assistant``, ``owner-chat`` or ``owner-viewer``: the ``by`` of an origin.
        today: The date written with an origin (default: today).

    Returns:
        ``status`` (200, 400 or 409), ``answer`` and ``writes``: ``(file, new text)`` in the
        order to write them; a text ``None`` removes the file.
    """
    status, answer, changes, order = run(
        texts, request, author=author, today=today or dt.date.today()
    )
    writes = tuple((path, changes[path]) for path in order)
    return PlanEditResult(status, answer, writes)  # type: ignore[arg-type]


def item_fingerprints(texts: Mapping[str, str | None]) -> dict[tuple[str, str], str]:
    """``(kind, id)`` -> fingerprint of every WBS item, series, track, deliverable and backlog
    item, as the operations check them."""
    return dict(Index(texts).fingerprints())  # type: ignore[arg-type]


def fingerprint_of(files: PlanFiles, request: Mapping[str, Any]) -> str | None:
    """The current fingerprint of the item a request names (``id``, else ``successor``)."""
    ref = request.get("id", request.get("successor"))
    if not isinstance(ref, str):
        return None
    ix = Index(files.texts)
    node = ix.node_of(ref)
    return None if node is None else ix.fingerprint(node)


for _name, _function in OPERATIONS.items():
    register_operation(
        plan_edit_operation(_name, apply_wbs_edit, fingerprint_of=fingerprint_of), replace=True
    )
