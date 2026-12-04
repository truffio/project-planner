"""See the whole team's loading over time (feature #35): TO #113 (and #112's figures).

Team loading is FTE per day: ``team.named`` (people, role counts and track members during their
sprints) and ``team.needs`` (unnamed staffing needs) are separate series (D37, D42).
"""

from __future__ import annotations

from pathlib import Path

from .helpers import (
    D,
    build,
    by_day,
    copy_fixture,
    dates,
    edit_yaml,
    person_loading,
    row,
    working_days,
)


def _week(series: dict[str, D], first: str, last: str) -> list[D]:
    return [v for d, v in series.items() if first <= d <= last]


def test_needs_and_sprint_teams_are_counted_visibly(tmp_path: Path) -> None:
    """TO #113: a need for 2 developers adds a separate part to the bars in its period, and
    excluding needs removes exactly that part; a track of 3 people at 100% adds 3 FTE during each
    of its sprints."""
    # ---- calc/team-needs: Alice 100% (week 1), then Alice 50% + a need for 2 x Developer (week 2)
    snap = build("calc/team-needs")
    named, needs = (
        working_days(snap, snap["team"]["named"]),
        working_days(snap, snap["team"]["needs"]),
    )
    assert _week(named, "2026-10-05", "2026-10-09") == [D(1)] * 5
    assert _week(needs, "2026-10-05", "2026-10-09") == [D(0)] * 5
    assert _week(named, "2026-10-12", "2026-10-16") == [D("0.5")] * 5
    assert _week(needs, "2026-10-12", "2026-10-16") == [D(2)] * 5  # the need is a separate part
    totals = {d: named[d] + needs[d] for d in named}  # the bar with needs included
    assert _week(totals, "2026-10-12", "2026-10-16") == [D("2.5")] * 5
    # Excluding needs removes exactly that part: what is left is the named series.
    assert {d: totals[d] - needs[d] for d in totals} == named
    assert sum(totals.values()) - sum(named.values()) == sum(needs.values()) == D(10)
    # The need is not capacity nor anyone's loading: its task keeps its dates, Alice stays at 50%.
    assert dates(snap, "T-BUILD") == ("2026-10-12T09:00", "2026-10-16T17:00")
    alice = by_day(snap, person_loading(snap, "P-ALICE")["avg"])
    assert [alice[f"2026-10-{n:02d}"] for n in (12, 13, 14, 15, 16)] == ["50"] * 5
    assert snap["loading"]["needs"] == [{"role": "Developer", "count": "2", "tasks": ["T-BUILD"]}]
    assert (
        "needs" in row(snap, "T-BUILD")["inputs"]
        and "assignments" in row(snap, "T-BUILD")["inputs"]
    )
    assert snap["team"]["team_size"] == "1"  # needs are not team members
    assert snap["problems"] == []

    # ---- calc/team (TO #112 figures): two people at 50% count as one FTE
    team = build("calc/team")
    t_named = working_days(team, team["team"]["named"])
    assert _week(t_named, "2026-10-05", "2026-10-09") == [D(1)] * 5  # Alice 50% + Bob 50%
    assert (
        _week(t_named, "2026-10-12", "2026-10-14") == [D(3)] * 3
    )  # + Carol 100% + Dan 100% (peak)
    assert _week(t_named, "2026-10-15", "2026-10-16") == [D(1)] * 2
    assert team["team"]["team_size"] == "4"
    assert max(t_named.values()) == D(3) and max(t_named, key=t_named.__getitem__) == "2026-10-12"
    assert D(3) / D(team["team"]["team_size"]) * 100 == D(75)  # the same bar as % of team
    assert D(1) / D(team["team"]["team_size"]) * 100 == D(25)
    assert all(v == D(0) for v in working_days(team, team["team"]["needs"]).values())

    # ---- sprints: a track of 3 people at 100% adds 3 FTE during each of its sprints
    sp = build("sprints")
    s_named = working_days(sp, sp["team"]["named"])
    assert sp["team"]["team_size"] == "7"
    series = sp["sprints"]["series"][0]
    sprint_days: dict[str, list[str]] = {}
    for sprint in series["sprints"]:
        first, last = sprint["start"][:10], sprint["finish"][:10]
        sprint_days[sprint["id"]] = [d for d in s_named if first <= d <= last]
    for n in range(1, 8):
        days = sprint_days[f"A{n}"]
        assert len(days) == (9 if n == 5 else 10)  # the holiday is no working day: no capacity
        assert days == sprint_days[f"B{n}"]
        # Track A (3 FTE) and track B (2 FTE) both run: the team curve reads 5 on every sprint day.
        assert {s_named[d] for d in days} == {D(5)}
    assert "2027-05-06" not in s_named  # holiday inside sprint 5: nothing counted
    assert by_day(sp, sp["team"]["named"])["2027-05-06"] is None
    # Isolate track A: with track B's team gone, each sprint day shows exactly A's 3 FTE.
    folder = copy_fixture("sprints", tmp_path)

    def empty_b(data: dict) -> None:
        next(t for t in data["sprint_series"][0]["tracks"] if t["id"] == "B")["members"] = []

    edit_yaml(folder, "sprints.yaml", empty_b)
    only_a = build(folder)
    a_named = working_days(only_a, only_a["team"]["named"])
    for n in range(1, 8):
        assert {a_named[d] for d in sprint_days[f"A{n}"]} == {D(3)}, f"A{n}"
    # Outside the sprints only the named work counts: the workshop (Priya) and the phases after.
    assert _week(s_named, "2027-03-01", "2027-03-05") == [D(1)] * 5
    # The need for 2 business users is separate, in its period only (the acceptance week).
    s_needs = working_days(sp, sp["team"]["needs"])
    assert {d: v for d, v in s_needs.items() if v != 0} == {
        d: D(2) for d in s_needs if "2027-06-28" <= d <= "2027-07-02"
    }
    assert sp["loading"]["needs"] == [
        {"role": "Business user", "count": "2", "tasks": ["T-ACCEPT"]}
    ]
