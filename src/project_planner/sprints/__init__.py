"""Sprint layer: sprint series, capacity, placements, forecast and their expansion.

Entry point: :func:`plan_sprints` (``LoadedPlan`` -> :class:`SprintPlan`). It turns
each sprint series into engine nodes (sprint tasks per track chained back to back,
the track's team assigned; series start/end milestones carrying the series'
dependencies), computes each sprint's capacity, load and state, forecasts the
unplaced estimated backlog in backlog order (D33) and schedules the expanded
project. See :mod:`.plan` for the algorithm, :mod:`.forecast` and :mod:`.expand`
for the rules, :mod:`.model` for the result types.

Rules decided where the spec leaves room (to confirm with the owner):

1. Forecast is next-fit per track in backlog order; it never goes back to an
   earlier sprint. It does not top up sprints holding explicit placements, but it
   fills empty sprints between them. Sprints without capacity are skipped.
2. Items are never split. An item larger than an empty sprint goes into it alone
   (that sprint is over capacity); otherwise a forecast sprint never exceeds capacity.
3. An item without a track goes to the track of the first series where it lands
   earliest (ties: written order).
4. Sprints needed per track = the last sprint holding an explicit or forecast item
   (0 when none). A track with no work has no sprint.
5. The series starts at the first working instant its predecessors allow (possibly
   mid-day after hour-based work); sprint *n* covers calendar weeks
   ``[start + (n-1)L, start + nL)``; capacity uses the working time of that window.
6. An item placed twice counts in no sprint and is not forecast; it stays in the
   series' backlog total and its ``not_planned_days``. Same for items whose tracks
   have no people.
7. ``FS``/``FF`` on a series use its end milestone, ``SS``/``SF`` its start; a series
   successor of ``FF``/``SF`` constrains only its end milestone, not the sprints.
8. A series dependency closing a loop through a series is left out (``DEP_CYCLE``).
"""

from project_planner.sprints.expand import (
    anchor_node_id,
    end_node_id,
    start_node_id,
)
from project_planner.sprints.model import (
    BacklogItemResult,
    Flag,
    FlagCode,
    FlagSeverity,
    GeneratedNode,
    GeneratedRole,
    PlacementKind,
    SeriesResult,
    SprintCard,
    SprintPlan,
    SprintResult,
    SprintState,
    TrackResult,
)
from project_planner.sprints.plan import plan_sprints

__all__ = [
    "BacklogItemResult",
    "Flag",
    "FlagCode",
    "FlagSeverity",
    "GeneratedNode",
    "GeneratedRole",
    "PlacementKind",
    "SeriesResult",
    "SprintCard",
    "SprintPlan",
    "SprintResult",
    "SprintState",
    "TrackResult",
    "anchor_node_id",
    "end_node_id",
    "plan_sprints",
    "start_node_id",
]
