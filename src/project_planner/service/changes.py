"""What a write changed, for the ``changed`` event: its author, items and summary (M09).

``contract/events.md``, "Changes and their authors":

* :data:`AUTHORS` are the authors of a change. ``owner-viewer`` writes through
  ``POST /api/edit``; ``assistant`` and ``owner-chat`` through ``/mcp`` (the tools tell them
  apart from the origins of the call, M13); ``file`` is a change seen in the files that the
  service did not write.
* :func:`describe_write` gives the event's ``items`` and ``summary`` for one write (one request,
  or one ``batch``). ``items`` are the answer's ``EditOk.items`` when the edit layer gives them;
  for the operations whose answers do not carry them yet (the register, requirements, calendar
  and people operations of before M01), they are derived from the request and the answer.
  ``summary`` is one phrase per kind of change, with its count, joined with `` · `` in the order
  the kinds first occur.
* :func:`describe_files` is the summary of a change seen in the files.

Pure functions: the snapshot passed in (the one shown when the write was made) is only read,
for the names and WBS numbers of the parents of new items and the kind of a requirement record.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from project_planner.planfiles.model import (
    BACKLOG_FILE,
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_FILE,
    SPRINTS_FILE,
    WBS_DIR,
)

__all__ = [
    "AUTHORS",
    "AUTHOR_ASSISTANT",
    "AUTHOR_FILE",
    "AUTHOR_OWNER_CHAT",
    "AUTHOR_VIEWER",
    "MCP_AUTHORS",
    "describe_files",
    "describe_write",
    "is_plan_file",
    "operations_of",
]

AUTHOR_ASSISTANT = "assistant"
AUTHOR_OWNER_CHAT = "owner-chat"
AUTHOR_VIEWER = "owner-viewer"
AUTHOR_FILE = "file"
#: Every author of a ``changed`` event (``ChangeAuthor``).
AUTHORS = frozenset({AUTHOR_ASSISTANT, AUTHOR_OWNER_CHAT, AUTHOR_VIEWER, AUTHOR_FILE})
#: The authors of a write through ``/mcp``.
MCP_AUTHORS = frozenset({AUTHOR_ASSISTANT, AUTHOR_OWNER_CHAT})

_SINGLE_FILES = frozenset({PLAN_FILE, BACKLOG_FILE, SPRINTS_FILE, REQUIREMENTS_FILE, REGISTER_FILE})
_LEVEL_FILE = re.compile(r"^requirements/L[^/]*\.md$")


def is_plan_file(rel: str) -> bool:
    """Whether ``rel`` (relative to the folder, ``/``-separated) is a file the loader reads."""
    if rel in _SINGLE_FILES:
        return True
    head, sep, name = rel.partition("/")
    if sep and head == WBS_DIR and "/" not in name and name.endswith(".yaml"):
        return True
    return bool(_LEVEL_FILE.match(rel))


def describe_files(files: Sequence[str]) -> str:
    """``<file> changed``, or ``n files changed``."""
    if len(files) == 1:
        return f"{files[0]} changed"
    return f"{len(files)} files changed"


def operations_of(request: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The operations of a request: those of a ``batch``, else the request itself."""
    if request.get("op") == "batch":
        ops = request.get("ops")
        return [op for op in ops if isinstance(op, Mapping)] if isinstance(ops, list) else []
    return [request]


# ---------------------------------------------------------------------------------- phrases


def _counted(singular: str, plural: str, verb: str) -> Callable[[int], str]:
    return lambda n: f"{n} {singular if n == 1 else plural} {verb}"


def _fixed(text: str) -> Callable[[int], str]:
    return lambda n: text


_PLURALS = {
    "group": "groups",
    "register row": "register rows",
    "task": "tasks",
    "milestone": "milestones",
    "item": "items",
    "dependency": "dependencies",
    "assignment": "assignments",
    "staffing need": "staffing needs",
    "sprint series": "sprint series",
    "track": "tracks",
    "backlog item": "backlog items",
    "placement": "placements",
    "person": "people",
    "value": "values",
    "requirement": "requirements",
    "assumption": "assumptions",
    "column": "columns",
    "sizing": "sizing",
}


def _noun(singular: str, verb: str) -> Callable[[int], str]:
    return _counted(singular, _PLURALS[singular], verb)


#: Operations whose phrase depends only on the operation: (key noun, verb).
_SIMPLE: dict[str, tuple[str, str]] = {
    "move_item": ("item", "moved"),
    "delete_item": ("item", "deleted"),
    "set_sizing": ("sizing", "changed"),
    "clear_sizing": ("sizing", "cleared"),
    "add_dependency": ("dependency", "added"),
    "set_dependency": ("dependency", "changed"),
    "remove_dependency": ("dependency", "removed"),
    "set_assignment": ("assignment", "changed"),
    "remove_assignment": ("assignment", "removed"),
    "set_need": ("staffing need", "changed"),
    "remove_need": ("staffing need", "removed"),
    "add_series": ("sprint series", "added"),
    "set_series": ("sprint series", "changed"),
    "remove_series": ("sprint series", "removed"),
    "add_track": ("track", "added"),
    "set_track": ("track", "changed"),
    "remove_track": ("track", "removed"),
    "add_backlog_item": ("backlog item", "added"),
    "set_backlog_item": ("backlog item", "changed"),
    "move_backlog_item": ("backlog item", "moved"),
    "delete_backlog_item": ("backlog item", "removed"),
    "place_item": ("placement", "changed"),
    "unplace_item": ("placement", "changed"),
    "add_person": ("person", "added"),
    "set_person": ("person", "changed"),
    "delete_person": ("person", "removed"),
    "add_column": ("column", "changed"),
    "rename_column": ("column", "changed"),
    "move_column": ("column", "changed"),
    "remove_column": ("column", "changed"),
    "change_kind": ("register row", "changed kind"),  # #344: a row became another kind
}

#: Operations described by one phrase without a count.
_UNCOUNTED: dict[str, str] = {
    "set_setting": "settings changed",
    "set_calendar": "calendar changed",
    "set_calendar_days": "calendar changed",
    "add_row": "register rearranged",
    "set_row_text": "register rearranged",
    "delete_rows": "register rearranged",
    "move_rows": "register rearranged",
    "indent_rows": "register rearranged",
    "set_tag": "register rearranged",
}

_REQUIREMENT_VERBS = {
    "add_requirement": "added",
    "set_field": "changed",
    "delete_requirement": "deleted",
}

#: Keys of ``set_item`` that are not a value it sets.
_SET_ITEM_OTHER_KEYS = frozenset({"op", "id", "fingerprint", "origin", "token", "label"})


class _Plan:
    """What the summary needs from the snapshot shown at the time of the write."""

    def __init__(self, snapshot: Mapping[str, Any] | None) -> None:
        self.snapshot = snapshot
        self._rows: dict[str, tuple[str, str]] | None = None  # id -> (wbs, name)
        self._children: dict[str | None, list[str]] | None = None  # parent -> child ids
        self._kinds: dict[str, str] | None = None  # requirement id -> kind

    def _index_rows(self) -> None:
        rows: dict[str, tuple[str, str]] = {}
        children: dict[str | None, list[str]] = {}
        for row in (self.snapshot or {}).get("rows") or []:
            if not isinstance(row, Mapping) or not isinstance(row.get("id"), str):
                continue
            rows[row["id"]] = (str(row.get("wbs") or ""), str(row.get("name") or row["id"]))
            if row.get("kind") != "track":
                children.setdefault(row.get("parent"), []).append(row["id"])
        self._rows, self._children = rows, children

    @property
    def rows(self) -> dict[str, tuple[str, str]]:
        if self._rows is None:
            self._index_rows()
        assert self._rows is not None
        return self._rows

    @property
    def children(self) -> dict[str | None, list[str]]:
        if self._children is None:
            self._index_rows()
        assert self._children is not None
        return self._children

    def requirement_kind(self, rid: Any) -> str:
        if self._kinds is None:
            records = ((self.snapshot or {}).get("requirements") or {}).get("records") or []
            self._kinds = {
                r["id"]: str(r.get("kind") or "requirement")
                for r in records
                if isinstance(r, Mapping) and isinstance(r.get("id"), str)
            }
        kind = self._kinds.get(rid) if isinstance(rid, str) else None
        return "assumption" if kind == "assumption" else "requirement"


class _NewItems:
    """WBS numbers and names of the items added so far in the write (by label and by ID)."""

    def __init__(self, plan: _Plan, created: Mapping[int, str]) -> None:
        self.plan = plan
        self.created = created  # op index -> new ID
        self.known: dict[str, tuple[str, str]] = {}  # "@label" or new ID -> (wbs, name)
        self.extra_children: dict[str | None, int] = {}

    def lookup(self, ref: Any) -> tuple[str, str] | None:
        if not isinstance(ref, str):
            return None
        return self.known.get(ref) or self.plan.rows.get(ref)

    def add(self, index: int, op: Mapping[str, Any]) -> str:
        """The place phrase of ``add_item`` ``op`` (``under <wbs> <name>`` or
        ``at the top level``), recording the new item for later operations."""
        parent = op.get("parent")
        parent_wbs: str | None
        if parent is None:
            where = "at the top level"
            parent_wbs = ""
        else:
            found = self.lookup(parent)
            if found is None:
                where = f"under {parent}"
                parent_wbs = None
            else:
                parent_wbs, parent_name = found
                shown = f"{parent_wbs} {parent_name}" if parent_wbs else parent_name
                where = f"under {shown}"
        wbs = self._number(parent, parent_wbs, op)
        name = str(op.get("name") or "")
        entry = (wbs or "", name or self.created.get(index, ""))
        label = op.get("label")
        if isinstance(label, str):
            self.known[f"@{label}"] = entry
        new_id = self.created.get(index)
        if new_id:
            self.known[new_id] = entry
        return where

    def _number(self, parent: Any, parent_wbs: str | None, op: Mapping[str, Any]) -> str | None:
        """The new item's WBS number when it can be told before the next build."""
        if parent_wbs is None:
            return None
        key = parent if isinstance(parent, str) else None
        existing = self.plan.children.get(key, []) if key is None or key in self.plan.rows else []
        count = len(existing) + self.extra_children.get(key, 0)
        self.extra_children[key] = self.extra_children.get(key, 0) + 1
        if "place_after" not in op:
            position: int | None = count + 1
        elif op.get("place_after") is None:
            position = 1
        else:
            after = self.lookup(op.get("place_after"))
            last = after[0].rpartition(".")[2] if after and after[0] else ""
            position = int(last) + 1 if last.isdigit() else None
        if position is None:
            return None
        return f"{parent_wbs}.{position}" if parent_wbs else str(position)


def _summary(ops: Sequence[Mapping[str, Any]], answer: Mapping[str, Any], plan: _Plan) -> str:
    created = {
        int(c["index"]): str(c["id"])
        for c in answer.get("created") or []
        if isinstance(c, Mapping) and isinstance(c.get("index"), int) and c.get("id")
    }
    if not created and isinstance(answer.get("created_id"), str) and len(ops) == 1:
        created = {0: answer["created_id"]}
    new_items = _NewItems(plan, created)
    phrases: dict[tuple[Any, ...], list[Any]] = {}  # key -> [count, render]
    labelled_kinds: dict[str, str] = {}

    def add(key: tuple[Any, ...], render: Callable[[int], str], count: int = 1) -> None:
        entry = phrases.setdefault(key, [0, render])
        entry[0] += count

    for index, op in enumerate(ops):
        name = op.get("op")
        if name == "add_item":
            kind = op.get("kind") if op.get("kind") in ("group", "task", "milestone") else "item"
            where = new_items.add(index, op)
            add(("add_item", kind, where), _noun(str(kind), f"added {where}"))
        elif name == "set_item":
            keys = set(op) - _SET_ITEM_OTHER_KEYS
            verb = "renamed" if keys == {"name"} else "changed"
            add(("item", verb), _noun("item", verb))
        elif name in _SIMPLE:
            noun, verb = _SIMPLE[name]
            add((noun, verb), _noun(noun, verb))
        elif name in _UNCOUNTED:
            add((_UNCOUNTED[name],), _fixed(_UNCOUNTED[name]))
        elif name == "confirm_values":
            values = op.get("values")
            add(("value", "confirmed"), _noun("value", "confirmed"), len(values or []))
        elif name in _REQUIREMENT_VERBS:
            if name == "add_requirement":
                kind = "assumption" if op.get("kind") == "assumption" else "requirement"
                label = op.get("label")
                if isinstance(label, str):
                    labelled_kinds[f"@{label}"] = kind
            else:
                rid = op.get("id")
                kind = labelled_kinds.get(rid) if isinstance(rid, str) else None
                kind = kind or plan.requirement_kind(rid)
            verb = _REQUIREMENT_VERBS[str(name)]
            add((kind, verb), _noun(kind, verb))
        else:
            add(("plan changed",), _fixed("plan changed"))
    return " · ".join(render(count) for count, render in phrases.values())


# ------------------------------------------------------------------------------------ items


def _row_items(
    op: Mapping[str, Any], answer: Mapping[str, Any], plan: _Plan
) -> list[dict[str, Any]]:
    name = op.get("op")
    out: list[dict[str, Any]] = []
    if name == "delete_rows":
        for row in op.get("rows") or []:
            if isinstance(row, Mapping) and isinstance(row.get("fingerprint"), str):
                out.append({"kind": "register_row", "id": row["fingerprint"], "change": "deleted"})
        return out
    for row in answer.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if isinstance(row.get("id"), str):
            rid = row["id"]
            out.append({"kind": plan.requirement_kind(rid), "id": rid, "change": "changed"})
        elif isinstance(row.get("fingerprint"), str):
            change = "added" if name == "add_row" else "changed"
            out.append({"kind": "register_row", "id": row["fingerprint"], "change": change})
    return out


def _derived_items(
    op: Mapping[str, Any], answer: Mapping[str, Any], plan: _Plan, project_id: str
) -> list[dict[str, Any]]:
    """The items of one operation whose answer carries no ``items`` (operations before M01)."""
    name = op.get("op")
    created_id = answer.get("created_id")
    if name == "add_requirement":
        kind = "assumption" if op.get("kind") == "assumption" else "requirement"
        out = [{"kind": kind, "id": created_id, "change": "added"}] if created_id else []
        return out + [i for i in _row_items(op, answer, plan) if i["id"] != created_id]
    if name in ("set_field", "delete_requirement"):
        change = "changed" if name == "set_field" else "deleted"
        out = [{"kind": plan.requirement_kind(op.get("id")), "id": op.get("id"), "change": change}]
        if name == "delete_requirement":
            out += [i for i in _row_items(op, answer, plan) if i["id"] != op.get("id")]
        return [i for i in out if isinstance(i["id"], str)]
    if name in ("add_row", "set_row_text", "delete_rows", "move_rows", "indent_rows", "set_tag"):
        return _row_items(op, answer, plan)
    if name in ("add_column", "rename_column", "move_column", "remove_column"):
        cid = created_id if name == "add_column" else op.get("id")
        change = {"add_column": "added", "remove_column": "deleted"}.get(str(name), "changed")
        out = [{"kind": "column", "id": cid, "change": change}] if isinstance(cid, str) else []
        return out + _row_items(op, answer, plan)
    if name in ("add_person", "set_person", "delete_person"):
        pid = created_id if name == "add_person" else op.get("id")
        change = {"add_person": "added", "delete_person": "deleted"}.get(str(name), "changed")
        return [{"kind": "person", "id": pid, "change": change}] if isinstance(pid, str) else []
    if name in ("set_calendar", "set_calendar_days"):
        return [{"kind": "calendar", "id": project_id, "change": "changed"}] if project_id else []
    return []


def _clean(items: Iterable[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        if not all(isinstance(item.get(k), str) for k in ("kind", "id", "change")):
            continue
        out.append({"kind": item["kind"], "id": item["id"], "change": item["change"]})
    return out


def describe_write(
    request: Mapping[str, Any],
    answer: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
) -> tuple[list[dict[str, Any]], str]:
    """The ``items`` and ``summary`` of the ``changed`` event of a successful write.

    ``request`` is the ``EditRequest`` written (one operation or a ``batch``), ``answer`` its
    ``EditOk``, ``snapshot`` the one shown when it was written (``None``: not known).
    """
    plan = _Plan(snapshot)
    ops = operations_of(request)
    if isinstance(answer.get("items"), list):
        items = _clean(answer["items"])
    else:
        project = (snapshot or {}).get("project") or {}
        project_id = str(project.get("id") or "") if isinstance(project, Mapping) else ""
        items = []
        for op in ops:
            items.extend(_clean(_derived_items(op, answer, plan, project_id)))
    return items, _summary(ops, answer, plan)
