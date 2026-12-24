"""Checking an edit request against ``contract/edit.schema.json`` (no schema library).

The rules are those of the schema, written out: required keys, no other keys,
types, ``minLength``, ``minimum``, the enums and the fingerprint pattern. One
difference: ``token`` may be left out, because the edit layer does not check it
(the service's write guard does, and ``planner edit`` has none); when present it
must be a non-empty string as the schema says.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

_FINGERPRINT = re.compile(r"[0-9a-f]{12}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

Check = Callable[[Any, str], None]


class InvalidRequest(Exception):
    """The request does not match the schema (``INVALID_REQUEST``)."""


def _fail(path: str, expected: str) -> None:
    raise InvalidRequest(f"{path}: expected {expected}")


def _text(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value:
        _fail(path, "non-empty text")


def _text_or_null(value: Any, path: str) -> None:
    if value is not None and not isinstance(value, str):
        _fail(path, "text or null")


def _nonempty_text_or_null(value: Any, path: str) -> None:
    if value is not None:
        _text(value, path)


def _whole(value: Any, path: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        _fail(path, "a whole number >= 0")


def _fingerprint(value: Any, path: str) -> None:
    if not isinstance(value, str) or _FINGERPRINT.fullmatch(value) is None:
        _fail(path, "a fingerprint (12 lower-case hex characters)")


def _fingerprint_or_null(value: Any, path: str) -> None:
    if value is not None:
        _fingerprint(value, path)


def _any_text(value: Any, path: str) -> None:
    if not isinstance(value, str):
        _fail(path, "text")


def _date_text(value: Any, path: str) -> None:
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        _fail(path, "a date YYYY-MM-DD")


def _enum(*choices: Any) -> Check:
    def check(value: Any, path: str) -> None:
        if isinstance(value, bool) or value not in choices:
            _fail(path, " or ".join(repr(c) for c in choices))

    return check


def _object(value: Any, path: str, required: dict[str, Check], optional: dict[str, Check]) -> None:
    if not isinstance(value, Mapping):
        _fail(path, "an object")
    for key in value:
        if key not in required and key not in optional:
            raise InvalidRequest(f"{path}: unknown key {key!r}")
    for key, check in required.items():
        if key not in value:
            raise InvalidRequest(f"{path}: missing key {key!r}")
        check(value[key], f"{path}.{key}")
    for key, check in optional.items():
        if key in value:
            check(value[key], f"{path}.{key}")


def _row_at(value: Any, path: str) -> None:
    _object(value, path, {"index": _whole, "fingerprint": _fingerprint}, {})


def _row_ref(value: Any, path: str) -> None:
    if isinstance(value, Mapping) and "id" in value:
        _object(value, path, {"id": _text}, {})
    else:
        _row_at(value, path)


def _row_ref_or_null(value: Any, path: str) -> None:
    if value is not None:
        _row_ref(value, path)


def _calendar_day(value: Any, path: str) -> None:
    _object(
        value,
        path,
        {"date": _date_text},
        {"name": _any_text, "kind": _enum("working", "nonworking")},
    )


def _list_or_empty_of(item: Check) -> Check:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, list):
            _fail(path, "a list")
        for i, entry in enumerate(value):
            item(entry, f"{path}[{i}]")

    return check


def _list_of(item: Check) -> Check:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, list) or not value:
            _fail(path, "a non-empty list")
        for i, entry in enumerate(value):
            item(entry, f"{path}[{i}]")

    return check


_OPERATIONS: dict[str, tuple[dict[str, Check], dict[str, Check]]] = {
    "add_row": (
        {
            "kind": _enum("title", "note"),
            "after": _row_ref_or_null,
            "indent": _whole,
            "text": _text,
        },
        {},
    ),
    "set_row_text": ({"row": _row_at, "text": _text}, {}),
    "delete_rows": ({"rows": _list_of(_row_at)}, {}),
    "move_rows": ({"rows": _list_of(_row_ref), "after": _row_ref_or_null}, {}),
    "indent_rows": ({"rows": _list_of(_row_ref), "delta": _enum(1, -1)}, {}),
    "add_requirement": (
        {
            "kind": _enum("requirement", "assumption", "sow", "standard"),
            "after": _row_ref_or_null,
            "indent": _whole,
            "statement": _text,
        },
        {},
    ),
    "set_field": (
        {"id": _text, "fingerprint": _fingerprint, "field": _text, "value": _text_or_null},
        {},
    ),
    "delete_requirement": ({"id": _text, "fingerprint": _fingerprint}, {}),
    # #344: a row becomes another kind in place
    "change_kind": (
        {
            "row": _row_ref,
            "kind": _enum("title", "note", "requirement", "assumption", "sow", "standard"),
        },
        {"fingerprint": _fingerprint},
    ),
    "set_tag": (
        {"row": _row_ref, "column": _text, "value": _nonempty_text_or_null},
        {},
    ),
    "add_column": ({"name": _text}, {"at": _whole}),
    "rename_column": ({"id": _text, "name": _text}, {}),
    "move_column": ({"id": _text, "to": _whole}, {}),
    "remove_column": ({"id": _text}, {}),
    # The calendar and the people (PlanEditOp; see project_planner.edits.plan_settings).
    "set_calendar": (
        {
            "key": _enum(
                "hours_per_day", "working_days_per_year", "working_weekdays", "workday_start"
            ),
            "value": _text_or_null,
            "fingerprint": _fingerprint_or_null,
        },
        {},
    ),
    "set_calendar_days": (
        {
            "key": _enum("holidays", "exceptions"),
            "days": _list_or_empty_of(_calendar_day),
            "fingerprint": _fingerprint_or_null,
        },
        {},
    ),
    "add_person": (
        {"name": _text},
        {"role": _text, "hourly_rate": _text, "description": _text},
    ),
    "set_person": (
        {
            "id": _text,
            "fingerprint": _fingerprint,
            "field": _enum("name", "role", "hourly_rate", "description"),
            "value": _text_or_null,
        },
        {},
    ),
    "delete_person": ({"id": _text, "fingerprint": _fingerprint}, {}),
}

# M07: labels on the operations that create, confirmed on deletes and removals (D65).
_LABEL = re.compile(r"[A-Za-z0-9_-]{1,40}")


def _label(value: Any, path: str) -> None:
    if not isinstance(value, str) or _LABEL.fullmatch(value) is None:
        _fail(path, "a label (1 to 40 letters, digits, _ or -)")


def _bool(value: Any, path: str) -> None:
    if not isinstance(value, bool):
        _fail(path, "true or false")


for _name in ("add_row", "add_requirement", "add_column", "add_person", "change_kind"):
    _OPERATIONS[_name][1]["label"] = _label
for _name in ("delete_rows", "delete_requirement", "remove_column", "delete_person"):
    _OPERATIONS[_name][1]["confirmed"] = _bool


# M04: staffing, plan settings and confirm_values (edits/staffing.py, settings.py, confirm.py).
_M04_ITEM_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*|@[A-Za-z0-9_-]{1,40}")


def _m04_item_ref(value: Any, path: str) -> None:
    if not isinstance(value, str) or _M04_ITEM_REF.fullmatch(value) is None:
        _fail(path, 'an item ID (or "@label" in a batch)')


def _m04_percent(value: Any, path: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        _fail(path, "a number or its text")


def _m04_count(value: Any, path: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        _fail(path, "a whole number >= 1")


def _m04_bool(value: Any, path: str) -> None:
    if not isinstance(value, bool):
        _fail(path, "true or false")


def _m04_origin(value: Any, path: str) -> None:
    from project_planner.edits._provenance import OriginError, check_origin

    try:
        check_origin(value)
    except OriginError as exc:
        raise InvalidRequest(f"{path}: {exc}") from None


def _m04_value_ref(value: Any, path: str) -> None:
    _object(
        value,
        path,
        {"item": _m04_item_ref, "field": _text},
        {"fingerprint": _fingerprint},
    )


_M04_TASK = {"task": _m04_item_ref}
_OPERATIONS.update(
    {
        "set_assignment": (
            {**_M04_TASK, "person": _m04_item_ref, "percent": _m04_percent},
            {"origin": _m04_origin, "fingerprint": _fingerprint},
        ),
        "remove_assignment": (
            {**_M04_TASK, "person": _m04_item_ref},
            {"fingerprint": _fingerprint, "confirmed": _m04_bool},
        ),
        "set_need": (
            {**_M04_TASK, "role": _text},
            {
                "count": _m04_count,
                "percent": _m04_percent,
                "origin": _m04_origin,
                "fingerprint": _fingerprint,
            },
        ),
        "remove_need": (
            {**_M04_TASK, "role": _text},
            {"fingerprint": _fingerprint, "confirmed": _m04_bool},
        ),
        "set_setting": (
            {
                "key": _enum("name", "start", "currency", "cost_report_unit"),
                "value": _text_or_null,
            },
            {"fingerprint": _fingerprint},
        ),
        "confirm_values": ({"values": _list_of(_m04_value_ref)}, {}),
    }
)


# M03: WBS items, sizing and dependencies (edits/wbs/). The rules across keys (at least one of
# name/description/objective, exactly one of effort/duration, type or lag) are checked there.
def _m03_ref_or_null(value: Any, path: str) -> None:
    if value is not None:
        _m04_item_ref(value, path)


_M03_FP = {"fingerprint": _fingerprint}
_M03_PAIR = {"predecessor": _m04_item_ref, "successor": _m04_item_ref}
_M03_LINK = _enum("FS", "SS", "FF", "SF")
_OPERATIONS.update(
    {
        "add_item": (
            {
                "kind": _enum("group", "task", "milestone"),
                "parent": _m03_ref_or_null,
                "name": _text,
            },
            {
                "place_after": _m03_ref_or_null,
                "description": _text,
                "objective": _text,
                "label": _label,
                "origin": _m04_origin,
            },
        ),
        "set_item": (
            {"id": _m04_item_ref},
            {
                **_M03_FP,
                "name": _text,
                "description": _nonempty_text_or_null,
                "objective": _nonempty_text_or_null,
                "origin": _m04_origin,
            },
        ),
        "move_item": (
            {"id": _m04_item_ref, "parent": _m03_ref_or_null},
            {**_M03_FP, "place_after": _m03_ref_or_null},
        ),
        "delete_item": ({"id": _m04_item_ref}, {**_M03_FP, "confirmed": _bool}),
        "set_sizing": (
            {"id": _m04_item_ref, "origin": _m04_origin},
            {**_M03_FP, "effort": _text, "duration": _text},
        ),
        "clear_sizing": ({"id": _m04_item_ref}, {**_M03_FP}),
        "add_dependency": (
            {**_M03_PAIR},
            {"type": _M03_LINK, "lag": _text, "origin": _m04_origin, **_M03_FP},
        ),
        "set_dependency": (
            {**_M03_PAIR},
            {"type": _M03_LINK, "lag": _nonempty_text_or_null, "origin": _m04_origin, **_M03_FP},
        ),
        "remove_dependency": ({**_M03_PAIR}, {**_M03_FP, "confirmed": _bool}),
    }
)


def validate_request(request: Any) -> str:
    """Check a request; return its operation name.

    Raises:
        InvalidRequest: with a message naming the first key that is wrong.
    """
    if not isinstance(request, Mapping):
        raise InvalidRequest("the request must be a JSON object")
    op = request.get("op")
    if not isinstance(op, str) or op not in _OPERATIONS:
        raise InvalidRequest(f"op: expected one of {', '.join(_OPERATIONS)}")
    required, optional = _OPERATIONS[op]
    _object(
        request,
        "request",
        {"op": lambda v, p: None, **required},
        {"token": _text, **optional},
    )
    return op


# M16: origins on requirements and people; level, type and fields of a new requirement.
def _field_texts(value: Any, path: str) -> None:
    if not isinstance(value, Mapping):
        _fail(path, "an object of field names and their values as text")
    for name, text in value.items():
        _text(text, f"{path}.{name}")


# #359, #363: the row and column operations name the outline they change: the requirements register
# (the default), the statement of work (register: "sow") or the industry standards ("standards").
# A record's outline follows its kind.
REGISTER_OUTLINE_OPS = (
    "add_row",
    "set_row_text",
    "delete_rows",
    "move_rows",
    "indent_rows",
    "set_tag",
    "add_column",
    "rename_column",
    "move_column",
    "remove_column",
    "change_kind",
)
for _name in REGISTER_OUTLINE_OPS:
    _OPERATIONS[_name][1]["register"] = _enum("requirements", "sow", "standards")

_OPERATIONS["add_requirement"][1].update(
    {
        "level": _text,
        "requirement_type": _text,
        "fields": _field_texts,
        "origin": _m04_origin,
    }
)
for _name in ("set_field", "add_person", "set_person", "change_kind"):
    _OPERATIONS[_name][1]["origin"] = _m04_origin


# M05: sprints and backlog (project_planner.edits.sprints)
from project_planner.edits.sprints.schema import SPRINT_OPERATIONS  # noqa: E402

_OPERATIONS.update(SPRINT_OPERATIONS)

OPERATION_NAMES = tuple(_OPERATIONS)
"""The operations of the contract, in schema order."""
