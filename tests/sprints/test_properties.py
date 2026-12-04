"""Property tests: conservation of work and capacity limits of the forecast."""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from project_planner.sprints import PlacementKind, plan_sprints
from project_planner.sprints.forecast import ForecastItem, forecast
from tests.sprints.helpers import members, sprints_plan

pytestmark = pytest.mark.property

estimates = st.integers(min_value=0, max_value=60).map(lambda n: Fraction(n, 2))


@given(
    items=st.lists(
        st.tuples(estimates, st.sampled_from(["A", "B", "AB"])), min_size=0, max_size=40
    ),
    caps=st.lists(st.integers(min_value=0, max_value=30), min_size=1, max_size=6),
    explicit=st.sets(st.tuples(st.sampled_from("AB"), st.integers(1, 8)), max_size=4),
)
def test_forecast_conserves_work_and_respects_capacity(items, caps, explicit) -> None:  # type: ignore[no-untyped-def]
    if not any(caps):
        caps = [*caps, 1]

    def cap(track: str, index: int) -> Fraction:
        return Fraction(caps[(index + (track == "B")) % len(caps)])

    fitems = [ForecastItem(f"i{n}", e, tuple(t)) for n, (e, t) in enumerate(items)]
    r = forecast(
        fitems,
        capacity=cap,
        explicit=lambda t, i: (t, i) in explicit,
        usable_tracks=frozenset("AB"),
    )
    assert not r.not_forecast
    assert sum(r.loads.values(), Fraction(0)) == sum((i.estimate for i in fitems), Fraction(0))
    count: dict[tuple[str, int], int] = {}
    for item_id, key in r.placed.items():
        assert key[0] in next(i.tracks for i in fitems if i.id == item_id)
        assert key not in explicit and cap(*key) > 0
        count[key] = count.get(key, 0) + 1
    for key, load in r.loads.items():
        assert load <= cap(*key) or count[key] == 1
    # Backlog order on each track: sprint indexes never decrease.
    last: dict[str, int] = {}
    for item in fitems:
        track, index = r.placed[item.id]
        assert index >= last.get(track, 0)
        last[track] = index


@given(
    estimates_pd=st.lists(st.integers(min_value=0, max_value=40), min_size=1, max_size=30),
    tracks=st.lists(st.sampled_from(["A", "B", None]), min_size=30, max_size=30),
    placed=st.lists(st.tuples(st.integers(0, 29), st.sampled_from(["A1", "A2", "B1", "B4"])),
                    max_size=5),
    team_a=st.integers(min_value=1, max_value=4),
)  # fmt: skip
def test_plan_placed_plus_forecast_equals_estimated_backlog(  # type: ignore[no-untyped-def]
    estimates_pd, tracks, placed, team_a
) -> None:
    entries = [
        {
            "id": "E",
            "name": "E",
            "items": [
                {"id": f"X{n}", "name": "x", "estimate": f"{e}pd",
                 **({"track": tracks[n]} if tracks[n] else {})}
                for n, e in enumerate(estimates_pd)
            ],
        }
    ]  # fmt: skip
    placements: dict[str, list[str]] = {}
    used: set[str] = set()
    for n, sid in placed:
        item = f"X{n}"
        if n < len(estimates_pd) and item not in used:
            used.add(item)
            placements.setdefault(sid, []).append(item)
    people = ("P-A1", "P-A2", "P-A3", "P-PO")[:team_a]
    sp = plan_sprints(
        sprints_plan(backlog_entries=entries, placements=placements, track_a=members(*people))
    )
    s = sp.series[0]
    total = Decimal(sum(estimates_pd))
    assert s.backlog_days == total
    assert s.explicit_days + s.forecast_days == total
    in_sprints = sum((x.load for x in s.sprints), Decimal(0))
    assert in_sprints == total
    for x in s.sprints:
        forecast_cards = [c for c in x.cards if c.forecast]
        if x.forecast and x.capacity is not None and x.load > x.capacity:
            assert len(forecast_cards) == 1
    for n in range(len(estimates_pd)):
        assert sp.backlog[f"X{n}"].placement is not PlacementKind.NONE
