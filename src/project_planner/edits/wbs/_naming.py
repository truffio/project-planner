"""IDs of new WBS items and names of new ``wbs/`` files (reference: New IDs, New WBS files).

Pure functions of the plan's IDs and file names.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from project_planner.planfiles.ids import DEFAULT_ID_WIDTH, NumberedId, split_id
from project_planner.planfiles.model import WBS_DIR

DEFAULT_PREFIXES = {"group": "G-", "task": "T-", "milestone": "M-"}


def new_item_id(
    kind: str, above: Sequence[tuple[str, str]], used: Iterable[str], tracks: Iterable[str] = ()
) -> str:
    """The ID of a new WBS item of ``kind`` inserted below ``above``.

    Args:
        kind: ``group``, ``task`` or ``milestone``.
        above: ``(id, kind)`` of the WBS items before the insertion point in WBS order.
        used: Every ID of the folder and both retired lists.
        tracks: Track IDs: a prefix equal to one is passed over (its sprints ``C1``,
            ``C2``... would clash with the new ID).
    """
    track_ids = set(tracks)
    prefix = DEFAULT_PREFIXES[kind]
    for item_id, item_kind in reversed(list(above)):
        if item_kind != kind:
            continue
        parts = split_id(item_id)
        if parts is not None and parts.prefix and parts.prefix not in track_ids:
            prefix = parts.prefix
            break
    highest, width, seen = 0, DEFAULT_ID_WIDTH, False
    for used_id in used:
        parts = split_id(used_id)
        if parts is None or parts.prefix != prefix:
            continue
        if not seen or parts.number > highest:
            highest, width, seen = parts.number, parts.width, True
        elif parts.number == highest:
            width = max(width, parts.width)
    return str(NumberedId(prefix, highest + 1, width))


_RUN = re.compile(r"[^a-z0-9]+")
_LEADING = re.compile(r"^([0-9]+)")


def file_slug(name: str, item_id: str) -> str:
    """``<name>`` of ``wbs/<number>-<name>.yaml``: lower case, every run of other characters
    than ``a``-``z`` and ``0``-``9`` a ``-`` (none at either end), at most 40 characters;
    the ID in lower case when nothing is left."""
    slug = _RUN.sub("-", name.lower()).strip("-")[:40].strip("-")
    if not slug:
        slug = _RUN.sub("-", item_id.lower()).strip("-")[:40].strip("-") or "item"
    return slug


def _stem(path: str) -> str:
    return path[len(WBS_DIR) + 1 : -len(".yaml")]


def _number(path: str | None) -> tuple[int, int] | None:
    if path is None:
        return None
    found = _LEADING.match(_stem(path))
    return (int(found.group(1)), len(found.group(1))) if found else None


def new_file_name(
    name: str, item_id: str, prev: str | None, nxt: str | None, taken: Iterable[str]
) -> str | None:
    """``wbs/<number>-<name>.yaml`` sorting after ``prev`` and before ``nxt`` (file paths, or
    ``None`` at either end), not equal to a ``taken`` path ignoring case. ``None`` when no
    such name is found (the neighbours leave no room)."""
    slug = file_slug(name, item_id)
    lower = {t.lower() for t in taken}
    p, n = _number(prev), _number(nxt)
    width = max([w for _, w in (x for x in (p, n) if x is not None)] or [0])
    numbers: list[str] = []
    if p is None and n is None:
        numbers.append("10" if prev is None else "")
    elif p is None:
        numbers.append(str(n[0] // 2).zfill(width) if prev is None else "")  # type: ignore[index]
    elif n is None:
        numbers.append(str(p[0] + 10).zfill(width))
    elif n[0] - p[0] >= 2:
        numbers.append(str((p[0] + n[0]) // 2).zfill(width))
    if p is not None:
        numbers.append(str(p[0]).zfill(p[1]) + "5")
    candidates = [f"{WBS_DIR}/{num}-{slug}.yaml" for num in numbers if num]
    if prev is not None:
        stem = _stem(prev)
        candidates += [f"{WBS_DIR}/{stem}{'5' * k}-{slug}.yaml" for k in range(1, 4)]
    for candidate in candidates:
        for k in range(1, 100):
            path = candidate if k == 1 else candidate[: -len(".yaml")] + f"-{k}.yaml"
            if path.lower() in lower:
                continue
            if (prev is None or prev < path) and (nxt is None or path < nxt):
                return path
            break
    return None
