"""Rewriting the references to sprint and backlog items: placements, dependencies, new lists.

* :func:`apply_placements` changes the ``placements`` of a sprint series (sprint ID -> item IDs).
* :func:`dependency_owners` finds the entries (WBS items, other series) whose ``after`` names
  given IDs, so that a removal can take those dependencies away too.
* :func:`append_block` adds a new top-level key at the end of a file.
* :func:`insert_entry_lines` puts rendered or moved entry lines into a list.
* :func:`block_with_child` rewrites a one-line parent entry in block style with its first child.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence

import yaml

from project_planner.edits._yaml import (
    Doc,
    get,
    inline,
    is_null,
    key_text,
    pairs,
    scalar,
    text_value,
)
from project_planner.edits.sprints._lines import content_end, indent_of, key_spans, line_of
from project_planner.edits.sprints._model import Item, ListRef, Model
from project_planner.edits.sprints._write import (
    WBS_ORDER,
    Lines,
    Raw,
    Session,
    Target,
    Unwritable,
    _bare_key_line,
)
from project_planner.planfiles.fingerprint import entry_spans, entry_start

__all__ = [
    "append_block",
    "apply_placements",
    "block_with_child",
    "dependency_owners",
    "insert_entry_lines",
    "reindent",
]

SKIP_FILES = ("requirements.yaml", "register.yaml")


# ----------------------------------------------------------------------------- placements


def _sprint_sort_key(model: Model, series: Item, sprint: str) -> tuple[int, int]:
    found = model.sprint_owner(sprint)
    if found is None or found[0] not in series.children["tracks"].items:
        return (10_000, 0)
    return (series.children["tracks"].items.index(found[0]), found[1])


def _list_text(ids: Sequence[str]) -> str:
    return "[" + ", ".join(scalar(i, flow=True) for i in ids) + "]"


def apply_placements(
    session: Session, series: Item, changes: Mapping[str, Sequence[str] | None]
) -> bool:
    """Set the item list of sprints of ``series`` (``None`` or empty removes the sprint's key).

    Returns True when anything is written. Sprints are kept in track and number order.
    """
    model = session.model
    current = model.placements(series)
    merged = dict(current)
    for sprint, ids in changes.items():
        if ids:
            merged[sprint] = list(ids)
        else:
            merged.pop(sprint, None)
    if merged == current:
        return False
    node = get(series.node, "placements")
    tf = series.doc.tf
    order = sorted(merged, key=lambda s: _sprint_sort_key(model, series, s))
    existing_order = list(current)
    keep_order = [s for s in existing_order if s in merged]
    for sprint in order:
        if sprint not in keep_order:
            later = [
                k
                for k in keep_order
                if _sprint_sort_key(model, series, k) > _sprint_sort_key(model, series, sprint)
            ]
            keep_order.insert(keep_order.index(later[0]) if later else len(keep_order), sprint)
    if node is None and not series.node.flow_style:
        lines = ["placements:"] + [
            f"  {key_text(s, flow=False)}: {_list_text(merged[s])}" for s in keep_order
        ]
        session.set_key(series, "placements", Lines(tuple(lines)))
        return True
    flow_all = series.node.flow_style or not isinstance(node, yaml.MappingNode) or node.flow_style
    if flow_all:
        if not merged:
            session.set_key(series, "placements", None)
        else:
            text = (
                "{"
                + ", ".join(
                    f"{key_text(s, flow=True)}: {_list_text(merged[s])}" for s in keep_order
                )
                + "}"
            )
            session.set_key(series, "placements", Raw(text))
        return True
    spans = key_spans(tf, series.node, series.last + 1)
    pfirst, plast, _, _ = spans["placements"]
    if not merged:
        session.edits(series.file).delete(pfirst, plast)
        return True
    edits = session.edits(series.file)
    assert isinstance(node, yaml.MappingNode)
    inner = key_spans(tf, node, plast + 1)
    column = int(node.value[0][0].start_mark.column)
    pad = " " * column
    for sprint in changes:
        if sprint in inner:
            first, last, _, value = inner[sprint]
            if sprint not in merged:
                edits.delete(first, last)
            elif isinstance(value, yaml.SequenceNode) and not value.flow_style:
                dash = indent_of(tf.line(line_of(value.value[0]))) if value.value else column + 2
                new = [f"{pad}{key_text(sprint, flow=False)}:"] + [
                    f"{' ' * dash}- {scalar(i, flow=False)}" for i in merged[sprint]
                ]
                edits.replace(first, last, new)
            else:
                edits.replace(
                    first,
                    last,
                    [f"{pad}{key_text(sprint, flow=False)}: {_list_text(merged[sprint])}"],
                )
        elif sprint in merged:
            line = f"{pad}{key_text(sprint, flow=False)}: {_list_text(merged[sprint])}"
            following = [
                k
                for k in inner
                if k in keep_order and keep_order.index(k) > keep_order.index(sprint)
            ]
            if following:
                anchor = min(inner[k][0] for k in following) - 1
            else:
                anchor = max(last for _, last, _, _ in inner.values())
            edits.insert_after(anchor, [line])
    return True


# ----------------------------------------------------------------------------- dependencies


def _walk(doc: Doc, file: str) -> Iterator[Target]:
    if doc.root is None:
        return
    yield from _walk_mapping(doc, file, doc.root, 1, len(doc.tf.lines))


def _walk_mapping(
    doc: Doc, file: str, node: yaml.MappingNode, first: int, last: int
) -> Iterator[Target]:
    yield Target(doc, node, first, last, WBS_ORDER, file)
    if node.flow_style:
        return
    entries = list(pairs(node))
    for i, (_, _knode, value) in enumerate(entries):
        stop = line_of(entries[i + 1][1]) if i + 1 < len(entries) else last + 1
        if isinstance(value, yaml.SequenceNode) and not value.flow_style:
            lines = doc.tf.lines
            starts = [entry_start(lines, line_of(n)) for n in value.value]
            spans = entry_spans(lines, starts, stop)
            for child, (a, b) in zip(value.value, spans, strict=True):
                if isinstance(child, yaml.MappingNode):
                    yield from _walk_mapping(doc, file, child, a, b)


def _names(node: yaml.MappingNode) -> set[str]:
    after = get(node, "after")
    out: set[str] = set()
    if isinstance(after, yaml.SequenceNode):
        for entry in after.value:
            pred = (
                text_value(get(entry, "item"))
                if isinstance(entry, yaml.MappingNode)
                else text_value(entry)
            )
            if pred:
                out.add(pred)
    return out


def dependency_owners(model: Model, ids: frozenset[str]) -> list[tuple[Target, str]]:
    """Entries whose ``after`` names one of ``ids``, with the ID of each (every plan file)."""
    out: list[tuple[Target, str]] = []
    for file, doc in model.docs.items():
        if file in SKIP_FILES:
            continue
        for target in _walk(doc, file):
            if _names(target.node) & ids:
                owner = text_value(get(target.node, "id")) or ""
                out.append((target, owner))
        nested = [t for t in _walk(doc, file) if t.node.flow_style]
        # a flow mapping inside another flow mapping cannot be told apart by line
        for target in nested:
            for _, _, value in pairs(target.node):
                if _contains_after(value, ids):
                    raise Unwritable(
                        f"{file} writes an entry with a dependency inside another entry on one "
                        "line; write one entry per line to change it here"
                    )
    return out


def _contains_after(node: yaml.Node, ids: frozenset[str]) -> bool:
    if isinstance(node, yaml.MappingNode):
        if _names(node) & ids:
            return True
        return any(_contains_after(v, ids) for _, v in node.value)
    if isinstance(node, yaml.SequenceNode):
        return any(_contains_after(v, ids) for v in node.value)
    return False


# ----------------------------------------------------------------------------- new lines


def append_block(session: Session, file: str, lines: list[str]) -> None:
    """Add ``lines`` at the end of ``file`` (after a blank line when the file has content)."""
    tf = session.model.doc(file).tf
    count = len(tf.lines)
    if count == 0:
        session.edits(file).insert_after(0, lines)
        return
    blank = tf.is_blank(count)
    session.edits(file).insert_after(count, lines if blank else ["", *lines])


def insert_entry_lines(
    session: Session, ref: ListRef, lines: list[str], after: Item | None | str
) -> None:
    """Insert already rendered entry ``lines`` (dash at ``ref.dash``) into the list ``ref``."""
    edits = session.edits(ref.file)
    if ref.is_flow and ref.has_entries:
        raise Unwritable(
            f"the {ref.key} list is written on one line ([...]); write one entry per line "
            "to change it here"
        )
    if not ref.has_entries:
        edits.replace(ref.key_first, ref.key_last, [_bare_key_line(ref.doc, ref), *lines])
        return
    if after is None:
        anchor = ref.key_first
    elif isinstance(after, Item):
        anchor = after.last
    else:
        anchor = ref.spans[-1][1]
    edits.insert_after(anchor, lines)


def reindent(lines: Sequence[str], delta: int) -> list[str]:
    """``lines`` moved ``delta`` columns right (left when negative); blank lines stay empty."""
    out: list[str] = []
    for line in lines:
        if not line.strip():
            out.append("")
        elif delta >= 0:
            out.append(" " * delta + line)
        else:
            out.append(line[min(-delta, indent_of(line)) :])
    return out


def block_with_child(session: Session, parent: Item, child_lines: Sequence[str]) -> None:
    """Rewrite a parent written on one line in block style, with ``items:`` and the child.

    ``child_lines`` are the child entry's lines with its dash at the parent's key column + 2
    (``block_with_child`` takes care of ``items:`` itself).
    """
    doc = parent.doc
    dash = indent_of(doc.tf.line(parent.first))
    column = dash + 2
    lines: list[str] = []
    for name, _, value in pairs(parent.node):
        if name == "items":
            continue
        if name == "provenance":
            continue
        lines.append(f"{' ' * column}{key_text(name, flow=False)}: {inline(doc, value)}")
    prov = get(parent.node, "provenance")
    items_block = [f"{' ' * column}items:", *child_lines]
    if prov is not None and not is_null(prov):
        lines += items_block
        lines.append(f"{' ' * column}provenance: {inline(doc, prov)}")
    else:
        lines += items_block
    lines[0] = " " * dash + "- " + lines[0].lstrip(" ")
    session.edits(parent.file).replace(parent.first, parent.last, lines)


__all__ += ["content_end"]
