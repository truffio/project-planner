"""Origins as provenance entries: the one place where an origin becomes YAML (D59, D67).

A plan change says where a value comes from with an **origin**
(``contract/edit.schema.json``, ``Origin``)::

    {"kind": "owner"}                                   # the owner stated it
    {"kind": "source", "ref": "brief.md §4", "quote": "..."}   # a document states it
    {"kind": "proposed", "note": "..."}                 # the author worked it out

The planner writes it as the value's provenance entry (``docs/format/reference.md``
section 6), adding ``by`` and ``date``:

* :func:`provenance_entry` - origin -> entry, keys in the canonical order ``kind, ref,
  quote, by, date, note``. ``by`` is ``owner`` for kind ``owner`` whoever sends it;
  for ``source`` and ``proposed`` it is the author's name the caller gives
  (:func:`by_for`: ``owner`` for an edit from the viewer, ``assistant`` for the /mcp
  tools).
* :func:`confirmed_entry` - what ``confirm_values`` writes over a ``proposed`` entry:
  ``{kind: confirmed, by: owner, date, note}``, the proposer's note kept.
* :func:`flow_text` - an entry as one YAML flow mapping, ready for a line of a plan
  file (``{kind: owner, by: owner, date: 2026-12-12}``).

``confirmed`` is never an origin: only :func:`confirmed_entry` produces it. Pure
functions, no file access: the operations (M03-M07) decide where the entry goes.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any, Final

from project_planner.edits._yaml import flow_mapping, key_text, scalar

__all__ = [
    "ASSISTANT",
    "AUTHORS",
    "ORIGIN_KINDS",
    "OWNER",
    "PROVENANCE_KEYS",
    "OriginError",
    "by_for",
    "check_origin",
    "confirmed_entry",
    "flow_text",
    "provenance_entry",
]

OWNER: Final = "owner"
"""``by`` of everything the owner states or confirms."""
ASSISTANT: Final = "assistant"
"""``by`` of what the assistant takes from a document or proposes through the /mcp tools."""

ORIGIN_KINDS: Final = ("owner", "source", "proposed")
"""The kinds an origin may have; ``confirmed`` is not one of them."""

PROVENANCE_KEYS: Final = ("kind", "ref", "quote", "by", "date", "note")
"""Keys of a provenance entry in the order they are written (reference section 6)."""

AUTHORS: Final = ("assistant", "owner-chat", "owner-viewer")
"""Authors of a write through the service (``ChangeAuthor`` of the snapshot contract,
without ``file``)."""

_ALLOWED: Final[dict[str, tuple[set[str], set[str]]]] = {
    # kind: (required keys besides kind, optional keys)
    "owner": (set(), {"note"}),
    "source": ({"ref"}, {"quote"}),
    "proposed": ({"note"}, set()),
}


class OriginError(ValueError):
    """The origin does not have the shape of the contract; the edit layer answers 400
    ``INVALID_REQUEST`` with this message."""


def check_origin(origin: object) -> dict[str, str]:
    """The origin as a plain dict, after checking its shape; raises :class:`OriginError`.

    Required: ``ref`` for ``source``, ``note`` for ``proposed``; every value a text
    that is not empty; no other key.
    """
    if not isinstance(origin, Mapping):
        raise OriginError("origin must be an object with a kind")
    kind = origin.get("kind")
    if kind == "confirmed":
        raise OriginError(
            "origin cannot be confirmed: only the owner confirms, with confirm_values"
        )
    if kind not in _ALLOWED:
        raise OriginError("origin kind must be owner, source or proposed")
    required, optional = _ALLOWED[kind]
    keys = set(origin) - {"kind"}
    unknown = keys - required - optional
    if unknown:
        raise OriginError(f"origin {kind} does not take {', '.join(sorted(unknown))}")
    missing = required - keys
    if missing:
        what = {"ref": "ref (where the document says it)", "note": "note (the reasoning)"}
        raise OriginError(f"origin {kind} needs {', '.join(what[k] for k in sorted(missing))}")
    out = {"kind": str(kind)}
    for key in sorted(keys):
        value = origin[key]
        if not isinstance(value, str) or not value.strip():
            raise OriginError(f"origin {key} must be text that is not empty")
        out[key] = value
    return out


def by_for(kind: str, author: str) -> str:
    """``by`` for an origin of ``kind`` written by ``author`` (``AUTHORS``).

    ``owner`` for kind ``owner`` and for every edit from the viewer; ``assistant`` for
    a source or a proposal sent through the /mcp tools (``assistant`` or ``owner-chat``:
    the assistant read the document or did the reasoning).
    """
    if author not in AUTHORS:
        raise ValueError(f"unknown author {author!r}; expected one of {', '.join(AUTHORS)}")
    if kind == "owner" or author == "owner-viewer":
        return OWNER
    return ASSISTANT


def provenance_entry(origin: object, *, by: str, on: dt.date) -> dict[str, Any]:
    """The provenance entry an origin is written as, keys in ``PROVENANCE_KEYS`` order.

    Args:
        origin: An origin of the contract (checked with :func:`check_origin`).
        by: Who sends it for ``source`` and ``proposed`` (see :func:`by_for`); ignored
            for ``owner``, whose ``by`` is always ``owner``.
        on: The date of the change (today, in the service's time zone).

    Returns:
        A dict of text values and ``date`` (a :class:`datetime.date`), e.g.
        ``{"kind": "proposed", "by": "assistant", "date": date(2026, 12, 12),
        "note": "two days per room"}``.
    """
    if not isinstance(on, dt.date) or isinstance(on, dt.datetime):
        raise TypeError("on must be a date")
    if not isinstance(by, str) or not by.strip():
        raise ValueError("by must be text that is not empty")
    checked = check_origin(origin)
    values: dict[str, Any] = dict(checked)
    values["by"] = OWNER if checked["kind"] == "owner" else by
    values["date"] = on
    return {key: values[key] for key in PROVENANCE_KEYS if key in values}


def confirmed_entry(entry: Mapping[str, Any], *, on: dt.date) -> dict[str, Any]:
    """What ``confirm_values`` writes in place of a ``proposed`` entry.

    ``{kind: confirmed, by: owner, date: on}`` and the proposer's ``note`` when it had
    one; ``ref`` and ``quote`` are kept too, if a hand-written entry had them. Raises
    ``ValueError`` for an entry that is not ``proposed`` (the operation answers
    ``NOT_PROPOSED``; an entry already ``confirmed`` is left as it is by the caller).
    """
    if not isinstance(on, dt.date) or isinstance(on, dt.datetime):
        raise TypeError("on must be a date")
    if entry.get("kind") != "proposed":
        raise ValueError(f"only a proposed value can be confirmed, not {entry.get('kind')!r}")
    values: dict[str, Any] = {"kind": "confirmed", "by": OWNER, "date": on}
    for key in ("ref", "quote", "note"):
        if entry.get(key) not in (None, ""):
            values[key] = entry[key]
    return {key: values[key] for key in PROVENANCE_KEYS if key in values}


def flow_text(entry: Mapping[str, Any]) -> str:
    """An entry as a one-line YAML flow mapping, in ``PROVENANCE_KEYS`` order.

    Text is plain where it reads back as the same text, else double-quoted; the date
    is written plain (``date: 2026-12-12``) so that it reads back as a date.
    """
    unknown = set(entry) - set(PROVENANCE_KEYS)
    if unknown:
        raise ValueError(f"not provenance keys: {', '.join(sorted(unknown))}")
    items: list[tuple[str, str]] = []
    for key in PROVENANCE_KEYS:
        if key not in entry:
            continue
        value = entry[key]
        if key == "date":
            if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
                raise TypeError("date must be a date")
            rendered = value.isoformat()
        else:
            if not isinstance(value, str):
                raise TypeError(f"{key} must be text")
            rendered = scalar(value, flow=True)
        items.append((key_text(key, flow=True), rendered))
    return flow_mapping(items)
