"""Readers of ``requirements.yaml`` and ``register.yaml`` (format 0.2, reference section 10).

Both readers are tolerant like the rest of the plan loader (D35): an entry that cannot
be used is left out, or its value replaced by its default, and reported as a
:class:`~project_planner.planfiles.model.Problem` with file, line, item and field. They
never raise for file content.

* :func:`read_requirements_file` gives the records of ``requirements.yaml``
  (:class:`~project_planner.planfiles.model.Requirement`), each with its line, last line
  and fingerprint (:mod:`project_planner.planfiles.fingerprint`).
* :func:`read_register_file` gives the
  :class:`~project_planner.planfiles.model.Register`: columns, usable rows (indents
  clamped) with index, line and fingerprint, and the retired IDs.

The readers report through a :class:`Host`, which the plan loader implements: problems
go to the plan's list and record IDs are claimed in the folder's ID registry, so a record
whose ID is already used (by a record or any other plan item) is left out
(``DUPLICATE_ID``). The rules that compare entries (unique column IDs, one row per record,
indent steps, declared tag columns) are those of
:func:`project_planner.planfiles.schema.rule_errors`, applied with lines.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Protocol

from project_planner.engine.errors import Severity
from project_planner.planfiles.fingerprint import (
    entry_spans,
    entry_start,
    fingerprint_lines,
    split_lines,
)
from project_planner.planfiles.model import (
    OUTLINES,
    REGISTER_FILE,
    REQUIREMENTS_OUTLINE,
    SOW_OUTLINE,
    STANDARDS_OUTLINE,
    Fallback,
    Outline,
    ProblemCode,
    Provenance,
    RecordKind,
    Register,
    RegisterColumn,
    RegisterRow,
    RegisterRowKind,
    Requirement,
    SourceLocation,
)
from project_planner.planfiles.values import describe, id_of, text_of
from project_planner.planfiles.yamlsource import ParsedFile, YMap, YNode, YScalar, YSeq

__all__ = [
    "COLUMN_KEYS",
    "RECORD_KEYS",
    "REGISTER_KEYS",
    "ROW_KEYS",
    "Host",
    "ProblemCode",
    "claim_record",
    "flow_text",
    "read_register_file",
    "read_requirements_file",
    "report_type_renamed",
]

RECORD_KEYS = (
    "id",
    "kind",
    "level",
    "requirement_type",
    "statement",
    "rationale",
    "status",
    "provenance",
)
"""Keys of a record with a meaning; every other key is kept as written (``other_fields``)."""
_OLD_RECORD_KEYS = ("type", "parents", "Parent(s)")
REGISTER_KEYS = (
    "columns",
    "rows",
    "sow_columns",
    "sow_rows",
    "std_columns",
    "std_rows",
    "retired_ids",
)
"""Top-level keys of ``register.yaml``."""
ROW_KEYS = ("req", "title", "note", "indent", "tags")
"""Keys of a register row."""
COLUMN_KEYS = ("id", "name")
"""Keys of a register column."""

_E = Severity.ERROR
_W = Severity.WARNING
_LEFT = Fallback.LEFT_OUT
_DEFAULT = Fallback.DEFAULT_USED
_ROW_KINDS = ("req", "title", "note")


class Host(Protocol):
    """What the readers need from the plan loader."""

    def report(
        self,
        file: str,
        line: int | None,
        item: str | None,
        key: str | None,
        code: str,
        message: str,
        expected: str | None = None,
        fallback: Fallback | None = None,
        severity: Severity = Severity.ERROR,
    ) -> None:
        """Add one problem."""

    def claim_id(self, item_id: str, kind: str, file: str, line: int) -> bool:
        """Register an ID in the folder's registry; False (reported) when already used."""

    def provenance_record(
        self, node: YNode, file: str, item: str | None, key: str
    ) -> Provenance | None:
        """Read one provenance record (reports its problems)."""

    def unknown_keys(
        self, m: YMap, allowed: Iterable[str], file: str, item: str | None, where: str
    ) -> None:
        """Report every key of ``m`` not in ``allowed`` (warning, ignored)."""


# =============================================================================
# Shared helpers
# =============================================================================


def claim_record(host: Host, record_id: str, kind: RecordKind, file: str, line: int) -> bool:
    """Claim a record's ID; ``False`` when the ID is already used (reported, record left out)."""
    return host.claim_id(record_id, kind.value, file, line)


def report_type_renamed(
    host: Host, file: str, line: int, record_id: str, key: str, *, used_instead: bool
) -> None:
    """Report ``type`` (``Type``) read as ``requirement_type`` (``REQ_TYPE_RENAMED``, warning)."""
    if used_instead:
        message = (
            f"{record_id} writes both '{key}' and 'requirement_type'; '{key}' is the old name "
            f"and is ignored, 'requirement_type' is used"
        )
        fallback: Fallback | None = _LEFT
    else:
        message = (
            f"'{key}' is the old name of 'requirement_type'; it is read as the requirement type"
        )
        fallback = None
    host.report(
        file,
        line,
        record_id,
        key,
        ProblemCode.REQ_TYPE_RENAMED,
        message,
        "requirement_type: ...",
        fallback,
        _W,
    )


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def flow_text(node: YNode, *, nested: bool = False) -> str:
    """A value as text: a scalar as written, a list or mapping in YAML flow style.

    ``Inspection`` -> ``"Inspection"``; ``[a, b]`` (or a block list) -> ``"[a, b]"``;
    ``{x: 1}`` -> ``"{x: 1}"``. Quoted scalars inside a list or mapping are written in
    double quotes.
    """
    if isinstance(node, YScalar):
        if not nested:
            return node.text
        if node.is_null:
            return "null" if node.text in ("", "~", "null", "Null", "NULL") else node.text
        if node.plain and "\n" not in node.text:
            return node.text
        return _quoted(node.text)
    if isinstance(node, YSeq):
        return "[" + ", ".join(flow_text(item, nested=True) for item in node.items) + "]"
    if isinstance(node, YMap):
        return (
            "{"
            + ", ".join(
                f"{key}: {flow_text(value, nested=True)}" for key, value in node.entries.items()
            )
            + "}"
        )
    return ""  # pragma: no cover


def _present(m: YMap, key: str) -> YNode | None:
    node = m.get(key)
    if node is None or (isinstance(node, YScalar) and node.is_null):
        return None
    return node


def _file_shape(host: Host, pf: ParsedFile, expected: str) -> None:
    what = "empty" if pf.root is None else describe(pf.root)
    host.report(
        pf.path,
        pf.root.line if pf.root is not None else None,
        None,
        None,
        ProblemCode.FILE_SHAPE,
        f"{pf.path} is {what}, not {expected}; the file is left out",
        expected,
        _LEFT,
    )


def _list(host: Host, m: YMap, key: str, file: str) -> YSeq | None:
    node = m.get(key)
    if node is None or (isinstance(node, YScalar) and node.is_null):
        return None
    if isinstance(node, YSeq):
        return node
    host.report(
        file,
        m.key_line(key),
        None,
        key,
        ProblemCode.BAD_VALUE,
        f"{key} is {describe(node)}, not a list; it is left out",
        f"a list, e.g. {key}: [...]",
        _LEFT,
    )
    return None


def _spans(lines: list[str], root: YMap, key: str, seq: YSeq) -> list[tuple[int, int] | None]:
    """The lines of each entry of the top-level list ``key`` (``None`` where unknown)."""
    if not seq.items or not lines:
        return [None] * len(seq.items)
    try:
        starts = [entry_start(lines, min(max(n.line, 1), len(lines))) for n in seq.items]
        after = [line for k, line in root.key_lines.items() if line > root.key_line(key)]
        end = min(after) if after else len(lines) + 1
        end = max(end, starts[-1] + 1)
        return list(entry_spans(lines, starts, end))
    except ValueError:
        return [None] * len(seq.items)


# =============================================================================
# requirements.yaml
# =============================================================================


def read_requirements_file(host: Host, pf: ParsedFile, text: str | None) -> list[Requirement]:
    """The usable records of ``requirements.yaml``, in file order.

    Args:
        host: Where problems are reported and IDs claimed.
        pf: The parsed file.
        text: The file's text (for fingerprints), or ``None`` when it could not be decoded.
    """
    if pf.root is None and pf.problems:
        return []  # unreadable: already reported
    root = pf.root
    if not isinstance(root, YMap) or "requirements" not in root:
        _file_shape(host, pf, "a mapping with a 'requirements' list")
        return []
    host.unknown_keys(root, ("requirements",), pf.path, None, pf.path)
    seq = _list(host, root, "requirements", pf.path)
    if seq is None:
        return []
    lines = split_lines(text) if text is not None else []
    spans = _spans(lines, root, "requirements", seq)
    out: list[Requirement] = []
    for node, span in zip(seq.items, spans, strict=True):
        record = _record(host, node, pf.path, lines, span)
        if record is not None:
            out.append(record)
    return out


def _text(host: Host, m: YMap, key: str, file: str, item: str) -> str | None:
    node = _present(m, key)
    if node is None:
        return None
    value = text_of(node, key)
    if isinstance(value, str):
        return value
    host.report(file, m.key_line(key), item, key, value.code, value.message, value.expected, _LEFT)
    return None


def _record(
    host: Host, node: YNode, file: str, lines: list[str], span: tuple[int, int] | None
) -> Requirement | None:
    if not isinstance(node, YMap):
        host.report(
            file,
            node.line,
            None,
            "requirements",
            ProblemCode.BAD_VALUE,
            f"an entry of requirements is {describe(node)}, not a record; it is left out",
            "a mapping with 'id' and 'statement'",
            _LEFT,
        )
        return None
    id_node = _present(node, "id")
    if id_node is None:
        host.report(
            file,
            node.line,
            None,
            "id",
            ProblemCode.MISSING_KEY,
            "this record has no 'id', so nothing can refer to it; it is left out",
            "an ID such as 'REQ-001'",
            _LEFT,
        )
        return None
    rid = id_of(id_node, "record id")
    if not isinstance(rid, str):
        host.report(
            file,
            node.key_line("id"),
            None,
            "id",
            rid.code,
            rid.message + "; the record is left out",
            rid.expected,
            _LEFT,
        )
        return None
    # kind first: the registry says what the ID names
    kind = RecordKind.REQUIREMENT
    kind_node = _present(node, "kind")
    if kind_node is not None:
        kinds = [k.value for k in RecordKind]
        if isinstance(kind_node, YScalar) and kind_node.text in kinds:
            kind = RecordKind(kind_node.text)
        else:
            host.report(
                file,
                node.key_line("kind"),
                rid,
                "kind",
                ProblemCode.BAD_VALUE,
                f"kind {describe(kind_node)} is not known; {rid} is read as a requirement",
                "kind: requirement | assumption | sow | standard",
                _DEFAULT,
            )
    if not claim_record(host, rid, kind, file, node.key_line("id")):
        return None

    statement = ""
    statement_node = _present(node, "statement")
    if statement_node is None:
        host.report(
            file,
            node.line,
            rid,
            "statement",
            ProblemCode.MISSING_KEY,
            f"{rid} has no 'statement'; it is shown with an empty one",
            "statement: what is required (or assumed)",
            _DEFAULT,
        )
    else:
        value = text_of(statement_node, "statement")
        if isinstance(value, str):
            statement = value
        else:
            host.report(
                file,
                node.key_line("statement"),
                rid,
                "statement",
                value.code,
                value.message + "; an empty statement is shown",
                value.expected,
                _DEFAULT,
            )

    level = _text(host, node, "level", file, rid)
    requirement_type = _text(host, node, "requirement_type", file, rid)
    if "type" in node:
        old = _text(host, node, "type", file, rid)
        both = "requirement_type" in node
        report_type_renamed(host, file, node.key_line("type"), rid, "type", used_instead=both)
        if not both:
            requirement_type = old
    for key in ("parents", "Parent(s)"):
        if key in node:
            host.report(
                file,
                node.key_line(key),
                rid,
                key,
                ProblemCode.LINK_NOT_USED,
                f"'{key}' links {rid} to other records; requirements no longer link to each "
                f"other (D48), so it is ignored",
                "no parent links (arrange the register instead)",
                _LEFT,
                _W,
            )
    provenance: Provenance | None = None
    prov_node = _present(node, "provenance")
    if prov_node is not None:
        provenance = host.provenance_record(prov_node, file, rid, "provenance")
    other = {
        key: flow_text(value)
        for key, value in node.entries.items()
        if key not in RECORD_KEYS and key not in _OLD_RECORD_KEYS
    }
    first = span[0] if span is not None else node.line
    layout = {
        key: value.layout
        for key, value in node.entries.items()
        if isinstance(value, YScalar) and value.layout is not None
    }
    return Requirement(
        id=rid,
        location=SourceLocation(file, first),
        statement=statement,
        kind=kind,
        level=level,
        requirement_type=requirement_type,
        rationale=_text(host, node, "rationale", file, rid),
        status=_text(host, node, "status", file, rid),
        provenance=provenance,
        other_fields=other,
        layout=layout,
        last_line=span[1] if span is not None else None,
        fingerprint=fingerprint_lines(lines, span) if span is not None else None,
    )


# =============================================================================
# register.yaml
# =============================================================================


def read_register_file(
    host: Host,
    pf: ParsedFile,
    text: str | None,
    known_ids: Iterable[str],
    sow_ids: Iterable[str] = (),
    std_ids: Iterable[str] = (),
) -> Register:
    """The register as loaded from ``register.yaml`` (reference "The register").

    Args:
        host: Where problems are reported.
        pf: The parsed file.
        text: The file's text (for fingerprints), or ``None``.
        known_ids: IDs of the plan's requirements and assumptions; a row of ``rows`` naming
            another ID is left out (``REGISTER_UNKNOWN_ID``).
        sow_ids: IDs of the statement-of-work items (kind ``sow``, #359): the records the rows
            of ``sow_rows`` may name.
        std_ids: IDs of the requirements of industry standards (kind ``standard``, #363): the
            records the rows of ``std_rows`` may name.
    """
    file = pf.path
    if pf.root is None and pf.problems:
        return Register(file=REGISTER_FILE)
    root = pf.root
    if not isinstance(root, YMap):
        _file_shape(host, pf, "a mapping with 'columns', 'rows' and 'retired_ids'")
        return Register(file=REGISTER_FILE)
    host.unknown_keys(root, REGISTER_KEYS, file, None, file)
    lines = split_lines(text) if text is not None else []
    ids = {
        REQUIREMENTS_OUTLINE.name: set(known_ids),
        SOW_OUTLINE.name: set(sow_ids),
        STANDARDS_OUTLINE.name: set(std_ids),
    }
    found: dict[str, tuple[RegisterColumn, ...] | tuple[RegisterRow, ...]] = {}
    for outline in OUTLINES:
        columns = _columns(host, root, file, outline.columns_key)
        others = {i: o for o in OUTLINES if o is not outline for i in ids[o.name]}
        found[outline.columns_key] = columns
        found[outline.rows_key] = _rows(
            host,
            root,
            file,
            lines,
            {c.id for c in columns},
            ids[outline.name],
            outline.rows_key,
            others,
        )
    retired = _retired(host, root, file)
    return Register(file=REGISTER_FILE, retired_ids=retired, **found)  # type: ignore[arg-type]


def _columns(host: Host, root: YMap, file: str, key: str = "columns") -> tuple[RegisterColumn, ...]:
    seq = _list(host, root, key, file)
    if seq is None:
        return ()
    out: list[RegisterColumn] = []
    seen: dict[str, int] = {}
    for node in seq.items:
        if not isinstance(node, YMap):
            host.report(
                file,
                node.line,
                None,
                key,
                ProblemCode.BAD_VALUE,
                f"an entry of {key} is {describe(node)}, not a column; it is left out",
                "{id: ..., name: ...}",
                _LEFT,
            )
            continue
        id_node, name_node = _present(node, "id"), _present(node, "name")
        if id_node is None or name_node is None:
            missing = "'id'" if id_node is None else "'name'"
            if id_node is None and name_node is None:
                missing = "'id' and 'name'"
            host.report(
                file,
                node.line,
                None,
                "id" if id_node is None else "name",
                ProblemCode.MISSING_KEY,
                f"this column has no {missing}; it is left out",
                "{id: a stable column ID, name: the header shown}",
                _LEFT,
            )
            continue
        cid = id_of(id_node, "column id")
        if not isinstance(cid, str):
            host.report(
                file,
                node.key_line("id"),
                None,
                "id",
                cid.code,
                cid.message + "; the column is left out",
                cid.expected,
                _LEFT,
            )
            continue
        host.unknown_keys(node, COLUMN_KEYS, file, cid, "a register column")
        name = text_of(name_node, "column name")
        if not isinstance(name, str) or name == "":
            host.report(
                file,
                node.key_line("name"),
                cid,
                "name",
                ProblemCode.BAD_VALUE,
                f"the name of column {cid} is {describe(name_node)}, not text; "
                f"the column is left out",
                "a header text",
                _LEFT,
            )
            continue
        if cid in seen:
            host.report(
                file,
                node.key_line("id"),
                cid,
                "id",
                ProblemCode.DUPLICATE_ENTRY,
                f"column {cid} is already declared (line {seen[cid]}); this one is left out",
                "each column ID once",
                _LEFT,
            )
            continue
        seen[cid] = node.line
        out.append(RegisterColumn(cid, name, SourceLocation(file, node.line)))
    return tuple(out)


def _rows(
    host: Host,
    root: YMap,
    file: str,
    lines: list[str],
    columns: set[str],
    known: set[str],
    key: str = "rows",
    other: Mapping[str, Outline] | None = None,
) -> tuple[RegisterRow, ...]:
    """The usable rows of one outline: ``rows`` (requirements and assumptions), ``sow_rows``
    (statement-of-work items, #359) or ``std_rows`` (requirements of industry standards, #363).
    ``other`` gives, for the IDs of the other outlines' records, the outline each belongs to: a
    row here naming one of them is left out with a message that says where it belongs."""
    seq = _list(host, root, key, file)
    if seq is None:
        return ()
    spans = _spans(lines, root, key, seq)
    out: list[RegisterRow] = []
    shown: dict[str, int] = {}
    previous = -1  # indent of the row kept before; the first row may have indent 0 only
    for index, (node, span) in enumerate(zip(seq.items, spans, strict=True)):
        line = span[0] if span is not None else node.line
        if not isinstance(node, YMap):
            host.report(
                file,
                line,
                None,
                key,
                ProblemCode.BAD_VALUE,
                f"row {index} is {describe(node)}, not a row; it is left out",
                "{req: ID}, {title: text} or {note: text}, with optional indent and tags",
                _LEFT,
            )
            continue
        present = [k for k in _ROW_KINDS if k in node]
        if len(present) != 1:
            found = ", ".join(present) if present else "none of them"
            host.report(
                file,
                line,
                None,
                key,
                ProblemCode.BAD_VALUE,
                f"row {index} must have exactly one of req, title or note (it has {found}); "
                f"it is left out",
                "exactly one of req, title or note",
                _LEFT,
            )
            continue
        kind = RegisterRowKind(present[0])
        value_node = node.entries[kind.value]
        req_id: str | None = None
        row_text: str | None = None
        item: str | None = None
        if kind is RegisterRowKind.REQ:
            ref = id_of(value_node, "req")
            if not isinstance(ref, str):
                host.report(
                    file,
                    line,
                    None,
                    "req",
                    ref.code,
                    ref.message + "; the row is left out",
                    ref.expected,
                    _LEFT,
                )
                continue
            item = ref
            if other is not None and ref in other:
                where = other[ref].rows_key
                what = f"shown in {other[ref].title}"
                host.report(
                    file,
                    line,
                    ref,
                    "req",
                    ProblemCode.REGISTER_UNKNOWN_ID,
                    f"row {index} of {key} names {ref}, which is {what}; its row belongs in "
                    f"{where}, so this row is left out",
                    f"a row in {where}",
                    _LEFT,
                )
                continue
            if ref not in known:
                host.report(
                    file,
                    line,
                    ref,
                    "req",
                    ProblemCode.REGISTER_UNKNOWN_ID,
                    f"row {index} names {ref}, which no record in requirements.yaml has; "
                    f"the row is left out",
                    "the ID of a record in requirements.yaml",
                    _LEFT,
                )
                continue
            if ref in shown:
                host.report(
                    file,
                    line,
                    ref,
                    "req",
                    ProblemCode.DUPLICATE_ENTRY,
                    f"{ref} already has a row (line {shown[ref]}); this row is left out",
                    "one row per record",
                    _LEFT,
                )
                continue
            req_id = ref
        else:
            value = text_of(value_node, kind.value)
            if not isinstance(value, str) or value == "":
                host.report(
                    file,
                    line,
                    None,
                    kind.value,
                    ProblemCode.BAD_VALUE,
                    f"the {kind.value} of row {index} is {describe(value_node)}, not text; "
                    f"the row is left out",
                    "a non-empty text",
                    _LEFT,
                )
                continue
            row_text = value
        host.unknown_keys(node, ROW_KEYS, file, item, "a register row")
        indent = _indent(host, node, file, line, item, index, previous)
        previous = indent
        tags = _tags(host, node, file, line, item, columns)
        if req_id is not None:
            shown[req_id] = line
        out.append(
            RegisterRow(
                kind=kind,
                indent=indent,
                req_id=req_id,
                text=row_text,
                tags=tags,
                index=index,
                location=SourceLocation(file, line),
                last_line=span[1] if span is not None else None,
                fingerprint=fingerprint_lines(lines, span) if span is not None else None,
            )
        )
    return tuple(out)


def _indent(
    host: Host, node: YMap, file: str, line: int, item: str | None, index: int, previous: int
) -> int:
    indent = 0
    value = _present(node, "indent")
    if value is not None:
        if (
            isinstance(value, YScalar)
            and value.plain
            and value.tag == "tag:yaml.org,2002:int"
            and value.text.isdigit()
        ):
            indent = int(value.text)
        else:
            host.report(
                file,
                line,
                item,
                "indent",
                ProblemCode.BAD_VALUE,
                f"indent {describe(value)} of row {index} is not a whole number >= 0; 0 is used",
                "a whole number >= 0",
                _DEFAULT,
            )
    if indent > previous + 1:
        allowed = previous + 1
        host.report(
            file,
            line,
            item,
            "indent",
            ProblemCode.OUT_OF_RANGE,
            f"indent {indent} of row {index} is more than one level deeper than the row above; "
            f"{allowed} is used",
            f"at most {allowed}",
            _DEFAULT,
        )
        indent = allowed
    return indent


def _tags(
    host: Host, node: YMap, file: str, line: int, item: str | None, columns: set[str]
) -> dict[str, str]:
    tags_node = _present(node, "tags")
    if tags_node is None:
        return {}
    if not isinstance(tags_node, YMap):
        host.report(
            file,
            line,
            item,
            "tags",
            ProblemCode.BAD_VALUE,
            f"tags is {describe(tags_node)}, not a mapping of column -> value; it is left out",
            "tags: {<column id>: <value>}",
            _LEFT,
        )
        return {}
    out: dict[str, str] = {}
    for key, value in tags_node.entries.items():
        if key not in columns:
            host.report(
                file,
                line,
                item,
                "tags",
                ProblemCode.UNKNOWN_REF,
                f"tag column {key!r} is not declared in columns; this tag is left out",
                "the id of a column declared in columns",
                _LEFT,
            )
            continue
        if not isinstance(value, YScalar):
            host.report(
                file,
                line,
                item,
                "tags",
                ProblemCode.BAD_VALUE,
                f"the {key} tag is {describe(value)}, not text; it is left out",
                "a single text value",
                _LEFT,
            )
            continue
        if value.is_null or value.text == "":
            continue
        out[key] = value.text
    return out


def _retired(host: Host, root: YMap, file: str) -> tuple[str, ...]:
    seq = _list(host, root, "retired_ids", file)
    if seq is None:
        return ()
    out: list[str] = []
    for node in seq.items:
        rid = id_of(node, "retired ID")
        if not isinstance(rid, str):
            host.report(
                file,
                node.line,
                None,
                "retired_ids",
                rid.code,
                rid.message + "; it is left out",
                rid.expected,
                _LEFT,
            )
        elif rid not in out:
            out.append(rid)
    return tuple(out)
