"""Fingerprints of the plan items the snapshot names (``Row``, ``BacklogItem``, ``Project``).

A fingerprint is the first 12 hex characters of the SHA-1 of an item's exact source lines
(``docs/format/reference.md``, Fingerprints; :mod:`project_planner.planfiles.fingerprint`). Edits
send it back so that another author's change is detected.

Which lines belong to which item (the plan items; people, the calendar and the requirements
register have their own, already filled in):

* **A WBS item, sprint series, track or backlog item:** its list entry (``-`` line to its last
  line of content), **without** the lines of its children (the entries of ``items``, for a
  series of ``tracks``). So that a change to a child, or adding or removing one, never changes
  the parent's fingerprint, everything from the first child's first line to the last child's
  last line is left out, the blank and comment lines between children included. The line
  holding the key (``items:``) and the keys after the children stay.
* **The item of a ``wbs/`` file:** the whole file, again without its children.
* **The project:** the ``project`` block of ``plan.yaml``: its key line and the lines indented
  under it.

Files are parsed once per distinct text (a cache keyed by the file's name and text), so a
build after a one-file change parses one file.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

import yaml

from project_planner.edits._yaml import Doc, NotReadable, is_null, last_line, parse_doc
from project_planner.planfiles.fingerprint import (
    entry_spans,
    entry_start,
    fingerprint,
    fingerprint_lines,
)

__all__ = ["PlanPrints", "file_prints", "project_fingerprint"]

PLAN_FILE = "plan.yaml"
WBS_DIR = "wbs/"

# Top-level list key -> the key of the children of one of its entries.
_LISTS: Mapping[str, str] = {"wbs": "items", "sprint_series": "tracks", "backlog": "items"}


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


def _scalar(node: yaml.Node | None) -> str | None:
    if isinstance(node, yaml.ScalarNode) and node.value != "":
        return str(node.value)
    return None


def _child_list(node: yaml.Node, key: str) -> yaml.SequenceNode | None:
    """The block list under ``key`` of a mapping entry, or ``None`` (absent, null, flow)."""
    if not isinstance(node, yaml.MappingNode):
        return None
    for key_node, value in node.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == key:
            if isinstance(value, yaml.SequenceNode) and not value.flow_style and value.value:
                return value
            return None
    return None


def _entry_id(node: yaml.Node) -> str | None:
    if not isinstance(node, yaml.MappingNode):
        return None
    for key_node, value in node.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == "id":
            return _scalar(value)
    return None


def _next_key_line(node: yaml.Node, key: str) -> int:
    """The line of the key after ``key`` in the mapping ``node`` (a large number if none)."""
    if isinstance(node, yaml.MappingNode):
        keys = [k for k, _ in node.value]
        for i, key_node in enumerate(keys):
            if (
                isinstance(key_node, yaml.ScalarNode)
                and key_node.value == key
                and i + 1 < len(keys)
            ):
                return _line(keys[i + 1])
    return 1 << 30


def _list_spans(lines: list[str], seq: yaml.SequenceNode, end: int) -> list[tuple[int, int]]:
    starts = [entry_start(lines, _line(item)) for item in seq.value]
    return entry_spans(lines, starts, end)


def _collect(
    lines: list[str],
    node: yaml.Node,
    span: tuple[int, int],
    child_key: str,
    out: dict[str, str],
) -> None:
    """Fingerprints of the entry ``node`` (lines ``span``) and, below it, of its children."""
    first, last = span
    children = _child_list(node, child_key)
    kept = lines[first - 1 : last]
    if children is not None:
        # An indented block list's end mark is where the next token starts: the parent's next
        # key or next sibling. End the list before either (#343).
        end = min(
            last_line(children) + 1, last + 1, _next_key_line(node, child_key), len(lines) + 1
        )
        spans = _list_spans(lines, children, end)
        for child, child_span in zip(children.value, spans, strict=True):
            _collect(lines, child, child_span, child_key, out)
        block_first = max(spans[0][0], first)
        block_last = min(spans[-1][1], last)
        if block_first <= block_last:
            kept = lines[first - 1 : block_first - 1] + lines[block_last:last]
    item_id = _entry_id(node)
    if item_id is not None and item_id not in out:
        out[item_id] = fingerprint("".join(f"{line}\n" for line in kept))


@lru_cache(maxsize=512)
def file_prints(name: str, text: str) -> Mapping[str, str]:
    """Item ID -> fingerprint, for every plan item written in one file."""
    try:
        doc = parse_doc(name, text)
    except NotReadable:
        return {}
    lines = doc.tf.lines
    out: dict[str, str] = {}
    try:
        if name.startswith(WBS_DIR) and doc.root is not None and lines:
            _collect(lines, doc.root, (1, len(lines)), "items", out)
        for key, _key_node, value in doc.keys:
            child_key = _LISTS.get(key)
            if child_key is None or not isinstance(value, yaml.SequenceNode):
                continue
            if value.flow_style or not value.value:
                continue
            spans = _list_spans(lines, value, doc.next_key_line(key))
            for item, span in zip(value.value, spans, strict=True):
                _collect(lines, item, span, child_key, out)
    except (ValueError, RecursionError):
        return {}
    return out


def _block_span(doc: Doc, key: str) -> tuple[int, int] | None:
    found = doc.key(key)
    if found is None:
        return None
    key_node, value = found
    first = _line(key_node)
    if is_null(value):
        return first, first
    end = min(last_line(value), doc.next_key_line(key) - 1, len(doc.tf.lines))
    last = max(first, end)
    tf = doc.tf
    while last > first and (tf.is_blank(last) or tf.is_comment(last)):
        last -= 1
    return first, last


def project_fingerprint(text: str) -> str | None:
    """Fingerprint of the ``project`` block of ``plan.yaml``'s text, or ``None`` without one."""
    try:
        doc = parse_doc(PLAN_FILE, text)
    except NotReadable:
        return None
    span = _block_span(doc, "project")
    if span is None:
        return None
    return fingerprint_lines(doc.tf.lines, span)


class PlanPrints:
    """The fingerprints of the plan items of one folder, read from its files on demand."""

    def __init__(self, folder: str | Path) -> None:
        self._folder = Path(folder)
        self._texts: dict[str, str | None] = {}

    def text(self, file: str) -> str | None:
        """A plan file's text as on disk, or ``None`` when it cannot be read."""
        if file not in self._texts:
            try:
                self._texts[file] = (self._folder / file).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                self._texts[file] = None
        return self._texts[file]

    def item(self, file: str, item_id: str) -> str | None:
        """Fingerprint of item ``item_id`` written in ``file``, or ``None`` if not found."""
        text = self.text(file)
        if text is None:
            return None
        return file_prints(file, text).get(item_id)

    def project(self) -> str | None:
        """Fingerprint of the project block of ``plan.yaml``."""
        text = self.text(PLAN_FILE)
        return None if text is None else project_fingerprint(text)
