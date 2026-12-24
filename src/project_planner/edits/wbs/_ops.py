"""The nine WBS operations (M03, #325): pure functions of the plan files' texts.

Each operation reads the plan through :class:`~project_planner.edits.wbs._index.Index`, records
line edits per file (:class:`Writer`), applies them, reads the result back to check it, and
answers with the contract's ``EditOk``; a refusal raises :class:`Refused`, a stale fingerprint
:class:`Conflict` (nothing is written for either).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._provenance import by_for, flow_text, provenance_entry
from project_planner.edits._text import LineEdits
from project_planner.edits._yaml import block_value_lines, flow_mapping, inline, scalar
from project_planner.edits.wbs._index import (
    GROUP,
    SERIES,
    TASK,
    Dep,
    Index,
    ListAt,
    Node,
    block_entries,
    is_wbs_file,
    line_of,
    present,
    scalar_text,
    yscalar,
)
from project_planner.edits.wbs._lines import (
    CannotWrite,
    ItemWrite,
    entry_lines,
    entry_to_root,
    flow_root_lines,
    key_spans,
    reindent,
)
from project_planner.edits.wbs._naming import new_file_name, new_item_id
from project_planner.planfiles.model import PLAN_FILE
from project_planner.planfiles.values import Bad, lag_of, sizing_of

MISSING: Any = object()
"""``place_after`` absent (put the item last)."""

UNITS = "h, hour, hours, d, day or days"


class Refused(Exception):
    """A 400 answer: ``code``, ``message`` and extra keys of ``EditProblem``."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


class Conflict(Exception):
    """A 409 answer: the item changed or went since the caller read it."""

    def __init__(self, kind: str, item_id: str, yours: str | None, theirs: str | None) -> None:
        super().__init__(item_id)
        self.item = {"kind": kind, "id": item_id}
        self.yours = yours
        self.theirs = theirs


@dataclass
class Done:
    """A 200 answer: the body and the files changed (``None``: removed), in write order."""

    answer: dict[str, Any]
    changes: dict[str, str | None] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)


@dataclass
class Ctx:
    """What an operation works with."""

    ix: Index
    request: Mapping[str, Any]
    author: str
    today: dt.date

    def origin_text(self, origin: Any) -> str | None:
        if origin is None:
            return None
        by = by_for(str(origin.get("kind")), self.author)
        return flow_text(provenance_entry(origin, by=by, on=self.today))


# ============================================================================= writing


class Writer:
    """Line edits per file, new files and removed files; :meth:`texts` applies them."""

    def __init__(self, ix: Index) -> None:
        self.ix = ix
        self.edits: dict[str, LineEdits] = {}
        self.created: dict[str, str] = {}
        self.removed: list[str] = []
        self.receiving: list[str] = []
        self.losing: list[str] = []

    def of(self, path: str) -> LineEdits:
        if path not in self.edits:
            self.edits[path] = LineEdits(self.ix.doc(path).tf)
        return self.edits[path]

    def texts(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for path, edits in self.edits.items():
            if path in self.removed or edits.empty:
                continue
            new = edits.apply()[0].text
            if new != self.ix.texts.get(path):
                out[path] = new
        out.update(self.created)
        for path in self.removed:
            out[path] = None
        return out

    def order(self, changes: Mapping[str, str | None]) -> list[str]:
        """Created and receiving files first, files losing lines next, removed files last."""
        first = [p for p in [*self.created, *self.receiving] if p in changes]
        last = [p for p in self.removed if p in changes]
        losing = [p for p in self.losing if p in changes]
        middle = [p for p in changes if p not in first and p not in last and p not in losing]
        return list(dict.fromkeys([*first, *middle, *losing, *last]))


def write_item(w: Writer, item_write: ItemWrite) -> None:
    try:
        item_write.apply(w.of(item_write.item.file))
    except CannotWrite as exc:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(item_write.item)} cannot be changed here: {exc}. Edit its file by hand.",
            items=[item_write.item.id],
        ) from None


def label(node: Node) -> str:
    return f"{node.name} ({node.id})"


# ============================================================================= finding


def gone(ix: Index, ref: str, request: Mapping[str, Any], yours: str | None = None) -> Exception:
    """The answer for an ID that is not in the plan: 409 with a fingerprint, else NOT_FOUND."""
    if isinstance(request.get("fingerprint"), str):
        return Conflict(TASK, ref, yours, None)
    return Refused("NOT_FOUND", f"There is no item {ref} in the plan.", items=[ref])


def wrong_kind(ix: Index, ref: str, wanted: str) -> Refused:
    kind = ix.registry.get(ref, ("item", ""))[0].replace("_", " ")
    if not ix.usable.get(ref, True):
        return Refused(
            "NOT_ALLOWED", f"{ref} is a {kind} the plan cannot use; fix it first.", items=[ref]
        )
    return Refused("NOT_ALLOWED", f"{ref} is a {kind}, not {wanted}.", items=[ref])


def wbs_item(ctx: Ctx, ref: str, yours: str | None = None, theirs_key: str | None = None) -> Node:
    """The group, task or milestone ``ref``, its fingerprint checked."""
    ix = ctx.ix
    node = ix.items.get(ref)
    if node is None:
        if ref in ix.registry:
            raise wrong_kind(ix, ref, "a group, task or milestone")
        raise gone(ix, ref, ctx.request, yours)
    check_print(ctx, node, yours, theirs_key)
    return node


def check_print(ctx: Ctx, node: Node, yours: str | None, theirs_key: str | None) -> None:
    given = ctx.request.get("fingerprint")
    if isinstance(given, str) and given != ctx.ix.fingerprint(node):
        theirs = None
        if theirs_key is not None:
            theirs = scalar_text(present(node.node, theirs_key))
        raise Conflict(node.kind, node.id, yours, theirs)


def editable(node: Node) -> None:
    if node.inline:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(node)} is written inside a list on one line; write that list one item per "
            "line first.",
            items=[node.id],
        )


# ============================================================================= set_item


def set_item(ctx: Ctx) -> Done:
    req = ctx.request
    given = [k for k in ("name", "description", "objective") if k in req]
    if not given:
        raise Refused("INVALID_REQUEST", "set_item: give name, description or objective.")
    yours = next((req[k] for k in given if isinstance(req[k], str)), None)
    node = wbs_item(ctx, str(req["id"]), yours, given[0])
    editable(node)
    name = req.get("name")
    if name is not None and not str(name).strip():
        raise Refused("INVALID_VALUE", "A name cannot be blank.", items=[node.id])
    w = Writer(ctx.ix)
    iw = ItemWrite(node, ctx.ix.doc(node.file))
    origin = ctx.origin_text(req.get("origin"))
    for key in given:
        iw.text(key, req[key])
        iw.provenance[key] = origin if req[key] is not None else None
    drop_unwritten_provenance(iw, node)
    write_item(w, iw)
    return finish(ctx, w, node.id, expect={node.id: {k: req[k] for k in given}})


def drop_unwritten_provenance(iw: ItemWrite, node: Node) -> None:
    """Leave out removals of provenance entries the item does not have."""
    prov = present(node.node, "provenance")
    have = set()
    if isinstance(prov, yaml.MappingNode):
        have = {str(k.value) for k, _ in prov.value}
    for key in [k for k, v in iw.provenance.items() if v is None and k not in have]:
        del iw.provenance[key]


# ============================================================================= sizing


def checked_size(node: Node, key: str, value: str) -> str:
    """The value as written in the file, after checking it reads as a size with its unit."""
    text = scalar(value, flow=False)
    try:
        parsed = yaml.compose(f"k: {text}\n", Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        parsed = None
    found = yscalar(parsed.value[0][1]) if isinstance(parsed, yaml.MappingNode) else None
    result = sizing_of(found, key) if found is not None else None
    if result is None or isinstance(result, Bad):
        raise Refused(
            "INVALID_VALUE",
            f"{value!r} is not a {key} for {label(node)}: write a number >= 0 with its unit, "
            f"one of {UNITS} (such as 5d or 40h).",
            items=[node.id],
        )
    return value


def sizing_text(node: Node) -> str | None:
    for key in ("duration", "effort"):
        text = scalar_text(present(node.node, key))
        if text is not None:
            return text
    return None


def set_sizing(ctx: Ctx) -> Done:
    req = ctx.request
    keys = [k for k in ("effort", "duration") if k in req]
    if len(keys) != 1:
        raise Refused("INVALID_REQUEST", "set_sizing: give exactly one of effort and duration.")
    key = keys[0]
    other = "duration" if key == "effort" else "effort"
    value = str(req[key])
    ix = ctx.ix
    node = ix.items.get(str(req["id"]))
    if node is None:
        ref = str(req["id"])
        if ref in ix.registry:
            raise wrong_kind(ix, ref, "a task")
        raise gone(ix, ref, req, value)
    given = req.get("fingerprint")
    if isinstance(given, str) and given != ix.fingerprint(node):
        raise Conflict(node.kind, node.id, value, sizing_text(node))
    if node.kind != TASK:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(node)} is a {node.kind}: only tasks have a duration or an effort.",
            items=[node.id],
        )
    editable(node)
    checked_size(node, key, value)
    w = Writer(ix)
    iw = ItemWrite(node, ix.doc(node.file))
    iw.raw(key, [f"{key}: {scalar(value, False)}"], scalar(value, True))
    iw.provenance[key] = ctx.origin_text(req["origin"])
    iw.provenance[other] = None
    if _has_key(node, other):
        iw.text(other, None)
        if not _has_key(node, key):
            replace_in_place(iw, node, other, key)  # the new key takes the old one's line
    drop_unwritten_provenance(iw, node)
    write_item(w, iw)
    return finish(ctx, w, node.id, expect={node.id: {key: value, other: None}})


def _has_key(node: Node, key: str) -> bool:
    return any(isinstance(k, yaml.ScalarNode) and k.value == key for k, _ in node.node.value)


def replace_in_place(iw: ItemWrite, node: Node, old: str, new: str) -> None:
    """Write key ``new`` where ``old`` is (block items), instead of at its canonical place."""
    if node.flow:
        return
    iw.keys[old] = iw.keys.pop(new)


def clear_sizing(ctx: Ctx) -> Done:
    req = ctx.request
    ix = ctx.ix
    node = ix.items.get(str(req["id"]))
    if node is None:
        ref = str(req["id"])
        if ref in ix.registry:
            raise wrong_kind(ix, ref, "a task")
        raise gone(ix, ref, req)
    check_print(ctx, node, None, None)
    if node.kind != TASK:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(node)} is a {node.kind}: only tasks have a duration or an effort.",
            items=[node.id],
        )
    keys = [k for k in ("duration", "effort") if _has_key(node, k)]
    if not keys:
        return Done({"ok": True})
    editable(node)
    w = Writer(ix)
    iw = ItemWrite(node, ix.doc(node.file))
    for key in keys:
        iw.text(key, None)
        iw.provenance[key] = None
    iw.provenance.setdefault("duration", None)
    iw.provenance.setdefault("effort", None)
    drop_unwritten_provenance(iw, node)
    write_item(w, iw)
    return finish(ctx, w, node.id, expect={node.id: {"duration": None, "effort": None}})


# ============================================================================= dependencies


def endpoint(ctx: Ctx, ref: str, role: str, yours: str | None = None) -> Node:
    """The task, milestone or sprint series at one end of a dependency."""
    ix = ctx.ix
    node = ix.node_of(ref)
    if node is None:
        if ref in ix.registry:
            raise wrong_kind(ix, ref, "a task, milestone or sprint series")
        if role == "successor":
            raise gone(ix, ref, ctx.request, yours)
        raise Refused("NOT_FOUND", f"There is no item {ref} in the plan.", items=[ref])
    if node.kind == GROUP:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(node)} is a group: dependencies link tasks, milestones and sprint series.",
            items=[node.id],
        )
    if node.kind == SERIES and not node.usable:
        raise wrong_kind(ix, ref, "a usable sprint series")
    return node


def dep_entry(ix: Index, succ: Node, pred: str) -> Dep | None:
    for dep in ix.deps:
        if dep.owner is succ and dep.pred == pred:
            return dep
    return None


def checked_lag(succ: Node, lag: str) -> str:
    text = scalar(lag, flow=True)
    try:
        parsed = yaml.compose(f"[{text}]\n", Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        parsed = None
    found = yscalar(parsed.value[0]) if isinstance(parsed, yaml.SequenceNode) else None
    result = lag_of(found) if found is not None else None
    if result is None or isinstance(result, Bad):
        raise Refused(
            "INVALID_VALUE",
            f"{lag!r} is not a lag for {label(succ)}: write a signed working time with its unit, "
            f"one of {UNITS} (such as 2d, -1d or +4h).",
            items=[succ.id],
        )
    return text


def read_back(flow: str | None) -> str | None:
    """A value written in flow style as the loader reads its text."""
    if flow is None:
        return None
    node = yaml.compose(f"[{flow}]", Loader=yaml.SafeLoader)
    assert isinstance(node, yaml.SequenceNode)
    return scalar_text(node.value[0])


def render_dep(pred: str, dep_type: str, lag: str | None, prov: str | None) -> str:
    if dep_type == "FS" and lag is None and prov is None:
        return scalar(pred, flow=True)
    pairs = [("item", scalar(pred, flow=True))]
    if dep_type != "FS":
        pairs.append(("type", dep_type))
    if lag is not None:
        pairs.append(("lag", lag))
    if prov is not None:
        pairs.append(("provenance", prov))
    return flow_mapping(pairs)


def find_loop(ix: Index, pred: str, succ: str) -> list[str] | None:
    """The items from ``succ`` to ``pred`` along dependencies, if ``succ`` leads to ``pred``."""
    nexts = ix.successors()
    back: dict[str, str | None] = {succ: None}
    queue = [succ]
    while queue:
        current = queue.pop(0)
        if current == pred:
            path = [current]
            while back[path[-1]] is not None:
                path.append(back[path[-1]])  # type: ignore[arg-type]
            return list(reversed(path))
        for nxt in nexts.get(current, ()):
            if nxt not in back:
                back[nxt] = current
                queue.append(nxt)
    return None


def write_after(
    ctx: Ctx, w: Writer, succ: Node, change: Dep | None, entry: str | None, drop_prov: bool
) -> None:
    """Change the successor's ``after`` list: ``change`` (an existing entry) becomes ``entry``
    (``None``: removed); with ``change`` ``None``, ``entry`` is added."""
    ix = ctx.ix
    doc = ix.doc(succ.file)
    tf = doc.tf
    iw = ItemWrite(succ, doc)
    entries = ix.after_nodes(succ)
    value = present(succ.node, "after")
    new_list = [
        inline(doc, e) if e is not (change.node if change else None) else entry for e in entries
    ]
    if change is None:
        new_list.append(entry)
    kept = [e for e in new_list if e is not None]
    prov_after = drop_prov and not kept
    if succ.flow or value is None or not isinstance(value, yaml.SequenceNode) or value.flow_style:
        if not kept:
            iw.raw("after", None, None)
            if prov_after:
                iw.provenance["after"] = None
        elif all(not e.startswith("{") for e in kept):
            text = "[" + ", ".join(kept) + "]"
            iw.raw("after", [f"after: {text}"], text)
        else:
            iw.raw(
                "after",
                ["after:", *[f"  - {e}" for e in kept]],
                "[" + ", ".join(kept) + "]",
            )
        drop_unwritten_provenance(iw, succ)
        write_item(w, iw)
        return
    # a block list: entry by entry
    editable(succ)
    spans = key_spans(tf, succ.node, succ.last)
    span = next(s for s in spans if s.name == "after")
    part = ListAt(succ.file, span.key, value, [], span.last + 1)
    part.entries = block_entries(tf.lines, value, span.last + 1)
    edits = w.of(succ.file)
    if not kept:
        iw.raw("after", None, None)
        if prov_after:
            iw.provenance["after"] = None
        drop_unwritten_provenance(iw, succ)
        write_item(w, iw)
        return
    dash = len(tf.line(part.entries[0][1])) - len(tf.line(part.entries[0][1]).lstrip(" "))
    if change is None:
        assert entry is not None
        edits.insert_after(part.entries[-1][2], [" " * dash + "- " + entry])
        return
    at = part.entry_of(change.node)
    if at is None:
        raise Refused("NOT_ALLOWED", f"The dependencies of {label(succ)} cannot be changed here.")
    if entry is None:
        edits.delete(at[0], at[1])
    else:
        edits.replace(at[0], at[1], [" " * dash + "- " + entry])


def add_dependency(ctx: Ctx) -> Done:
    req = ctx.request
    pred_id, succ_id = str(req["predecessor"]), str(req["successor"])
    lag = req.get("lag")
    succ = endpoint(ctx, succ_id, "successor", lag)
    check_print(ctx, succ, lag, None)
    pred = endpoint(ctx, pred_id, "predecessor")
    if pred.id == succ.id:
        raise Refused(
            "DEPENDENCY_LOOP",
            f"{label(succ)} cannot depend on itself.",
            items=[succ.id],
        )
    ix = ctx.ix
    if dep_entry(ix, succ, pred.id) is not None:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(succ)} already depends on {label(pred)}; change it with set_dependency.",
            items=[succ.id, pred.id],
        )
    if succ.kind == SERIES and present(succ.node, "start") is not None:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(succ)} has a fixed start; remove it before giving the series a predecessor.",
            items=[succ.id],
        )
    loop = find_loop(ix, pred.id, succ.id)
    if loop is not None:
        names = " -> ".join(loop + [succ.id])
        raise Refused(
            "DEPENDENCY_LOOP",
            f"{label(succ)} cannot depend on {label(pred)}: {pred.id} already waits for "
            f"{succ.id} ({names}), so each would wait for the other.",
            items=loop,
        )
    lag_text = checked_lag(succ, str(lag)) if lag is not None else None
    dep_type = str(req.get("type") or "FS")
    entry = render_dep(pred.id, dep_type, lag_text, ctx.origin_text(req.get("origin")))
    w = Writer(ix)
    write_after(ctx, w, succ, None, entry, False)
    expect = {succ.id: {"after": (pred.id, dep_type, read_back(lag_text))}}
    return finish(ctx, w, succ.id, expect=expect)


def set_dependency(ctx: Ctx) -> Done:
    req = ctx.request
    if "type" not in req and "lag" not in req:
        raise Refused("INVALID_REQUEST", "set_dependency: give type or lag.")
    pred_id, succ_id = str(req["predecessor"]), str(req["successor"])
    yours = req.get("lag") if isinstance(req.get("lag"), str) else req.get("type")
    succ = endpoint(ctx, succ_id, "successor", yours)
    ix = ctx.ix
    dep = dep_entry(ix, succ, pred_id)
    given = req.get("fingerprint")
    if isinstance(given, str) and given != ix.fingerprint(succ):
        theirs = None
        if dep is not None:
            theirs = dep.lag if "lag" in req else dep.type
        raise Conflict(succ.kind, succ.id, yours, theirs)
    if dep is None:
        if pred_id not in ix.registry:
            raise Refused("NOT_FOUND", f"There is no item {pred_id} in the plan.", items=[pred_id])
        raise Refused(
            "NOT_FOUND",
            f"{label(succ)} does not depend on {pred_id}; add the dependency with add_dependency.",
            items=[succ.id, pred_id],
        )
    dep_type = str(req["type"]) if req.get("type") else dep.type
    if "lag" in req:
        lag_text = checked_lag(succ, str(req["lag"])) if req["lag"] is not None else None
    else:
        lag_node = present(dep.node, "lag") if isinstance(dep.node, yaml.MappingNode) else None
        lag_text = inline(ix.doc(succ.file), lag_node) if lag_node is not None else None
    entry = render_dep(pred_id, dep_type, lag_text, ctx.origin_text(req.get("origin")))
    w = Writer(ix)
    write_after(ctx, w, succ, dep, entry, False)
    expect = {succ.id: {"after": (pred_id, dep_type, read_back(lag_text))}}
    return finish(ctx, w, succ.id, expect=expect)


def remove_dependency(ctx: Ctx) -> Done:
    req = ctx.request
    pred_id, succ_id = str(req["predecessor"]), str(req["successor"])
    succ = endpoint(ctx, succ_id, "successor")
    check_print(ctx, succ, None, None)
    ix = ctx.ix
    dep = dep_entry(ix, succ, pred_id)
    if dep is None:
        if pred_id not in ix.registry:
            raise Refused("NOT_FOUND", f"There is no item {pred_id} in the plan.", items=[pred_id])
        return Done({"ok": True})
    w = Writer(ix)
    write_after(ctx, w, succ, dep, None, True)
    return finish(ctx, w, succ.id, expect={succ.id: {"no_after": pred_id}})


# ============================================================================= places


@dataclass
class Place:
    """Where an item's lines go.

    ``how``: ``list`` (into a block list at ``anchor``, ``lines`` built by :meth:`lines_for`),
    ``key`` (the group has no child yet: ``span`` of its ``type``/``items`` key is replaced by
    ``items:`` and the entry), ``file`` (a new ``wbs/`` file ``path``).
    """

    how: str
    file: str
    dash: int = 0
    anchor: int = 0
    first: bool = False
    blank: bool = False
    span: tuple[int, int] = (0, 0)
    key_column: int = 0
    path: str = ""
    parent: Node | None = None


def blank_style(ix: Index, part: ListAt, file: str) -> bool:
    """True when the entries of the list (else of another list of the file) are separated by
    blank lines."""
    tf = ix.doc(file).tf

    def of(entries: list[tuple[Any, int, int]]) -> bool | None:
        if len(entries) < 2:
            return None
        for (_, _, last), (_, first, _) in zip(entries, entries[1:], strict=False):
            if any(tf.is_blank(n) for n in range(last + 1, first)):
                return True
        return False

    found = of(part.entries)
    if found is not None:
        return found
    for node in ix.order:
        if node.file == file and node.sub is not None:
            found = of(node.sub.entries)
            if found is not None:
                return found
    if ix.wbs_list is not None and file == PLAN_FILE:
        found = of(ix.wbs_list.entries)
        if found is not None:
            return found
    return False


def child_offset(ix: Index, file: str) -> int:
    """How much deeper than ``items:`` the ``-`` of its entries is written in this file."""
    for node in ix.order:
        if node.file == file and node.sub is not None and node.sub.entries and node.sub.key:
            tf = ix.doc(file).tf
            line = tf.line(node.sub.entries[0][1])
            return len(line) - len(line.lstrip(" ")) - int(node.sub.key.start_mark.column)
    return 2


def siblings(ix: Index, parent: Node | None, moving: Node | None) -> list[Node]:
    items = parent.children if parent is not None else ix.top
    return [n for n in items if n is not moving]


def find_place(
    ctx: Ctx, parent: Node | None, after: Node | None, first: bool, moving: Node | None, name: str
) -> Place:
    """Where an item goes: under ``parent`` (``None``: top level), directly after ``after``
    (``first``: first; neither: last)."""
    ix = ctx.ix
    sibs = siblings(ix, parent, moving)
    if not first and after is None and sibs:
        after = sibs[-1]
    if parent is not None:
        if parent.inline or parent.flow:
            raise Refused(
                "NOT_ALLOWED",
                f"{label(parent)} is written on one line; write it one key per line first.",
                items=[parent.id],
            )
        sub = parent.sub
        if not sibs:
            return key_place(ix, parent)
        assert sub is not None
        if not sub.is_block:
            raise Refused(
                "NOT_ALLOWED",
                f"The items of {label(parent)} are written on one line; write them one per "
                "line first.",
                items=[parent.id],
            )
        return list_place(ix, sub, parent.file, after, sibs)
    # top level
    # A blank plan has no top-level item yet: the first one gets a new wbs/ file (#345).
    if after is None:
        nxt = sibs[0] if sibs else None
    elif after in sibs:
        nxt = next((s for s in sibs[sibs.index(after) + 1 :]), None)
    else:
        nxt = None
    if (after is not None and after.file == PLAN_FILE) or (
        after is None and nxt is not None and nxt.file == PLAN_FILE
    ):
        part = ix.wbs_list
        assert part is not None
        if not part.is_block:
            raise Refused(
                "NOT_ALLOWED",
                "The wbs list of plan.yaml is written on one line; write it one item per line "
                "first.",
            )
        return list_place(ix, part, PLAN_FILE, after, [s for s in sibs if s.file == PLAN_FILE])
    prev_file = after.file if after is not None else None
    next_file = nxt.file if nxt is not None and is_wbs_file(nxt.file) else None
    if prev_file is not None and not is_wbs_file(prev_file):
        prev_file = None
    item_id = moving.id if moving is not None else ""
    taken = [p for p, t in ix.texts.items() if t is not None]
    path = new_file_name(name, item_id or name, prev_file, next_file, taken)
    if path is None:
        raise Refused(
            "NOT_ALLOWED",
            f"No new file name sorts between {prev_file} and {next_file}; rename one of them "
            "first.",
        )
    return Place("file", path, path=path)


def list_place(ix: Index, part: ListAt, file: str, after: Node | None, sibs: list[Node]) -> Place:
    tf = ix.doc(file).tf
    line = tf.line(part.entries[0][1])
    dash = len(line) - len(line.lstrip(" "))
    blank = blank_style(ix, part, file)
    if after is None:
        return Place("list", file, dash=dash, anchor=part.key_line, first=True, blank=blank)
    return Place("list", file, dash=dash, anchor=after.last, blank=blank)


def key_place(ix: Index, parent: Node) -> Place:
    doc = ix.doc(parent.file)
    spans = key_spans(doc.tf, parent.node, parent.last)
    by_name = {s.name: s for s in spans}
    span = by_name.get("items")
    if span is not None:
        value = span.value
        if isinstance(value, yaml.SequenceNode) and value.value:
            raise Refused(
                "NOT_ALLOWED",
                f"The items of {label(parent)} are written in a form that cannot be changed here.",
                items=[parent.id],
            )
    else:
        span = by_name.get("type")
    if span is None or span.last != span.first:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(parent)} is written in a form that cannot take items here.",
            items=[parent.id],
        )
    if doc.tf.line(span.first)[: span.column].strip():
        raise CannotWriteRefusal(parent)
    column = span.column
    dash = column + child_offset(ix, parent.file)
    blank = blank_style(ix, ListAt(parent.file, None, None, [], 0), parent.file)
    return Place(
        "key",
        parent.file,
        dash=dash,
        span=(span.first, span.last),
        key_column=column,
        blank=blank,
        parent=parent,
    )


def CannotWriteRefusal(node: Node) -> Refused:  # noqa: N802
    return Refused(
        "NOT_ALLOWED",
        f"{label(node)} is written in a form that cannot be changed here.",
        items=[node.id],
    )


def put(w: Writer, place: Place, entry: list[str], root: list[str] | None = None) -> None:
    """Write an item's lines (``entry``: as a list entry with its ``-`` at column 0; ``root``:
    as a file, for a new file) at ``place``."""
    if place.how == "file":
        newline = w.ix.newline
        lines = root if root is not None else entry_to_root(entry)
        w.created[place.path] = newline.join(lines) + newline
        return
    edits = w.of(place.file)
    w.receiving.append(place.file)
    lines = reindent(entry, place.dash)
    if place.how == "key":
        pad = " " * place.key_column
        edits.replace(place.span[0], place.span[1], [f"{pad}items:", *lines])
        return
    sep = [""] if place.blank else []
    if place.first:
        edits.insert_after(place.anchor, [*lines, *sep])
    else:
        edits.insert_after(place.anchor, [*sep, *lines])


def take(w: Writer, node: Node, also: list[Node] = ()) -> None:  # type: ignore[assignment]
    """Remove an item's lines (with those of ``also``, entries of the same list) from its file;
    an item of a ``wbs/`` file removes the file."""
    ix = w.ix
    if node.is_root:
        w.removed.append(node.file)
        return
    part = node.container
    assert part is not None
    gone_nodes = {id(n.node) for n in [node, *also]}
    w.losing.append(node.file)
    remove_entries(w, node.file, part, gone_nodes, node.parent, empty_for(ix, node))


def empty_for(ix: Index, node: Node) -> str:
    """What a list left empty becomes: a group's ``type: group``, plan.yaml's ``wbs: []``."""
    if node.kind == SERIES:
        return "[]"
    return "group" if node.parent is not None else "[]"


def remove_entries(
    w: Writer, file: str, part: ListAt, drop: set[int], owner: Node | None, empty: str
) -> None:
    """Remove the entries of ``part`` whose node is in ``drop`` (by ``id``) with one blank
    separator per run of entries; comment lines stay. An emptied list's key becomes
    ``type: group`` (``empty`` ``"group"``: a group without items) or ``key: []``."""
    tf = w.ix.doc(file).tf
    edits = w.of(file)
    entries = part.entries
    flags = [id(n) in drop for n, _, _ in entries]
    if all(flags):
        assert part.key is not None
        line = tf.line(line_of(part.key))
        column = int(part.key.start_mark.column)
        if line[:column].strip():
            raise CannotWriteRefusal(owner) if owner else Refused("NOT_ALLOWED", "cannot write")
        tail = line[column + len(str(part.key.value)) + 1 :]
        container = owner.node if owner is not None else w.ix.doc(file).root
        has_type = isinstance(container, yaml.MappingNode) and present(container, "type")
        if empty == "group" and has_type:
            edits.delete(line_of(part.key), line_of(part.key))
        elif empty == "group":
            edits.replace(
                line_of(part.key), line_of(part.key), [f"{line[:column]}type: group{tail}"]
            )
        else:
            edits.replace(
                line_of(part.key), line_of(part.key), [f"{line[:column]}{part.key.value}: []{tail}"]
            )
        for _, first, last in entries:
            edits.delete(first, last)
        return
    n = len(entries)
    i = 0
    while i < n:
        if not flags[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and flags[j + 1]:
            j += 1
        for k in range(i, j + 1):
            edits.delete(entries[k][1], entries[k][2])
            if k < j:  # blank lines between two entries removed: they go too
                for gap in range(entries[k][2] + 1, entries[k + 1][1]):
                    if tf.is_blank(gap):
                        edits.delete(gap, gap)
        first, last = entries[i][1], entries[j][2]
        if i > 0:
            if first - 1 > entries[i - 1][2] and tf.is_blank(first - 1):
                edits.delete(first - 1, first - 1)
        elif j + 1 < n and last + 1 < entries[j + 1][1] and tf.is_blank(last + 1):
            edits.delete(last + 1, last + 1)
        i = j + 1


# ============================================================================= add_item


def add_item(ctx: Ctx) -> Done:
    req = ctx.request
    ix = ctx.ix
    kind = str(req["kind"])
    name = str(req["name"])
    if not name.strip():
        raise Refused("INVALID_VALUE", "A name cannot be blank.")
    parent = parent_of(ctx, req.get("parent"))
    after, first = after_of(ctx, parent, req.get("place_after", MISSING), None)
    place = find_place(ctx, parent, after, first, None, name)
    above = above_point(ix, parent, after, first)
    tracks = [t for t in ix.tracks]
    new_id = new_item_id(kind, above, ix.used, tracks)
    origin = ctx.origin_text(req.get("origin"))
    values = [("id", new_id), ("name", name)]
    if kind != TASK:
        values.append(("type", kind))
    for key in ("objective", "description"):
        if req.get(key) is not None:
            values.append((key, str(req[key])))
    flow = place.how == "list" and kind != GROUP and all_flow(ix, parent, place)
    if flow:
        pairs = [(k, scalar(v, True)) for k, v in values]
        if origin is not None:
            pairs.append(("provenance", flow_mapping([("item", origin)])))
        entry = ["- " + flow_mapping(pairs)]
    else:
        body: list[str] = []
        for key, value in values:
            body += block_value_lines(key, value, 2)
        if origin is not None:
            body += ["  provenance:", f"    item: {origin}"]
        entry = ["- " + body[0][2:], *body[1:]]
    w = Writer(ix)
    put(w, place, entry)
    expect = {new_id: {"name": name, "_parent": parent.id if parent else None}}
    done = finish(ctx, w, new_id, expect=expect, added=new_id)
    done.answer["created_id"] = new_id
    return done


def all_flow(ix: Index, parent: Node | None, place: Place) -> bool:
    sibs = siblings(ix, parent, None)
    sibs = [s for s in sibs if s.file == place.file]
    return bool(sibs) and all(s.flow and not s.inline for s in sibs)


def parent_of(ctx: Ctx, ref: Any) -> Node | None:
    if ref is None:
        return None
    ix = ctx.ix
    node = ix.items.get(str(ref))
    if node is None:
        if str(ref) in ix.registry:
            raise wrong_kind(ix, str(ref), "a group")
        raise Refused("NOT_FOUND", f"There is no item {ref} in the plan.", items=[str(ref)])
    if node.kind != GROUP:
        raise Refused(
            "NOT_ALLOWED",
            f"{label(node)} is a {node.kind}: only a group has items.",
            items=[node.id],
        )
    return node


def after_of(
    ctx: Ctx, parent: Node | None, ref: Any, moving: Node | None
) -> tuple[Node | None, bool]:
    """``(sibling to go after, first)`` from ``place_after``."""
    if ref is MISSING:
        return None, False
    if ref is None:
        return None, True
    ix = ctx.ix
    node = ix.items.get(str(ref))
    if node is None:
        if str(ref) in ix.registry:
            raise wrong_kind(ix, str(ref), "a group, task or milestone")
        raise Refused("NOT_FOUND", f"There is no item {ref} in the plan.", items=[str(ref)])
    if node is moving and moving.parent is parent:
        return node, False  # directly after itself: where it is
    if node is moving or node not in (parent.children if parent is not None else ix.top):
        where = label(parent) if parent is not None else "the top level"
        raise Refused(
            "NOT_ALLOWED", f"{label(node)} is not directly under {where}.", items=[node.id]
        )
    return node, False


def above_point(
    ix: Index, parent: Node | None, after: Node | None, first: bool
) -> list[tuple[str, str]]:
    """``(id, kind)`` of the WBS items before the insertion point, in WBS order."""
    order = ix.order
    if after is not None:
        last = list(after.walk())[-1]
        stop = order.index(last) + 1
    elif first:
        stop = order.index(parent) + 1 if parent is not None else 0
    elif parent is not None:
        last = list(parent.walk())[-1]
        stop = order.index(last) + 1
    else:
        stop = len(order)
    return [(n.id, n.kind) for n in order[:stop]]


# ============================================================================= move_item


def move_item(ctx: Ctx) -> Done:
    req = ctx.request
    ix = ctx.ix
    node = wbs_item(ctx, str(req["id"]))
    parent = parent_of(ctx, req.get("parent"))
    p = parent
    while p is not None:
        if p is node:
            raise Refused(
                "NOT_ALLOWED",
                f"{label(node)} cannot move under itself or under one of its own items.",
                items=[node.id],
            )
        p = p.parent
    after, first = after_of(ctx, parent, req.get("place_after", MISSING), node)
    if after is node:
        return Done({"ok": True})
    editable(node)
    sibs = siblings(ix, parent, node)
    if not first and after is None:
        after = sibs[-1] if sibs else None
        first = after is None
    index = 0 if first else sibs.index(after) + 1  # type: ignore[arg-type]
    if parent is node.parent:
        now = parent.children if parent is not None else ix.top
        if now.index(node) == index:
            return Done({"ok": True})  # already there
    place = find_place(ctx, parent, after, first, node, node.name)
    w = Writer(ix)
    tf = ix.doc(node.file).tf
    if node.is_root and place.how == "file":
        if place.path == node.file:
            return Done({"ok": True})
        w.created[place.path] = ix.texts[node.file] or ""
        w.removed.append(node.file)
    else:
        entry = entry_lines(tf, node)
        root = None
        if place.how == "file" and node.flow:
            root = flow_root_lines(ix.doc(node.file), node.node)
        put(w, place, entry, root)
        take(w, node)
    expect = {node.id: {"_parent": parent.id if parent else None, "_index": index}}
    return finish(ctx, w, node.id, expect=expect, moved=node.id)


# ============================================================================= delete_item


def delete_item(ctx: Ctx) -> Done:
    req = ctx.request
    ix = ctx.ix
    ref = str(req["id"])
    node = ix.items.get(ref)
    if node is None:
        if ref in ix.registry:
            raise wrong_kind(ix, ref, "a group, task or milestone")
        if ref in ix.retired or isinstance(req.get("fingerprint"), str):
            return Done({"ok": True})  # already gone
        raise Refused("NOT_FOUND", f"There is no item {ref} in the plan.", items=[ref])
    check_print(ctx, node, None, None)
    editable(node)
    w = Writer(ix)
    removed = {n.id for n in node.walk()}
    take(w, node)
    # the sprint series in it go with it; a series' parent naming another deleted item goes
    in_it = [s for s in ix.series_order if s.parent is not None and s.parent.id in removed]
    by_list: dict[int, list[Node]] = {}
    for series in in_it:
        if series.inline:
            editable(series)
        by_list.setdefault(id(series.container), []).append(series)
    for group in by_list.values():
        part = group[0].container
        assert part is not None
        w.losing.append(group[0].file)
        remove_entries(w, group[0].file, part, {id(s.node) for s in group}, None, "[]")
    for series in ix.series_order:
        if series in in_it or series.parent_text not in removed:
            continue
        iw = ItemWrite(series, ix.doc(series.file))
        iw.text("parent", None)
        write_item(w, iw)
    gone_ids = removed | {s.id for s in in_it} | {t.id for s in in_it for t in s.children}
    return finish(ctx, w, node.id, expect={}, deleted=gone_ids, references=True)


# ============================================================================= finishing


def finish(
    ctx: Ctx,
    w: Writer,
    target: str,
    *,
    expect: Mapping[str, Mapping[str, Any]],
    added: str | None = None,
    moved: str | None = None,
    deleted: set[str] | None = None,
    references: bool = False,
) -> Done:
    """Apply the edits, read the files back, check the change and answer."""
    ix = ctx.ix
    try:
        changes = w.texts()
    except ValueError as exc:  # overlapping edits: a form this module does not handle
        raise Refused(
            "NOT_ALLOWED", f"The change cannot be written line by line ({exc})."
        ) from None
    if references and deleted:
        changes = complete_delete(ix, changes)
    new_texts = {**ix.texts, **changes}
    after = Index(new_texts)
    broken = [p for p in after.unreadable if p in changes]
    if broken:
        raise RuntimeError(f"the change would make {broken[0]} unreadable")
    verify(ix, after, expect, added, deleted or set())
    answer: dict[str, Any] = {"ok": True}
    items = written(ix, after, target, added, moved, deleted or set())
    if items:
        answer["items"] = items
    return Done(answer, changes, w.order(changes))


def complete_delete(ix: Index, changes: dict[str, str | None]) -> dict[str, str | None]:
    """References to the deleted items removed, their IDs retired (edits.dependents)."""
    from project_planner.edits.batch import PlanFiles
    from project_planner.edits.dependents import CannotRemove, after_delete

    before = PlanFiles(dict(ix.texts))
    after = before.changed(changes)
    try:
        extra = after_delete(before, after)
    except CannotRemove as exc:
        raise Refused("NOT_ALLOWED", f"{exc}.") from None
    return {**changes, **extra}


def verify(
    before: Index,
    after: Index,
    expect: Mapping[str, Mapping[str, Any]],
    added: str | None,
    deleted: set[str],
) -> None:
    """Read the result back: every ID kept (or added, or deleted) as intended, values set."""
    problems: list[str] = []
    old = {k: v[0] for k, v in before.registry.items()}
    new = {k: v[0] for k, v in after.registry.items()}
    for item_id, kind in old.items():
        if item_id in deleted:
            if item_id in new:
                problems.append(f"{item_id} is still there")
        elif item_id not in new:
            problems.append(f"{item_id} went")
        elif new[item_id] != kind:
            problems.append(f"{item_id} was a {kind}, now a {new[item_id]}")
    for item_id in new:
        if item_id not in old and item_id != added:
            problems.append(f"{item_id} appeared")
    for item_id, values in expect.items():
        node = after.node_of(item_id)
        if node is None:
            problems.append(f"{item_id} cannot be read back")
            continue
        for key, value in values.items():
            if key == "_parent":
                got = node.parent.id if node.parent is not None else None
                if got != value:
                    problems.append(f"{item_id} is under {got}, not {value}")
            elif key == "_index":
                sibs = node.parent.children if node.parent is not None else after.top
                if sibs.index(node) != value:
                    problems.append(f"{item_id} is at {sibs.index(node)}, not {value}")
            elif key == "after":
                pred, dep_type, lag = value
                dep = dep_entry(after, node, pred)
                if dep is None or dep.type != dep_type or dep.lag != lag:
                    problems.append(f"{item_id} after {pred} reads back wrong")
            elif key == "no_after":
                if dep_entry(after, node, value) is not None:
                    problems.append(f"{item_id} still depends on {value}")
            else:
                got = scalar_text(present(node.node, key))
                if got != value:
                    problems.append(f"{item_id}.{key} reads back as {got!r}, not {value!r}")
    if problems:
        raise Refused(
            "NOT_ALLOWED",
            "The change cannot be written line by line in these files ("
            + "; ".join(problems[:3])
            + "). Edit the file by hand.",
        )


def written(
    before: Index,
    after: Index,
    target: str,
    added: str | None,
    moved: str | None,
    deleted: set[str],
) -> list[dict[str, Any]]:
    """``ItemWritten`` of the target first, then every item added, changed or deleted."""
    old = {(n.kind, n.id): n for n in before.all_nodes()}
    new = {(n.kind, n.id): n for n in after.all_nodes()}
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(key: tuple[str, str], change: str) -> None:
        if key in seen:
            return
        seen.add(key)
        entry: dict[str, Any] = {"kind": key[0], "id": key[1], "change": change}
        if change != "deleted":
            fp = after.fingerprint(new[key])
            if fp is not None:
                entry["fingerprint"] = fp
        out.append(entry)

    for key in [k for k in new if k[1] == target] + [k for k in old if k[1] == target]:
        if key not in old:
            add(key, "added")
        elif key not in new:
            add(key, "deleted")
        else:
            add(key, "changed")
    for key, node in new.items():
        if key not in old:
            add(key, "added")
        elif before.fingerprint(old[key]) != after.fingerprint(node) or key[1] == moved:
            add(key, "changed")
    for key in old:
        if key not in new:
            add(key, "deleted")
    return out


# ============================================================================= entry point


OPERATIONS = {
    "add_item": add_item,
    "set_item": set_item,
    "move_item": move_item,
    "delete_item": delete_item,
    "set_sizing": set_sizing,
    "clear_sizing": clear_sizing,
    "add_dependency": add_dependency,
    "set_dependency": set_dependency,
    "remove_dependency": remove_dependency,
}


def run(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str,
    today: dt.date,
) -> tuple[int, dict[str, Any], dict[str, str | None], list[str]]:
    """Apply one WBS operation: ``(status, answer, changes, order)``."""
    ix = Index(texts)
    op = str(request.get("op"))
    if PLAN_FILE not in ix.docs:
        what = ix.unreadable.get(PLAN_FILE, "There is no readable plan.yaml")
        return 400, problem("FILE_NOT_READABLE", f"{what}. Fix the file first."), {}, []
    needed = [p for p in ix.unreadable if p == PLAN_FILE or is_wbs_file(p) or p in NEEDED]
    if needed:
        what = ix.unreadable[needed[0]]
        return 400, problem("FILE_NOT_READABLE", f"{what}. Fix the file first."), {}, []
    ctx = Ctx(ix, request, author, today)
    try:
        done = OPERATIONS[op](ctx)
    except Refused as exc:
        return 400, problem(exc.code, exc.message, **exc.extra), {}, []
    except Conflict as exc:
        return (
            409,
            {"conflict": {"item": exc.item, "yours": exc.yours, "theirs": exc.theirs}},
            {},
            [],
        )
    return 200, done.answer, done.changes, done.order


NEEDED = ("sprints.yaml", "backlog.yaml")


def problem(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"problem": {"code": code, "message": message, **extra}}


__all__ = ["MISSING", "OPERATIONS", "run"]
