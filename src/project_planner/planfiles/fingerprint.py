"""Fingerprints of requirement records and register rows (format v0.2, D52).

A fingerprint is a short hash of the exact text of one item in its file. The
loader stores it on every record and row, the snapshot sends it to the viewer,
and the edit layer checks it before changing an item, so an edit never lands on
an item someone else changed meanwhile (D51, D52). All three use this module, so
they always agree. Reference: ``docs/format/reference.md`` section 10.

Definitions
-----------
* **Lines.** A file's text is cut into lines at ``\\r\\n``, ``\\r``, ``\\n`` and the
  other YAML line breaks (NEL ``\\x85``, LS ``\\u2028``, PS ``\\u2029``), exactly
  where the YAML parser counts a new line, so line numbers here are the loader's
  line numbers (1-based). See :func:`split_lines`.
* **An item's lines** are the lines of its entry in the file's list
  (``requirements`` or ``rows``): from the line where the entry starts (the line
  of its ``-``) to its last line of content. Blank lines, and comment lines
  indented no deeper than the entry's ``-``, that come after the entry belong to
  no item. A register row written on one line is that line. See :func:`entry_span`.
* **Fingerprint.** The first 12 hexadecimal characters (lower case) of the SHA-1
  of the item's lines encoded as UTF-8, each line ending with ``\\n``. Line endings
  are therefore normalised: a file saved with CRLF gives the same fingerprints as
  with LF, and the last line counts the same whether or not the file ends with a
  line break. Every other character counts, spaces and comments inside the item
  included. See :func:`fingerprint`.

Typical use (the loader, on the text of ``requirements.yaml``)::

    lines = split_lines(text)
    starts = [entry_start(lines, node.line) for node in seq.items]
    spans = entry_spans(lines, starts, end)    # end: next top-level key, or len(lines) + 1
    prints = [fingerprint_lines(lines, s) for s in spans]

Pure functions only: no file access.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

__all__ = [
    "FINGERPRINT_LENGTH",
    "entry_span",
    "entry_spans",
    "entry_start",
    "fingerprint",
    "fingerprint_lines",
    "normalise_line_endings",
    "span_text",
    "split_lines",
]

FINGERPRINT_LENGTH = 12
"""Number of hexadecimal characters of a fingerprint."""

_BREAK = re.compile("\r\n|[\r\n\x85  ]")
_BARE_DASH = re.compile(r"-(\s+#.*)?$")


def split_lines(text: str) -> list[str]:
    """The lines of ``text`` without their line endings, as the YAML parser counts them.

    A final line ending does not start another line: ``"a\\nb\\n"`` and
    ``"a\\r\\nb"`` both give ``["a", "b"]``; ``""`` gives ``[]``.
    """
    if not text:
        return []
    lines = _BREAK.split(text)
    if lines[-1] == "":
        lines.pop()
    return lines


def normalise_line_endings(text: str) -> str:
    """``text`` with every line ending (``\\r\\n``, ``\\r``, NEL, LS, PS) written as ``\\n``."""
    return _BREAK.sub("\n", text)


def fingerprint(lines_text: str) -> str:
    """Fingerprint of an item from the text of its lines.

    Line endings are normalised to ``\\n`` and a missing final line ending is
    added, then the text is hashed: the first :data:`FINGERPRINT_LENGTH` hex
    characters of its SHA-1 (UTF-8).

    Args:
        lines_text: The item's lines, as written in the file (any line endings).

    Returns:
        12 lower-case hexadecimal characters, e.g. ``"3f2a9c0d1b7e"``.
    """
    text = normalise_line_endings(lines_text)
    if text and not text.endswith("\n"):
        text += "\n"
    digest = hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()
    return digest[:FINGERPRINT_LENGTH]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def entry_start(lines: Sequence[str], value_line: int) -> int:
    """Line of the ``-`` of a list entry whose value starts on ``value_line``.

    Normally the same line (``- id: X``, ``- {req: X}``). When the ``-`` stands
    alone on an earlier line (``-`` then ``id: X`` below it), that line, skipping
    blank and comment lines in between.
    """
    if not 1 <= value_line <= len(lines):
        raise ValueError(f"line {value_line} is not in the text ({len(lines)} lines)")
    if lines[value_line - 1].lstrip(" ").startswith("-"):
        return value_line
    line = value_line - 1
    while line >= 1:
        stripped = lines[line - 1].strip()
        if _BARE_DASH.match(stripped):
            return line
        if stripped and not stripped.startswith("#"):
            break
        line -= 1
    return value_line


def entry_span(lines: Sequence[str], first: int, stop: int) -> tuple[int, int]:
    """The lines of one list entry: ``(first, last)``, 1-based and inclusive.

    The entry starts on line ``first`` (the line of its ``-``). It runs at most to
    the line before ``stop`` and ends on its last line of content: trailing blank
    lines, and trailing comment lines indented no deeper than the ``-`` of line
    ``first``, are not part of it. Comment lines indented deeper (inside the
    entry) are. The span always holds line ``first``.

    Args:
        lines: The file's lines (:func:`split_lines`).
        first: Line where the entry starts.
        stop: Line where the next entry of the same list starts; for the last
            entry, the line of the next key of the file's top-level mapping, or
            ``len(lines) + 1`` when the list ends the file.

    Raises:
        ValueError: if ``first`` is not a line of ``lines``.
    """
    if not 1 <= first <= len(lines):
        raise ValueError(f"line {first} is not in the text ({len(lines)} lines)")
    dash = _indent(lines[first - 1])
    last = min(max(stop - 1, first), len(lines))
    while last > first:
        line = lines[last - 1]
        stripped = line.strip()
        if stripped and not (stripped.startswith("#") and _indent(line) <= dash):
            break
        last -= 1
    return first, last


def entry_spans(lines: Sequence[str], starts: Sequence[int], end: int) -> list[tuple[int, int]]:
    """The spans (:func:`entry_span`) of consecutive entries of one list.

    Args:
        lines: The file's lines (:func:`split_lines`).
        starts: First line of each entry, in written order.
        end: Line where the list ends: the line of the next top-level key, or
            ``len(lines) + 1``.
    """
    out: list[tuple[int, int]] = []
    for i, first in enumerate(starts):
        stop = starts[i + 1] if i + 1 < len(starts) else end
        out.append(entry_span(lines, first, stop))
    return out


def span_text(lines: Sequence[str], span: tuple[int, int]) -> str:
    """Lines ``span[0]`` to ``span[1]`` (1-based, inclusive), each ending with ``\\n``."""
    first, last = span
    return "".join(f"{line}\n" for line in lines[first - 1 : last])


def fingerprint_lines(lines: Sequence[str], span: tuple[int, int]) -> str:
    """:func:`fingerprint` of the lines in ``span``: ``fingerprint(span_text(lines, span))``."""
    return fingerprint(span_text(lines, span))
