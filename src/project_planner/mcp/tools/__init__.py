"""The MCP tools of the planner, M5 set (M13, #335; ``contract/mcp-tools.md``).

Each tool is a :class:`Tool`: its catalogue entry (name, title, description, input schema and
annotations, word for word as in ``contract/mcp-tools.json``) and the coroutine that answers a
call. The modules of this package hold one family each (:mod:`.read`, :mod:`.wbs`,
:mod:`.sizing`, :mod:`.dependencies`, :mod:`.staffing`, :mod:`.requirements`, :mod:`.register`,
:mod:`.confirm`); :mod:`project_planner.mcp.server` lists them.

Change tools (:func:`run_change`)
---------------------------------
A call is ``{"changes": [...]}``. Each change is checked against the shape the catalogue gives
it (its ``op``, the fields it takes and needs) and turned into one operation of
``contract/edit.schema.json`` by the tool's translator; the operations go to the service as
**one batch** (:meth:`PlanAccess.write`), under the service's one lock, so either all are
saved or none. Values (units, ranges, IDs, loops, origins) are checked by the edit layer, whose
reason in plain words is passed on.

**Author.** ``owner-chat`` when every origin of the call is ``owner`` (and there is at least
one), or for ``confirm_values`` (the owner's word); else ``assistant`` (``contract/events.md``).

**Answers** (``answers`` in the catalogue): ``{ok: true, summary, created?, changed?,
fingerprints?}`` with the summary the ``changed`` event carries; ``refused``,
``needs_confirmation``, ``conflict`` or ``busy`` with nothing saved, each with a ``reason`` in
plain words that the assistant can pass on, and the ``index`` (from 0) of the change concerned.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING, Any, Final

import anyio

from project_planner.queries import PlanView, Refused, view_of
from project_planner.service.changes import describe_write

if TYPE_CHECKING:
    from project_planner.service.assistant import PlanAccess

__all__ = [
    "AUTHOR_ASSISTANT",
    "AUTHOR_OWNER_CHAT",
    "MAX_CHANGES",
    "Answer",
    "Call",
    "ChangeShape",
    "Refusal",
    "Tool",
    "Translate",
    "answer_of",
    "author_of",
    "change_shapes",
    "no_project",
    "refused",
    "run_change",
    "OUTLINE_SECTIONS",
    "outline_snapshot",
    "sow_snapshot",
]

Answer = dict[str, Any]
"""A tool's answer: a JSON object with ``ok``."""

AUTHOR_ASSISTANT = "assistant"
AUTHOR_OWNER_CHAT = "owner-chat"

MAX_CHANGES = 500
"""At most this many changes in one call (``maxItems`` of every change tool)."""

_NO_PROJECT_REASON = (
    "No plan is open in the planner. Open or create one first (plans, or File › Open in the "
    "viewer)."
)


def refused(
    code: str, reason: str, *, index: int | None = None, items: Sequence[str] = ()
) -> Answer:
    """``{ok: false, refused: {index?, code, reason, items?}}``: nothing was saved."""
    body: dict[str, Any] = {}
    if index is not None:
        body["index"] = index
    body["code"] = code
    body["reason"] = reason
    if items:
        body["items"] = list(items)
    return {"ok": False, "refused": body}


def no_project() -> Answer:
    """The answer of any tool when no plan is open."""
    return refused("NO_PROJECT", _NO_PROJECT_REASON)


class Refusal(Exception):
    """A change the tool refuses before anything is sent to the planner (nothing saved)."""

    def __init__(
        self, code: str, reason: str, *, index: int | None = None, items: Sequence[str] = ()
    ) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.index = index
        self.items = tuple(items)

    def answer(self) -> Answer:
        return refused(self.code, self.reason, index=self.index, items=self.items)


@dataclass(frozen=True)
class Tool:
    """One MCP tool: its catalogue entry and the coroutine that answers a call."""

    definition: Mapping[str, Any]
    call: Callable[[PlanAccess, Mapping[str, Any]], Awaitable[Answer]]

    @property
    def name(self) -> str:
        return str(self.definition["name"])


# ============================================================================ change shapes


@dataclass(frozen=True)
class ChangeShape:
    """The fields one kind of change takes (``allowed``) and needs (``required``)."""

    allowed: frozenset[str]
    required: frozenset[str]


def change_shapes(definition: Mapping[str, Any]) -> dict[str | None, ChangeShape]:
    """The change kinds of a change tool, by ``op`` (``None``: changes without ``op``).

    Read from the catalogue entry's input schema: each alternative of ``changes.items``; two
    alternatives of one op (``set_sizing`` with effort or with duration) are merged: the fields
    of either are allowed, the fields both need are required.
    """
    items = definition["inputSchema"]["properties"]["changes"]["items"]
    shapes: dict[str | None, ChangeShape] = {}
    for alt in items.get("anyOf", [items]):
        props = alt.get("properties", {})
        op = props.get("op", {}).get("const")
        allowed = frozenset(props)
        required = frozenset(alt.get("required", ()))
        known = shapes.get(op)
        if known is not None:
            allowed, required = allowed | known.allowed, required & known.required
        shapes[op] = ChangeShape(allowed, required)
    return shapes


_NOTHING = "Nothing was saved."


def _names(keys: Sequence[str] | frozenset[str]) -> str:
    return ", ".join(sorted(keys))


def _check_change(
    tool: str, shapes: Mapping[str | None, ChangeShape], index: int, change: Any
) -> None:
    """The change has the shape of one of the tool's changes, else a :class:`Refusal`."""
    if not isinstance(change, Mapping):
        raise Refusal(
            "INVALID_REQUEST",
            f"Change {index} is not an object: each change is an object. {_NOTHING}",
            index=index,
        )
    if None in shapes:
        op: Any = None
        what = f"Change {index}"
    else:
        op = change.get("op")
        if op not in shapes:
            ops = ", ".join(str(o) for o in shapes)
            given = f"op {op!r}" if op is not None else "no op"
            raise Refusal(
                "INVALID_REQUEST",
                f"Change {index} has {given}: {tool} takes the ops {ops}. {_NOTHING}",
                index=index,
            )
        what = f"Change {index} ({op})"
    shape = shapes[op]
    unknown = [k for k in change if k not in shape.allowed]
    if unknown:
        fields = _names(shape.allowed - {"op"})
        raise Refusal(
            "INVALID_REQUEST",
            f"{what} does not take {_names(unknown)}; its fields are {fields}. {_NOTHING}",
            index=index,
        )
    missing = [k for k in shape.required if k not in change]
    if missing:
        raise Refusal("INVALID_REQUEST", f"{what} needs {_names(missing)}. {_NOTHING}", index=index)


# ============================================================================ one call


#: Operations that add, move or delete register rows: after one of them in a call, a row's
#: index may name another row than get_register showed.
ROW_ORDER_OPS = frozenset(
    {"add_row", "add_requirement", "move_rows", "delete_rows", "delete_requirement"}
)


@dataclass
class Call:
    """One call of a change tool while its batch is built.

    Attributes:
        snapshot: The snapshot shown when the call started (every write before it is built).
        view: Its index (:func:`project_planner.queries.view_of`).
        changes: The changes as the assistant sent them.
        ops: The edit operations built so far, one per change.
        synthetic: Labels the tool gave to changes itself (left out of the answer).
        end_label: The label of the last row added at the end of the register in this call.
    """

    snapshot: Mapping[str, Any]
    view: PlanView
    changes: list[Mapping[str, Any]]
    ops: list[dict[str, Any]] = field(default_factory=list)
    synthetic: set[str] = field(default_factory=set)
    end_label: str | None = None

    @cached_property
    def user_labels(self) -> frozenset[str]:
        return frozenset(c["label"] for c in self.changes if isinstance(c.get("label"), str))

    def rows_reordered(self) -> bool:
        """Whether an earlier change of the call adds, moves or deletes register rows."""
        return any(op.get("op") in ROW_ORDER_OPS for op in self.ops)

    def new_label(self, stem: str) -> str:
        """A label no change of the call uses, kept out of the answer."""
        label = stem
        while label in self.user_labels or label in self.synthetic:
            label = "_" + label
        self.synthetic.add(label)
        return label


Translate = Callable[[Call, int, Mapping[str, Any]], dict[str, Any]]
"""Turns change ``index`` of a call into one edit operation (or raises :class:`Refusal`)."""


OUTLINE_SECTIONS: Final[dict[str, str]] = {
    "requirements": "register",
    "sow": "sow_register",
    "standards": "std_register",
}
"""The snapshot section of each outline of register.yaml (#359, #363)."""


def outline_snapshot(outline: str) -> Callable[[Mapping[str, Any]], Mapping[str, Any]]:
    """A function giving the snapshot with this outline's section in place of the register, so a
    tool reads and names its rows as it does those of the register."""
    section = OUTLINE_SECTIONS[outline]

    def of(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
        out = dict(snapshot)
        out["register"] = snapshot.get(section) or {"columns": [], "rows": []}
        return out

    return of


def sow_snapshot(snapshot: Mapping[str, Any]) -> Mapping[str, Any]:
    """The snapshot with the statement-of-work outline (#359) in place of the register."""
    return outline_snapshot("sow")(snapshot)


def copy_change(call: Call, index: int, change: Mapping[str, Any]) -> dict[str, Any]:
    """A change whose fields are those of its edit operation."""
    return dict(change)


def author_of(changes: Sequence[Mapping[str, Any]]) -> str:
    """``owner-chat`` when every origin given is ``owner`` (at least one), else ``assistant``."""
    kinds = [c["origin"].get("kind") for c in changes if isinstance(c.get("origin"), Mapping)]
    if kinds and all(kind == "owner" for kind in kinds):
        return AUTHOR_OWNER_CHAT
    return AUTHOR_ASSISTANT


async def run_change(
    access: PlanAccess,
    arguments: Mapping[str, Any],
    definition: Mapping[str, Any],
    translate: Translate,
    *,
    request_of: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    author: str | None = None,
    options: tuple[str, ...] = (),
    snapshot_of: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
) -> Answer:
    """Check, translate and write the changes of one call as one batch; the tool's answer.

    ``request_of`` builds the edit request from the operations (default: a ``batch``);
    ``author`` overrides :func:`author_of`. ``options`` are the arguments the tool takes besides
    ``changes`` (checked by the tool itself); ``snapshot_of`` gives the snapshot the changes are
    read against (the statement-of-work outline as the register, #359).
    """
    tool = str(definition["name"])
    shapes = _SHAPES.get(tool)
    if shapes is None:
        shapes = _SHAPES[tool] = change_shapes(definition)
    try:
        changes = _changes_of(tool, arguments, options)
        for index, change in enumerate(changes):
            _check_change(tool, shapes, index, change)
    except Refusal as refusal:
        return refusal.answer()
    snapshot = await access.fresh_snapshot()
    if snapshot is None:
        return no_project()
    if snapshot_of is not None:
        snapshot = snapshot_of(snapshot)
    try:
        view = await anyio.to_thread.run_sync(view_of, snapshot)
    except Refused as exc:
        return exc.answer()
    call = Call(snapshot, view, changes)
    try:
        for index, change in enumerate(changes):
            call.ops.append(translate(call, index, change))
    except Refusal as refusal:
        return refusal.answer()
    request = (request_of or _batch)(call.ops)
    outcome = await access.write(request, author=author or author_of(changes))
    return answer_of(outcome.status, outcome.answer, request, call)


_SHAPES: dict[str, dict[str | None, ChangeShape]] = {}


def _batch(ops: list[dict[str, Any]]) -> dict[str, Any]:
    return {"op": "batch", "ops": ops}


def _changes_of(
    tool: str, arguments: Mapping[str, Any], options: tuple[str, ...] = ()
) -> list[Mapping[str, Any]]:
    unknown = [k for k in arguments if k != "changes" and k not in options]
    if unknown:
        raise Refusal(
            "INVALID_REQUEST", f"{tool} takes only changes, not {_names(unknown)}. {_NOTHING}"
        )
    changes = arguments.get("changes")
    if not isinstance(changes, list) or not changes:
        raise Refusal(
            "INVALID_REQUEST",
            f"{tool} needs changes: a list of one to {MAX_CHANGES} changes. Nothing was saved.",
        )
    if len(changes) > MAX_CHANGES:
        raise Refusal(
            "INVALID_REQUEST",
            f"{len(changes)} changes are too many for one call (at most {MAX_CHANGES}): send "
            "them in several calls. Nothing was saved.",
        )
    return changes


# ============================================================================ answers

_CHANGE_PREFIX = re.compile(r"^Change \d+ of \d+ \([^)]*\): ")
_REQUEST_PREFIX = re.compile(r"\brequest(?:\.|: )")


def plain(message: str) -> str:
    """The edit layer's message without the batch's ``Change k of n (op):`` prefix (the
    answer gives the index) and without its ``request.`` paths."""
    text = _CHANGE_PREFIX.sub("", message.strip())
    text = _REQUEST_PREFIX.sub("", text)
    if "nothing was" not in text.lower():
        text = text.rstrip()
        if text and text[-1] not in ".!?":
            text += "."
        text = f"{text} {_NOTHING}"
    return text


def _ok(body: Mapping[str, Any], request: Mapping[str, Any], call: Call) -> Answer:
    items = [i for i in body.get("items", ()) if isinstance(i, Mapping)]
    _, summary = describe_write(request, body, call.snapshot)
    answer: Answer = {"ok": True, "summary": summary or "Nothing needed changing."}
    created = []
    for entry in body.get("created", ()):
        made = {k: v for k, v in entry.items() if k in ("index", "label", "id")}
        if made.get("label") in call.synthetic:
            del made["label"]
        created.append(made)
    if created:
        answer["created"] = created
    if items:
        answer["changed"] = [
            {"id": str(i["id"]), "kind": str(i["kind"]), "change": str(i["change"])} for i in items
        ]
    fingerprints = {
        str(i["id"]): str(i["fingerprint"])
        for i in items
        if i.get("fingerprint") and i.get("kind") != "register_row"
    }
    for record in body.get("requirements", ()):
        fingerprints[str(record["id"])] = str(record["fingerprint"])
    if fingerprints:
        answer["fingerprints"] = fingerprints
    return answer


#: The edit layer's ``ConflictItemKind`` as the answers name kinds (``ItemChanged.kind``).
_KINDS = {"row": "register_row"}


def _what(call: Call, kind: str, item: Mapping[str, Any]) -> tuple[str, str]:
    """``(id, words)`` naming the item of a conflict."""
    item_id = item.get("id")
    if kind == "register_row" or (item_id is None and item.get("index") is not None):
        index = item.get("index")
        return f"row {index}", f"Row {index} of the register"
    if kind == "column":
        return str(item_id), f"The column {item_id}"
    if item_id is None:
        return kind, f"The {kind}"
    name = call.view.name_of(str(item_id))
    words = f"{name} ({item_id})" if name != item_id else str(item_id)
    return str(item_id), words


def _conflict(body: Mapping[str, Any], call: Call) -> Answer:
    conflict = body["conflict"]
    item = conflict.get("item") or {}
    index = int(conflict.get("index") or 0)
    kind = str(item.get("kind") or "item")
    kind = _KINDS.get(kind, kind)
    item_id, words = _what(call, kind, item)
    reread = "get_register" if kind in ("register_row", "column") else "get_item"
    out: dict[str, Any] = {
        "index": index,
        "item": {"id": item_id, "kind": kind},
        "reason": (
            f"{words} was changed by someone else (the owner in the viewer, or another program) "
            f"after you read it, so nothing was saved. Read it again with {reread}, tell the "
            "owner what changed and check with them before sending the change again."
        ),
    }
    for key in ("yours", "theirs"):
        if conflict.get(key) is not None:
            out[key] = conflict[key]
    return {"ok": False, "conflict": out}


def _needs_confirmation(problem: Mapping[str, Any], call: Call) -> Answer:
    index = int(problem.get("index") or 0)
    item = problem.get("item") or {}
    item_id = str(item.get("id") or (problem.get("items") or ["?"])[0])
    reason = plain(str(problem.get("message", "")))
    if len(call.changes) > 1:
        reason += (
            f' The change to repeat with "confirmed": true is change {index} of this call '
            "(counted from 0); send the whole call again."
        )
    dependents = [
        {"id": str(d["id"]), "name": str(d.get("name") or d["id"]), "how": str(d.get("how", ""))}
        for d in problem.get("dependents", ())
    ]
    return {
        "ok": False,
        "needs_confirmation": {
            "index": index,
            "item": {"id": item_id, "name": str(item.get("name") or item_id)},
            "reason": reason,
            "dependents": dependents,
        },
    }


def _busy(body: Mapping[str, Any]) -> Answer:
    retry = int(body.get("retry") or 1)
    file = body.get("file")
    what = f"The plan file {file}" if file else "A plan file"
    out: dict[str, Any] = {
        "retry": retry,
        "reason": (
            f"{what} is locked by another program (an editor or a sync tool), so nothing was "
            f"saved. Send the same call again in {retry} second{'s' if retry != 1 else ''}."
        ),
    }
    if file:
        out["file"] = str(file)
    return {"ok": False, "busy": out}


def answer_of(
    status: int, body: Mapping[str, Any], request: Mapping[str, Any], call: Call
) -> Answer:
    """The tool's answer to the service's answer (``POST /api/edit`` statuses)."""
    if status == 200:
        return _ok(body, request, call)
    if status == 503:
        return _busy(body)
    if "conflict" in body:
        return _conflict(body, call)
    problem = body.get("problem") or {}
    code = str(problem.get("code") or "INVALID_REQUEST")
    if code == "NO_PROJECT":
        return no_project()
    if code == "NEEDS_CONFIRMATION":
        return _needs_confirmation(problem, call)
    index = problem.get("index")
    return refused(
        code,
        plain(str(problem.get("message") or "The planner refused the change.")),
        index=int(index) if isinstance(index, int) else None,
        items=[str(i) for i in problem.get("items", ())],
    )
