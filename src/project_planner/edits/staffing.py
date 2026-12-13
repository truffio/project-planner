"""Staffing: people on tasks and staffing needs (feature #247).

:func:`apply_staffing_edit` takes the texts of the plan files and one request of
``contract/edit.schema.json`` whose ``op`` is in :data:`STAFFING_OPS` (``set_assignment``,
``remove_assignment``, ``set_need``, ``remove_need``) and returns the answer and the files to
write, in the style of :func:`project_planner.edits.plan_settings.apply_plan_edit`. It reads
and writes nothing.

Rules
-----
* **Only the task's list changes.** An assignment is an entry of the task's ``people`` list,
  a need an entry of its ``needs`` list (reference §5). In a list written one entry per line,
  only the entry concerned is written, added (after the last entry) or removed; the other
  entries, comments and every other line of every file stay as they were. A list written on
  one line (``people: [P-DAN]``) is rewritten as a whole: on one line again when all its
  entries are plain IDs, else one entry per line. A list that loses its last entry loses its
  key (the default is no one). A new list goes after the key that precedes it in the order
  ``id``, ``name``, ``type``, ``objective``, ``description``, ``duration``, ``effort``,
  ``people``, ``needs``, ``after``, ``structure``, ``provenance``.
* **Entries written** are one flow mapping: ``{person: P-ANA, percent: 50}`` (a person already
  on the task keeps their place and the keys the edit does not set), ``{role: Electrician,
  count: 2, percent: 80}`` with ``count`` and ``percent`` only when given (absent: 1 and 100).
  The percent is written as given (``"50"``, ``33.5``).
* **Origins** (D59, D67): the entry's own ``provenance`` becomes the origin
  (:func:`project_planner.edits._provenance.provenance_entry`, ``by`` from the author), or is
  removed when none is given: it described the old value. ``confirmed`` is never written here.
  The item's ``provenance.people``/``provenance.needs`` (a record for the whole list) is left
  as it is.
* **Checks** (as the loader checks, so nothing is written that it would leave out): the task
  must exist (``NOT_FOUND``; ``409`` when a fingerprint was given), be a task (a group,
  milestone or other item is ``NOT_ALLOWED``), and for ``set_assignment`` the person must be a
  person of the plan (``NOT_FOUND``: add them first). A percent must be a number > 0 and at most
  the maximum (100 unless the engine's ``max_assignment_percent`` is raised, D4):
  ``INVALID_VALUE``. A role is text on one line.
* **Removing** a person who is not on the task, or a need that is not there, answers 200 with
  nothing written. ``confirmed`` is accepted and changes nothing: nothing depends on an
  assignment or a need (D65).
* **Fingerprint** (optional): the task's, as reference.md "Fingerprints" defines it
  (:attr:`project_planner.edits.confirm.PlanItem.fingerprint`). A different one is ``409`` and
  nothing is written.
* A task written on one line (``- {id: T-X, ...}``) is ``NOT_ALLOWED``: write it one key per
  line to change its people here.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

import yaml

from project_planner.edits._provenance import by_for, flow_text, provenance_entry
from project_planner.edits._text import LineEdits
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits._yaml import (
    Doc,
    flow_mapping,
    get,
    inline,
    is_null,
    last_line,
    pairs,
    scalar,
    text_value,
)
from project_planner.edits.confirm import (
    Conflict,
    PlanFiles,
    PlanItem,
    Refused,
    _key_stop,
    _seq_entries,
)
from project_planner.edits.plan_settings import PlanEditResult
from project_planner.engine.config import MAX_ASSIGNMENT_PERCENT

__all__ = [
    "STAFFING_OPERATIONS",
    "STAFFING_OPS",
    "TASK_KEYS",
    "apply_staffing_edit",
    "percent_text",
]

STAFFING_OPS = frozenset({"set_assignment", "remove_assignment", "set_need", "remove_need"})
"""The operations of this module (``ChangeOp`` in ``contract/edit.schema.json``)."""

TASK_KEYS = (
    "id",
    "name",
    "type",
    "objective",
    "description",
    "duration",
    "effort",
    "people",
    "needs",
    "after",
    "structure",
    "provenance",
)
"""The order a new ``people`` or ``needs`` key is placed by (the order of reference §5)."""

_PERCENT = re.compile(r"(0|[1-9][0-9]*)(\.[0-9]+)?")
_LINE_BREAKS = ("\r", "\n", "\x85", " ", " ")


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


# ----------------------------------------------------------------------------- values


def percent_text(value: Any, maximum: Decimal = MAX_ASSIGNMENT_PERCENT) -> str:
    """A percent of a request as the text to write, after the loader's check (D4).

    A number is written as given (``50``, ``33.5``); text must be a plain decimal number
    (``"50"``, ``"12.5"``: no sign, unit or exponent). Raises :class:`Refused`
    (``INVALID_VALUE``) for anything else, for 0 or less, and above ``maximum``.
    """
    if isinstance(value, bool):
        text = None
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        rendered = repr(value)
        text = rendered if _PERCENT.fullmatch(rendered) else None
        if text is None and value == value and value not in (float("inf"), float("-inf")):
            text = format(Decimal(rendered), "f")
            text = text if _PERCENT.fullmatch(text) else None
    elif isinstance(value, str):
        text = value.strip() if _PERCENT.fullmatch(value.strip()) else None
    else:
        text = None
    shown = value if isinstance(value, str) else repr(value)
    if text is None:
        raise Refused(
            "INVALID_VALUE",
            f"A percent is a number, such as 50 or 33.5 (50 means 50%); {shown!r} is not.",
        )
    try:
        number = Decimal(text)
    except InvalidOperation:  # pragma: no cover - the pattern only lets numbers through
        raise Refused("INVALID_VALUE", f"{shown!r} is not a number.") from None
    top = format(maximum.normalize(), "f")
    if number <= 0 or number > maximum:
        raise Refused(
            "INVALID_VALUE",
            f"A percent must be more than 0 and at most {top} (D4); {text} is not. "
            f"{'Leave the person off the task instead.' if number <= 0 else ''}".rstrip(),
        )
    return text


def _role(value: str) -> str:
    text = value.strip()
    if not text:
        raise Refused("INVALID_VALUE", "A need needs a role, such as Electrician.")
    if any(b in text for b in _LINE_BREAKS):
        raise Refused("INVALID_VALUE", "A role is one line of text.")
    return text


def _need_text(role: str, count: Any, percent: Any) -> str:
    text = role if count in (None, 1, "1") else f"{role} × {count}"
    if percent not in (None, 100, "100"):
        text += f" at {percent}%"
    return text


# ----------------------------------------------------------------------------- locating


def _task(files: PlanFiles, request: Mapping[str, Any], what: str, yours: str | None) -> PlanItem:
    task_id = str(request["task"])
    item = files.find(task_id)
    if item is None:
        if "fingerprint" in request:
            raise Conflict("task", task_id, yours, None)
        raise files.missing(task_id)
    if "fingerprint" in request and request["fingerprint"] != item.fingerprint:
        kind = item.kind if item.kind in ("group", "task", "milestone") else "task"
        raise Conflict(kind, task_id, yours, _theirs(item, request))
    if item.kind != "task":
        article = "an" if item.kind[0] in "aeiou" else "a"
        kind = item.kind.replace("_", " ")
        raise Refused(
            "NOT_ALLOWED",
            f"{item.label} is {article} {kind}: only tasks take {what}.",
            items=[task_id],
        )
    if item.node.flow_style:
        raise Refused(
            "NOT_ALLOWED",
            f"{item.label} is written on one line ({{...}}) in {item.file}; write it one key "
            f"per line to change its {what} here.",
            items=[task_id],
        )
    return item


def _entries(item: PlanItem, list_name: str) -> list[yaml.Node]:
    seq = get(item.node, list_name)
    return list(seq.value) if isinstance(seq, yaml.SequenceNode) else []


def _person_of(node: yaml.Node) -> str | None:
    if isinstance(node, yaml.ScalarNode):
        return text_value(node)
    if isinstance(node, yaml.MappingNode):
        return text_value(get(node, "person"))
    return None


def _role_of(node: yaml.Node) -> str | None:
    return text_value(get(node, "role")) if isinstance(node, yaml.MappingNode) else None


def _find(item: PlanItem, list_name: str, wanted: str) -> int | None:
    match = _person_of if list_name == "people" else _role_of
    for i, node in enumerate(_entries(item, list_name)):
        if match(node) == wanted:
            return i
    return None


def _percent_of(node: yaml.Node) -> str:
    if isinstance(node, yaml.MappingNode):
        return text_value(get(node, "percent")) or "100"
    return "100"


def _theirs(item: PlanItem, request: Mapping[str, Any]) -> str | None:
    """The current value the request would change (a conflict's ``theirs``)."""
    if "person" in request:
        index = _find(item, "people", str(request["person"]))
        return None if index is None else _percent_of(_entries(item, "people")[index])
    index = _find(item, "needs", str(request["role"]).strip())
    if index is None:
        return None
    node = _entries(item, "needs")[index]
    return _need_text(
        _role_of(node) or "",
        text_value(get(node, "count")),
        text_value(get(node, "percent")),
    )


# ----------------------------------------------------------------------------- writing


def _content_end(doc: Doc, first: int, last: int) -> int:
    while last > first and (doc.tf.is_blank(last) or doc.tf.is_comment(last)):
        last -= 1
    return last


def _key_spans(item: PlanItem) -> dict[str, tuple[int, int]]:
    """Lines of each key of the task's (block) mapping."""
    doc, keys = item.doc, list(pairs(item.node))
    out: dict[str, tuple[int, int]] = {}
    for i, (name, key_node, value) in enumerate(keys):
        first = _line(key_node)
        nxt = _line(keys[i + 1][1]) - 1 if i + 1 < len(keys) else item.last
        end = min(last_line(value), nxt, item.last)
        out[name] = (first, _content_end(doc, first, max(first, end)))
    return out


def _column(item: PlanItem) -> int:
    return next((int(k.start_mark.column) for _, k, _ in pairs(item.node)), 0)


def _list_lines(list_name: str, texts: list[str], column: int, flow: bool) -> list[str]:
    pad = " " * column
    if flow:
        return [f"{pad}{list_name}: [{', '.join(texts)}]"]
    return [f"{pad}{list_name}:", *[f"{pad}  - {text}" for text in texts]]


def _is_bare(text: str) -> bool:
    return not text.startswith("{")


def _write_list(
    item: PlanItem, list_name: str, index: int | None, new_entry: str | None
) -> LineEdits | None:
    """Replace (``index`` given), append (``index`` None) or remove (``new_entry`` None) one
    entry of the task's list; ``None`` when nothing changes."""
    doc, node = item.doc, item.node
    edits = LineEdits(doc.tf)
    spans = _key_spans(item)
    column = _column(item)
    found = next(((k, v) for name, k, v in pairs(node) if name == list_name), None)
    seq = found[1] if found is not None else None
    if found is not None and spans[list_name][0] == item.first and item.first != 1:
        raise Refused(  # pragma: no cover - the id comes first on a task's line
            "NOT_ALLOWED",
            f"{list_name} is the first key of {item.label}; write id first to change it here.",
            items=[item.id],
        )
    if seq is not None and not is_null(seq) and not isinstance(seq, yaml.SequenceNode):
        raise Refused(
            "NOT_ALLOWED",
            f"The {list_name} of {item.label} is not a list; fix {item.file} first.",
            items=[item.id],
        )
    entries = list(seq.value) if isinstance(seq, yaml.SequenceNode) else []
    if not entries:
        if new_entry is None:
            return None
        lines = _list_lines(list_name, [new_entry], column, flow=False)
        if found is None:
            rank = TASK_KEYS.index(list_name)
            before = [s for k, s in spans.items() if k in TASK_KEYS[:rank]]
            anchor = max(before, key=lambda s: s[1])[1] if before else item.first
            edits.insert_after(anchor, lines)
        else:
            edits.replace(*spans[list_name], lines)
        return edits
    assert isinstance(seq, yaml.SequenceNode)
    if seq.flow_style:
        texts = [inline(doc, entry) for entry in entries]
        if new_entry is None:
            assert index is not None
            del texts[index]
        elif index is None:
            texts.append(new_entry)
        else:
            texts[index] = new_entry
        if not texts:
            edits.delete(*spans[list_name])
        else:
            flow = all(_is_bare(t) for t in texts)
            edits.replace(*spans[list_name], _list_lines(list_name, texts, column, flow))
        return edits
    stop = min(_key_stop(node, list_name, item.last + 1), spans[list_name][1] + 1)
    located = _seq_entries(doc, seq, stop)
    dash_line = doc.tf.line(located[0][1])
    dash = " " * (len(dash_line) - len(dash_line.lstrip(" ")))
    if new_entry is None:
        assert index is not None
        if len(located) == 1:
            edits.delete(*spans[list_name])
        else:
            _, first, last = located[index]
            edits.delete(first, last)
    elif index is None:
        edits.insert_after(located[-1][2], [f"{dash}- {new_entry}"])
    else:
        _, first, last = located[index]
        line = doc.tf.line(first)
        prefix = line[: len(line) - len(line.lstrip(" "))]
        edits.replace(first, last, [f"{prefix}- {new_entry}"])
    return edits


def _kept(doc: Doc, old: yaml.Node | None, own: tuple[str, ...]) -> list[tuple[str, str]]:
    """The other keys of an entry, as written (an edit only sets its own keys)."""
    if not isinstance(old, yaml.MappingNode):
        return []
    return [
        (inline(doc, k), inline(doc, v))
        for name, k, v in pairs(old)
        if name not in (*own, "provenance")
    ]


def _origin_flow(request: Mapping[str, Any], author: str, today: dt.date) -> str | None:
    origin = request.get("origin")
    if origin is None:
        return None
    entry = provenance_entry(origin, by=by_for(str(origin["kind"]), author), on=today)
    return flow_text(entry)


def _assignment_entry(
    doc: Doc, old: yaml.Node | None, person: str, percent: str, origin: str | None
) -> str:
    if isinstance(old, yaml.MappingNode) and get(old, "person") is not None:
        who = inline(doc, get(old, "person"))  # type: ignore[arg-type]
    elif isinstance(old, yaml.ScalarNode):
        who = inline(doc, old)
    else:
        who = scalar(person, flow=True)
    items = [("person", who), ("percent", percent), *_kept(doc, old, ("person", "percent"))]
    if origin is not None:
        items.append(("provenance", origin))
    return flow_mapping(items)


def _need_entry(
    doc: Doc,
    old: yaml.Node | None,
    role: str,
    count: int | None,
    percent: str | None,
    origin: str | None,
) -> str:
    role_node = get(old, "role") if isinstance(old, yaml.MappingNode) else None
    items = [("role", inline(doc, role_node) if role_node is not None else scalar(role, True))]
    if count is not None:
        items.append(("count", str(count)))
    if percent is not None:
        items.append(("percent", percent))
    items += _kept(doc, old, ("role", "count", "percent"))
    if origin is not None:
        items.append(("provenance", origin))
    return flow_mapping(items)


def _yours(op: str, request: Mapping[str, Any]) -> str | None:
    if op == "set_assignment":
        return str(request["percent"])
    if op == "set_need":
        return _need_text(
            str(request["role"]).strip(), request.get("count"), request.get("percent")
        )
    return None


def _apply(
    files: PlanFiles,
    request: Mapping[str, Any],
    *,
    author: str,
    today: dt.date,
    maximum: Decimal,
) -> tuple[PlanItem, LineEdits | None]:
    op = request["op"]
    people = op in ("set_assignment", "remove_assignment")
    item = _task(files, request, "people" if people else "staffing needs", _yours(op, request))
    doc = item.doc
    if op == "set_assignment":
        person = str(request["person"])
        found = files.find(person)
        if found is None or found.kind != "person":
            what = "" if found is None else f" ({person} is {found.label}, not a person)"
            raise Refused(
                "NOT_FOUND",
                f"There is no person {person} in the plan{what}. Add them first (change_people, "
                "or Resources in the viewer), then put them on the task.",
                items=[person],
            )
        percent = percent_text(request["percent"], maximum)
        index = _find(item, "people", person)
        old = None if index is None else _entries(item, "people")[index]
        origin = _origin_flow(request, author, today)
        return item, _write_list(
            item, "people", index, _assignment_entry(doc, old, person, percent, origin)
        )
    if op == "remove_assignment":
        index = _find(item, "people", str(request["person"]))
        return item, None if index is None else _write_list(item, "people", index, None)
    role = _role(str(request["role"]))
    index = _find(item, "needs", role)
    if op == "remove_need":
        return item, None if index is None else _write_list(item, "needs", index, None)
    percent_given = request.get("percent")
    need_percent = None if percent_given is None else percent_text(percent_given, maximum)
    old = None if index is None else _entries(item, "needs")[index]
    origin = _origin_flow(request, author, today)
    entry = _need_entry(doc, old, role, request.get("count"), need_percent, origin)
    return item, _write_list(item, "needs", index, entry)


def _check(after: PlanFiles, request: Mapping[str, Any]) -> None:
    """The change reads back as asked (a bug of this module otherwise)."""
    item = after.find(str(request["task"]))
    if item is None:  # pragma: no cover - a bug
        raise RuntimeError(f"{request['task']} is no longer found after the change")
    op = request["op"]
    if op in ("set_assignment", "remove_assignment"):
        index = _find(item, "people", str(request["person"]))
        if (index is None) != (op == "remove_assignment"):  # pragma: no cover - a bug
            raise RuntimeError(f"{request['person']} on {item.id} was not written as asked")
    else:
        index = _find(item, "needs", str(request["role"]).strip())
        if (index is None) != (op == "remove_need"):  # pragma: no cover - a bug
            raise RuntimeError(f"the need {request['role']} on {item.id} was not written")


def apply_staffing_edit(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str,
    today: dt.date | None = None,
    max_percent: Decimal = MAX_ASSIGNMENT_PERCENT,
) -> PlanEditResult:
    """Apply one staffing change (:data:`STAFFING_OPS`).

    Args:
        texts: Every plan file by name relative to the folder (``plan.yaml``,
            ``wbs/20-works.yaml``...; ``None``: no such file). The people are looked up in
            all of them.
        request: The request (checked here against the schema too).
        author: Who sends it (``assistant``, ``owner-chat`` or ``owner-viewer``): gives the
            origin's ``by`` (:func:`project_planner.edits._provenance.by_for`).
        today: The date written with an origin (default: today).
        max_percent: The highest percent allowed (the engine's ``max_assignment_percent``).

    Returns:
        200 with the task in ``items`` and the files to write (nothing when already so); 400;
        409 when the task's fingerprint differs or the task is gone.
    """
    on = today or dt.date.today()
    try:
        op = validate_request(request)
        if op not in STAFFING_OPS:
            raise InvalidRequest(f"op: expected one of {', '.join(sorted(STAFFING_OPS))}")
    except InvalidRequest as exc:
        return PlanEditResult(400, {"problem": {"code": "INVALID_REQUEST", "message": str(exc)}})
    files = PlanFiles(texts)
    try:
        item, edits = _apply(files, request, author=author, today=on, maximum=max_percent)
    except Refused as exc:
        return PlanEditResult(400, exc.answer())
    except Conflict as exc:
        return PlanEditResult(409, {"conflict": exc.body})
    if edits is None or edits.empty:
        return PlanEditResult(200, {"ok": True})
    new_text = edits.apply()[0].text
    if new_text == item.doc.tf.text:
        return PlanEditResult(200, {"ok": True})
    after = PlanFiles({**texts, item.file: new_text})
    _check(after, request)
    written = after.items[item.id]
    answer = {
        "ok": True,
        "items": [
            {"kind": "task", "id": item.id, "change": "changed", "fingerprint": written.fingerprint}
        ],
    }
    return PlanEditResult(200, answer, ((item.file, new_text),))


STAFFING_OPERATIONS = dict.fromkeys(STAFFING_OPS, apply_staffing_edit)
"""Operation name -> function, for the dispatcher (M07)."""
