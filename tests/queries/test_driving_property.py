"""Property tests of the driving chain on random networks (M06 #328).

For random plans (every dependency type, leads and lags in hours with fractions the engine
rounds, 7.5-hour days, a holiday, a Saturday shift):

* every scheduled task's date is explained: its chain starts at the plan start, and each link's
  predecessor date plus lag (as the engine rounds it) gives exactly the date it sets;
* the drivers of a task are exactly the dependencies whose constraint is binding;
* the snapshot (read back from its datetime texts) and the engine (axis minutes) give the same
  chains.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_planner.engine.driving import network_from_schedule
from project_planner.engine.schedule import schedule
from project_planner.planfiles.loader import load_folder
from project_planner.queries import explain_date
from project_planner.snapshot import build_snapshot

HEAD = """\
format: "0.2"
project: {id: PROP, name: Property, start: 2027-03-03}
calendar:
  hours_per_day: 7.5
  working_days_per_year: 220
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:30"
  holidays:
    - {date: 2027-03-09, name: Holiday}
  exceptions:
    - {date: 2027-03-13, kind: working, name: Saturday shift}
wbs:
"""

TYPES = ("FS", "SS", "FF", "SF")


@st.composite
def plans(draw: st.DrawFn) -> str:
    n = draw(st.integers(2, 9))
    lines = [HEAD]
    for i in range(n):
        hours = draw(st.sampled_from(["0h", "2h", "4.5h", "7.5h", "1d", "2.5d", "3d"]))
        after = []
        for j in range(i):
            if draw(st.integers(0, 2)) == 0:
                type_ = draw(st.sampled_from(TYPES))
                lag = draw(st.sampled_from(["0h", "1h", "-1h", "0.3h", "-0.3h", "1d", "-2d", "3h"]))
                after.append(f"{{item: T-{j}, type: {type_}, lag: {lag}}}")
        dep = f", after: [{', '.join(after)}]" if after else ""
        lines.append(f"  - {{id: T-{i}, name: Task {i}, duration: {hours}{dep}}}\n")
    return "".join(lines)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(plans())
def test_chains_explain_every_date_and_match_the_engine(text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "plan.yaml").write_text(text, encoding="utf-8")
        loaded = load_folder(folder)
        result = schedule(loaded.project)
        snap = build_snapshot(folder)
        assert snap["problems"] == []
    net = network_from_schedule(loaded.project, result)
    for node_id, timing in net.timings.items():
        # The drivers are exactly the binding constraints.
        duration = timing.finish - timing.start
        binding = set()
        for link in net.incoming(node_id):
            p = net.timings[link.pred]
            value = p.date(link.uses) + link.lag_minutes
            as_start = value if link.sets == "start" else value - duration
            assert as_start <= timing.start
            if as_start == timing.start:
                binding.add(link.id)
        drivers = net.drivers(node_id)
        assert {d.link.id for d in drivers if d.link is not None} == binding
        assert drivers, node_id
        # The chain replays: from the plan start, each link gives the next date exactly.
        steps = net.chain(node_id, "finish")
        assert steps[0].driver is not None and steps[0].driver.kind == "plan_start"
        assert net.timings[steps[0].node].start == 0
        for prev, step in zip(steps, steps[1:], strict=False):
            link = step.driver.link if step.driver is not None else None
            assert link is not None and link.pred == prev.node
            pred, succ = net.timings[prev.node], net.timings[step.node]
            assert pred.date(link.uses) + link.lag_minutes == succ.date(link.sets)
        # The snapshot gives the same chain.
        a = explain_date(snap, node_id, "finish")
        assert [e["id"] for e in a["chain"]] == [s.node for s in steps]
