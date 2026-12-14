"""The twelve sprint and backlog operations of ``contract/edit.schema.json``.

Each handler reads the request (already checked by :mod:`project_planner.edits.sprints.schema`),
locates the items it names, refuses (:class:`Refused`, 400), reports a conflict (:class:`Conflict`,
409) or records its line edits in the :class:`~project_planner.edits.sprints._write.Session`.
:func:`project_planner.edits.sprints.apply_sprint_edit` runs one and builds the answer.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import yaml

from project_planner.edits._provenance import by_for, provenance_entry
from project_planner.edits._yaml import get, is_null
from project_planner.edits.sprints._ids import new_numbered_id, new_track_id
from project_planner.edits.sprints._model import BACKLOG, SERIES, TRACK, Item, ListRef, Model
from project_planner.edits.sprints._refs import (
    append_block,
    apply_placements,
    block_with_child,
    dependency_owners,
    insert_entry_lines,
    reindent,
)
from project_planner.edits.sprints._values import (
    ValueProblem,
    check_date,
    check_estimate,
    check_focus,
    check_percent,
    check_weeks,
)
from project_planner.edits.sprints._write import (
    Lines,
    Members,
    Raw,
    Ref,
    Session,
    Txt,
    Unwritable,
    Value,
    add_entry,
    delete_entry,
    entries_flow,
    render_entry,
    retire_ids,
)
from project_planner.planfiles.model import BACKLOG_FILE, SPRINTS_FILE

__all__ = ["Conflict", "Ctx", "HANDLERS", "Refused"]

_CONFLICT_KIND = {SERIES: "sprint_series", TRACK: "track", BACKLOG: "backlog_item"}
_WRITTEN_KIND = _CONFLICT_KIND


class Refused(Exception):
    """The edit is refused (400); nothing is written."""

    def __init__(
        self,
        code: str,
        message: str,
        items: Sequence[str] = (),
        *,
        dependents: Sequence[dict[str, str]] | None = None,
        item: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.items = list(items)
        self.dependents = dependents
        self.item = item


class Conflict(Exception):
    """The item was changed or removed by someone else (409); nothing is written."""

    def __init__(self, kind: str, item_id: str, yours: str | None, theirs: str | None) -> None:
        super().__init__(f"conflict on {item_id}")
        self.body: dict[str, Any] = {
            "item": {"kind": kind, "id": item_id},
            "yours": yours,
            "theirs": theirs,
        }


@dataclass
class Ctx:
    """One operation being applied."""

    model: Model
    session: Session
    request: Mapping[str, Any]
    author: str
    today: dt.date
    used: frozenset[str]
    max_percent: Decimal
    created: list[str] = field(default_factory=list)
    written: list[tuple[str, str, str]] = field(default_factory=list)
    """``(kind, id, change)``; ``change`` ``added``, ``changed`` or ``deleted``."""
    maybe: list[tuple[str, str]] = field(default_factory=list)
    """Items that count as changed only when their own lines changed."""

    def entry(self, origin: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """The provenance entry of the request's origin, or ``None`` without one."""
        origin = origin if origin is not None else self.request.get("origin")
        if origin is None:
            return None
        return provenance_entry(origin, by=by_for(origin["kind"], self.author), on=self.today)

    def add(self, kind: str, item_id: str, change: str) -> None:
        self.written.append((_WRITTEN_KIND.get(kind, kind), item_id, change))

    def touch(self, kind: str, item_id: str) -> None:
        self.maybe.append((_WRITTEN_KIND.get(kind, kind), item_id))


# ----------------------------------------------------------------------------- locating


_NOUN = {SERIES: "sprint series", TRACK: "track", BACKLOG: "backlog item"}


def _locate(
    ctx: Ctx,
    kind: str,
    item_id: str,
    fingerprint: str | None,
    *,
    yours: str | None = None,
    field_name: str | None = None,
    gone_ok: bool = False,
) -> Item | None:
    model = ctx.model
    item = model.by_id.get(item_id)
    if item is not None and item.kind != kind:
        found = {SERIES: "a sprint series", TRACK: "a track", BACKLOG: "a backlog item"}[item.kind]
        raise Refused("NOT_FOUND", f"{item_id} is {found}, not a {_NOUN[kind]}.", [item_id])
    if item is None and item_id in model.wbs:
        raise Refused("NOT_FOUND", f"{item_id} is a plan item, not a {_NOUN[kind]}.", [item_id])
    if item is None:
        if gone_ok:
            return None
        if fingerprint is not None:
            raise Conflict(_CONFLICT_KIND[kind], item_id, yours, None)
        raise Refused("NOT_FOUND", f"There is no {_NOUN[kind]} {item_id} in the plan.", [item_id])
    if fingerprint is not None and not item.frozen and item.fingerprint != fingerprint:
        theirs = item.value(field_name) if field_name else item.name
        raise Conflict(_CONFLICT_KIND[kind], item_id, yours, theirs)
    return item


def _writable(item: Item) -> None:
    if item.frozen:
        raise Unwritable(
            f"{item.id} is in a list written on one line ([...]); write one entry per line "
            "to change it here"
        )


def _nonblank(text: str, what: str) -> str:
    if not text.strip():
        raise ValueProblem(f"The {what} cannot be empty.")
    return text.strip() if what == "name" else text


def _group(ctx: Ctx, ident: str) -> str:
    wbs = ctx.model.wbs.get(ident)
    if wbs is None:
        raise Refused("NOT_FOUND", f"There is no group {ident} in the plan.", [ident])
    if wbs.kind != "group":
        raise Refused(
            "NOT_ALLOWED",
            f"{ident} is a {wbs.kind}, not a group: a series sits in a group.",
            [ident],
        )
    return ident


def _track(ctx: Ctx, ident: str) -> Item:
    found = ctx.model.find(TRACK, ident)
    if found is None:
        raise Refused("NOT_FOUND", f"There is no track {ident} in the plan.", [ident])
    return found


def _members(ctx: Ctx, members: Sequence[Mapping[str, Any]]) -> Members:
    seen: set[str] = set()
    out: list[tuple[str, str | None]] = []
    for member in members:
        person = member["person"]
        if person not in ctx.model.people:
            raise Refused("NOT_FOUND", f"There is no person {person} in the plan.", [person])
        if person in seen:
            raise ValueProblem(f"{person} is listed twice in the team.")
        seen.add(person)
        percent = member.get("percent")
        out.append((person, None if percent is None else check_percent(percent, ctx.max_percent)))
    return Members(tuple(out))


def _needs_confirmation(ctx: Ctx, item: Item, what: str) -> None:
    """Refuse with ``NEEDS_CONFIRMATION`` when something depends on ``item`` (D65).

    The lookup is M07's (``edits.dependents.DEPENDENTS``), the one the batch engine uses, so a
    direct call and a call through ``apply_change`` give the same dependents.
    """
    # imported here: edits.dependents imports edits.batch, which imports edits._validate
    from project_planner.edits.batch import PlanFiles
    from project_planner.edits.dependents import DEPENDENTS

    if ctx.request.get("confirmed") is True:
        return
    found = DEPENDENTS[str(ctx.request["op"])](PlanFiles(ctx.model.texts), ctx.request)
    deps = found.dependents if found else []
    if not deps:
        return
    shown = "; ".join(f"{d['id']} ({d['how']})" for d in deps[:6])
    more = f" and {len(deps) - 6} more" if len(deps) > 6 else ""
    name = item.name or item.id
    raise Refused(
        "NEEDS_CONFIRMATION",
        f"{what} {item.id} ({name}) is used by: {shown}{more}. Removing it takes those along; "
        "ask the owner, then send the request again with confirmed: true.",
        [item.id],
        dependents=deps,
        item={"id": item.id, "name": name},
    )


def _field_origin(ctx: Ctx, key: str, value: object, item: Item) -> None:
    """The provenance entry of ``key``: the request's origin, or none for a removed value."""
    entry = ctx.entry() if value is not None else None
    ctx.session.set_prov(item, key, entry)


# ----------------------------------------------------------------------------- series


def _series_position(ctx: Ctx) -> tuple[ListRef | None, Item | None | str, list[str]]:
    model = ctx.model
    req = ctx.request
    lists = model.series_lists
    if "place_after" in req:
        target = req["place_after"]
        if target is None:
            return (lists[0] if lists else None), None, []
        sibling = model.find(SERIES, target)
        if sibling is None:
            raise Refused("NOT_FOUND", f"There is no sprint series {target} to go after.", [target])
        _writable(sibling)
        ids = [s.id for s in model.series]
        return sibling.container, sibling, ids[: ids.index(sibling.id) + 1]
    with_entries = [r for r in lists if r.has_entries]
    ref = (with_entries or lists)[-1] if lists else None
    return ref, "last", [s.id for s in model.series]


def op_add_series(ctx: Ctx) -> None:
    req = ctx.request
    name = _nonblank(req["name"], "name")
    length = check_weeks(req["sprint_length"])
    fields: list[tuple[str, Value]] = []
    new_id = new_numbered_id("S-", [], ())
    ref, after, above = _series_position(ctx)
    new_id = new_numbered_id("S-", above, ctx.used | ctx.model.all_ids)
    fields.append(("id", Ref(new_id)))
    fields.append(("name", Txt(name)))
    if "description" in req:
        fields.append(("description", Txt(_nonblank(req["description"], "description"))))
    if req.get("parent") is not None:
        fields.append(("parent", Ref(_group(ctx, req["parent"]))))
    fields.append(("sprint_length", Ref(length)))
    if "start" in req:
        fields.append(("start", Raw(check_date(req["start"]))))
    if "focus_factor" in req:
        fields.append(("focus_factor", Raw(check_focus(req["focus_factor"]))))
    entry = ctx.entry()
    prov = {"item": entry} if entry is not None else {}
    if ref is None:
        lines = ["sprint_series:", *render_entry(fields, prov, 2, flow=False)]
        append_block(ctx.session, SPRINTS_FILE, lines)
    else:
        add_entry(ctx.session, ref, fields, prov, after=after)
    ctx.created.append(new_id)
    ctx.add(SERIES, new_id, "added")


def op_set_series(ctx: Ctx) -> None:
    req = ctx.request
    key, value = req["field"], req["value"]
    item = _locate(ctx, SERIES, req["id"], req.get("fingerprint"), yours=value, field_name=key)
    assert item is not None
    _writable(item)
    new: Value | None
    if key == "name":
        if value is None:
            raise Refused("NOT_ALLOWED", "A sprint series needs a name; it cannot be removed.")
        new = Txt(_nonblank(value, "name"))
    elif key == "description":
        new = None if value is None else Txt(_nonblank(value, "description"))
    elif key == "parent":
        new = None if value is None else Ref(_group(ctx, value))
    elif key == "sprint_length":
        if value is None:
            raise Refused("NOT_ALLOWED", "A sprint series needs a sprint length; use set it.")
        new = Ref(check_weeks(value))
    elif key == "start":
        after = get(item.node, "after")
        if value is not None and isinstance(after, yaml.SequenceNode) and after.value:
            raise Refused(
                "NOT_ALLOWED",
                f"{item.id} starts after other items, so it cannot also have a fixed start. "
                "Remove its dependencies first.",
                [item.id],
            )
        new = None if value is None else Raw(check_date(value))
    else:
        new = None if value is None else Raw(check_focus(value))
    ctx.session.set_key(item, key, new)
    _field_origin(ctx, key, new, item)
    ctx.touch(SERIES, item.id)


def op_remove_series(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    item = _locate(ctx, SERIES, req["id"], req.get("fingerprint"), gone_ok=True)
    if item is None:
        return
    _writable(item)
    _needs_confirmation(ctx, item, "The sprint series")
    tracks = list(item.children["tracks"].items)
    ids = frozenset({item.id})
    for target, owner in dependency_owners(model, ids):
        if target.node is item.node:
            continue
        ctx.session.drop_dependencies(target, ids)
        kind = (
            "sprint_series"
            if owner in model.by_id and model.by_id[owner].kind == SERIES
            else (model.wbs[owner].kind if owner in model.wbs else "task")
        )
        ctx.written.append((kind, owner, "changed"))
    track_ids = {t.id for t in tracks}
    for entry in model.backlog:
        if entry.value("track") in track_ids:
            _drop_track_key(ctx, entry)
    delete_entry(ctx.session, item)
    retire_ids(ctx.session, [item.id, *(t.id for t in tracks)])
    ctx.add(SERIES, item.id, "deleted")
    for track in tracks:
        ctx.add(TRACK, track.id, "deleted")


def _drop_track_key(ctx: Ctx, entry: Item) -> None:
    _writable(entry)
    ctx.session.set_key(entry, "track", None)
    ctx.session.set_prov(entry, "track", None)
    ctx.add(BACKLOG, entry.id, "changed")


# ----------------------------------------------------------------------------- tracks


def op_add_track(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    series = _locate(ctx, SERIES, req["series"], req.get("fingerprint"), yours=req["name"])
    assert series is not None
    _writable(series)
    name = _nonblank(req["name"], "name")
    ref = series.children["tracks"]
    after: Item | None | str = "last"
    if "place_after" in req:
        if req["place_after"] is None:
            after = None
        else:
            sibling = _track(ctx, req["place_after"])
            if sibling.parent is not series:
                raise Refused(
                    "NOT_ALLOWED",
                    f"Track {sibling.id} is not in {series.id}, so a track cannot go after it.",
                    [sibling.id],
                )
            after = sibling
    new_id = new_track_id(set(ctx.used | model.all_ids), [t.id for t in model.tracks])
    fields: list[tuple[str, Value]] = [("id", Ref(new_id)), ("name", Txt(name))]
    if "description" in req:
        fields.append(("description", Txt(_nonblank(req["description"], "description"))))
    if "members" in req:
        fields.append(("members", _members(ctx, req["members"])))
    entry = ctx.entry()
    prov = {"item": entry} if entry is not None else {}
    if ref.key_node is None:
        if series.node.flow_style:
            raise Unwritable(
                f"{series.id} is written on one line; write one key per line to add tracks"
            )
        lines = ["tracks:", *render_entry(fields, prov, 2, flow=False)]
        ctx.session.set_key(series, "tracks", Lines(tuple(lines)))
    else:
        add_entry(ctx.session, ref, fields, prov, after=after)
    ctx.created.append(new_id)
    ctx.add(TRACK, new_id, "added")
    ctx.touch(SERIES, series.id)


def op_set_track(ctx: Ctx) -> None:
    req = ctx.request
    if not any(k in req for k in ("name", "description", "members")):
        raise Refused("INVALID_REQUEST", "set_track needs a name, a description or members to set.")
    item = _locate(ctx, TRACK, req["id"], req.get("fingerprint"), yours=req.get("name"))
    assert item is not None
    _writable(item)
    if "name" in req:
        value = Txt(_nonblank(req["name"], "name"))
        ctx.session.set_key(item, "name", value)
        _field_origin(ctx, "name", value, item)
    if "description" in req:
        desc = req["description"]
        new = None if desc is None else Txt(_nonblank(desc, "description"))
        ctx.session.set_key(item, "description", new)
        _field_origin(ctx, "description", new, item)
    if "members" in req:
        members = _members(ctx, req["members"])
        ctx.session.set_key(item, "members", members)
        _field_origin(ctx, "members", members, item)
    ctx.touch(TRACK, item.id)


def op_remove_track(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    item = _locate(ctx, TRACK, req["id"], req.get("fingerprint"), gone_ok=True)
    if item is None:
        return
    _writable(item)
    series = model.series_of(item)
    if len(series.children["tracks"].items) <= 1:
        raise Refused(
            "NOT_ALLOWED",
            f"{item.id} is the last track of {series.id}; a series needs a track. "
            "Remove the series instead.",
            [item.id, series.id],
        )
    _needs_confirmation(ctx, item, "The track")
    placed = {
        sprint: None
        for sprint in model.placements(series)
        if (owner := model.sprint_owner(sprint)) is not None and owner[0] is item
    }
    if placed and apply_placements(ctx.session, series, placed):
        ctx.touch(SERIES, series.id)
    for entry in model.backlog:
        if entry.value("track") == item.id:
            _drop_track_key(ctx, entry)
    delete_entry(ctx.session, item)
    retire_ids(ctx.session, [item.id])
    ctx.add(TRACK, item.id, "deleted")


# ----------------------------------------------------------------------------- backlog


def _has_estimate(item: Item) -> bool:
    value = get(item.node, "estimate")
    return value is not None and not is_null(value)


def _backlog_parent(ctx: Ctx, ident: str | None, *, moving: Item | None = None) -> Item | None:
    if ident is None:
        return None
    parent = ctx.model.find(BACKLOG, ident)
    if parent is None:
        raise Refused("NOT_FOUND", f"There is no backlog item {ident} to go under.", [ident])
    if parent.level >= 2:
        raise Refused(
            "NOT_ALLOWED",
            f"{ident} is a sub-feature: the backlog has three levels (epic, feature, "
            "sub-feature), so nothing goes under it.",
            [ident],
        )
    if _has_estimate(parent):
        raise Refused(
            "NOT_ALLOWED",
            f"{ident} has an estimate of its own; an item with sub-items is the sum of theirs. "
            "Remove its estimate first.",
            [ident],
        )
    return parent


def _backlog_position(
    ctx: Ctx, parent: Item | None, *, skip: Item | None = None
) -> tuple[ListRef | None, Item | None | str, int]:
    """The list, the sibling to go after (``None`` first, ``"last"``) and the index in the
    depth-first order of the backlog where the new item goes."""
    model = ctx.model
    req = ctx.request
    flat = model.backlog
    if parent is None:
        lists = model.backlog_lists
        if "place_after" not in req:
            with_entries = [r for r in lists if r.has_entries]
            ref = (with_entries or lists)[-1] if lists else None
            return ref, "last", len(flat)
        if req["place_after"] is None:
            return (lists[0] if lists else None), None, 0
    ref = parent.children["items"] if parent is not None else None
    if "place_after" not in req:
        assert parent is not None
        return ref, "last", flat.index(parent) + 1 + len(list(parent.descendants()))
    if req["place_after"] is None:
        assert parent is not None
        return ref, None, flat.index(parent) + 1
    sibling = ctx.model.find(BACKLOG, req["place_after"])
    if sibling is None:
        raise Refused(
            "NOT_FOUND",
            f"There is no backlog item {req['place_after']} to go after.",
            [req["place_after"]],
        )
    wanted = parent.id if parent is not None else None
    actual = sibling.parent.id if sibling.parent is not None else None
    if actual != wanted:
        raise Refused(
            "NOT_ALLOWED",
            f"{sibling.id} is not directly under {wanted or 'the top level'}, so an item "
            "cannot go directly after it there.",
            [sibling.id],
        )
    _writable(sibling)
    if sibling is skip:
        raise Refused("NOT_ALLOWED", f"{sibling.id} cannot go after itself.", [sibling.id])
    return sibling.container, sibling, flat.index(sibling) + 1 + len(list(sibling.descendants()))


def _child_dash(parent: Item) -> int:
    """Column of the ``-`` of the entries of a parent's (new) ``items`` list."""
    first = parent.doc.tf.line(parent.first)
    return len(first) - len(first.lstrip(" ")) + 4


def _put_under(
    ctx: Ctx,
    parent: Item | None,
    ref: ListRef | None,
    after: Item | None | str,
    render: Callable[[int, bool], list[str]],
) -> None:
    """Write an entry (``render(dash, flow)``) at its place in the list of ``parent``'s items."""
    session = ctx.session
    if parent is None:
        if ref is None:
            append_block(session, BACKLOG_FILE, ["backlog:", *render(2, False)])
            return
        insert_entry_lines(session, ref, render(ref.dash, entries_flow(ref)), after)
        return
    assert ref is not None
    _writable(parent)
    if ref.key_node is not None:
        if parent.node.flow_style:
            raise Unwritable(
                f"{parent.id} is written on one line with its sub-items; write one entry per line "
                "to change it here"
            )
        insert_entry_lines(session, ref, render(ref.dash, entries_flow(ref)), after)
        return
    if parent.node.flow_style:
        inner = get(parent.node, "items")
        if inner is not None and not is_null(inner) and getattr(inner, "value", None):
            raise Unwritable(
                f"{parent.id} is written on one line with its sub-items; write one entry per line "
                "to change it here"
            )
        block_with_child(session, parent, render(_child_dash(parent), False))
        return
    lines = ["items:", *render(2, False)]
    session.set_key(parent, "items", Lines(tuple(lines)))


def op_add_backlog_item(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    name = _nonblank(req["name"], "name")
    parent = _backlog_parent(ctx, req.get("parent"))
    ref, after, position = _backlog_position(ctx, parent)
    level = 0 if parent is None else parent.level + 1
    above = [b.id for b in model.backlog[:position] if b.level == level]
    default = ("E-", "F-", "SF-")[level]
    new_id = new_numbered_id(default, above, ctx.used | model.all_ids)
    fields: list[tuple[str, Value]] = [("id", Ref(new_id)), ("name", Txt(name))]
    if "description" in req:
        fields.append(("description", Txt(_nonblank(req["description"], "description"))))
    if "estimate" in req:
        fields.append(("estimate", Ref(check_estimate(req["estimate"]))))
    if "track" in req:
        fields.append(("track", Ref(_track(ctx, req["track"]).id)))
    entry = ctx.entry()
    prov = {"item": entry} if entry is not None else {}
    _put_under(
        ctx, parent, ref, after, lambda dash, flow: render_entry(fields, prov, dash, flow=flow)
    )
    ctx.created.append(new_id)
    ctx.add(BACKLOG, new_id, "added")
    if parent is not None:
        ctx.touch(BACKLOG, parent.id)


def op_set_backlog_item(ctx: Ctx) -> None:
    req = ctx.request
    key, value = req["field"], req["value"]
    item = _locate(ctx, BACKLOG, req["id"], req.get("fingerprint"), yours=value, field_name=key)
    assert item is not None
    _writable(item)
    new: Value | None
    if key == "name":
        if value is None:
            raise Refused("NOT_ALLOWED", "A backlog item needs a name; it cannot be removed.")
        new = Txt(_nonblank(value, "name"))
    elif key == "description":
        new = None if value is None else Txt(_nonblank(value, "description"))
    elif key == "estimate":
        if value is not None and item.subitems:
            raise Refused(
                "NOT_ALLOWED",
                f"{item.id} has sub-items: its estimate is the sum of theirs. "
                "Estimate the sub-items instead.",
                [item.id],
            )
        new = None if value is None else Ref(check_estimate(value))
    else:
        new = None if value is None else Ref(_track(ctx, value).id)
    ctx.session.set_key(item, key, new)
    _field_origin(ctx, key, new, item)
    ctx.touch(BACKLOG, item.id)


def _height(item: Item) -> int:
    below = [d.level for d in item.descendants()]
    return max(below) - item.level if below else 0


def op_move_backlog_item(ctx: Ctx) -> None:
    req = ctx.request
    item = _locate(ctx, BACKLOG, req["id"], req.get("fingerprint"))
    assert item is not None
    _writable(item)
    parent = _backlog_parent(ctx, req["parent"])
    if parent is not None and (parent is item or parent in set(item.descendants())):
        raise Refused(
            "NOT_ALLOWED",
            f"{item.id} cannot go under itself or under one of its own sub-items.",
            [item.id],
        )
    new_level = 0 if parent is None else parent.level + 1
    if new_level + _height(item) > 2:
        raise Refused(
            "NOT_ALLOWED",
            f"{item.id} with its sub-items would be deeper than a sub-feature there; the backlog "
            "has three levels.",
            [item.id],
        )
    ref, after, _ = _backlog_position(ctx, parent, skip=item)
    # an item already at the place it is sent to stays where it is
    if ref is item.container:
        assert ref is not None
        siblings = [s for s in ref.items if s is not item]
        if after is None:
            index = 0
        elif isinstance(after, str):  # "last"
            index = len(siblings)
        else:
            index = siblings.index(after) + 1
        if siblings[:index] + [item] + siblings[index:] == ref.items:
            return
    tf = item.doc.tf
    first_line = tf.line(item.first)
    old_dash = len(first_line) - len(first_line.lstrip(" "))
    text = tf.lines[item.first - 1 : item.last]
    items_ref = parent.children["items"] if parent is not None else None
    if (
        parent is not None
        and items_ref is not None
        and items_ref.key_node is None
        and not parent.node.flow_style
    ):
        ctx.session.set_key(parent, "items", Lines(("items:", *reindent(text, 2 - old_dash))))
    else:
        _put_under(ctx, parent, ref, after, lambda dash, flow: reindent(text, dash - old_dash))
    old_parent = item.parent
    delete_entry(ctx.session, item)
    ctx.touch(BACKLOG, item.id)
    if old_parent is not None:
        ctx.touch(BACKLOG, old_parent.id)
    if parent is not None:
        ctx.touch(BACKLOG, parent.id)


def op_delete_backlog_item(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    item = _locate(ctx, BACKLOG, req["id"], req.get("fingerprint"), gone_ok=True)
    if item is None:
        return
    _writable(item)
    _needs_confirmation(ctx, item, "The backlog item")
    below = list(item.descendants())
    ids = {item.id, *(d.id for d in below)}
    for series in model.series:
        changes: dict[str, list[str] | None] = {}
        for sprint, placed in model.placements(series).items():
            kept = [i for i in placed if i not in ids]
            if kept != placed:
                changes[sprint] = kept
        if changes and apply_placements(ctx.session, series, changes):
            ctx.touch(SERIES, series.id)
    parent = item.parent
    delete_entry(ctx.session, item)
    retire_ids(ctx.session, [item.id, *(d.id for d in below)])
    ctx.add(BACKLOG, item.id, "deleted")
    for sub in below:
        ctx.add(BACKLOG, sub.id, "deleted")
    if parent is not None:
        ctx.touch(BACKLOG, parent.id)


# ----------------------------------------------------------------------------- placements


def _unplace_everywhere(
    ctx: Ctx, item_id: str, keep: str | None = None
) -> list[tuple[Item, dict[str, list[str] | None]]]:
    out: list[tuple[Item, dict[str, list[str] | None]]] = []
    for series in ctx.model.series:
        changes: dict[str, list[str] | None] = {}
        for sprint, placed in ctx.model.placements(series).items():
            if sprint != keep and item_id in placed:
                changes[sprint] = [i for i in placed if i != item_id]
        if changes:
            out.append((series, changes))
    return out


def op_place_item(ctx: Ctx) -> None:
    req = ctx.request
    model = ctx.model
    item = _locate(ctx, BACKLOG, req["item"], None)
    assert item is not None
    if item.subitems:
        raise Refused(
            "NOT_ALLOWED",
            f"{item.id} has sub-items; place its sub-items instead.",
            [item.id],
        )
    sprint = req["sprint"]
    owner = model.sprint_owner(sprint)
    if owner is None:
        raise Refused(
            "NOT_FOUND",
            f"There is no sprint {sprint}: no track has an ID that starts it "
            "(a sprint is its track's ID and a number, such as A3).",
            [sprint],
        )
    series = model.series_of(owner[0])
    fingerprint = req.get("fingerprint")
    if fingerprint is not None and not series.frozen and series.fingerprint != fingerprint:
        raise Conflict("sprint_series", series.id, sprint, series.name)
    _writable(series)
    current = model.placements(series).get(sprint, [])
    changes: dict[str, list[str] | None] = {}
    if item.id not in current:
        changes[sprint] = [*current, item.id]
    done: list[Item] = []
    others = _unplace_everywhere(ctx, item.id, keep=sprint)
    for other, other_changes in others:
        if other is series:
            changes.update(other_changes)
        else:
            _writable(other)
            if apply_placements(ctx.session, other, other_changes):
                done.append(other)
    if changes and apply_placements(ctx.session, series, changes):
        done.append(series)
    for changed in done:
        ctx.touch(SERIES, changed.id)


def op_unplace_item(ctx: Ctx) -> None:
    req = ctx.request
    item = _locate(ctx, BACKLOG, req["item"], None)
    assert item is not None
    holders = _unplace_everywhere(ctx, item.id)
    fingerprint = req.get("fingerprint")
    if holders and fingerprint is not None:
        series = holders[0][0]
        if not series.frozen and series.fingerprint != fingerprint:
            raise Conflict("sprint_series", series.id, None, series.name)
    for series, changes in holders:
        _writable(series)
        if apply_placements(ctx.session, series, changes):
            ctx.touch(SERIES, series.id)


HANDLERS: dict[str, Callable[[Ctx], None]] = {
    "add_series": op_add_series,
    "set_series": op_set_series,
    "remove_series": op_remove_series,
    "add_track": op_add_track,
    "set_track": op_set_track,
    "remove_track": op_remove_track,
    "add_backlog_item": op_add_backlog_item,
    "set_backlog_item": op_set_backlog_item,
    "move_backlog_item": op_move_backlog_item,
    "delete_backlog_item": op_delete_backlog_item,
    "place_item": op_place_item,
    "unplace_item": op_unplace_item,
}
