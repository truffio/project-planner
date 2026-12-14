"""Property tests: an edit changes the lines of its item and no others (M05, #327).

For random operations on the ``sprints`` fixture, written with each line ending, with and without
a byte order mark and a final newline, the lines outside the edited entry are byte-identical, the
other files are untouched (``plan.yaml`` gains retired IDs only), the line endings stay the file's
own, and the edited plan loads without a problem it did not have.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from project_planner.edits.sprints import apply_sprint_edit
from project_planner.edits.sprints._model import Model

from ..conftest import with_endings
from .conftest import TODAY, Texts, fixture_texts, problems_of

pytestmark = pytest.mark.property

BASE = fixture_texts("sprints")
LEAVES = ["SF-A01", "SF-A02", "SF-A05", "SF-A10", "SF-A15", "SF-B01", "SF-B05", "SF-B10"]
SPRINTS = ["A1", "A2", "A3", "A4", "A5", "B1", "B2", "B3"]
FEATURES = ["F-ACCOUNT", "F-BOOKING", "F-PAYMENT", "F-SCHED", "F-REPORTS", "F-ADMIN"]
ORIGINS = [None, {"kind": "owner"}, {"kind": "proposed", "note": "a guess"}]


def variant(newline: str, bom: bool, final: bool) -> Texts:
    out: Texts = {}
    for name, text in BASE.items():
        text = with_endings(text or "", newline)
        if not final:
            text = text.rstrip("\r\n")
        out[name] = ("\ufeff" + text) if bom and name.endswith(".yaml") else text
    return out


def split(text: str | None) -> list[str]:
    body = (text or "").removeprefix("\ufeff")
    return [x.rstrip("\r\n") for x in re.findall(r"[^\n]*\n|[^\n]+", body)]


def span_of(texts: Texts, file: str, item_id: str) -> tuple[int, int]:
    item = Model(texts).by_id[item_id]
    assert item.doc.name == file
    return item.first, item.last


def apply(texts: Texts, request: dict[str, Any]) -> Texts | None:
    result = apply_sprint_edit(texts, request, today=TODAY)
    if result.status != 200:
        return None
    return result.texts


def outside(old: str | None, new: str | None, span: tuple[int, int]) -> None:
    """Every line of ``old`` outside the 1-based ``span`` is in ``new``, in the same place."""
    a, b = split(old), split(new)
    first, last = span
    head, tail = a[: first - 1], a[last:]
    assert b[: len(head)] == head
    assert b[len(b) - len(tail) :] == tail if tail else True


def same_endings(old: str | None, new: str | None, newline: str, bom: bool) -> None:
    body = (new or "").removeprefix("\ufeff")
    assert (new or "").startswith("\ufeff") == bom
    assert not re.search(r"(?<!\r)\n" if newline == "\r\n" else r"\r", body)


def unchanged_except(old: Texts, new: Texts, names: set[str]) -> None:
    for name, text in old.items():
        if name not in names:
            assert new.get(name) == text, name


def retired_only(old: str | None, new: str | None) -> None:
    """``plan.yaml`` changed only by a ``retired_ids`` line."""
    a, b = split(old), split(new)
    gone = [x for x in a if x not in b]
    assert all(x.startswith("retired_ids:") for x in gone)
    extra = [x for x in b if x not in a]
    assert all(x.startswith("retired_ids:") or not x.strip() for x in extra)


forms = st.sampled_from(
    [
        ("\n", False, True),
        ("\r\n", False, True),
        ("\n", True, True),
        ("\n", False, False),
        ("\r\n", True, False),
    ]
)

SETTINGS = settings(
    max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)


@st.composite
def edits(draw: st.DrawFn) -> tuple[dict[str, Any], str | None, str | None]:
    """A request, the file it must stay inside, and the item whose lines it may change."""
    origin = draw(st.sampled_from(ORIGINS))
    extra = {"origin": origin} if origin else {}
    kind = draw(st.sampled_from(["series", "track", "backlog", "place", "unplace"]))
    if kind == "series":
        field, value = draw(
            st.sampled_from(
                [
                    ("focus_factor", "0.7"),
                    ("focus_factor", None),
                    ("sprint_length", "3w"),
                    ("description", "Two\nteams"),
                    ("parent", None),
                    ("name", "Dev"),
                ]
            )
        )
        return (
            {"op": "set_series", "id": "DEV", "field": field, "value": value, **extra},
            "sprints.yaml",
            "DEV",
        )
    if kind == "track":
        track = draw(st.sampled_from(["A", "B"]))
        change = draw(
            st.sampled_from(
                [
                    {"name": "Renamed"},
                    {"description": "Words"},
                    {"description": None},
                    {"members": [{"person": "P-A1", "percent": 50}]},
                    {"members": []},
                ]
            )
        )
        return {"op": "set_track", "id": track, **change, **extra}, "sprints.yaml", track
    if kind == "backlog":
        item = draw(st.sampled_from(LEAVES))
        field, value = draw(
            st.sampled_from(
                [
                    ("estimate", "9pd"),
                    ("estimate", "40h"),
                    ("estimate", None),
                    ("track", "B"),
                    ("track", None),
                    ("name", "New: name"),
                ]
            )
        )
        return (
            {"op": "set_backlog_item", "id": item, "field": field, "value": value, **extra},
            "backlog.yaml",
            item,
        )
    sprint = draw(st.sampled_from(SPRINTS))
    item = draw(st.sampled_from(LEAVES))
    if kind == "place":
        return {"op": "place_item", "item": item, "sprint": sprint}, "sprints.yaml", None
    return {"op": "unplace_item", "item": item}, "sprints.yaml", None


@SETTINGS
@given(form=forms, edit=edits())
def test_a_set_changes_only_its_entry(
    form: tuple[str, bool, bool], edit: tuple[dict[str, Any], str, str | None]
) -> None:
    newline, bom, final = form
    texts = variant(newline, bom, final)
    request, file, item = edit
    new = apply(texts, request)
    event(f"{request['op']}: {'applied' if new is not None else 'refused'}")
    if new is None:  # refused: nothing to compare (a refusal writes nothing, tested elsewhere)
        return
    unchanged_except(texts, new, {file})
    if item is not None:
        outside(texts[file], new[file], span_of(texts, file, item))
    else:  # a placement: inside the series that holds the sprint or the item
        outside(texts[file], new[file], span_of(texts, file, "DEV"))
    same_endings(texts[file], new[file], newline, bom)
    with tempfile.TemporaryDirectory() as folder:
        before = problems_of(texts, Path(folder) / "a")
        after = problems_of(new, Path(folder) / "b")
    assert [p for p in after if p not in before] == []


@SETTINGS
@given(
    form=forms,
    where=st.sampled_from(["series", "track", "epic", "feature", "sub"]),
    anchor=st.sampled_from(["first", "last", "middle"]),
    origin=st.sampled_from(ORIGINS),
)
def test_an_add_only_inserts_lines(
    form: tuple[str, bool, bool], where: str, anchor: str, origin: dict[str, Any] | None
) -> None:
    newline, bom, final = form
    texts = variant(newline, bom, final)
    extra: dict[str, Any] = {"origin": origin} if origin else {}
    place: dict[str, Any] = {}
    if anchor == "first":
        place = {"place_after": None}
    elif anchor == "middle":
        place = {
            "place_after": {
                "series": "DEV",
                "track": "A",
                "epic": "E-PORTAL",
                "feature": "F-ACCOUNT",
                "sub": "SF-A02",
            }[where]
        }
    requests = {
        "series": {"op": "add_series", "name": "New: series", "sprint_length": "1w"},
        "track": {"op": "add_track", "series": "DEV", "name": "New track"},
        "epic": {"op": "add_backlog_item", "name": "New epic"},
        "feature": {"op": "add_backlog_item", "parent": "E-PORTAL", "name": "New feature"},
        "sub": {
            "op": "add_backlog_item",
            "parent": "F-ACCOUNT",
            "name": "New sub",
            "estimate": "3pd",
        },
    }
    file = "backlog.yaml" if where in ("epic", "feature", "sub") else "sprints.yaml"
    request = {**requests[where], **place, **extra}
    new = apply(texts, request)
    if new is None:
        pytest.fail("an add was refused")
    unchanged_except(texts, new, {file})
    old_lines, new_lines = split(texts[file]), split(new[file])
    # every old line stays, in order; only new lines come in between
    it = iter(new_lines)
    assert all(any(x == y for y in it) for x in old_lines)
    assert len(new_lines) > len(old_lines)
    same_endings(texts[file], new[file], newline, bom)
    with tempfile.TemporaryDirectory() as folder:
        before = problems_of(texts, Path(folder) / "a")
        after = problems_of(new, Path(folder) / "b")
    assert [p for p in after if p not in before and "no tracks" not in p] == []


@SETTINGS
@given(form=forms, item=st.sampled_from(LEAVES + FEATURES + ["E-PORTAL", "E-OPS"]))
def test_a_delete_removes_the_entry_and_its_placements(
    form: tuple[str, bool, bool], item: str
) -> None:
    newline, bom, final = form
    texts = variant(newline, bom, final)
    result = apply_sprint_edit(
        texts, {"op": "delete_backlog_item", "id": item, "confirmed": True}, today=TODAY
    )
    assert result.status == 200
    new = result.texts or {}
    unchanged_except(texts, new, {"backlog.yaml", "sprints.yaml", "plan.yaml"})
    retired_only(texts["plan.yaml"], new["plan.yaml"])
    first, last = span_of(texts, "backlog.yaml", item)
    outside(texts["backlog.yaml"], new["backlog.yaml"], (first, last))
    # the deleted lines are exactly those of the entry (and one blank beside it at most)
    removed = len(split(texts["backlog.yaml"])) - len(split(new["backlog.yaml"]))
    assert last - first + 1 <= removed <= last - first + 2 or removed == last - first
    for text in (new["backlog.yaml"], new["sprints.yaml"]):
        assert item not in re.findall(r"[A-Za-z0-9-]+", text or "")
    same_endings(texts["backlog.yaml"], new["backlog.yaml"], newline, bom)
    with tempfile.TemporaryDirectory() as folder:
        before = problems_of(texts, Path(folder) / "a")
        after = problems_of(new, Path(folder) / "b")
    assert [p for p in after if p not in before] == []


@SETTINGS
@given(
    form=forms,
    item=st.sampled_from(FEATURES + LEAVES),
    parent=st.sampled_from([None, "E-PORTAL", "E-OPS", "F-BOOKING", "F-ADMIN"]),
)
def test_a_move_keeps_every_line_of_the_entry(
    form: tuple[str, bool, bool], item: str, parent: str | None
) -> None:
    newline, bom, final = form
    texts = variant(newline, bom, final)
    new = apply(texts, {"op": "move_backlog_item", "id": item, "parent": parent})
    event(f"move: {'applied' if new is not None else 'refused'}")
    if new is None:
        return
    unchanged_except(texts, new, {"backlog.yaml"})
    old_lines, new_lines = split(texts["backlog.yaml"]), split(new["backlog.yaml"])
    first, last = span_of(texts, "backlog.yaml", item)
    entry = [x.strip() for x in old_lines[first - 1 : last]]
    # all content lines of the entry are still there (re-indented), and nothing else was lost
    kept = [x.strip() for x in new_lines]
    assert all(x in kept for x in entry)
    old_rest = [x.strip() for x in old_lines[: first - 1] + old_lines[last:]]
    assert all(x in kept for x in old_rest if x != "items: []")
    same_endings(texts["backlog.yaml"], new["backlog.yaml"], newline, bom)
    with tempfile.TemporaryDirectory() as folder:
        before = problems_of(texts, Path(folder) / "a")
        after = problems_of(new, Path(folder) / "b")
    assert [p for p in after if p not in before] == []
