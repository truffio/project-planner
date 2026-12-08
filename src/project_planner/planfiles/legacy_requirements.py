"""Fallback reader of the old requirement level files ``requirements/L*.md`` (format 0.1).

Before format 0.2 (D50, D53), requirements were Markdown level files in the format of
ReqViewer: fenced ``req`` and ``asm`` blocks of ``Field: value`` lines. Such a folder still
opens (D35): this module reads the files itself (ReqViewer is no longer used) and turns
each block into a :class:`~project_planner.planfiles.model.Requirement`, with the mapping
of reference section 10 ("Old layout"):

* ``req`` -> ``kind: requirement``, ``asm`` -> ``kind: assumption``.
* ``ID`` -> ``id``; ``Statement`` (else ``Assumption``) -> ``statement``.
* ``Level``, else the file's level (``L1.md`` -> ``L1``) -> ``level``.
* ``Type`` -> ``requirement_type`` (reported: ``REQ_TYPE_RENAMED``).
* ``Rationale`` -> ``rationale``; ``Status`` -> ``status``.
* ``Confirmed by`` -> ``{kind: confirmed, by, ref: <Source>}``, else ``Proposed by`` ->
  ``{kind: proposed, by}``, else ``Source`` -> ``{kind: source, ref}``. A provenance
  field that the chosen record does not use (``Source`` next to ``Proposed by``,
  ``Proposed by`` next to ``Confirmed by``) is kept as an other field, so nothing written
  is lost.
* ``Parent(s)`` is a link the format no longer has: ignored and reported once per record
  (``LINK_NOT_USED``), unless it holds ``—`` (or nothing), which is no link.
* Every other field is kept under its name in lower case with spaces as ``_``
  (``Affects`` -> ``affects``), as written, in file order.

Section markers (``<!-- BEGIN SECTION X -->``) and ``###`` headings are not records. Files
are read in natural level order (``L0.md``, ``L1.md`` ... ``L10.md``), each file top to
bottom. Every file read is reported once (``REQ_LEGACY_LEVEL_FILES``, warning): the
register cannot be edited until ``planner migrate`` converts the folder.

The reader is tolerant like the plan loader: a block it cannot use is left out and
reported; it never raises for file content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from project_planner.engine.errors import Severity
from project_planner.planfiles.fingerprint import split_lines
from project_planner.planfiles.model import (
    REQUIREMENTS_DIR,
    Fallback,
    Provenance,
    ProvenanceKind,
    RecordKind,
    Requirement,
    SourceLocation,
)
from project_planner.planfiles.requirements import (
    RECORD_KEYS,
    Host,
    ProblemCode,
    claim_record,
    report_type_renamed,
)
from project_planner.planfiles.values import ID_PATTERN

__all__ = [
    "LEVEL_FILE_PATTERN",
    "NO_LINK",
    "LegacyBlock",
    "LegacyField",
    "file_level",
    "level_file_paths",
    "parse_level_file",
    "read_level_files",
]

LEVEL_FILE_PATTERN = re.compile(r"^(L\d+)")
"""The level of a level file is the start of its name: ``L1.md`` and ``L1-extra.md`` -> ``L1``."""

NO_LINK = "—"
"""A ``Parent(s)`` value meaning "no parent" (an em dash): not a link, not reported."""

_FENCE = re.compile(r"^```(req|asm)\s*$")
_NEAR_FENCE = re.compile(r"^\s*(?:`{3,}|~{3,})\s*(?:req|asm)\b", re.IGNORECASE)
_FIELD = re.compile(r"^([A-Za-z][\w()/ ]*?):\s*(.*)$")
_PARENT_FIELDS = frozenset({"parent(s)", "parents", "parent"})
_W = Severity.WARNING
_E = Severity.ERROR


@dataclass(frozen=True, slots=True)
class LegacyField:
    """One ``Field: value`` of a block: name and value as written, and the field's line."""

    name: str
    value: str
    line: int


@dataclass(slots=True)
class LegacyBlock:
    """One fenced block of a level file, as written.

    Attributes:
        kind: ``"req"`` or ``"asm"`` (the fence).
        file: Path of the file relative to the plan folder.
        line: Line of the opening fence (1-based).
        last_line: Line of the closing fence, or the file's last line when unclosed.
        closed: False when the file ends before the closing fence.
        fields: The fields in written order (a repeated field is kept once, the first).
    """

    kind: str
    file: str
    line: int
    last_line: int
    closed: bool = True
    fields: list[LegacyField] = field(default_factory=list)

    def get(self, name: str) -> LegacyField | None:
        """The field of this name (case-sensitive, as ReqViewer reads it), or ``None``."""
        for f in self.fields:
            if f.name == name:
                return f
        return None


def file_level(name: str) -> str:
    """Level of a level file from its name: ``"L1.md"`` -> ``"L1"`` (else the name's stem)."""
    match = LEVEL_FILE_PATTERN.search(name)
    return match.group(1) if match else Path(name).stem


def _natural_key(text: str) -> tuple[tuple[int, int | str], ...]:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in re.split(r"(\d+)", text)
        if part
    )


def level_file_paths(folder: str | Path) -> list[str]:
    """The old level files of a plan folder, relative paths in reading order.

    ``requirements/L*.md`` (files only, directly in ``requirements/``), sorted by level in
    natural order (``L2`` before ``L10``), then by name.
    """
    root = Path(folder) / REQUIREMENTS_DIR
    if not root.is_dir():
        return []
    try:
        names = [p.name for p in root.glob("L*.md") if p.is_file()]
    except OSError:
        return []
    names.sort(key=lambda n: (_natural_key(file_level(n)), _natural_key(n)))
    return [f"{REQUIREMENTS_DIR}/{name}" for name in names]


def parse_level_file(host: Host, rel: str, text: str) -> list[LegacyBlock]:
    """The ``req`` and ``asm`` blocks of one level file, in written order.

    Lines that are neither a field nor a continuation (an indented line adding to the
    field above) are reported and left out, as are repeated fields; an unclosed block is
    reported and read to the end of the file. A line that looks like a fence but is not
    one (```` ```REQ ````, ``~~~req``) is reported: its block is not read.
    """
    lines = split_lines(text)
    blocks: list[LegacyBlock] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence is None:
            if _NEAR_FENCE.match(line):
                host.report(
                    rel,
                    i + 1,
                    None,
                    None,
                    ProblemCode.BAD_VALUE,
                    f"{line.strip()[:40]!r} is not a record fence; the block is not read",
                    "a block opened by ```req or ```asm alone on its line",
                    Fallback.LEFT_OUT,
                    _E,
                )
            i += 1
            continue
        start = i + 1
        body: list[tuple[int, str]] = []
        i += 1
        while i < len(lines) and lines[i].strip() != "```":
            body.append((i + 1, lines[i]))
            i += 1
        closed = i < len(lines)
        block = LegacyBlock(
            kind=fence.group(1),
            file=rel,
            line=start,
            last_line=i + 1 if closed else max(len(lines), start),
            closed=closed,
        )
        if not closed:
            host.report(
                rel,
                start,
                None,
                None,
                ProblemCode.BAD_VALUE,
                f"the ```{block.kind} block is not closed; it is read to the end of the file",
                "a line ``` closing the block",
                None,
                _E,
            )
        _fields(host, block, body)
        blocks.append(block)
        i += 1
    return blocks


def _fields(host: Host, block: LegacyBlock, body: list[tuple[int, str]]) -> None:
    current: int | None = None  # index in block.fields of the field a continuation adds to
    for lineno, line in body:
        if not line.strip():
            continue
        if line[0] in " \t":
            if current is None:
                host.report(
                    block.file,
                    lineno,
                    None,
                    None,
                    ProblemCode.BAD_VALUE,
                    "an indented line comes before any field; it is left out",
                    "'Field: value' lines; indent only to continue the field above",
                    Fallback.LEFT_OUT,
                    _E,
                )
                continue
            f = block.fields[current]
            block.fields[current] = LegacyField(
                f.name, (f.value + " " + line.strip()).strip(), f.line
            )
            continue
        match = _FIELD.match(line)
        if match is None:
            host.report(
                block.file,
                lineno,
                None,
                None,
                ProblemCode.BAD_VALUE,
                f"{line.strip()[:40]!r} is not a 'Field: value' line; it is left out",
                "'Field: value'",
                Fallback.LEFT_OUT,
                _E,
            )
            current = None
            continue
        name, value = match.group(1).strip(), match.group(2).strip()
        first = block.get(name)
        if first is not None:
            host.report(
                block.file,
                lineno,
                None,
                name,
                ProblemCode.DUPLICATE_ENTRY,
                f"field {name!r} is written twice in this block (first on line {first.line}); "
                f"the second is left out",
                "each field once per block",
                Fallback.LEFT_OUT,
                _E,
            )
            current = None
            continue
        block.fields.append(LegacyField(name, value, lineno))
        current = len(block.fields) - 1


def _other_name(name: str) -> str:
    """``Affects`` -> ``affects``, ``Allocated to`` -> ``allocated_to`` (reference §10)."""
    out = re.sub(r"\s+", "_", name.strip().lower())
    return name if out in RECORD_KEYS else out


def _record(host: Host, block: LegacyBlock, level: str) -> Requirement | None:
    file = block.file
    id_field = block.get("ID")
    if id_field is None or not id_field.value:
        host.report(
            file,
            block.line,
            None,
            "ID",
            ProblemCode.MISSING_KEY,
            f"this ```{block.kind} block has no ID, so nothing can refer to it; it is left out",
            "an 'ID: ...' line in every req and asm block",
            Fallback.LEFT_OUT,
            _E,
        )
        return None
    rid = id_field.value
    if ID_PATTERN.fullmatch(rid) is None:
        host.report(
            file,
            id_field.line,
            None,
            "ID",
            ProblemCode.BAD_VALUE,
            f"ID {rid!r} is not a valid ID; the record is left out",
            "an ID of letters, digits, '_', '.', '-', starting with a letter or digit",
            Fallback.LEFT_OUT,
            _E,
        )
        return None
    kind = RecordKind.REQUIREMENT if block.kind == "req" else RecordKind.ASSUMPTION
    if not claim_record(host, rid, kind, file, id_field.line):
        return None

    used: set[str] = {"ID"}

    def value_of(name: str) -> str | None:
        f = block.get(name)
        if f is None:
            return None
        used.add(name)
        return f.value or None

    statement_field = block.get("Statement") or block.get("Assumption")
    if statement_field is not None:
        used.add(statement_field.name)
    statement = statement_field.value if statement_field is not None else ""
    if not statement:
        expected = "Assumption" if kind is RecordKind.ASSUMPTION else "Statement"
        host.report(
            file,
            statement_field.line if statement_field is not None else block.line,
            rid,
            statement_field.name if statement_field is not None else expected,
            ProblemCode.MISSING_KEY,
            f"{rid} has no statement; it is shown with an empty one",
            f"a '{expected}: ...' line",
            Fallback.DEFAULT_USED,
            _E,
        )
    level_value = value_of("Level") or level
    type_field = block.get("Type")
    requirement_type: str | None = None
    if type_field is not None:
        used.add("Type")
        requirement_type = type_field.value or None
        report_type_renamed(host, file, type_field.line, rid, "Type", used_instead=False)
    rationale = value_of("Rationale")
    status = value_of("Status")
    provenance = _provenance(block, used)
    for f in block.fields:
        if f.name.lower() in _PARENT_FIELDS:
            used.add(f.name)
            if f.value and f.value != NO_LINK:
                host.report(
                    file,
                    f.line,
                    rid,
                    f.name,
                    ProblemCode.LINK_NOT_USED,
                    f"{f.name} links {rid} to {f.value}; requirements no longer link to each "
                    f"other (D48), so the link is ignored",
                    "no parent field (arrange the register instead)",
                    Fallback.LEFT_OUT,
                    _W,
                )
    other = {_other_name(f.name): f.value for f in block.fields if f.name not in used}
    return Requirement(
        id=rid,
        location=SourceLocation(file, block.line),
        statement=statement,
        kind=kind,
        level=level_value,
        requirement_type=requirement_type,
        rationale=rationale,
        status=status,
        provenance=provenance,
        other_fields=other,
        last_line=block.last_line,
        fingerprint=None,
    )


def _provenance(block: LegacyBlock, used: set[str]) -> Provenance | None:
    """``Confirmed by`` beats ``Proposed by``, which beats ``Source`` (reference §10)."""
    fields = {
        name: f.value
        for name in ("Confirmed by", "Proposed by", "Source")
        if (f := block.get(name)) is not None and f.value
    }
    if "Confirmed by" in fields:
        used.add("Confirmed by")
        if "Source" in fields:
            used.add("Source")
        return Provenance(
            ProvenanceKind.CONFIRMED, ref=fields.get("Source"), by=fields["Confirmed by"]
        )
    if "Proposed by" in fields:
        used.add("Proposed by")
        return Provenance(ProvenanceKind.PROPOSED, by=fields["Proposed by"])
    if "Source" in fields:
        used.add("Source")
        return Provenance(ProvenanceKind.SOURCE, ref=fields["Source"])
    for name in ("Confirmed by", "Proposed by", "Source"):  # empty values carry nothing
        f = block.get(name)
        if f is not None and not f.value:
            used.add(name)
    return None


def read_level_files(host: Host, files: list[tuple[str, str]]) -> list[Requirement]:
    """The records of the old level files, in reading order.

    Args:
        host: Where problems are reported and record IDs claimed (the plan loader).
        files: ``(relative path, text)`` of each level file, in reading order
            (:func:`level_file_paths`).

    Returns:
        The usable records. Each file is reported once (``REQ_LEGACY_LEVEL_FILES``); every
        ``Type`` (``REQ_TYPE_RENAMED``) and ``Parent(s)`` link (``LINK_NOT_USED``) too.
    """
    records: list[Requirement] = []
    for rel, text in files:
        level = file_level(Path(rel).name)
        host.report(
            rel,
            None,
            None,
            None,
            ProblemCode.REQ_LEGACY_LEVEL_FILES,
            f"{rel} holds requirements in the old level-file layout (format 0.1); they are "
            f"read as written (level {level}), but the register cannot be edited until the "
            f"plan is migrated",
            "requirements.yaml and register.yaml: run 'planner migrate <folder>'",
            None,
            _W,
        )
        for block in parse_level_file(host, rel, text):
            record = _record(host, block, level)
            if record is not None:
                records.append(record)
    return records
