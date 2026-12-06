"""YAML structure of ``requirements.yaml`` and ``register.yaml`` for the edit layer.

:func:`parse_doc` composes a file with PyYAML (the C loader where available, as the
plan loader does) and finds its top-level keys and the entries of its lists. The
lines of an entry and its fingerprint come from
:mod:`project_planner.planfiles.fingerprint` exactly as the loader computes them:
``entry_start`` on the line of each list item, ``entry_spans`` up to the line of
the next top-level key (or the end of the file).

The rendering helpers write values in the canonical style of the format
(reference section 10): a scalar is plain where PyYAML reads it back as the same
text, else double-quoted on one line; a multi-line value of a record is a literal
block (``|-``). :func:`inline` writes an existing node on one line in flow style,
reusing its source text where that is safe, so an untouched value keeps the
quoting its author chose.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import yaml

from project_planner.edits._text import TextFile
from project_planner.planfiles.fingerprint import entry_spans, entry_start, fingerprint_lines

_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

NULL_TAG = "tag:yaml.org,2002:null"
STR_TAG = "tag:yaml.org,2002:str"
TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"
INT_TAG = "tag:yaml.org,2002:int"

ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
"""An ID (reference section 3); the same rule as the loader's ``values.ID_PATTERN``."""

_LINE_BREAKS = ("\r", "\n", "\x85", "\u2028", "\u2029")


class NotReadable(Exception):
    """A file the edit layer cannot change: not YAML, or not the shape of its kind."""


@dataclass
class Entry:
    """One item of a top-level list, located as the loader locates it.

    Attributes:
        index: 0-based position in the list as written.
        node: The item's YAML node.
        first: Its first line (the line of its ``-``), 1-based.
        last: Its last line of content (inclusive).
        fingerprint: Fingerprint of lines ``first`` to ``last``.
    """

    index: int
    node: yaml.Node
    first: int
    last: int
    fingerprint: str


@dataclass
class ListPart:
    """A top-level key holding a list (``requirements``, ``rows``, ``columns``...).

    Attributes:
        key: The key's name.
        key_node: The key's node, or ``None`` when the file does not have the key.
        value: The value's node (a sequence, or a null scalar), or ``None``.
        entries: The items, in written order.
    """

    key: str
    key_node: yaml.ScalarNode | None = None
    value: yaml.Node | None = None
    entries: list[Entry] = field(default_factory=list)

    @property
    def present(self) -> bool:
        """True when the file has the key."""
        return self.key_node is not None

    @property
    def key_line(self) -> int:
        """Line of the key (the key must be present)."""
        assert self.key_node is not None
        return int(self.key_node.start_mark.line) + 1

    @property
    def is_flow(self) -> bool:
        """True for a flow-style list (``[...]``), empty or not."""
        return isinstance(self.value, yaml.SequenceNode) and bool(self.value.flow_style)

    @property
    def is_block(self) -> bool:
        """True when items are written one per entry (``- ...`` lines)."""
        return isinstance(self.value, yaml.SequenceNode) and not self.value.flow_style


@dataclass
class Doc:
    """A parsed ``requirements.yaml`` or ``register.yaml``.

    Attributes:
        name: File name (for messages).
        tf: The text as lines (see :class:`~project_planner.edits._text.TextFile`).
        root: The top-level mapping node, or ``None`` for an empty file.
        keys: ``(name, key node, value node)`` of the top-level keys, in order.
    """

    name: str
    tf: TextFile
    root: yaml.MappingNode | None
    keys: list[tuple[str, yaml.ScalarNode, yaml.Node]]
    _src: str = field(init=False, repr=False)
    _parts: dict[str, ListPart] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._src = self.tf.body
        self._parts = {}

    def key(self, name: str) -> tuple[yaml.ScalarNode, yaml.Node] | None:
        """``(key node, value node)`` of top-level key ``name``, or ``None``."""
        for key_name, key_node, value in self.keys:
            if key_name == name:
                return key_node, value
        return None

    def next_key_line(self, name: str) -> int:
        """Line of the top-level key after ``name``, or the line after the last line."""
        after = False
        for key_name, key_node, _ in self.keys:
            if after:
                return int(key_node.start_mark.line) + 1
            if key_name == name:
                after = True
        return len(self.tf.lines) + 1

    def list_part(self, name: str) -> ListPart:
        """The list under top-level key ``name`` (empty when absent or null).

        Raises:
            NotReadable: if the key holds something other than a list or null.
        """
        if name in self._parts:
            return self._parts[name]
        found = self.key(name)
        if found is None:
            part = ListPart(name)
        else:
            key_node, value = found
            part = ListPart(name, key_node, value)
            if isinstance(value, yaml.SequenceNode):
                lines = self.tf.lines
                starts = [entry_start(lines, int(item.start_mark.line) + 1) for item in value.value]
                spans = entry_spans(lines, starts, self.next_key_line(name))
                part.entries = [
                    Entry(i, item, first, last, fingerprint_lines(lines, (first, last)))
                    for i, (item, (first, last)) in enumerate(zip(value.value, spans, strict=True))
                ]
            elif not is_null(value):
                raise NotReadable(f"{self.name}: '{name}' must be a list")
        self._parts[name] = part
        return part

    def dash_column(self, part: ListPart, default: int = 2) -> int:
        """Column of the ``-`` of the list's entries (``default`` when it has none)."""
        for entry in part.entries:
            line = self.tf.line(entry.first)
            return len(line) - len(line.lstrip(" "))
        return default

    def slice(self, node: yaml.Node) -> str:
        """The source text of ``node``."""
        return self._src[node.start_mark.index : node.end_mark.index]


def parse_doc(name: str, text: str, default_newline: str = "\n") -> Doc:
    """Parse one file's text.

    Raises:
        NotReadable: for text that is not YAML, or whose top level is not a block
            mapping (an empty file, or one holding only comments, is fine).
    """
    tf = TextFile.parse(text, default_newline)
    try:
        root = yaml.compose(tf.body, Loader=_LOADER)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        where = f" (line {int(mark.line) + 1})" if mark is not None else ""
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        raise NotReadable(f"{name} is not readable YAML{where}: {problem}") from exc
    except (RecursionError, MemoryError) as exc:
        raise NotReadable(f"{name} is nested too deeply to read") from exc
    if root is None or (isinstance(root, yaml.ScalarNode) and is_null(root)):
        return Doc(name, tf, None, [])
    if not isinstance(root, yaml.MappingNode):
        raise NotReadable(f"{name} must be a mapping of keys")
    if root.flow_style:
        raise NotReadable(f"{name}: write the top-level keys one per line (block style)")
    keys: list[tuple[str, yaml.ScalarNode, yaml.Node]] = []
    seen: set[str] = set()
    for key_node, value in root.value:
        if not isinstance(key_node, yaml.ScalarNode) or key_node.value in seen:
            continue
        seen.add(key_node.value)
        keys.append((key_node.value, key_node, value))
    return Doc(name, tf, root, keys)


# ----------------------------------------------------------------------------
# Reading nodes
# ----------------------------------------------------------------------------


def is_null(node: yaml.Node | None) -> bool:
    """A null scalar (``~``, ``null``, or nothing)."""
    return isinstance(node, yaml.ScalarNode) and node.tag == NULL_TAG


def pairs(node: yaml.Node) -> Iterator[tuple[str, yaml.ScalarNode, yaml.Node]]:
    """``(key text, key node, value node)`` of a mapping; a repeated key counts once (the first)."""
    if not isinstance(node, yaml.MappingNode):
        return
    seen: set[str] = set()
    for key_node, value in node.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value not in seen:
            seen.add(key_node.value)
            yield key_node.value, key_node, value


def get(node: yaml.Node, key: str) -> yaml.Node | None:
    """Value of ``key`` in a mapping node, or ``None``."""
    for name, _, value in pairs(node):
        if name == key:
            return value
    return None


def text_value(node: yaml.Node | None) -> str | None:
    """A scalar's text as written (unquoted), or ``None`` for a collection or null."""
    if isinstance(node, yaml.ScalarNode) and not is_null(node):
        return str(node.value)
    return None


def string_value(node: yaml.Node | None) -> str | None:
    """A scalar's text when YAML reads it as text (a string or a date), else ``None``."""
    if isinstance(node, yaml.ScalarNode) and node.tag in (STR_TAG, TIMESTAMP_TAG):
        return str(node.value)
    return None


def int_value(node: yaml.Node | None) -> int | None:
    """A whole number >= 0 written as a YAML integer, else ``None``."""
    if not isinstance(node, yaml.ScalarNode) or node.tag != INT_TAG:
        return None
    try:
        value = yaml.load(node.value, Loader=_LOADER)
    except Exception:  # noqa: BLE001 - any unreadable number counts as not a number
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def last_line(node: yaml.Node) -> int:
    """Last line (1-based) holding text of ``node``.

    A block scalar or block collection ends where the next token starts, so its
    end mark is at column 0 of the line after it (blank lines included); the line
    before the end mark is then its last line, which the callers trim.
    """
    end = node.end_mark
    if int(end.column) == 0 and int(end.line) > int(node.start_mark.line):
        return int(end.line)
    return int(end.line) + 1


# ----------------------------------------------------------------------------
# Rendering
# ----------------------------------------------------------------------------

_ESCAPES = {
    "\0": "\\0",
    "\a": "\\a",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\v": "\\v",
    "\f": "\\f",
    "\r": "\\r",
    "\x1b": "\\e",
    '"': '\\"',
    "\\": "\\\\",
    "\x85": "\\N",
    "\u2028": "\\L",
    "\u2029": "\\P",
}


def _needs_escape(char: str) -> bool:
    code = ord(char)
    return (
        code < 0x20
        or 0x7F <= code <= 0x9F
        or 0xD800 <= code <= 0xDFFF
        or code in (0xFEFF, 0xFFFE, 0xFFFF)
    )


def quoted(text: str) -> str:
    """``text`` as a double-quoted YAML scalar on one line."""
    out = ['"']
    for char in text:
        if char in _ESCAPES:
            out.append(_ESCAPES[char])
        elif _needs_escape(char):
            code = ord(char)
            out.append(f"\\x{code:02X}" if code <= 0xFF else f"\\u{code:04X}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


_CHECK_LOADERS: tuple[Any, ...] = tuple(dict.fromkeys([_LOADER, yaml.SafeLoader]))
"""Text written plain must read back the same with libyaml and with the pure-Python
loader: the loader uses whichever is installed, and they differ on some plain text
(libyaml reads ``{k: 0? 1}``, the pure-Python loader does not)."""


def _load(text: str) -> Any:
    """``text`` read by every loader; raises when one cannot read it or they disagree."""
    values = [yaml.load(text, Loader=loader) for loader in _CHECK_LOADERS]  # noqa: S506
    if any(repr(value) != repr(values[0]) for value in values[1:]):
        raise ValueError("the YAML loaders read this text differently")
    return values[0]


def _reads_as(doc: str, expected: Any) -> bool:
    try:
        value = _load(doc)
    except Exception:  # noqa: BLE001 - anything unreadable is simply not usable as written
        return False
    if not isinstance(value, dict) or len(value) != 1:
        return False
    (got,) = value.values()
    return type(got) is type(expected) and got == expected


def plain_ok(text: str, flow: bool) -> bool:
    """True when ``text`` written plain reads back as the same text (a string).

    ``flow`` checks it as a value inside a flow mapping (``{k: text}``), else as a
    block mapping value (``k: text``). A number, date, ``true``, ``null`` or text
    with YAML indicators fails and must be quoted.
    """
    if not text or text != text.strip() or any(b in text for b in _LINE_BREAKS):
        return False
    doc = f"{{k: {text}}}" if flow else f"k: {text}"
    return _reads_as(doc, text)


def scalar(text: str, flow: bool) -> str:
    """``text`` as a one-line YAML string: plain where possible, else double-quoted."""
    return text if plain_ok(text, flow) else quoted(text)


def key_text(name: str, flow: bool) -> str:
    """A mapping key: plain where it reads back as the same text, else double-quoted."""
    if name and name == name.strip() and not any(b in name for b in _LINE_BREAKS):
        doc = f"{{{name}: x}}" if flow else f"{name}: x"
        try:
            value = _load(doc)
        except Exception:  # noqa: BLE001
            value = None
        if isinstance(value, dict) and list(value) == [name] and value[name] == "x":
            return name
    return quoted(name)


def block_value_lines(key: str, text: str, column: int) -> list[str]:
    """``key: text`` in a block mapping whose keys are at ``column``.

    One line when ``text`` has no line break; a literal block (``|-``, ``|`` or
    ``|+`` by its trailing line breaks) when it has, if that reads back exactly;
    else one double-quoted line.
    """
    pad = " " * column
    if "\n" not in text:
        return [f"{pad}{key}: {scalar(text, flow=False)}"]
    lines = _literal_lines(text)
    if lines is not None:
        header, body = lines
        rendered = [f"{pad}{key}: {header}"] + [f"{pad}  {line}" if line else "" for line in body]
        check = "k: " + header + "\n" + "".join(f"  {line}\n" if line else "\n" for line in body)
        if _reads_as(check, text):
            return rendered
    return [f"{pad}{key}: {quoted(text)}"]


def _literal_lines(text: str) -> tuple[str, list[str]] | None:
    if any(b in text for b in ("\r", "\x85", "\u2028", "\u2029")):
        return None
    if any(_needs_escape(c) for c in text if c not in "\t\n"):
        return None
    stripped = text.rstrip("\n")
    trailing = len(text) - len(stripped)
    if not stripped:
        return None
    body = stripped.split("\n")
    first_content = next(line for line in body if line.strip() or line)
    if first_content[:1] in (" ", "\t"):
        return None  # the block's indentation would be read from it
    if trailing == 0:
        return "|-", body
    if trailing == 1:
        return "|", body
    return "|+", body + [""] * (trailing - 1)


def inline(doc: Doc, node: yaml.Node) -> str:
    """``node`` written on one line in flow style, keeping its source where safe.

    A quoted scalar on one line keeps its quotes as written; a plain scalar stays
    plain when it reads the same inside a flow collection; anything else (block
    scalars, multi-line scalars, block collections) is written anew.
    """
    if isinstance(node, yaml.ScalarNode):
        value = str(node.value)
        if node.style in (None, ""):
            if node.tag == NULL_TAG:
                return value or "null"
            if _same_in_flow(value):
                return value
            return quoted(value)
        if node.style in ('"', "'"):
            source = doc.slice(node)
            if not any(b in source for b in _LINE_BREAKS):
                return source
        return quoted(value)
    if isinstance(node, yaml.SequenceNode):
        return "[" + ", ".join(inline(doc, item) for item in node.value) + "]"
    if isinstance(node, yaml.MappingNode):
        return "{" + ", ".join(f"{inline(doc, k)}: {inline(doc, v)}" for k, v in node.value) + "}"
    raise TypeError(f"unexpected YAML node {type(node).__name__}")  # pragma: no cover


def _same_in_flow(value: str) -> bool:
    if not value or any(b in value for b in _LINE_BREAKS):
        return False
    try:
        in_flow = _load(f"{{k: {value}}}")
        in_block = _load(f"k: {value}")
    except Exception:  # noqa: BLE001
        return False
    return (
        isinstance(in_flow, dict)
        and isinstance(in_block, dict)
        and list(in_flow) == ["k"]
        and type(in_flow["k"]) is type(in_block.get("k"))
        and in_flow["k"] == in_block.get("k")
    )


def flow_mapping(items: list[tuple[str, str]]) -> str:
    """``{k: v, ...}`` from already rendered keys and values."""
    return "{" + ", ".join(f"{k}: {v}" for k, v in items) + "}"
