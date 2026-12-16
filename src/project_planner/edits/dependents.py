"""Two-step deletion (D65): what depends on an item, and what goes with it once confirmed.

* :data:`DEPENDENTS` - op name -> lookup ``(files, request) -> Dependents | None`` for every
  delete or removal that others can depend on. The engine (:func:`project_planner.edits.api.
  apply_change`) calls it before the operation unless ``confirmed: true``; any dependent makes
  the answer ``400 NEEDS_CONFIRMATION`` (:func:`needs_confirmation`) and nothing is written.
  The lookups read the plan loaded from the texts in memory, so in a batch they see what the
  earlier operations did (a person taken off every task first deletes without asking).

  =====================  =======================================================================
  ``delete_item``         the items under it and the series in it ("under G-IT, deleted with
                          it"), and every item, series or deliverable not deleted with it that
                          names one of them (a dependency, ``produced_by``, ``milestone``)
  ``delete_person``       the tasks they are on ("assigned 50%") and the tracks they are a member
                          of ("member of track C")
  ``remove_series``       items depending on it, backlog items placed in its sprints, backlog
                          items whose ``track`` is one of its tracks
  ``remove_track``        backlog items placed in its sprints or whose ``track`` it is
  ``delete_backlog_item`` its sub-items, and the placements of it or of them (``id`` is the
                          sprint, as ``Dependent`` says)
  =====================  =======================================================================

  ``delete_requirement``, ``delete_rows``, ``remove_column``, ``remove_dependency``,
  ``remove_assignment``, ``remove_need`` and ``unplace_item`` have nothing depending on them.

* :func:`after_delete` - run by the engine after every delete or removal: the plan item IDs the
  operation deleted (an ``id`` written before and nowhere after) have every reference left to
  them removed from the plan files (:func:`remove_references`) and are added to ``retired_ids``
  in ``plan.yaml`` (:func:`retire`). Both leave a file alone when the operation did it already.

Only the lines concerned change: an entry of a block list is its lines; a list written on one
line is written again on one line without the entry (the others as written); a key whose list
becomes empty is removed. A reference inside a mapping written on one line rewrites that mapping
on its line.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from typing import Any

import yaml

from project_planner.edits._text import LineEdits, TextFile
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    get,
    inline,
    is_null,
    last_line,
    parse_doc,
    scalar,
    text_value,
)
from project_planner.edits.batch import (
    Dependents,
    PlanFiles,
    Step,
    defined_ids,
)
from project_planner.planfiles.fingerprint import entry_spans, entry_start
from project_planner.planfiles.model import (
    PLAN_FILE,
    REGISTER_FILE,
    REQUIREMENTS_DIR,
    REQUIREMENTS_FILE,
    WbsItemKind,
)

__all__ = [
    "DEPENDENTS",
    "CannotRemove",
    "after_delete",
    "backlog_item_dependents",
    "deleted_ids",
    "needs_confirmation",
    "person_dependents",
    "remove_references",
    "retire",
    "series_dependents",
    "track_dependents",
    "wbs_item_dependents",
]

_SHOWN = 10
"""Dependents named in the message (all of them are in ``dependents``)."""


# ============================================================================= lookups


def _number(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text


_HOW = {
    "FS": "starts after {p}",
    "SS": "starts when {p} starts",
    "FF": "finishes after {p}",
    "SF": "finishes after {p} starts",
}


def _dep_how(dep: Any) -> str:
    return _HOW.get(str(dep.type), "starts after {p}").format(p=dep.pred_id)


def _dependencies(plan: Any) -> list[Any]:
    """Every dependency (sprint series' too), by the WBS order of the successor."""
    children: dict[str | None, list[Any]] = {}
    for node in plan.project.nodes:
        children.setdefault(node.parent_id, []).append(node)
    position: dict[str, int] = {}

    def down(parent: str | None) -> None:
        for node in sorted(children.get(parent, ()), key=lambda n: n.order):
            position[node.id] = len(position)
            down(node.id)

    down(None)
    deps = [*plan.project.dependencies, *plan.series_dependencies]
    return sorted(
        deps, key=lambda d: (position.get(d.succ_id, len(position)), position.get(d.pred_id, 0))
    )


def wbs_item_dependents(files: PlanFiles, request: Mapping[str, Any]) -> Dependents | None:
    """``delete_item``: what is deleted with a group, task or milestone, and what names it."""
    item_id = str(request.get("id", ""))
    plan = files.plan()
    info = plan.wbs.get(item_id)
    if info is None or info.kind not in (
        WbsItemKind.GROUP,
        WbsItemKind.TASK,
        WbsItemKind.MILESTONE,
    ):
        return None
    nodes = {n.id: n for n in plan.project.nodes}
    children: dict[str, list[Any]] = {}
    for node in plan.project.nodes:
        if node.parent_id is not None:
            children.setdefault(node.parent_id, []).append(node)
    deleted: list[str] = []

    def down(parent: str) -> None:
        for child in sorted(children.get(parent, ()), key=lambda n: n.order):
            deleted.append(child.id)
            down(child.id)

    down(item_id)
    gone = {item_id, *deleted}
    out: list[dict[str, str]] = []
    for child in deleted:
        if plan.wbs[child].kind is WbsItemKind.TRACK:
            continue  # part of its series
        out.append(
            {"id": child, "name": nodes[child].name, "how": f"under {item_id}, deleted with it"}
        )
    names = {n.id: n.name for n in plan.project.nodes}
    seen: set[tuple[str, str]] = set()
    for dep in _dependencies(plan):
        if (
            dep.pred_id in gone
            and dep.succ_id not in gone
            and (dep.succ_id, dep.pred_id) not in seen
        ):
            seen.add((dep.succ_id, dep.pred_id))
            out.append(
                {
                    "id": dep.succ_id,
                    "name": names.get(dep.succ_id, dep.succ_id),
                    "how": _dep_how(dep),
                }
            )
    for deliverable in plan.deliverables:
        for task in deliverable.produced_by:
            if task in gone:
                out.append(
                    {"id": deliverable.id, "name": deliverable.name, "how": f"produced by {task}"}
                )
        if deliverable.milestone_id in gone:
            out.append(
                {
                    "id": deliverable.id,
                    "name": deliverable.name,
                    "how": f"delivered at {deliverable.milestone_id}",
                }
            )
    # M03: a series deleted with the group takes its sprints and tracks: the backlog items
    # placed in them or forecast in its tracks depend on it too.
    for series in plan.sprint_series:
        if series.id in gone:
            found = series_dependents(files, {"id": series.id})
            for dependent in found.dependents if found is not None else ():
                if dependent["how"].startswith(("placed in", "forecast in")):
                    out.append(dependent)  # dependencies on the series are listed above
    return Dependents({"id": item_id, "name": nodes[item_id].name}, out)


def person_dependents(files: PlanFiles, request: Mapping[str, Any]) -> Dependents | None:
    """``delete_person``: the tasks they are on and the tracks they are a member of."""
    person_id = str(request.get("id", ""))
    plan = files.plan()
    if person_id not in plan.people:
        return None
    names = {n.id: n.name for n in plan.project.nodes}
    person = next(r for r in plan.project.resources if r.id == person_id)
    out: list[dict[str, str]] = []
    percents = {(a.task_id, a.resource_id): a.percent for a in plan.project.assignments}
    for key in plan.assignments:  # in file order
        task_id, _, who = key.rpartition("/")
        if who == person_id:
            out.append(
                {
                    "id": task_id,
                    "name": names.get(task_id, task_id),
                    "how": f"assigned {_number(percents[(task_id, who)])}%",
                }
            )
    for series in plan.sprint_series:
        for track in series.tracks:
            if any(m.person_id == person_id for m in track.members):
                out.append(
                    {"id": track.id, "name": track.name, "how": f"member of track {track.id}"}
                )
    return Dependents({"id": person_id, "name": person.name}, out)


def _sprint_track(sprint_id: str, tracks: Iterable[str]) -> str | None:
    for track in sorted(tracks, key=len, reverse=True):
        rest = sprint_id[len(track) :]
        if sprint_id.startswith(track) and rest.isdigit():
            return track
    return None


def series_dependents(files: PlanFiles, request: Mapping[str, Any]) -> Dependents | None:
    """``remove_series``: items after it, items placed in its sprints or forecast in its tracks."""
    series_id = str(request.get("id", ""))
    plan = files.plan()
    series = next((s for s in plan.sprint_series if s.id == series_id), None)
    if series is None:
        return None
    names = {n.id: n.name for n in plan.project.nodes}
    backlog = {b.id: b for b in plan.backlog}
    out: list[dict[str, str]] = []
    for dep in _dependencies(plan):
        if dep.pred_id == series_id:
            out.append(
                {
                    "id": dep.succ_id,
                    "name": names.get(dep.succ_id, dep.succ_id),
                    "how": _dep_how(dep),
                }
            )
    for placement in series.placements:
        item = backlog.get(placement.item_id)
        out.append(
            {
                "id": placement.item_id,
                "name": item.name if item else placement.item_id,
                "how": f"placed in sprint {placement.sprint_id}",
            }
        )
    tracks = {t.id for t in series.tracks}
    for item in plan.backlog:
        if item.track_id in tracks and _explicit_track(files, item.id):
            out.append(
                {"id": item.id, "name": item.name, "how": f"forecast in track {item.track_id}"}
            )
    return Dependents({"id": series_id, "name": series.name}, out)


def track_dependents(files: PlanFiles, request: Mapping[str, Any]) -> Dependents | None:
    """``remove_track``: backlog items placed in its sprints or whose ``track`` it is."""
    track_id = str(request.get("id", ""))
    plan = files.plan()
    found = [(s, t) for s in plan.sprint_series for t in s.tracks if t.id == track_id]
    if not found:
        return None
    series, track = found[0]
    backlog = {b.id: b for b in plan.backlog}
    out: list[dict[str, str]] = []
    tracks = [t.id for t in series.tracks]
    for placement in series.placements:
        if _sprint_track(placement.sprint_id, tracks) == track_id:
            item = backlog.get(placement.item_id)
            out.append(
                {
                    "id": placement.item_id,
                    "name": item.name if item else placement.item_id,
                    "how": f"placed in sprint {placement.sprint_id}",
                }
            )
    for item in plan.backlog:
        if item.track_id == track_id and _explicit_track(files, item.id):
            out.append({"id": item.id, "name": item.name, "how": f"forecast in track {track_id}"})
    return Dependents({"id": track_id, "name": track.name}, out)


def backlog_item_dependents(files: PlanFiles, request: Mapping[str, Any]) -> Dependents | None:
    """``delete_backlog_item``: its sub-items and the placements of it or of them."""
    item_id = str(request.get("id", ""))
    plan = files.plan()
    backlog = {b.id: b for b in plan.backlog}
    if item_id not in backlog:
        return None
    under: list[str] = []

    def down(parent: str) -> None:
        for item in plan.backlog:
            if item.parent_id == parent:
                under.append(item.id)
                down(item.id)

    down(item_id)
    out = [
        {"id": b, "name": backlog[b].name, "how": f"under {item_id}, deleted with it"}
        for b in under
    ]
    gone = {item_id, *under}
    for series in plan.sprint_series:
        for placement in series.placements:
            if placement.item_id in gone:
                out.append(
                    {
                        "id": placement.sprint_id,
                        "name": f"Sprint {placement.sprint_id} of {series.name}",
                        "how": f"{placement.item_id} placed in sprint {placement.sprint_id}",
                    }
                )
    return Dependents({"id": item_id, "name": backlog[item_id].name}, out)


def _explicit_track(files: PlanFiles, item_id: str) -> bool:
    """Whether the backlog item writes ``track`` itself (not inherited from its parent)."""
    for name in files.names:
        text = files.text(name) or ""
        if item_id not in text or "track" not in text:
            continue
        try:
            root = yaml.compose(text.lstrip("﻿"), Loader=yaml.SafeLoader)
        except yaml.YAMLError:
            continue
        stack = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, yaml.MappingNode):
                if text_value(get(node, "id")) == item_id and get(node, "track") is not None:
                    return True
                stack.extend(v for _, v in node.value)
            elif isinstance(node, yaml.SequenceNode):
                stack.extend(node.value)
    return False


DEPENDENTS: dict[str, Callable[[PlanFiles, Mapping[str, Any]], Dependents | None]] = {
    "delete_item": wbs_item_dependents,
    "delete_person": person_dependents,
    "remove_series": series_dependents,
    "remove_track": track_dependents,
    "delete_backlog_item": backlog_item_dependents,
}
"""Op name -> what depends on the item it would delete or remove (see the module docstring)."""


def needs_confirmation(found: Dependents) -> Step:
    """The ``400 NEEDS_CONFIRMATION`` answer for ``found`` (nothing written)."""
    item = found.item
    listed = "; ".join(f"{d['name']} ({d['id']}) {d['how']}" for d in found.dependents[:_SHOWN])
    more = len(found.dependents) - _SHOWN
    if more > 0:
        listed += f"; and {more} more"
    count = len(found.dependents)
    message = (
        f"{item['name']} ({item['id']}) has {count} dependent{'s' if count != 1 else ''}: "
        f"{listed}. Confirmed, the deletion takes "
        f"{'them' if count != 1 else 'it'} away with it, or removes "
        f"{'their' if count != 1 else 'its'} reference to {item['id']}. Ask the owner first, "
        "then send the change again with confirmed: true. Nothing was saved."
    )
    return Step.refused(
        "NEEDS_CONFIRMATION",
        message,
        items=[item["id"]],
        dependents=[dict(d) for d in found.dependents],
        item=dict(item),
    )


# ============================================================================= after a deletion


class CannotRemove(Exception):
    """A reference is written in a form that cannot be changed line by line (``NOT_ALLOWED``)."""


def _plan_file(name: str) -> bool:
    return name not in (REQUIREMENTS_FILE, REGISTER_FILE) and not (
        name.startswith(REQUIREMENTS_DIR + "/")
    )


def deleted_ids(before: PlanFiles, after: PlanFiles) -> dict[str, str]:
    """ID -> kind of every plan item written in ``before`` and in no file of ``after``."""
    changed = [
        n
        for n in dict.fromkeys([*before.texts, *after.texts])
        if _plan_file(n) and before.text(n) != after.text(n)
    ]
    gone: dict[str, str] = {}
    for name in changed:
        old = defined_ids(name, before.text(name) or "")
        new = defined_ids(name, after.text(name) or "")
        for item_id, kind in old.items():
            if item_id not in new:
                gone[item_id] = kind
    for name in changed:  # moved to another changed file
        for item_id in defined_ids(name, after.text(name) or ""):
            gone.pop(item_id, None)
    if gone:
        for name in after.names:
            if name in changed or not _plan_file(name):
                continue
            text = after.text(name) or ""
            if any(item_id in text for item_id in gone):
                for item_id in defined_ids(name, text):
                    gone.pop(item_id, None)
    return gone


def after_delete(before: PlanFiles, after: PlanFiles) -> dict[str, str | None]:
    """The changes that complete a deletion: references to the deleted items removed and their
    IDs retired in ``plan.yaml``. Empty when nothing was deleted (or it was done already).

    Raises:
        CannotRemove: a reference cannot be removed line by line.
    """
    gone = deleted_ids(before, after)
    if not gone:
        return {}
    changes = remove_references(after, gone)
    plan_text = after.changed(changes).text(PLAN_FILE)
    if plan_text is not None:
        retired = retire(plan_text, list(gone))
        if retired != plan_text:
            changes[PLAN_FILE] = retired
    return changes


# ----------------------------------------------------------------------------- retired_ids


def retire(text: str, ids: Iterable[str]) -> str:
    """``plan.yaml`` with ``ids`` added to its top-level ``retired_ids`` (written on one line
    when new or when written on one line; one ``- ID`` per line when written so).

    Raises:
        CannotRemove: ``retired_ids`` is not a list.
    """
    try:
        doc = parse_doc(PLAN_FILE, text)
        part = doc.list_part("retired_ids")
    except NotReadable as exc:
        raise CannotRemove(f"{exc}; fix plan.yaml first") from None
    written = [text_value(e.node) for e in part.entries]
    new = [i for i in dict.fromkeys(ids) if i not in written]
    if not new:
        return text
    edits = LineEdits(doc.tf)
    tf = doc.tf
    if not part.present:
        count = len(tf.lines)
        lead = [""] if count and tf.line(count).strip() else []
        edits.insert_after(count, [*lead, "retired_ids: " + _flow_list(new)])
    elif part.is_block:
        dash = doc.dash_column(part)
        edits.insert_after(
            part.entries[-1].last, [" " * dash + "- " + scalar(i, False) for i in new]
        )
    else:
        assert part.value is not None
        items = [inline(doc, e.node) for e in part.entries] + [scalar(i, True) for i in new]
        _splice(doc, edits, part.value, "[" + ", ".join(items) + "]")
    return edits.apply()[0].text


def _flow_list(ids: list[str]) -> str:
    return "[" + ", ".join(scalar(i, True) for i in ids) + "]"


# ----------------------------------------------------------------------------- references

_LISTS = {"after": "item", "people": "person", "members": "person", "produced_by": None}
_SCALARS = ("milestone", "track")


class _Plan:
    """The removals found in one file: entries of lists, pairs of mappings, flow nodes to redo."""

    def __init__(self, doc: Doc, gone: Mapping[str, str]) -> None:
        self.doc = doc
        self.gone = gone
        self.tracks = [i for i, k in gone.items() if k == "track"]
        self.drop_entries: set[int] = set()  # id() of sequence entries to drop
        self.drop_pairs: set[int] = set()  # id() of key nodes whose pair is dropped
        self.touched: set[int] = set()  # id() of collections that lose something

    def names_gone(self, entry: yaml.Node, key: str | None) -> bool:
        if isinstance(entry, yaml.ScalarNode):
            return text_value(entry) in self.gone
        if key is not None and isinstance(entry, yaml.MappingNode):
            return text_value(get(entry, key)) in self.gone
        return False

    def sprint_gone(self, sprint: str) -> bool:
        return any(sprint.startswith(t) and sprint[len(t) :].isdigit() for t in self.tracks)

    def find(self, node: yaml.Node, top: bool) -> bool:
        """Mark removals under ``node``; True when anything under it changes."""
        changed = False
        if isinstance(node, yaml.MappingNode):
            for key_node, value in node.value:
                key = key_node.value if isinstance(key_node, yaml.ScalarNode) else None
                if (
                    key in _LISTS
                    and not (top and key == "people")
                    and isinstance(value, yaml.SequenceNode)
                ):
                    dropped = [e for e in value.value if self.names_gone(e, _LISTS[key])]
                    if dropped:
                        changed = True
                        if len(dropped) == len(value.value):
                            self.drop_pairs.add(id(key_node))
                        else:
                            self.drop_entries.update(id(e) for e in dropped)
                            self.touched.add(id(value))
                    continue
                if key in _SCALARS and text_value(value) in self.gone:
                    self.drop_pairs.add(id(key_node))
                    changed = True
                    continue
                if key == "placements" and isinstance(value, yaml.MappingNode):
                    if self._placements(value):
                        changed = True
                        if all(id(k) in self.drop_pairs for k, _ in value.value):
                            self.drop_pairs.add(id(key_node))
                    continue
                if self.find(value, False):
                    changed = True
            if changed:
                self.touched.add(id(node))
        elif isinstance(node, yaml.SequenceNode):
            for entry in node.value:
                if self.find(entry, False):
                    changed = True
            if changed:
                self.touched.add(id(node))
        return changed

    def _placements(self, mapping: yaml.MappingNode) -> bool:
        changed = False
        for key_node, value in mapping.value:
            sprint = text_value(key_node) or ""
            if self.sprint_gone(sprint):
                self.drop_pairs.add(id(key_node))
                changed = True
                continue
            if isinstance(value, yaml.SequenceNode):
                dropped = [e for e in value.value if self.names_gone(e, None)]
                if not dropped:
                    continue
                changed = True
                if len(dropped) == len(value.value):
                    self.drop_pairs.add(id(key_node))
                else:
                    self.drop_entries.update(id(e) for e in dropped)
                    self.touched.add(id(value))
        if changed:
            self.touched.add(id(mapping))
        return changed

    # ------------------------------------------------------------------ rendering

    def render(self, node: yaml.Node) -> str:
        """A flow node written on one line without what is dropped."""
        doc = self.doc
        if id(node) not in self.touched:
            return inline(doc, node)
        if isinstance(node, yaml.SequenceNode):
            kept = [self.render(e) for e in node.value if id(e) not in self.drop_entries]
            return "[" + ", ".join(kept) + "]"
        assert isinstance(node, yaml.MappingNode)
        kept = [
            f"{inline(doc, k)}: {self.render(v)}"
            for k, v in node.value
            if id(k) not in self.drop_pairs
        ]
        return "{" + ", ".join(kept) + "}"

    def emit(self, node: yaml.Node, edits: LineEdits) -> None:
        """Record the line edits of the removals under ``node`` (a block node)."""
        if id(node) not in self.touched:
            return
        if getattr(node, "flow_style", False):
            _splice(self.doc, edits, node, self.render(node))
            return
        if isinstance(node, yaml.MappingNode):
            items = list(node.value)
            for i, (key_node, value) in enumerate(items):
                if id(key_node) in self.drop_pairs:
                    stop = _line(items[i + 1][0]) if i + 1 < len(items) else None
                    self._drop_pair(node, key_node, value, stop, edits)
                else:
                    self.emit(value, edits)
        elif isinstance(node, yaml.SequenceNode):
            lines = self.doc.tf.lines
            starts = [entry_start(lines, _line(e)) for e in node.value]
            spans = entry_spans(lines, starts, _end(node, self.doc.tf) + 1)
            for entry, (first, last) in zip(node.value, spans, strict=True):
                if id(entry) in self.drop_entries:
                    edits.delete(first, last)
                else:
                    self.emit(entry, edits)

    def _drop_pair(
        self,
        mapping: yaml.MappingNode,
        key_node: yaml.Node,
        value: yaml.Node,
        stop: int | None,
        edits: LineEdits,
    ) -> None:
        tf = self.doc.tf
        first = _line(key_node)
        last = _end(value, tf) if not is_null(value) else first
        if stop is not None:
            last = min(last, stop - 1)
        last = _content_end(tf, first, max(first, last), int(key_node.start_mark.column))
        line = tf.line(first)
        if line.lstrip(" ").startswith("- "):
            raise CannotRemove(
                f"{self.doc.name} line {first}: '{key_node.value}' is the first key of its entry; "
                "write the entry's id first to change it here"
            )
        edits.delete(first, last)


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


def _end(node: yaml.Node, tf: TextFile | None = None) -> int:
    """Last line of ``node``. A nested block collection ends where the next token starts,
    which may be further right than column 0: the line of that token is not part of it."""
    end = node.end_mark
    line, column = int(end.line), int(end.column)
    block = isinstance(node, (yaml.SequenceNode, yaml.MappingNode)) and not node.flow_style
    if (
        block
        and tf is not None
        and column > 0
        and line > int(node.start_mark.line)
        and line < len(tf.lines)
        and not tf.lines[line][:column].strip()
    ):
        return line
    return last_line(node)


def _content_end(tf: TextFile, first: int, last: int, column: int) -> int:
    """``last`` moved up past blank lines and comments indented no deeper than ``column``."""
    while last > first:
        text = tf.line(last)
        stripped = text.strip()
        indent = len(text) - len(text.lstrip(" "))
        if not stripped or (stripped.startswith("#") and indent <= column):
            last -= 1
            continue
        break
    return last


def _splice(doc: Doc, edits: LineEdits, node: yaml.Node, new: str) -> None:
    """Replace ``node``'s source (from its start to its end mark) with ``new``."""
    tf = doc.tf
    first, last = _line(node), int(node.end_mark.line) + 1
    head = tf.line(first)[: int(node.start_mark.column)]
    tail = tf.line(last)[int(node.end_mark.column) :]
    edits.replace(first, last, [head + new + tail])


def remove_references(files: PlanFiles, gone: Mapping[str, str]) -> dict[str, str | None]:
    """New texts of the plan files that name a deleted item (ID -> kind in ``gone``).

    Removed: dependency entries (``after``), people on tasks and in track ``members``,
    ``produced_by`` entries, ``milestone`` and ``track`` keys, placements of deleted backlog
    items and the placements of a deleted track's sprints.

    Raises:
        CannotRemove: a reference cannot be removed line by line.
    """
    changes: dict[str, str | None] = {}
    for name in files.names:
        if not _plan_file(name):
            continue
        text = files.text(name) or ""
        if not any(item_id in text for item_id in gone):
            continue
        try:
            doc = parse_doc(name, text)
        except NotReadable:
            continue  # a file the loader leaves out: nothing in it counts
        if doc.root is None:
            continue
        found = _Plan(doc, gone)
        if not found.find(doc.root, name == PLAN_FILE):
            continue
        edits = LineEdits(doc.tf)
        found.emit(doc.root, edits)
        if not edits.empty:
            new = edits.apply()[0].text
            if new != text:
                changes[name] = new
    return changes
