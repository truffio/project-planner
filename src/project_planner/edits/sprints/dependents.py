"""What depends on a sprint series, a track or a backlog item (two-step deletion, D65).

:func:`sprint_dependents` is the one function the deleting operations of this package call.
M07's generic ``edits/dependents.py`` can replace it: it takes a located item and answers a
list of ``Dependent`` records (``{id, name, how}``, ``contract/edit.schema.json``) in plain words
for the owner, in the order the owner will meet them.
"""

from __future__ import annotations

from project_planner.edits.sprints._model import BACKLOG, SERIES, TRACK, Item, Model

__all__ = ["sprint_dependents", "sprint_label"]

_HOW = {
    "FS": "starts after {pred}",
    "SS": "starts with {pred}",
    "FF": "finishes with {pred}",
    "SF": "finishes after {pred} starts",
}


def sprint_label(model: Model, sprint: str) -> str:
    """``"sprint 3 of Portal team"`` for a sprint ID of the plan, else the ID."""
    found = model.sprint_owner(sprint)
    if found is None:
        return sprint
    track, number = found
    return f"sprint {number} of {track.name or track.id}"


def _placed_in(model: Model, series: Item) -> list[tuple[str, str]]:
    return [(sprint, ident) for sprint, ids in model.placements(series).items() for ident in ids]


def _backlog_name(model: Model, item_id: str) -> str:
    found = model.by_id.get(item_id)
    return (found.name if found is not None else None) or item_id


def sprint_dependents(model: Model, item: Item) -> list[dict[str, str]]:
    """The dependents of a series, a track or a backlog item, as ``Dependent`` records.

    * Series: the items with a dependency on it, then the backlog items placed in its sprints,
      then the backlog items whose ``track`` is one of its tracks.
    * Track: the backlog items placed in its sprints, then those whose ``track`` it is.
    * Backlog item: its sub-items (deleted with it), then the sprints that hold it or them.
    """
    out: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(ident: str, name: str, how: str) -> None:
        if ident not in seen:
            seen.add(ident)
            out.append({"id": ident, "name": name, "how": how})

    if item.kind == SERIES:
        for dep in model.dependencies():
            if dep.pred == item.id:
                add(
                    dep.succ,
                    dep.succ_name or dep.succ,
                    _HOW.get(dep.type, _HOW["FS"]).format(pred=item.id),
                )
        for sprint, ident in _placed_in(model, item):
            add(ident, _backlog_name(model, ident), f"placed in {sprint_label(model, sprint)}")
        tracks = {t.id: t for t in item.children["tracks"].items}
        for entry in model.backlog:
            if entry.value("track") in tracks:
                add(entry.id, entry.name or entry.id, f"forecast into track {entry.value('track')}")
    elif item.kind == TRACK:
        series = model.series_of(item)
        for sprint, ident in _placed_in(model, series):
            owner = model.sprint_owner(sprint)
            if owner is not None and owner[0] is item:
                add(ident, _backlog_name(model, ident), f"placed in {sprint_label(model, sprint)}")
        for entry in model.backlog:
            if entry.value("track") == item.id:
                add(entry.id, entry.name or entry.id, f"forecast into track {item.id}")
    elif item.kind == BACKLOG:
        below = list(item.descendants())
        for sub in below:
            parent = sub.parent
            add(
                sub.id,
                sub.name or sub.id,
                f"under {parent.id if parent else item.id}, deleted with it",
            )
        ids = {item.id, *(s.id for s in below)}
        for series in model.series:
            for sprint, ident in _placed_in(model, series):
                if ident in ids:
                    add(sprint, sprint_label(model, sprint), f"{ident} is placed in it")
    return out
