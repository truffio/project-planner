"""The requests of the sprint and backlog operations, checked against ``edit.schema.json``.

Written out like :mod:`project_planner.edits._validate` (no schema library): required keys, no
other keys, types, ``minLength``, enums and patterns. :data:`SPRINT_OPERATIONS` is registered in
that module's operation table. The checks raise ``InvalidRequest`` of that module, imported when
a check runs (so this module can be imported by it).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

__all__ = ["SPRINT_OPERATIONS", "SPRINT_OPS"]

Check = Callable[[Any, str], None]

_ITEM_REF = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*|@[A-Za-z0-9_-]{1,40})")
_LABEL = re.compile(r"[A-Za-z0-9_-]{1,40}")
_SPRINT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*[0-9]")
_FINGERPRINT = re.compile(r"[0-9a-f]{12}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _fail(path: str, expected: str) -> None:
    from project_planner.edits._validate import InvalidRequest

    raise InvalidRequest(f"{path}: expected {expected}")


def _unknown(path: str, key: str) -> None:
    from project_planner.edits._validate import InvalidRequest

    raise InvalidRequest(f"{path}: unknown key {key!r}")


def _missing(path: str, key: str) -> None:
    from project_planner.edits._validate import InvalidRequest

    raise InvalidRequest(f"{path}: missing key {key!r}")


def _text(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value:
        _fail(path, "non-empty text")


def _text_or_null(value: Any, path: str) -> None:
    if value is not None and not isinstance(value, str):
        _fail(path, "text or null")


def _nonempty_or_null(value: Any, path: str) -> None:
    if value is not None:
        _text(value, path)


def _boolean(value: Any, path: str) -> None:
    if not isinstance(value, bool):
        _fail(path, "true or false")


def _pattern(regex: re.Pattern[str], what: str) -> Check:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, str) or regex.fullmatch(value) is None:
            _fail(path, what)

    return check


_item_ref = _pattern(_ITEM_REF, 'an item ID (or an "@label")')
_label = _pattern(_LABEL, "a label (letters, digits, _ and -, at most 40)")
_sprint = _pattern(_SPRINT, "a sprint ID (track ID and number, A3)")
_fingerprint = _pattern(_FINGERPRINT, "a fingerprint (12 lower-case hex characters)")
_date = _pattern(_DATE, "a date YYYY-MM-DD")


def _item_ref_or_null(value: Any, path: str) -> None:
    if value is not None:
        _item_ref(value, path)


def _number_or_text(value: Any, path: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        _fail(path, "a number or its text")


def _enum(*choices: str) -> Check:
    def check(value: Any, path: str) -> None:
        if value not in choices:
            _fail(path, " or ".join(repr(c) for c in choices))

    return check


def _object(value: Any, path: str, required: dict[str, Check], optional: dict[str, Check]) -> None:
    if not isinstance(value, Mapping):
        _fail(path, "an object")
    for key in value:
        if key not in required and key not in optional:
            _unknown(path, key)
    for key, check in required.items():
        if key not in value:
            _missing(path, key)
        check(value[key], f"{path}.{key}")
    for key, check in optional.items():
        if key in value:
            check(value[key], f"{path}.{key}")


def _origin(value: Any, path: str) -> None:
    from project_planner.edits._provenance import OriginError, check_origin
    from project_planner.edits._validate import InvalidRequest

    try:
        check_origin(value)
    except OriginError as exc:
        raise InvalidRequest(f"{path}: {exc}") from exc


def _member(value: Any, path: str) -> None:
    _object(value, path, {"person": _item_ref}, {"percent": _number_or_text})


def _members(value: Any, path: str) -> None:
    if not isinstance(value, list):
        _fail(path, "a list")
    for i, entry in enumerate(value):
        _member(entry, f"{path}[{i}]")


_COMMON = {"label": _label, "origin": _origin}
_CONFIRMED = {"confirmed": _boolean}

SPRINT_OPERATIONS: dict[str, tuple[dict[str, Check], dict[str, Check]]] = {
    "add_series": (
        {"name": _text, "sprint_length": _text},
        {
            "parent": _item_ref_or_null,
            "place_after": _item_ref_or_null,
            "description": _text,
            "start": _date,
            "focus_factor": _number_or_text,
            **_COMMON,
        },
    ),
    "set_series": (
        {
            "id": _item_ref,
            "field": _enum(
                "name", "description", "parent", "sprint_length", "start", "focus_factor"
            ),
            "value": _text_or_null,
        },
        {"fingerprint": _fingerprint, "origin": _origin},
    ),
    "remove_series": ({"id": _item_ref}, {"fingerprint": _fingerprint, **_CONFIRMED}),
    "add_track": (
        {"series": _item_ref, "name": _text},
        {
            "fingerprint": _fingerprint,
            "place_after": _item_ref_or_null,
            "description": _text,
            "members": _members,
            **_COMMON,
        },
    ),
    "set_track": (
        {"id": _item_ref},
        {
            "fingerprint": _fingerprint,
            "name": _text,
            "description": _nonempty_or_null,
            "members": _members,
            "origin": _origin,
        },
    ),
    "remove_track": ({"id": _item_ref}, {"fingerprint": _fingerprint, **_CONFIRMED}),
    "add_backlog_item": (
        {"name": _text},
        {
            "parent": _item_ref_or_null,
            "place_after": _item_ref_or_null,
            "description": _text,
            "estimate": _text,
            "track": _item_ref,
            **_COMMON,
        },
    ),
    "set_backlog_item": (
        {
            "id": _item_ref,
            "field": _enum("name", "description", "estimate", "track"),
            "value": _text_or_null,
        },
        {"fingerprint": _fingerprint, "origin": _origin},
    ),
    "move_backlog_item": (
        {"id": _item_ref, "parent": _item_ref_or_null},
        {"fingerprint": _fingerprint, "place_after": _item_ref_or_null},
    ),
    "delete_backlog_item": ({"id": _item_ref}, {"fingerprint": _fingerprint, **_CONFIRMED}),
    "place_item": ({"item": _item_ref, "sprint": _sprint}, {"fingerprint": _fingerprint}),
    "unplace_item": ({"item": _item_ref}, {"fingerprint": _fingerprint}),
}

SPRINT_OPS = frozenset(SPRINT_OPERATIONS)
"""The operations of this package (a subset of ``ChangeOp`` in ``contract/edit.schema.json``)."""
