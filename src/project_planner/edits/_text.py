"""A file's text as lines that keep their own line endings, and edits by line number.

Every byte the edit layer does not mean to change must come out as it went in: the
BOM, each line's own ending (``\\r\\n``, ``\\n``, ``\\r``, NEL, LS, PS), and whether
the file ends with a line break. :class:`TextFile` cuts a text into lines exactly as
:func:`project_planner.planfiles.fingerprint.split_lines` does (so line numbers are
the YAML parser's and the loader's) and keeps each ending. :class:`LineEdits`
collects replacements, deletions and insertions addressed by the *original* line
numbers and applies them in one pass; lines that no edit names are copied with
their original endings. Pure functions only.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

BOM = "\ufeff"
"""A byte-order mark at the start of a text (kept as it was)."""

_BREAK = re.compile("\r\n|[\r\n\x85\u2028\u2029]")
"""The line breaks of :func:`~project_planner.planfiles.fingerprint.split_lines`."""


def first_line_ending(text: str) -> str | None:
    """The first line ending written in ``text``, or ``None`` when it has none."""
    match = _BREAK.search(text)
    return None if match is None else match.group(0)


@dataclass
class TextFile:
    """One file's text: an optional BOM, then lines with their endings.

    Attributes:
        bom: ``"\\ufeff"`` when the text starts with a BOM, else ``""``.
        lines: The lines without their endings (the BOM not included), as
            :func:`~project_planner.planfiles.fingerprint.split_lines` gives them.
        endings: The ending of each line as written; ``""`` for a last line
            without a line break.
        newline: The ending given to new lines: the file's first line ending, else
            the default passed to :meth:`parse`.
    """

    bom: str
    lines: list[str]
    endings: list[str]
    newline: str

    @classmethod
    def parse(cls, text: str, default_newline: str = "\n") -> TextFile:
        """Cut ``text`` into lines; new lines will use its first line ending."""
        bom = BOM if text.startswith(BOM) else ""
        body = text[len(bom) :]
        lines: list[str] = []
        endings: list[str] = []
        pos = 0
        for match in _BREAK.finditer(body):
            lines.append(body[pos : match.start()])
            endings.append(match.group(0))
            pos = match.end()
        if pos < len(body):
            lines.append(body[pos:])
            endings.append("")
        newline = first_line_ending(body) or default_newline
        return cls(bom, lines, endings, newline)

    @property
    def body(self) -> str:
        """The text without the BOM (what the YAML parser reads)."""
        return "".join(line + end for line, end in zip(self.lines, self.endings, strict=True))

    @property
    def text(self) -> str:
        """The whole text, BOM included."""
        return self.bom + self.body

    def line(self, number: int) -> str:
        """Line ``number`` (1-based)."""
        return self.lines[number - 1]

    def is_blank(self, number: int) -> bool:
        """True when line ``number`` exists and holds only spaces or tabs."""
        return 1 <= number <= len(self.lines) and not self.lines[number - 1].strip()

    def is_comment(self, number: int) -> bool:
        """True when line ``number`` exists and is a comment line."""
        return 1 <= number <= len(self.lines) and self.lines[number - 1].lstrip().startswith("#")


@dataclass
class _Replace:
    last: int
    lines: list[str]
    tag: Hashable | None


class LineEdits:
    """Edits of a :class:`TextFile` addressed by its original line numbers.

    * :meth:`replace` (and :meth:`delete`) give new contents for a range of lines.
      Ranges must not overlap.
    * :meth:`insert_after` adds lines after an original line (``0``: before the
      first line). Insertions after the same line keep the order they were made
      in; insertions after a line of a replaced range come after the replacement.

    :meth:`apply` returns the new file and, for every tagged block, the output line
    of its first line, so the caller can find what it wrote in the new text.
    """

    def __init__(self, source: TextFile) -> None:
        self.source = source
        self._replaced: dict[int, _Replace] = {}
        self._inserts: dict[int, list[tuple[list[str], Hashable | None]]] = defaultdict(list)
        self._late: dict[int, list[tuple[list[str], Hashable | None]]] = defaultdict(list)

    def replace(
        self, first: int, last: int, lines: Sequence[str], tag: Hashable | None = None
    ) -> None:
        """Lines ``first`` to ``last`` (inclusive) become ``lines``."""
        count = len(self.source.lines)
        if not 1 <= first <= last <= count:
            raise ValueError(f"lines {first}-{last} are not in the text ({count} lines)")
        for other_first, other in self._replaced.items():
            if first <= other.last and other_first <= last:
                raise ValueError(f"lines {first}-{last} overlap an earlier edit")
        self._replaced[first] = _Replace(last, list(lines), tag)

    def delete(self, first: int, last: int) -> None:
        """Remove lines ``first`` to ``last``."""
        self.replace(first, last, [])

    def insert_after(
        self,
        line: int,
        lines: Sequence[str],
        tag: Hashable | None = None,
        *,
        late: bool = False,
    ) -> None:
        """Add ``lines`` after original line ``line`` (``0``: at the top).

        ``late`` insertions come after every other insertion at the same line
        (used for the blank line that closes a newly written section).
        """
        if not 0 <= line <= len(self.source.lines):
            raise ValueError(f"line {line} is not in the text")
        (self._late if late else self._inserts)[line].append((list(lines), tag))

    @property
    def empty(self) -> bool:
        """True when no edit was recorded."""
        return not self._replaced and not self._inserts and not self._late

    def apply(self) -> tuple[TextFile, dict[Hashable, int]]:
        """The edited file, and the first output line (1-based) of every tagged block."""
        src = self.source
        newline = src.newline
        out_lines: list[str] = []
        out_ends: list[str] = []
        where: dict[Hashable, int] = {}

        def emit_new(lines: list[str], tag: Hashable | None) -> None:
            if tag is not None and lines:
                where[tag] = len(out_lines) + 1
            out_lines.extend(lines)
            out_ends.extend([newline] * len(lines))

        def emit_inserts(after: int) -> None:
            for lines, tag in self._inserts.get(after, ()):
                emit_new(lines, tag)
            for lines, tag in self._late.get(after, ()):
                emit_new(lines, tag)

        emit_inserts(0)
        number = 1
        count = len(src.lines)
        while number <= count:
            edit = self._replaced.get(number)
            if edit is not None:
                emit_new(edit.lines, edit.tag)
                for covered in range(number, edit.last + 1):
                    emit_inserts(covered)
                number = edit.last + 1
                continue
            out_lines.append(src.lines[number - 1])
            out_ends.append(src.endings[number - 1] or newline)
            emit_inserts(number)
            number += 1
        if out_lines and count and src.endings[-1] == "":
            out_ends[-1] = ""  # the file had no final line break: keep it that way
        return TextFile(src.bom, out_lines, out_ends, newline), where
