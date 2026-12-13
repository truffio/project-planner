"""``set_setting``: the project settings of ``plan.yaml`` (feature #257).

:func:`apply_setting_edit` takes the text of ``plan.yaml`` and one ``set_setting`` request of
``contract/edit.schema.json`` and returns the answer and the file to write, in the style of
:func:`project_planner.edits.plan_settings.apply_plan_edit`. It reads and writes nothing.

Rules
-----
* **One key's lines.** Only the line of the key in the ``project`` block changes (or is added,
  or removed); a comment after the value on that line is kept. Every other byte stays.
* **Values are checked as the loader checks them** (reference §4 ``project``), so a change never
  writes a value the loader would replace by its default: ``name`` is text on one line;
  ``start`` a date ``YYYY-MM-DD`` that exists (up to 9900-12-31); ``currency`` three upper-case
  letters; ``cost_report_unit`` ``person_hours``, ``person_days`` or ``person_years``. A bad
  value is ``400 INVALID_VALUE`` with the reason, and nothing is written.
* **Resetting** (``value: null``) removes the key, so the default applies (``currency`` USD,
  ``cost_report_unit`` person_days). ``name`` and ``start`` have no default and cannot be
  removed (``INVALID_VALUE``).
* **Settings carry no origin** and no provenance is written.
* **Fingerprint** (optional): that of the ``project`` block (its key line to its last line of
  content, as the calendar's), :func:`project_fingerprint`. A different one is ``409`` (item
  ``{kind: settings, id: <project ID>}``) and nothing is written.
* A ``project`` written on one line (``project: {...}``) is ``NOT_ALLOWED``: write it one key
  per line to change it here.
* A new key is placed after the key that comes before it in the order ``id``, ``name``,
  ``description``, ``start``, ``currency``, ``cost_report_unit``.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

import yaml

from project_planner.edits._text import LineEdits
from project_planner.edits._validate import InvalidRequest, validate_request
from project_planner.edits._yaml import (
    Doc,
    NotReadable,
    get,
    is_null,
    last_line,
    pairs,
    parse_doc,
    scalar,
    text_value,
)
from project_planner.edits.plan_settings import PlanEditResult
from project_planner.planfiles.fingerprint import fingerprint_lines
from project_planner.planfiles.model import PLAN_FILE

__all__ = [
    "PROJECT_KEYS",
    "SETTING_KEYS",
    "SETTING_OPERATIONS",
    "SETTING_OPS",
    "apply_setting_edit",
    "project_fingerprint",
]

SETTING_OPS = frozenset({"set_setting"})
"""The operation of this module (``ChangeOp`` in ``contract/edit.schema.json``)."""

SETTING_KEYS = ("name", "start", "currency", "cost_report_unit")
"""``SettingKey`` of the contract."""

PROJECT_KEYS = ("id", "name", "description", "start", "currency", "cost_report_unit")
"""The keys of the ``project`` block in the order a new key is placed by."""

COST_REPORT_UNITS = ("person_hours", "person_days", "person_years")
LATEST_START = dt.date(9900, 12, 31)
"""The loader's latest usable start (``planfiles.loader._LATEST_START``)."""

_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_CURRENCY = re.compile(r"[A-Z]{3}")
_LINE_BREAKS = ("\r", "\n", "\x85", " ", " ")


class _Refused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class _Conflict(Exception):
    def __init__(self, body: dict[str, Any]) -> None:
        super().__init__("conflict")
        self.body = body


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


def _content_end(doc: Doc, first: int, last: int) -> int:
    while last > first and (doc.tf.is_blank(last) or doc.tf.is_comment(last)):
        last -= 1
    return last


def _project_span(doc: Doc) -> tuple[int, int] | None:
    found = doc.key("project")
    if found is None:
        return None
    key_node, value = found
    first = _line(key_node)
    if is_null(value):
        return first, first
    end = min(last_line(value), doc.next_key_line("project") - 1, len(doc.tf.lines))
    return first, _content_end(doc, first, max(first, end))


def project_fingerprint(text: str) -> str | None:
    """Fingerprint of the ``project`` block of ``plan.yaml``, or ``None`` when it has none."""
    try:
        doc = parse_doc(PLAN_FILE, text)
    except NotReadable:
        return None
    span = _project_span(doc)
    return None if span is None else fingerprint_lines(doc.tf.lines, span)


# ----------------------------------------------------------------------------- values


def _name(value: str) -> str:
    text = value.strip()
    if not text:
        raise _Refused("INVALID_VALUE", "The plan needs a name; it cannot be empty.")
    if any(b in text for b in _LINE_BREAKS):
        raise _Refused("INVALID_VALUE", "The plan's name is one line of text.")
    return scalar(text, flow=False)


def _start(value: str) -> str:
    text = value.strip()
    match = _DATE.fullmatch(text)
    if match is None:
        raise _Refused(
            "INVALID_VALUE", f"The start must be a date written YYYY-MM-DD; {value!r} is not."
        )
    try:
        day = dt.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        raise _Refused(
            "INVALID_VALUE", f"{text} is not a date: that day does not exist in the calendar."
        ) from None
    if day > LATEST_START:
        raise _Refused(
            "INVALID_VALUE",
            f"{text} is too late to calculate a schedule; give a date up to "
            f"{LATEST_START.isoformat()}.",
        )
    return day.isoformat()


def _currency(value: str) -> str:
    text = value.strip()
    if _CURRENCY.fullmatch(text) is None:
        raise _Refused(
            "INVALID_VALUE",
            f"A currency is three upper-case letters, such as EUR or USD; {value!r} is not.",
        )
    return text


def _unit(value: str) -> str:
    text = value.strip()
    if text not in COST_REPORT_UNITS:
        raise _Refused(
            "INVALID_VALUE",
            f"The cost report unit is person_hours, person_days or person_years; {value!r} is "
            "not one of them.",
        )
    return text


_RENDER = {"name": _name, "start": _start, "currency": _currency, "cost_report_unit": _unit}


# ----------------------------------------------------------------------------- writing


def _project_map(doc: Doc) -> yaml.MappingNode:
    found = doc.key("project")
    if found is None or is_null(found[1]):
        raise _Refused(
            "NOT_ALLOWED", "plan.yaml has no project block; write project: with id, name and start."
        )
    value = found[1]
    if not isinstance(value, yaml.MappingNode):
        raise _Refused("NOT_ALLOWED", "The project in plan.yaml is not a mapping; fix it first.")
    if value.flow_style:
        raise _Refused(
            "NOT_ALLOWED",
            "The project in plan.yaml is written on one line ({...}); write it one key per line "
            "to change its settings here.",
        )
    return value


def _key_spans(doc: Doc, mapping: yaml.MappingNode, stop: int) -> dict[str, tuple[int, int]]:
    """Lines of each key of a block mapping that ends before line ``stop``."""
    items = list(pairs(mapping))
    out: dict[str, tuple[int, int]] = {}
    for i, (name, key_node, value) in enumerate(items):
        first = _line(key_node)
        nxt = _line(items[i + 1][1]) - 1 if i + 1 < len(items) else stop - 1
        end = min(last_line(value), nxt)
        out[name] = (first, _content_end(doc, first, max(first, end)))
    return out


def _trailing_comment(doc: Doc, value: yaml.Node) -> str:
    """`` # comment`` written after a one-line scalar value, else ``""``."""
    if not isinstance(value, yaml.ScalarNode) or value.start_mark.line != value.end_mark.line:
        return ""
    line = doc.tf.line(_line(value))
    rest = line[int(value.end_mark.column) :]
    return rest if rest.strip().startswith("#") else ""


def _set(doc: Doc, key: str, rendered: str | None) -> LineEdits:
    mapping = _project_map(doc)
    span = _project_span(doc)
    assert span is not None
    spans = _key_spans(doc, mapping, span[1] + 1)
    column = next((int(k.start_mark.column) for _, k, _ in pairs(mapping)), 2)
    edits = LineEdits(doc.tf)
    own = spans.get(key)
    if rendered is None:
        if own is not None:
            if len(spans) == 1:  # pragma: no cover - a project of one key has no start
                raise _Refused("NOT_ALLOWED", "The project block would be left empty.")
            edits.delete(*own)
        return edits
    if own is not None:
        value = get(mapping, key)
        assert value is not None
        first_line = doc.tf.line(own[0])
        prefix = first_line[: len(first_line) - len(first_line.lstrip(" "))]
        if first_line.lstrip(" ").startswith("- "):  # pragma: no cover - not a list entry
            prefix += "- "
        comment = _trailing_comment(doc, value) if own[0] == own[1] else ""
        edits.replace(own[0], own[1], [f"{prefix}{key}: {rendered}{comment}"])
        return edits
    rank = PROJECT_KEYS.index(key)
    before = [spans[k] for k in PROJECT_KEYS[:rank] if k in spans]
    anchor = max(before, key=lambda s: s[1])[1] if before else span[0]
    edits.insert_after(anchor, [f"{' ' * column}{key}: {rendered}"])
    return edits


def _current(doc: Doc, key: str) -> str | None:
    found = doc.key("project")
    if found is None or not isinstance(found[1], yaml.MappingNode):
        return None
    return text_value(get(found[1], key))


def _project_id(doc: Doc) -> str:
    return _current(doc, "id") or "project"


def apply_setting_edit(
    texts: Mapping[str, str | None],
    request: Mapping[str, Any],
    *,
    author: str | None = None,
    today: dt.date | None = None,
) -> PlanEditResult:
    """Set or reset one project setting (``set_setting``).

    Args:
        texts: The plan files by name; only ``plan.yaml`` is read.
        request: The ``set_setting`` request (checked here against the schema too).
        author: Not used: settings carry no origin (accepted so every change operation
            takes the same arguments).
        today: Not used, for the same reason.

    Returns:
        200 with the ``settings`` item and its new fingerprint (no ``items`` when the value
        was already so); 400 ``INVALID_VALUE``/``NOT_ALLOWED``/``FILE_NOT_READABLE``/
        ``INVALID_REQUEST``; 409 when the ``project`` block's fingerprint differs.
    """
    del author, today
    try:
        op = validate_request(request)
        if op not in SETTING_OPS:
            raise InvalidRequest("op: expected set_setting")
    except InvalidRequest as exc:
        return PlanEditResult(400, {"problem": {"code": "INVALID_REQUEST", "message": str(exc)}})
    key: str = request["key"]
    value: str | None = request["value"]
    text = texts.get(PLAN_FILE)
    try:
        if text is None:
            raise _Refused("FILE_NOT_READABLE", "There is no plan.yaml in the folder.")
        try:
            doc = parse_doc(PLAN_FILE, text)
        except NotReadable as exc:
            raise _Refused("FILE_NOT_READABLE", f"{exc}. Fix the file first.") from None
        if "fingerprint" in request:
            span = _project_span(doc)
            current = None if span is None else fingerprint_lines(doc.tf.lines, span)
            if current != request["fingerprint"]:
                raise _Conflict(
                    {
                        "item": {"kind": "settings", "id": _project_id(doc)},
                        "yours": value,
                        "theirs": _current(doc, key),
                    }
                )
        if value is None and key in ("name", "start"):
            raise _Refused(
                "INVALID_VALUE",
                f"The plan's {key} cannot be removed; give a new {key} instead.",
            )
        rendered = None if value is None else _RENDER[key](value)
        edits = _set(doc, key, rendered)
    except _Refused as exc:
        return PlanEditResult(400, {"problem": {"code": exc.code, "message": exc.message}})
    except _Conflict as exc:
        return PlanEditResult(409, {"conflict": exc.body})
    if edits.empty:
        return PlanEditResult(200, {"ok": True})
    new_text = edits.apply()[0].text
    if new_text == doc.tf.text:
        return PlanEditResult(200, {"ok": True})
    _check(new_text, key, value, rendered)
    item: dict[str, Any] = {"kind": "settings", "id": _project_id(doc), "change": "changed"}
    new_print = project_fingerprint(new_text)
    if new_print is not None:
        item["fingerprint"] = new_print
    return PlanEditResult(200, {"ok": True, "items": [item]}, ((PLAN_FILE, new_text),))


def _check(new_text: str, key: str, value: str | None, rendered: str | None) -> None:
    """The setting reads back as written (a bug of this module otherwise)."""
    loaded = yaml.safe_load(new_text)
    got = loaded.get("project", {}).get(key) if isinstance(loaded, dict) else None
    if rendered is None:
        if got is not None:  # pragma: no cover - a bug
            raise RuntimeError(f"project.{key} would still be written")
        return
    assert value is not None
    expected: Any = dt.date.fromisoformat(rendered) if key == "start" else value.strip()
    if got != expected:  # pragma: no cover - a bug
        raise RuntimeError(f"project.{key} would be read as {got!r}, not {expected!r}")


SETTING_OPERATIONS = {"set_setting": apply_setting_edit}
"""Operation name -> function, for the dispatcher (M07)."""
