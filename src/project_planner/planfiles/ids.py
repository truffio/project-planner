"""IDs of new requirement records (format v0.2, D52, D53).

A record written in the viewer, or added with ``planner edit``, gets its ID by
this rule (``docs/format/reference.md`` section 10, "New IDs"):

1. **Prefix.** The ID of the nearest record *of the same kind* above the
   insertion point, minus its trailing number: ``TEC-`` from ``TEC-013``. Records
   whose ID does not end in a number are passed over. With no such record above,
   the prefix is ``REQ-`` for a requirement, ``ASM-`` for an assumption,
   ``SOW-`` for a statement-of-work item and ``STD-`` for a requirement of an
   industry standard.
2. **Number.** One more than the highest number ever used with that prefix,
   counting the IDs in use and the retired IDs (``retired_ids`` of
   ``register.yaml``), so a deleted ID is never handed out again.
3. **Width.** The number is written with at least as many digits as the highest
   number used with that prefix (leading zeros kept: ``TEC-033`` after
   ``TEC-032``); 3 digits when the prefix was never used (``REQ-001``).

"Above" is the register's display order (:meth:`LoadedPlan.register_rows
<project_planner.planfiles.model.LoadedPlan.register_rows>`): arranged rows,
then unarranged records. Pure functions only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from project_planner.planfiles.model import RecordKind

__all__ = [
    "DEFAULT_ID_PREFIXES",
    "DEFAULT_ID_WIDTH",
    "NumberedId",
    "new_record_id",
    "split_id",
]

DEFAULT_ID_PREFIXES: dict[RecordKind, str] = {
    RecordKind.REQUIREMENT: "REQ-",
    RecordKind.ASSUMPTION: "ASM-",
    RecordKind.SOW: "SOW-",
    RecordKind.STANDARD: "STD-",
}
"""Prefix of a new record when no record of its kind is above it."""

DEFAULT_ID_WIDTH = 3
"""Digits of the number when the prefix was never used (``REQ-001``)."""

_NUMBERED = re.compile(r"^(.*?)([0-9]+)$")


@dataclass(frozen=True, slots=True)
class NumberedId:
    """An ID cut into its prefix and trailing number: ``TEC-013`` is ``("TEC-", 13, 3)``.

    Attributes:
        prefix: Everything before the trailing digits (never empty).
        number: The trailing digits as a number.
        width: How many digits are written (``3`` for ``013``).
    """

    prefix: str
    number: int
    width: int

    def __str__(self) -> str:
        return f"{self.prefix}{self.number:0{self.width}d}"


def split_id(record_id: str) -> NumberedId | None:
    """Cut an ID into prefix and trailing number, or ``None`` when it has no such pair.

    ``"TEC-013"`` -> ``NumberedId("TEC-", 13, 3)``; ``"L1-ELEC-002"`` ->
    ``("L1-ELEC-", 2, 3)``; ``"R7"`` -> ``("R", 7, 1)``. ``"SAFETY"`` (no trailing
    digits) and ``"2024"`` (digits only, no prefix) give ``None``. Only ASCII
    digits count.
    """
    match = _NUMBERED.match(record_id)
    if match is None or not match.group(1):
        return None
    digits = match.group(2)
    return NumberedId(match.group(1), int(digits), len(digits))


def new_record_id(
    kind: RecordKind | str,
    above: Iterable[tuple[str, RecordKind | str]],
    used_ids: Iterable[str],
) -> str:
    """The ID of a new record inserted below ``above``, by the rule of this module.

    Args:
        kind: Kind of the new record (``requirement`` or ``assumption``).
        above: ``(id, kind)`` of every record above the insertion point, in
            display order (top first, so the nearest record is last). Titles and
            notes are not records and are not listed.
        used_ids: Every ID that must not be handed out: the IDs of all records,
            the retired IDs, and preferably every other ID of the plan folder (IDs
            are unique across the folder). Only those with the chosen prefix
            count.

    Returns:
        A new ID, not in ``used_ids``: ``TEC-033``, ``REQ-001``, ``ASM-003``...
    """
    kind = RecordKind(kind)
    prefix = DEFAULT_ID_PREFIXES[kind]
    for record_id, record_kind in reversed(list(above)):
        if RecordKind(record_kind) is not kind:
            continue
        parts = split_id(record_id)
        if parts is not None:
            prefix = parts.prefix
            break
    highest = 0
    width = DEFAULT_ID_WIDTH
    seen = False
    for used in used_ids:
        parts = split_id(used)
        if parts is None or parts.prefix != prefix:
            continue
        if not seen or parts.number > highest:
            highest, width, seen = parts.number, parts.width, True
        elif parts.number == highest:
            width = max(width, parts.width)
    return str(NumberedId(prefix, highest + 1, width))
