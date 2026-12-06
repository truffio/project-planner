"""Editing ``wbs/*.yaml`` and ``plan.yaml`` for the migration, touching only the lines concerned.

* :func:`strip_links` removes every WBS item's ``requirements`` key and the
  ``requirements`` entry of its ``provenance`` (the provenance of the link goes with it); a
  ``provenance`` left with nothing else is removed too. Every other byte stays as it was:
  comments, spacing, line endings, a BOM, a missing final line break.
* :func:`set_format` changes the ``format`` value of ``plan.yaml`` and nothing else.

The files are located with PyYAML's node marks (the same parser the loader uses), and the
text is changed by cutting character ranges out of it; nothing is re-dumped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml

from project_planner.edits._text import TextFile
from project_planner.migrate._render import MigrationError

__all__ = ["Dropped", "set_format", "strip_links"]

_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_MAX_SHOWN = 100


@dataclass(frozen=True, slots=True)
class Dropped:
    """One thing removed from a WBS file: where it was and what it said."""

    file: str
    line: int
    item_id: str
    text: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.item_id}: {self.text}"


def _compose(file: str, text: str) -> tuple[TextFile, yaml.Node | None]:
    tf = TextFile.parse(text)
    try:
        return tf, yaml.compose(tf.body, Loader=_LOADER)
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        raise MigrationError(f"{file} is not readable YAML ({problem}); fix it first") from exc


def _pairs(node: yaml.MappingNode) -> list[tuple[str, yaml.Node, yaml.Node]]:
    return [(str(k.value), k, v) for k, v in node.value if isinstance(k, yaml.ScalarNode)]


def _get(node: yaml.Node | None, name: str) -> yaml.Node | None:
    if isinstance(node, yaml.MappingNode):
        for key, _, value in _pairs(node):
            if key == name:
                return value
    return None


def _line_offsets(tf: TextFile) -> list[int]:
    """Character offset in ``tf.body`` of the start of each line, plus the end of the text."""
    offsets = [0]
    for line, ending in zip(tf.lines, tf.endings, strict=True):
        offsets.append(offsets[-1] + len(line) + len(ending))
    return offsets


def _content_end_line(node: yaml.Node) -> int:
    """The last line (0-based) that holds text of ``node`` (trailing blank lines not counted)."""
    if isinstance(node, yaml.ScalarNode):
        end = node.end_mark
        if node.style in ("|", ">") and int(end.column) == 0:
            return int(end.line) - 1
        return int(end.line)
    if isinstance(node, yaml.CollectionNode) and node.flow_style:
        return int(node.end_mark.line)
    children: list[yaml.Node] = []
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            children += [key, value]
    elif isinstance(node, yaml.SequenceNode):
        children = list(node.value)
    if not children:
        return int(node.start_mark.line)
    return max(_content_end_line(c) for c in children)


class _Links:
    """Finds what to remove (as sets of key names per mapping) and cuts it out of the text."""

    def __init__(self, file: str, tf: TextFile) -> None:
        self.file = file
        self.tf = tf
        self.src = tf.body
        self.offsets = _line_offsets(tf)
        self.remove: dict[int, set[str]] = {}  # id(mapping node) -> keys to remove
        self.nodes: dict[int, yaml.MappingNode] = {}
        self.dirty: set[int] = set()  # nodes that hold an edit, or have one below them
        self.dropped: list[Dropped] = []

    # ------------------------------------------------------------------ finding

    def item(self, node: yaml.Node) -> None:
        if not isinstance(node, yaml.MappingNode):
            return
        names = {name for name, _, _ in _pairs(node)}
        item_id = str(getattr(_get(node, "id"), "value", "?"))
        if "requirements" in names:
            self._drop(node, "requirements", item_id)
        prov = _get(node, "provenance")
        if isinstance(prov, yaml.MappingNode) and "requirements" in {n for n, _, _ in _pairs(prov)}:
            if {n for n, _, _ in _pairs(prov)} == {"requirements"}:
                self._drop(node, "provenance", item_id)
            else:
                self._drop(prov, "requirements", item_id, "provenance.")
                self.mark(node)
        items = _get(node, "items")
        if isinstance(items, yaml.SequenceNode):
            for child in items.value:
                self.item(child)
                if id(child) in self.dirty:
                    self.mark(node)
                    self.mark(items)

    def mark(self, node: yaml.Node) -> None:
        self.dirty.add(id(node))

    def _drop(self, owner: yaml.MappingNode, key: str, item_id: str, prefix: str = "") -> None:
        self.remove.setdefault(id(owner), set()).add(key)
        self.nodes[id(owner)] = owner
        self.mark(owner)
        pair = next(p for p in _pairs(owner) if p[0] == key)
        first = int(pair[1].start_mark.line)
        last = _content_end_line(pair[2])
        shown = " ".join(self.tf.line(n + 1).strip() for n in range(first, last + 1))
        if len(shown) > _MAX_SHOWN:
            shown = shown[: _MAX_SHOWN - 3] + "..."
        self.dropped.append(Dropped(self.file, first + 1, item_id, prefix + shown))

    # ------------------------------------------------------------------ cutting

    def splices(self, node: yaml.Node) -> list[tuple[int, int, str]]:
        if id(node) not in self.dirty:
            return []
        if isinstance(node, yaml.CollectionNode) and node.flow_style:
            text = self._flow(node)
            return [(int(node.start_mark.index), int(node.end_mark.index), text)]
        out: list[tuple[int, int, str]] = []
        if isinstance(node, yaml.MappingNode):
            out += self._block_removals(node)
            removed = self.remove.get(id(node), set())
            for key, _, value in _pairs(node):
                if key not in removed:
                    out += self.splices(value)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                out += self.splices(child)
        return out

    def _flow(self, node: yaml.Node) -> str:
        """A flow collection written again without what is removed (kept parts as written)."""
        if id(node) not in self.dirty:
            return self.src[int(node.start_mark.index) : int(node.end_mark.index)]
        if isinstance(node, yaml.SequenceNode):
            return "[" + ", ".join(self._flow(c) for c in node.value) + "]"
        assert isinstance(node, yaml.MappingNode)
        removed = self.remove.get(id(node), set())
        parts = [
            self.src[int(k.start_mark.index) : int(k.end_mark.index)] + ": " + self._flow(v)
            for name, k, v in _pairs(node)
            if name not in removed
        ]
        return "{" + ", ".join(parts) + "}"

    def _block_removals(self, node: yaml.MappingNode) -> list[tuple[int, int, str]]:
        removed = self.remove.get(id(node), set())
        if not removed:
            return []
        pairs = _pairs(node)
        out: list[tuple[int, int, str]] = []
        covered_until = -1
        for i, (name, key_node, value) in enumerate(pairs):
            if name not in removed:
                continue
            first = int(key_node.start_mark.line)
            start_index = int(key_node.start_mark.index)
            if start_index < covered_until:
                continue
            before = self.src[self.offsets[first] : start_index]
            if before.strip():  # shares its line with a list dash: "- requirements: [...]"
                kept = next((p for p in pairs[i + 1 :] if p[0] not in removed), None)
                if kept is None:
                    raise MigrationError(
                        f"{self.file}: line {first + 1} has nothing but the removed key; "
                        f"remove it by hand"
                    )
                end = int(kept[1].start_mark.index)
                out.append((start_index, end, ""))
                covered_until = end
                continue
            last = _content_end_line(value)
            while last > first and (
                not self.tf.line(last + 1).strip() or self.tf.line(last + 1).lstrip()[:1] == "#"
            ):
                last -= 1
            out.append((self.offsets[first], self.offsets[last + 1], ""))
        return out


def strip_links(file: str, text: str, *, plan_file: bool = False) -> tuple[str, list[Dropped]]:
    """``text`` without the ``requirements`` of its WBS items, and what was removed.

    Args:
        file: The file's relative path (for messages).
        text: The file's text (BOM and line endings kept).
        plan_file: True for ``plan.yaml`` (items under ``wbs:``), False for a ``wbs/*.yaml``
            file (the file is one item).

    Raises:
        MigrationError: when the file is not readable YAML, or a removal cannot be made safely.
    """
    tf, root = _compose(file, text)
    if not isinstance(root, yaml.MappingNode):
        return text, []
    links = _Links(file, tf)
    if plan_file:
        wbs = _get(root, "wbs")
        if isinstance(wbs, yaml.SequenceNode):
            for entry in wbs.value:
                links.item(entry)
                if id(entry) in links.dirty:
                    links.mark(wbs)
                    links.mark(root)
    else:
        links.item(root)
    if not links.dropped:
        return text, []
    cuts = links.splices(root)
    cuts.sort()
    for (_, end, _), (start, _, _) in zip(cuts, cuts[1:], strict=False):
        if start < end:
            raise MigrationError(f"{file}: cannot remove the links automatically; remove by hand")
    body = links.src
    for start, end, replacement in reversed(cuts):
        body = body[:start] + replacement + body[end:]
    links.dropped.sort(key=lambda d: d.line)
    return tf.bom + body, links.dropped


def set_format(text: str, version: str) -> str:
    """``text`` of ``plan.yaml`` with ``format: "<version>"``; only that value changes.

    A ``plan.yaml`` without ``format`` gets the line ``format: "<version>"`` first.

    Raises:
        MigrationError: when the file is not readable YAML or ``format`` is not a one-line value.
    """
    tf, root = _compose("plan.yaml", text)
    if not isinstance(root, yaml.MappingNode):
        raise MigrationError("plan.yaml is not a mapping of keys")
    value = _get(root, "format")
    if value is None:
        newline = tf.newline
        return tf.bom + f'format: "{version}"{newline}' + tf.body
    if (
        not isinstance(value, yaml.ScalarNode)
        or int(value.start_mark.line) != int(value.end_mark.line)
        or value.style in ("|", ">")
    ):
        raise MigrationError("plan.yaml: 'format' is not a one-line value; change it by hand")
    start, end = int(value.start_mark.index), int(value.end_mark.index)
    body = tf.body
    new = f'"{version}"' if end > start else f' "{version}"'  # `format:` with no value
    return tf.bom + body[:start] + new + body[end:]
