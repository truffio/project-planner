"""YAML plan files parsed into a small tree that keeps the line of every value.

The loader needs the line of every key and entry to locate problems, so files are
*composed* (not constructed) with PyYAML's C loader where available
(``yaml.CSafeLoader``; the pure-Python ``SafeLoader`` otherwise) and the node graph
is turned into :class:`YMap` / :class:`YSeq` / :class:`YScalar` values. Scalars keep
their resolved YAML tag and their text exactly as written; turning them into
Python values (numbers as exact ``Decimal``, dates, IDs...) is done by
:mod:`project_planner.planfiles.values` with the rules of each field.

Parsing never raises: an unreadable file gives a :class:`ParsedFile` whose
``root`` is ``None`` and whose ``problems`` hold a ``YAML_SYNTAX`` problem. Anchors
and aliases are not part of the format: an alias to a mapping or a list is
reported (``BAD_VALUE``) and read as an empty value, so a crafted file cannot
blow up the tree. Duplicate keys in a mapping are reported (``DUPLICATE_ENTRY``)
and the later one is left out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.planfiles.model import Fallback, Problem, ProblemCode

__all__ = [
    "NULL_TAG",
    "ParsedFile",
    "YMap",
    "YNode",
    "YScalar",
    "YSeq",
    "parse_bytes",
]

_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

NULL_TAG = "tag:yaml.org,2002:null"


@dataclass(frozen=True, slots=True)
class YNode:
    """Base of the parsed values: the 1-based ``line`` where the value starts."""

    line: int


@dataclass(frozen=True, slots=True)
class YScalar(YNode):
    """A scalar: resolved YAML ``tag`` and ``text`` exactly as written.

    ``plain`` is true for an unquoted scalar (its tag was resolved implicitly).
    """

    tag: str
    text: str
    plain: bool = True

    @property
    def is_null(self) -> bool:
        """``~``, ``null`` or an empty value."""
        return self.tag == NULL_TAG


@dataclass(frozen=True, slots=True)
class YSeq(YNode):
    """A list."""

    items: tuple[YNode, ...] = ()


@dataclass(frozen=True, slots=True)
class YMap(YNode):
    """A mapping with text keys in written order.

    Attributes:
        entries: key text -> value (first occurrence of a key only).
        key_lines: key text -> 1-based line of the key.
    """

    entries: dict[str, YNode] = field(default_factory=dict)
    key_lines: dict[str, int] = field(default_factory=dict)

    def get(self, key: str) -> YNode | None:
        """The value of ``key``, or ``None`` when absent."""
        return self.entries.get(key)

    def key_line(self, key: str) -> int:
        """Line of ``key`` (the mapping's line when absent)."""
        return self.key_lines.get(key, self.line)

    def __contains__(self, key: object) -> bool:
        return key in self.entries


@dataclass(frozen=True, slots=True)
class ParsedFile:
    """One parsed plan file.

    Attributes:
        path: Path relative to the plan folder, ``/`` separators.
        root: The document's value, or ``None`` when the file is unreadable or empty.
        problems: Problems found while parsing (syntax, aliases, duplicate keys).
        empty: True when the file holds no document at all.
    """

    path: str
    root: YNode | None
    problems: tuple[Problem, ...] = ()
    empty: bool = False


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


class _Converter:
    def __init__(self, path: str) -> None:
        self.path = path
        self.problems: list[Problem] = []
        self.seen: set[int] = set()

    def alias(self, line: int) -> YScalar:
        self.problems.append(
            Problem(
                file=self.path,
                line=line,
                item_id=None,
                field=None,
                code=ProblemCode.BAD_VALUE,
                message="anchors and aliases (&name / *name) are not part of the plan format",
                expected="the value written out in full",
                fallback=Fallback.LEFT_OUT,
            )
        )
        return YScalar(line=line, tag=NULL_TAG, text="")

    def convert(self, node: yaml.Node, line_hint: int) -> YNode:
        if isinstance(node, yaml.ScalarNode):
            style = node.style
            return YScalar(
                line=_line(node),
                tag=str(node.tag),
                text=str(node.value),
                plain=style is None or style == "",
            )
        key = id(node)
        if key in self.seen:
            return self.alias(line_hint)
        self.seen.add(key)
        if isinstance(node, yaml.SequenceNode):
            return YSeq(
                line=_line(node),
                items=tuple(self.convert(item, _line(item)) for item in node.value),
            )
        if isinstance(node, yaml.MappingNode):
            entries: dict[str, YNode] = {}
            key_lines: dict[str, int] = {}
            for key_node, value_node in node.value:
                kline = _line(key_node)
                if not isinstance(key_node, yaml.ScalarNode):
                    self.problems.append(
                        Problem(
                            file=self.path,
                            line=kline,
                            item_id=None,
                            field=None,
                            code=ProblemCode.BAD_VALUE,
                            message="a key must be plain text, not a list or a mapping",
                            expected="a text key such as 'name'",
                            fallback=Fallback.LEFT_OUT,
                        )
                    )
                    continue
                text = str(key_node.value)
                if text in entries:
                    self.problems.append(
                        Problem(
                            file=self.path,
                            line=kline,
                            item_id=None,
                            field=text,
                            code=ProblemCode.DUPLICATE_ENTRY,
                            message=(
                                f"key '{text}' is written twice in one mapping "
                                f"(first on line {key_lines[text]})"
                            ),
                            expected="each key once per mapping",
                            fallback=Fallback.LEFT_OUT,
                        )
                    )
                    continue
                entries[text] = self.convert(value_node, kline)
                key_lines[text] = kline
            return YMap(line=_line(node), entries=entries, key_lines=key_lines)
        raise TypeError(f"unexpected YAML node {type(node).__name__}")  # pragma: no cover


def _syntax_problem(path: str, line: int | None, message: str) -> Problem:
    return Problem(
        file=path,
        line=line,
        item_id=None,
        field=None,
        code=ProblemCode.YAML_SYNTAX,
        message=message,
        expected='valid YAML (UTF-8, spaces not tabs, quoted times such as "09:00")',
        fallback=Fallback.LEFT_OUT,
    )


def _describe(exc: yaml.YAMLError) -> tuple[int | None, str]:
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    line = int(mark.line) + 1 if mark is not None else None
    parts = [str(p) for p in (getattr(exc, "context", None), getattr(exc, "problem", None)) if p]
    if not parts:
        parts = (str(exc).splitlines() or ["error"])[:1]
    text = "; ".join(parts)
    return line, f"the file is not readable YAML: {text}; the whole file is left out"


def parse_bytes(path: str, data: bytes) -> ParsedFile:
    """Parse one file's bytes. Never raises.

    Args:
        path: Path relative to the plan folder (used in problems).
        data: The file content.
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        return ParsedFile(
            path,
            None,
            (_syntax_problem(path, line, "the file is not UTF-8 text; it is left out"),),
        )
    try:
        node = yaml.compose(text, Loader=_LOADER)
    except yaml.YAMLError as exc:
        where, message = _describe(exc)
        return ParsedFile(path, None, (_syntax_problem(path, where, message),))
    except (RecursionError, MemoryError):
        return ParsedFile(
            path, None, (_syntax_problem(path, None, "the file is nested too deeply to read"),)
        )
    if node is None:
        return ParsedFile(path, None, (), empty=True)
    converter = _Converter(path)
    try:
        root = converter.convert(node, _line(node))
    except RecursionError:
        return ParsedFile(
            path, None, (_syntax_problem(path, None, "the file is nested too deeply to read"),)
        )
    return ParsedFile(path, root, tuple(converter.problems))
