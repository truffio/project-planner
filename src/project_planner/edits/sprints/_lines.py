"""Line arithmetic on parsed YAML for the sprint and backlog edits (pure helpers)."""

from __future__ import annotations

import yaml

from project_planner.edits._text import TextFile
from project_planner.edits._yaml import is_null, last_line, pairs

__all__ = [
    "content_end",
    "indent_of",
    "key_column",
    "key_spans",
    "line_of",
    "value_end",
]


def line_of(node: yaml.Node) -> int:
    """First line (1-based) of a node."""
    return int(node.start_mark.line) + 1


def indent_of(text: str) -> int:
    """Number of leading spaces of ``text``."""
    return len(text) - len(text.lstrip(" "))


def content_end(tf: TextFile, first: int, last: int) -> int:
    """``last`` moved up past blank and comment lines, never above ``first``."""
    last = min(last, len(tf.lines))
    while last > first and (tf.is_blank(last) or tf.is_comment(last)):
        last -= 1
    return last


def value_end(tf: TextFile, key_line: int, value: yaml.Node, stop: int) -> int:
    """Last line of content of a key whose value is ``value``; at most line ``stop - 1``."""
    end = key_line if is_null(value) else max(key_line, last_line(value))
    return content_end(tf, key_line, min(end, stop - 1))


def key_spans(
    tf: TextFile, mapping: yaml.MappingNode, stop: int
) -> dict[str, tuple[int, int, yaml.ScalarNode, yaml.Node]]:
    """``key -> (first line, last line, key node, value node)`` of a block mapping's keys.

    ``stop`` is the line after the mapping's last line: a key ends before the next key, or
    before ``stop``.
    """
    entries = list(pairs(mapping))
    out: dict[str, tuple[int, int, yaml.ScalarNode, yaml.Node]] = {}
    for i, (name, knode, value) in enumerate(entries):
        first = line_of(knode)
        bound = line_of(entries[i + 1][1]) if i + 1 < len(entries) else stop
        out[name] = (first, value_end(tf, first, value, bound), knode, value)
    return out


def key_column(mapping: yaml.MappingNode, default: int) -> int:
    """Column of the first key of a block mapping."""
    for knode, _ in mapping.value:
        return int(knode.start_mark.column)
    return default
