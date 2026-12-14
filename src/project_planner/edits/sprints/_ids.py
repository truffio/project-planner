"""IDs of new sprint series, tracks and backlog items (``docs/format/reference.md``, New IDs)."""

from __future__ import annotations

import re
import string
from collections.abc import Iterable

from project_planner.planfiles.ids import NumberedId, split_id

__all__ = ["new_numbered_id", "new_track_id"]


def new_numbered_id(default_prefix: str, above: Iterable[str], used: Iterable[str]) -> str:
    """The ID of a new item inserted below ``above`` (the IDs of the same kind, top first).

    The prefix is that of the nearest ID above that ends in a number (``SF-A`` from
    ``SF-A18``), else ``default_prefix``; the number is one more than the highest ever used
    with exactly that prefix among ``used`` (every ID of the plan folder and the retired IDs);
    it is padded to the width of that highest number, three digits for a prefix never used.
    """
    prefix = default_prefix
    for item_id in reversed(list(above)):
        parts = split_id(item_id)
        if parts is not None:
            prefix = parts.prefix
            break
    highest = 0
    width = 3
    seen = False
    for item_id in used:
        parts = split_id(item_id)
        if parts is None or parts.prefix != prefix:
            continue
        if not seen or parts.number > highest:
            highest, width, seen = parts.number, parts.width, True
        elif parts.number == highest:
            width = max(width, parts.width)
    return str(NumberedId(prefix, highest + 1, width))


def new_track_id(used: set[str], above: Iterable[str]) -> str:
    """The first capital letter ``A``..``Z`` that is no ID and that no letter-and-digits ID
    uses (its sprints would be ``B1``, ``B2``...); after ``Z``, the numbered rule with ``TR-``.
    """
    for letter in string.ascii_uppercase:
        if letter in used:
            continue
        clash = re.compile(re.escape(letter) + r"[0-9]+")
        if any(clash.fullmatch(other) for other in used):
            continue
        return letter
    candidate = new_numbered_id("TR-", above, used)
    return candidate
