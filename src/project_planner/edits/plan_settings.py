"""Edits of the calendar and the people (the viewer's Working calendar and Resources views).

:func:`apply_plan_edit` takes the texts of the plan files concerned and one request of
``contract/edit.schema.json`` whose ``op`` is a :data:`PLAN_OPS` name, and returns the answer
and the files to write. Like :func:`project_planner.edits.apply` it reads and writes nothing.

Rules
-----
* **Only the lines concerned change.** A calendar setting is its key's lines in the ``calendar``
  block of ``plan.yaml``; a person is their entry in the ``people`` list of the file that holds
  it. Comments and the other keys stay as written, so a change is a short Git diff.
* **Fingerprints** (:func:`calendar_fingerprint`, :func:`person_fingerprints`) are those of
  :mod:`project_planner.planfiles.fingerprint`: the calendar block from its key line to its last
  line of content, a person from the line of their ``-`` to their last line. The snapshot sends
  the same values (``project.calendar_fingerprint``, ``people[].fingerprint``); a request whose
  fingerprint differs is a conflict (409) and nothing is written.
* **Values are checked as the loader checks them** (``docs/format/reference.md`` §calendar,
  §people), so an edit never writes a value the loader would replace by its default: a bad value
  is ``INVALID_VALUE`` and nothing is written.
* **Nothing is invented.** Clearing a calendar setting removes its key (the default then applies,
  and the snapshot says so); a missing rate stays missing; a new person gets only what was typed.
  Setting or clearing ``hourly_rate`` removes that rate's provenance entry, which described the
  old value: no provenance is written for a value the owner typed.
* **Layouts the viewer does not edit**: a calendar written on one line (``calendar: {...}``), or a
  calendar or people list that is not a block mapping or list, is ``NOT_ALLOWED`` with a message
  saying how to write it; nothing is changed.
* **Removing a person** is refused (``NOT_ALLOWED``) while a task or a sprint track names them;
  the message lists them. A person already gone answers 200.
* **A new person** is written at the end of the ``people`` list, in the style of the entries
  already there (one line ``{id: ..., name: ...}`` when they are, else one key per line). Their
  ID is ``P-`` and the first word of the name in capitals (accents removed), made unique with
  ``-2``, ``-3``... across every ID of the plan.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import yaml

from project_planner.edits._text import LineEdits, TextFile
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    block_value_lines,
    flow_mapping,
    get,
    inline,
    is_null,
    last_line,
    pairs,
    parse_doc,
    scalar,
    text_value,
)
from project_planner.planfiles.fingerprint import fingerprint_lines
from project_planner.planfiles.model import PLAN_FILE

__all__ = [
    "CALENDAR_KEYS",
    "PERSON_FIELDS",
    "PLAN_OPS",
    "PlanEditResult",
    "apply_plan_edit",
    "calendar_fingerprint",
    "person_fingerprints",
]

PLAN_OPS = frozenset(
    {"set_calendar", "set_calendar_days", "add_person", "set_person", "delete_person"}
)
"""The operations of ``PlanEditOp`` in ``contract/edit.schema.json``."""

CALENDAR_KEYS = ("hours_per_day", "working_days_per_year", "working_weekdays", "workday_start")
DAYS_KEYS = ("holidays", "exceptions")
PERSON_FIELDS = ("name", "role", "hourly_rate", "description")

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")
_DEFAULT_HOURS = Decimal(8)
_DEFAULT_START = 9 * 60


@dataclass(frozen=True)
class PlanEditResult:
    """Status and ``EditAnswer`` body, and ``(file, new text)`` to write (empty unless 200); a
    text of ``None`` removes the file (a WBS file whose last item was deleted)."""

    status: int
    answer: dict[str, Any]
    writes: tuple[tuple[str, str | None], ...] = ()


class _Refused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class _Conflict(Exception):
    def __init__(self, kind: str, item_id: str | None, yours: str | None, theirs: str | None):
        super().__init__(kind)
        self.body: dict[str, Any] = {
            "item": {"kind": kind, **({"id": item_id} if item_id is not None else {})},
            "yours": yours,
            "theirs": theirs,
        }


# ----------------------------------------------------------------------------- locating


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


def _content_end(tf: TextFile, first: int, last: int) -> int:
    """``last`` moved up past blank and comment lines, not above ``first``."""
    while last > first and (tf.is_blank(last) or tf.is_comment(last)):
        last -= 1
    return last


def _calendar_span(doc: Doc) -> tuple[int, int] | None:
    found = doc.key("calendar")
    if found is None:
        return None
    key_node, value = found
    first = _line(key_node)
    if is_null(value):
        return first, first
    end = min(last_line(value), doc.next_key_line("calendar") - 1, len(doc.tf.lines))
    return first, _content_end(doc.tf, first, max(first, end))


def calendar_fingerprint(text: str) -> str | None:
    """Fingerprint of the ``calendar`` block of ``plan.yaml``, or ``None`` when it has none."""
    try:
        doc = parse_doc(PLAN_FILE, text)
    except NotReadable:
        return None
    span = _calendar_span(doc)
    return None if span is None else fingerprint_lines(doc.tf.lines, span)


def _person_id(node: yaml.Node) -> str | None:
    if not isinstance(node, yaml.MappingNode):
        return None
    return text_value(get(node, "id"))


def person_fingerprints(text: str, name: str = PLAN_FILE) -> dict[str, str]:
    """Person ID -> fingerprint of their entry, for every person of ``text``'s ``people`` list."""
    try:
        part = parse_doc(name, text).list_part("people")
    except NotReadable:
        return {}
    out: dict[str, str] = {}
    for entry in part.entries:
        pid = _person_id(entry.node)
        if pid is not None and pid not in out:
            out[pid] = entry.fingerprint
    return out


# ----------------------------------------------------------------------------- values


def _decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _number_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _hours(text: str) -> Decimal:
    value = _decimal(text)
    if value is None or value <= 0 or value > 24 or (value * 60) % 1 != 0:
        raise _Refused(
            "INVALID_VALUE",
            "Hours per day must be a number of hours more than 0 and at most 24, "
            f"in whole minutes (7.5 yes, 7.333 no); {text!r} is not.",
        )
    return value


def _days_per_year(text: str) -> int:
    try:
        value = int(text.strip())
    except ValueError:
        value = 0
    if not 1 <= value <= 366:
        raise _Refused(
            "INVALID_VALUE",
            f"Working days per year must be a whole number from 1 to 366; {text!r} is not.",
        )
    return value


def _weekdays(text: str) -> list[str]:
    names = {w.lower(): w for w in _WEEKDAYS}
    days: set[str] = set()
    for token in re.split(r"[\s,]+", text.strip()):
        if not token:
            continue
        day = names.get(token[:3].lower()) if len(token) >= 3 else None
        if day is None or (len(token) > 3 and not _full_name(token, day)):
            raise _Refused(
                "INVALID_VALUE",
                f"{token!r} is not a day of the week; use Mon, Tue, Wed, Thu, Fri, Sat, Sun.",
            )
        days.add(day)
    if not days:
        raise _Refused("INVALID_VALUE", "At least one working weekday is needed.")
    return [d for d in _WEEKDAYS if d in days]


def _full_name(token: str, day: str) -> bool:
    full = {
        "Mon": "monday",
        "Tue": "tuesday",
        "Wed": "wednesday",
        "Thu": "thursday",
        "Fri": "friday",
        "Sat": "saturday",
        "Sun": "sunday",
    }[day]
    return full.startswith(token.lower())


def _start(text: str) -> int:
    match = _TIME.fullmatch(text.strip())
    if match is None:
        raise _Refused(
            "INVALID_VALUE",
            f"The workday start must be a time HH:MM, such as 08:30; {text!r} is not.",
        )
    return int(match.group(1)) * 60 + int(match.group(2))


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise _Refused("INVALID_VALUE", f"{text!r} is not a date (YYYY-MM-DD).") from None


def _rate(text: str) -> Decimal:
    value = _decimal(text)
    if value is None or value < 0:
        raise _Refused(
            "INVALID_VALUE",
            f"An hourly rate must be a number of 0 or more (0 means free); {text!r} is not.",
        )
    return value


# ----------------------------------------------------------------------------- the calendar


def _calendar_map(doc: Doc) -> yaml.MappingNode | None:
    found = doc.key("calendar")
    if found is None or is_null(found[1]):
        return None
    value = found[1]
    if not isinstance(value, yaml.MappingNode):
        raise _Refused(
            "NOT_ALLOWED",
            "The calendar in plan.yaml is not a mapping of settings; fix plan.yaml first.",
        )
    if value.flow_style and not value.value:
        return None  # `calendar: {}`: no settings
    if value.flow_style:
        raise _Refused(
            "NOT_ALLOWED",
            "The calendar in plan.yaml is written on one line ({...}); write it one setting per "
            "line to edit it here.",
        )
    return value


def _key_span(doc: Doc, mapping: yaml.MappingNode, key: str, stop: int) -> tuple[int, int] | None:
    """Lines of ``key`` and its value inside a block mapping that ends before line ``stop``."""
    items = list(mapping.value)
    for i, (k, v) in enumerate(items):
        if isinstance(k, yaml.ScalarNode) and k.value == key:
            first = _line(k)
            nxt = _line(items[i + 1][0]) - 1 if i + 1 < len(items) else stop - 1
            end = min(last_line(v), nxt)
            return first, _content_end(doc.tf, first, max(first, end))
    return None


def _key_column(doc: Doc, mapping: yaml.MappingNode, default: int) -> int:
    for k, _ in mapping.value:
        return int(k.start_mark.column)
    return default


def _setting(mapping: yaml.MappingNode | None, key: str) -> str | None:
    if mapping is None:
        return None
    node = get(mapping, key)
    return None if node is None or is_null(node) else text_value(node)


def _current_hours(mapping: yaml.MappingNode | None) -> Decimal:
    value = _decimal(_setting(mapping, "hours_per_day") or "")
    return value if value is not None and 0 < value <= 24 else _DEFAULT_HOURS


def _current_start(mapping: yaml.MappingNode | None) -> int:
    match = _TIME.fullmatch((_setting(mapping, "workday_start") or "").strip())
    return int(match.group(1)) * 60 + int(match.group(2)) if match else _DEFAULT_START


def _set_calendar(doc: Doc, request: Mapping[str, Any]) -> None:
    key: str = request["key"]
    value: str | None = request["value"]
    mapping = _calendar_map(doc)
    if value is None:
        _write_calendar_key(doc, mapping, key, None)
        return
    hours: Decimal | None = None
    start: int | None = None
    if key == "hours_per_day":
        hours = _hours(value)
        start = _current_start(mapping)
        rendered = _number_text(hours)
    elif key == "workday_start":
        start = _start(value)
        hours = _current_hours(mapping)
        rendered = f'"{value.strip()}"'
    elif key == "working_days_per_year":
        rendered = str(_days_per_year(value))
    else:
        rendered = "[" + ", ".join(_weekdays(value)) + "]"
    if hours is not None and start is not None and start + hours * 60 > 24 * 60:
        raise _Refused(
            "INVALID_VALUE",
            "The working day must end by midnight: workday start plus hours per day "
            f"({_number_text(hours)} h from {start // 60:02d}:{start % 60:02d}) passes 24:00.",
        )
    _write_calendar_key(doc, mapping, key, [rendered])


def _write_calendar_key(
    doc: Doc, mapping: yaml.MappingNode | None, key: str, value_lines: list[str] | None
) -> None:
    """Write ``key: <value_lines[0]>`` (+ following lines) in the calendar, or remove the key."""
    tf = doc.tf
    edits = doc_edits(doc)
    span = _calendar_span(doc)
    if mapping is None:
        if value_lines is None:
            return
        block = ["calendar:", *_indented(key, value_lines, 2)]
        if span is not None:  # `calendar:` with nothing (null)
            edits.replace(span[0], span[1], block)
        else:
            _insert_section(doc, edits, block, after=("project",))
        return
    assert span is not None
    column = _key_column(doc, mapping, 2)
    stop = span[1] + 1
    own = _key_span(doc, mapping, key, stop)
    if value_lines is None:
        if own is None:
            return
        if len(mapping.value) == 1:
            edits.replace(
                span[0], span[1], [tf.line(span[0]).split("calendar", 1)[0] + "calendar: {}"]
            )
        else:
            edits.delete(*own)
        return
    new = _indented(key, value_lines, column)
    if own is not None:
        edits.replace(own[0], own[1], new)
    else:
        edits.insert_after(span[1], new)


def _indented(key: str, value_lines: list[str], column: int) -> list[str]:
    pad = " " * column
    first, *rest = value_lines
    if first == "":  # a block list follows
        return [f"{pad}{key}:", *[f"{pad}{line}" for line in rest]]
    return [f"{pad}{key}: {first}", *[f"{pad}{line}" for line in rest]]


def _days_from(mapping: yaml.MappingNode | None, key: str) -> list[date]:
    out: list[date] = []
    node = get(mapping, key) if mapping is not None else None
    if not isinstance(node, yaml.SequenceNode):
        return out
    for item in node.value:
        raw = (
            text_value(get(item, "date"))
            if isinstance(item, yaml.MappingNode)
            else text_value(item)
        )
        try:
            out.append(date.fromisoformat(raw or ""))
        except ValueError:
            continue
    return out


def _set_calendar_days(doc: Doc, request: Mapping[str, Any]) -> None:
    key: str = request["key"]
    mapping = _calendar_map(doc)
    seen: set[date] = set()
    other = set(_days_from(mapping, "exceptions" if key == "holidays" else "holidays"))
    rows: list[str] = []
    entries = sorted(request["days"], key=lambda d: str(d.get("date", "")))
    for entry in entries:
        day = _iso_date(entry["date"])
        if day in seen:
            raise _Refused("INVALID_VALUE", f"{day.isoformat()} is listed twice.")
        seen.add(day)
        if day in other:
            raise _Refused(
                "INVALID_VALUE",
                f"{day.isoformat()} is already a holiday; an exception cannot fall on a holiday."
                if key == "exceptions"
                else f"{day.isoformat()} is an exception day; remove the exception first.",
            )
        items = [("date", day.isoformat())]
        if key == "exceptions":
            kind = entry.get("kind")
            if kind not in ("working", "nonworking"):
                raise _Refused(
                    "INVALID_VALUE",
                    f"The exception on {day.isoformat()} needs a kind: working or non-working.",
                )
            items.append(("kind", kind))
        name = (entry.get("name") or "").strip()
        if name:
            items.append(("name", scalar(name, flow=True)))
        rows.append("  - " + flow_mapping(items))
    _write_calendar_key(doc, mapping, key, ["", *rows] if rows else None)


# ----------------------------------------------------------------------------- people


@dataclass
class _Found:
    file: str
    doc: Doc
    entry_first: int
    entry_last: int
    node: yaml.MappingNode
    fingerprint: str


def _people_docs(texts: Mapping[str, str | None]) -> list[tuple[str, Doc]]:
    docs: list[tuple[str, Doc]] = []
    for name, text in texts.items():
        if text is None:
            continue
        try:
            docs.append((name, parse_doc(name, text)))
        except NotReadable as exc:
            if name == PLAN_FILE:
                raise _Refused("FILE_NOT_READABLE", f"{exc}. Fix the file first.") from None
    return docs


def _find_person(docs: list[tuple[str, Doc]], pid: str) -> _Found | None:
    for name, doc in docs:
        try:
            part = doc.list_part("people")
        except NotReadable:
            continue
        for entry in part.entries:
            if _person_id(entry.node) == pid:
                assert isinstance(entry.node, yaml.MappingNode)
                return _Found(name, doc, entry.first, entry.last, entry.node, entry.fingerprint)
    return None


def _person_value(node: yaml.MappingNode, field: str) -> str | None:
    value = get(node, field)
    return None if value is None or is_null(value) else text_value(value)


def _rendered(field: str, value: str) -> str:
    if field == "hourly_rate":
        return _number_text(_rate(value))
    text = value.strip() if field == "name" else value
    return text


def _set_person(docs: list[tuple[str, Doc]], request: Mapping[str, Any]) -> str:
    pid: str = request["id"]
    field: str = request["field"]
    value: str | None = request["value"]
    found = _find_person(docs, pid)
    if found is None:
        raise _Conflict("person", pid, value, None)
    if found.fingerprint != request["fingerprint"]:
        raise _Conflict("person", pid, value, _person_value(found.node, field))
    if field == "name" and (value is None or not value.strip()):
        raise _Refused("INVALID_VALUE", "A person needs a name.")
    text = _rendered(field, value) if value is not None else None
    doc, node = found.doc, found.node
    edits = doc_edits(doc)
    if node.flow_style:
        items: list[tuple[str, str]] = []
        written = False
        for name, k, v in pairs(node):
            if name == field:
                written = True
                if text is not None:
                    items.append((inline(doc, k), _flow_value(field, text)))
                continue
            if name == "provenance" and field == "hourly_rate":
                rest = (
                    [
                        (inline(doc, kk), inline(doc, vv))
                        for n2, kk, vv in pairs(v)
                        if n2 != "hourly_rate"
                    ]
                    if isinstance(v, yaml.MappingNode)
                    else None
                )
                if rest:
                    items.append((inline(doc, k), flow_mapping(rest)))
                continue
            items.append((inline(doc, k), inline(doc, v)))
        if not written and text is not None:
            items.append((field, _flow_value(field, text)))
        prefix = doc.tf.line(found.entry_first)
        dash = len(prefix) - len(prefix.lstrip(" "))
        edits.replace(
            found.entry_first, found.entry_last, [" " * dash + "- " + flow_mapping(items)]
        )
        return found.file
    column = _key_column(doc, node, 4)
    stop = found.entry_last + 1
    own = _key_span(doc, node, field, stop)
    if text is None:
        if own is not None:
            if doc.tf.line(own[0]).lstrip(" ").startswith("- "):
                raise _Refused(
                    "NOT_ALLOWED",
                    f"{field} is the first key of the entry of {pid}; "
                    "write id first to remove it here.",
                )
            edits.delete(*own)
    else:
        new = (
            [f"{' ' * column}{field}: {text}"]
            if field == "hourly_rate"
            else block_value_lines(field, text, column)
        )
        if own is not None:
            first_line = doc.tf.line(own[0])
            if first_line.lstrip(" ").startswith("- "):  # the key is on the line of the dash
                new[0] = (
                    first_line[: len(first_line) - len(first_line.lstrip(" "))]
                    + "- "
                    + new[0].lstrip(" ")
                )
            edits.replace(own[0], own[1], new)
        else:
            edits.insert_after(found.entry_last, new)
    if field == "hourly_rate":
        _drop_rate_provenance(doc, node, edits, stop)
    return found.file


def _flow_value(field: str, text: str) -> str:
    return text if field == "hourly_rate" else scalar(text, flow=True)


def _drop_rate_provenance(doc: Doc, node: yaml.MappingNode, edits: LineEdits, stop: int) -> None:
    prov = get(node, "provenance")
    if not isinstance(prov, yaml.MappingNode) or get(prov, "hourly_rate") is None:
        return
    span = _key_span(doc, node, "provenance", stop)
    if span is None:
        return
    others = [(n, k, v) for n, k, v in pairs(prov) if n != "hourly_rate"]
    if not others:
        edits.delete(*span)
        return
    if prov.flow_style:
        line = doc.tf.line(span[0])
        pad = line[: len(line) - len(line.lstrip(" "))]
        dash = "- " if line.lstrip(" ").startswith("- ") else ""
        rest = flow_mapping([(inline(doc, k), inline(doc, v)) for _, k, v in others])
        edits.replace(span[0], span[1], [f"{pad}{dash}provenance: {rest}"])
        return
    inner = _key_span(doc, prov, "hourly_rate", span[1] + 1)
    if inner is not None:
        edits.delete(*inner)


def _ascii_word(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[A-Za-z0-9]+", plain)
    return words[0].upper() if words else "PERSON"


def _new_person_id(name: str, used: frozenset[str]) -> str:
    base = f"P-{_ascii_word(name)}"[:20]
    if base not in used:
        return base
    n = 2
    while f"{base}-{n}" in used:
        n += 1
    return f"{base}-{n}"


def _add_person(
    docs: list[tuple[str, Doc]], request: Mapping[str, Any], used: frozenset[str]
) -> tuple[str, str]:
    name = request["name"].strip()
    if not name:
        raise _Refused("INVALID_VALUE", "A person needs a name.")
    fields: list[tuple[str, str]] = [("name", name)]
    for field in ("role", "hourly_rate", "description"):
        value = request.get(field)
        if value is not None and value.strip():
            fields.append((field, _rendered(field, value)))
    known: set[str] = set(used)
    target: tuple[str, Doc] | None = None
    for file, doc in docs:
        try:
            part = doc.list_part("people")
        except NotReadable as exc:
            raise _Refused("NOT_ALLOWED", f"{exc}; fix {file} first.") from None
        for written in part.entries:
            pid = _person_id(written.node)
            if pid:
                known.add(pid)
        if target is None and part.present:
            target = (file, doc)
    pid = _new_person_id(name, frozenset(known))
    if target is None:
        target = next(((f, d) for f, d in docs if f == PLAN_FILE), None)
        if target is None:
            raise _Refused("FILE_NOT_READABLE", "plan.yaml cannot be read. Fix the file first.")
    file, doc = target
    part = doc.list_part("people")
    edits = doc_edits(doc)
    flow_entries = bool(part.entries) and all(
        isinstance(e.node, yaml.MappingNode) and e.node.flow_style for e in part.entries
    )
    dash = doc.dash_column(part, 2)
    if flow_entries:
        new_lines = [
            " " * dash
            + "- "
            + flow_mapping([("id", pid)] + [(k, _flow_value(k, v)) for k, v in fields])
        ]
    else:
        column = dash + 2
        new_lines = [" " * dash + "- id: " + scalar(pid, flow=False)]
        for k, v in fields:
            new_lines += (
                [f"{' ' * column}{k}: {v}"]
                if k == "hourly_rate"
                else block_value_lines(k, v, column)
            )
    if part.entries and part.is_block:
        edits.insert_after(
            _content_end(doc.tf, part.entries[-1].first, part.entries[-1].last), new_lines
        )
    elif part.present:
        if part.entries:
            raise _Refused(
                "NOT_ALLOWED",
                f"The people in {file} are written on one line ([...]); write one person per "
                "line to add people here.",
            )
        key_line = part.key_line
        end = (
            key_line
            if part.value is None or is_null(part.value)
            else max(key_line, last_line(part.value))
        )
        end = min(end, doc.next_key_line("people") - 1)
        edits.replace(key_line, _content_end(doc.tf, key_line, end), ["people:", *new_lines])
    else:
        _insert_section(doc, edits, ["people:", *new_lines], after=("calendar", "project"))
    return file, pid


def _delete_person(
    docs: list[tuple[str, Doc]], request: Mapping[str, Any], refs: Mapping[str, Sequence[str]]
) -> str | None:
    pid: str = request["id"]
    found = _find_person(docs, pid)
    if found is None:
        return None
    if found.fingerprint != request["fingerprint"]:
        raise _Conflict("person", pid, None, _person_value(found.node, "name"))
    users = list(refs.get(pid, ()))
    if users:
        shown = ", ".join(users[:8]) + (f" and {len(users) - 8} more" if len(users) > 8 else "")
        raise _Refused(
            "NOT_ALLOWED",
            f"{_person_value(found.node, 'name') or pid} is still named by {shown}. "
            "Take them off those first.",
        )
    doc = found.doc
    part = doc.list_part("people")
    edits = doc_edits(doc)
    if len(part.entries) == 1:
        key_line = part.key_line
        line = doc.tf.line(key_line)
        edits.replace(key_line, found.entry_last, [line[: line.index("people")] + "people: []"])
    else:
        edits.delete(found.entry_first, found.entry_last)
    return found.file


# ----------------------------------------------------------------------------- shared


_local = threading.local()


def doc_edits(doc: Doc) -> LineEdits:
    """The one :class:`LineEdits` of ``doc`` for the request being applied (per thread)."""
    pending: dict[int, LineEdits] = _local.edits
    edits = pending.get(id(doc))
    if edits is None:
        edits = pending[id(doc)] = LineEdits(doc.tf)
    return edits


def _insert_section(doc: Doc, edits: LineEdits, block: list[str], after: Sequence[str]) -> None:
    """Add a top-level section after the first of ``after`` the file has, else at the end."""
    for name in after:
        found = doc.key(name)
        if found is None:
            continue
        key_node, value = found
        first = _line(key_node)
        end = min(
            first if is_null(value) else last_line(value),
            doc.next_key_line(name) - 1,
            len(doc.tf.lines),
        )
        edits.insert_after(_content_end(doc.tf, first, max(first, end)), ["", *block])
        return
    count = len(doc.tf.lines)
    edits.insert_after(
        _content_end(doc.tf, 1, count) if count else 0, ["", *block] if count else block
    )


def _person_provenance(docs: list[tuple[str, Doc]], pid: str, key: str, flow: str | None) -> None:
    """One key of a person's provenance map becomes ``flow`` (one flow mapping), or goes
    when ``flow`` is ``None``; the map goes when it is left empty (M16)."""
    found = _find_person(docs, pid)
    if found is None:
        return
    doc, node = found.doc, found.node
    prov = get(node, "provenance")
    items = (
        [(n, inline(doc, k), inline(doc, v)) for n, k, v in pairs(prov)]
        if isinstance(prov, yaml.MappingNode)
        else []
    )
    if flow is None:
        if all(n != key for n, _, _ in items):
            return
        items = [item for item in items if item[0] != key]
    elif any(n == key for n, _, _ in items):
        items = [(n, k, flow if n == key else v) for n, k, v in items]
    else:
        items.append((key, key, flow))
    rendered = flow_mapping([(k, v) for _, k, v in items]) if items else None
    edits = doc_edits(doc)
    if node.flow_style:
        out: list[tuple[str, str]] = []
        for name, k, v in pairs(node):
            if name == "provenance":
                if rendered is not None:
                    out.append((inline(doc, k), rendered))
                continue
            out.append((inline(doc, k), inline(doc, v)))
        if rendered is not None and get(node, "provenance") is None:
            out.append(("provenance", rendered))
        prefix = doc.tf.line(found.entry_first)
        dash = len(prefix) - len(prefix.lstrip(" "))
        edits.replace(found.entry_first, found.entry_last, [" " * dash + "- " + flow_mapping(out)])
        return
    column = _key_column(doc, node, 4)
    span = _key_span(doc, node, "provenance", found.entry_last + 1)
    if span is None:
        if rendered is not None:
            edits.insert_after(
                _content_end(doc.tf, found.entry_first, found.entry_last),
                [f"{' ' * column}provenance: {rendered}"],
            )
        return
    if rendered is None:
        edits.delete(*span)
        return
    line = doc.tf.line(span[0])
    pad = line[: len(line) - len(line.lstrip(" "))]
    marker = "- " if line.lstrip(" ").startswith("- ") else ""
    edits.replace(span[0], span[1], [f"{pad}{marker}provenance: {rendered}"])


def _writes(docs: list[tuple[str, Doc]], pending: Mapping[int, LineEdits]) -> list[tuple[str, str]]:
    writes: list[tuple[str, str]] = []
    for file, doc in docs:
        edits = pending.get(id(doc))
        if edits is None or edits.empty:
            continue
        new_tf, _ = edits.apply()
        new_text = new_tf.text
        if new_text != doc.tf.text:
            writes.append((file, new_text))
    return writes


def apply_plan_edit(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    used_ids: frozenset[str] = frozenset(),
    references: Mapping[str, Sequence[str]] | None = None,
    author: str = "owner-viewer",
    today: date | None = None,
) -> PlanEditResult:
    """Apply one calendar or people edit (``request`` already checked against the schema).

    Args:
        texts: ``plan.yaml`` and every other plan file that holds a ``people`` list, by name
            (``None`` for a file that does not exist).
        request: The request; ``op`` is one of :data:`PLAN_OPS`.
        used_ids: Every ID of the plan, so a new person never takes one.
        references: Person ID -> the tasks and tracks that name them (for ``delete_person``).
        author: Who sends it; gives the ``by`` of an ``origin`` written (M16).
        today: The date written with an origin (default: today).

    ``add_person`` with an origin writes it as the person's provenance entry ``item``;
    ``set_person`` writes it as the field's entry, or removes that entry when no origin is
    given (it described the old value).
    """
    _local.edits = {}
    op = request["op"]
    try:
        docs = _people_docs(texts)
        plan_doc = next((d for f, d in docs if f == PLAN_FILE), None)
        created: str | None = None
        if op in ("set_calendar", "set_calendar_days"):
            if plan_doc is None:
                raise _Refused("FILE_NOT_READABLE", "plan.yaml cannot be read. Fix the file first.")
            current = _calendar_span(plan_doc)
            current_print = (
                None if current is None else fingerprint_lines(plan_doc.tf.lines, current)
            )
            if current_print != request["fingerprint"]:
                raise _Conflict("calendar", None, request.get("value"), None)
            if op == "set_calendar":
                _set_calendar(plan_doc, request)
            else:
                _set_calendar_days(plan_doc, request)
        elif op == "set_person":
            _set_person(docs, request)
        elif op == "add_person":
            _, created = _add_person(docs, request, used_ids)
        elif op == "delete_person":
            _delete_person(docs, request, references or {})
        else:  # pragma: no cover - the validator only lets PLAN_OPS through
            raise _Refused("INVALID_REQUEST", f"unknown operation {op!r}")
    except _Refused as exc:
        return PlanEditResult(400, {"problem": {"code": exc.code, "message": exc.message}})
    except _Conflict as exc:
        return PlanEditResult(409, {"conflict": exc.body})
    finally:
        pending: dict[int, LineEdits] = _local.edits
        _local.edits = {}
    writes = _writes(docs, pending)
    new_texts = {**{f: d.tf.text for f, d in docs}, **dict(writes)}
    if op in ("set_person", "add_person"):
        pid = created if created is not None else str(request["id"])
        key = "item" if op == "add_person" else str(request["field"])
        origin = request.get("origin")
        flow: str | None = None
        if isinstance(origin, Mapping):
            from project_planner.edits._provenance import by_for, flow_text, provenance_entry

            by = by_for(str(origin["kind"]), author)
            entry = provenance_entry(origin, by=by, on=today or date.today())
            flow = flow_text(entry)
        if flow is not None or op == "set_person":
            _local.edits = {}
            try:
                again = _people_docs(new_texts)
                _person_provenance(again, pid, key, flow)
                more = _writes(again, _local.edits)
            finally:
                _local.edits = {}
            if more:
                order = [f for f, _ in writes] + [f for f, _ in more if f not in dict(writes)]
                merged = {**dict(writes), **dict(more)}
                writes = [(f, merged[f]) for f in order]
                new_texts = {**new_texts, **dict(more)}
    answer: dict[str, Any] = {"ok": True}
    if created is not None:
        answer["created_id"] = created
    if op in ("set_calendar", "set_calendar_days"):
        answer["fingerprint"] = calendar_fingerprint(new_texts[PLAN_FILE])
    elif op in ("set_person", "add_person"):
        pid = created if created is not None else request["id"]
        for file, text in new_texts.items():
            fp = person_fingerprints(text, file).get(pid)
            if fp is not None:
                answer["fingerprint"] = fp
                break
    return PlanEditResult(200, answer, tuple(writes))
