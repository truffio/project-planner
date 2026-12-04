# The scheduling engine

The engine is the calculation core of the planner: pure Python, no files, no database, no
dependencies beyond the standard library. The plan-file loader builds a `Project` from the YAML
files and calls the engine; you can also call it directly. The storage side of the old
v1.4 API (SQLite workspace, CSV, notebook helpers) was removed (D39). The calculation rules are
unchanged (D22) and are specified in [`functional-spec.md`](functional-spec.md).

```python
from datetime import date
from decimal import Decimal

import project_planner as pp
from project_planner.engine.model import (
    Assignment, Dependency, DependencyType, NodeKind, Project, Resource, SizingMode, WbsNode,
)
from project_planner.engine.schedule import schedule, level
from project_planner.engine.validation import validate

project = Project(
    id="DEMO", name="Demo", start=date(2026, 10, 5),           # a Monday
    nodes=(
        WbsNode(id="T1", name="Design", kind=NodeKind.TASK,
                sizing_mode=SizingMode.EFFORT, sizing=pp.days(10)),
        WbsNode(id="T2", name="Build", kind=NodeKind.TASK, order=1,
                sizing_mode=SizingMode.DURATION, sizing=pp.days(5)),
    ),
    resources=(Resource(id="R1", name="Alice", hourly_rate=Decimal("100")),),
    assignments=(Assignment(task_id="T1", resource_id="R1", percent=Decimal(100)),),
    dependencies=(Dependency(id="D1", pred_id="T1", succ_id="T2", type=DependencyType.FS),),
)
print(validate(project))             # [] : a list of Issue objects, empty when fine
result = schedule(project)
for row in result.tasks():
    print(row.node_id, row.start, row.finish, row.duration_days, row.cost)
print(result.project_finish, result.total_cost)
```

```text
[]
T1 2026-10-05 09:00:00 2026-10-16 17:00:00 10 8000
T2 2026-10-19 09:00:00 2026-10-23 17:00:00 5 0
2026-10-23 17:00:00 8000
```

## Entry points

- `validate(project) -> list[Issue]` checks the model (IDs, parents, dependencies, assignments,
  rates, sizing). It never raises for a plan problem; `ensure_valid` raises `ValidationFailed`.
- `schedule(project) -> ScheduleResult` runs the forward pass and the cost and loading
  calculation. Tasks that cannot be scheduled (unsized, effort without capacity) are reported in
  `result.issues` and the result is marked incomplete.
- `level(project, ...)` is the optional leveling pass: it only delays whole tasks and never
  changes durations, assignments or cost. The toolkit does not use it yet (decision D25).
- `pp.hours(40)`, `pp.days("1.5")` build time quantities (`TimeQty`); strings such as `"40h"`
  and `"5d"` parse too. A bare number raises `TypeError`: a unit is always required.

## What the engine does

- **Sizing.** A task has a duration or an effort, in hours or days. It keeps exactly what was
  entered; every result is reported in working days. An effort task's duration follows from the
  combined allocation of its people.
- **Dependencies.** FS, SS, FF and SF, with a positive or negative lag counted in working time.
- **One calendar.** Working weekdays, hours per day, workday start, working days per year,
  holidays and exception days. A task that ends at the close of a day finishes at 17:00 (the
  end of the working period) that day, not at 09:00 the next morning.
- **Loading.** 130 % is shown as 130 %, never capped or averaged away.
- **Cost.** Each person contributes their own hours at their own hourly rate. A missing rate is
  flagged (`COST_MISSING_RATE`) and the total shown as incomplete, never guessed; `0` is a real
  rate. Money is `Decimal`; display rounds half-even to 2 places, totals come from unrounded
  contributions. Reports can use `person_hours`, `person_days` or `person_years` (hours per day
  times working days per year); the money is the same in every unit.

## Model types

Immutable dataclasses in `project_planner.engine.model`: `Project(id, name, start, currency,
cost_report_unit, calendar, nodes, resources, assignments, dependencies)`, `WbsNode(id, name,
kind, parent_id, order, sizing_mode, sizing)`, `Resource(id, name, hourly_rate)`,
`Assignment(task_id, resource_id, percent)`, `Dependency(id, pred_id, succ_id, type, lag)`,
`Calendar`, `Holiday(date, name)`, `CalendarException(date, kind, name)`, `TimeQty(value, unit)`.

String enums: `NodeKind` (`group`, `task`, `milestone`), `SizingMode` (`duration`, `effort`,
`none`), `TimeUnit` (`hours`, `days`), `DependencyType` (`FS`, `SS`, `FF`, `SF`), `WorkUnit`
(`person_hours`, `person_days`, `person_years`), `ExceptionKind` (`working`, `nonworking`),
`Weekday`. IDs are strings; money and rates are `Decimal`, never `float`.

## Results

`ScheduleResult` has `kind`, `complete`, `project_start`, `project_finish` (`None` unless
complete), `working_span_days`, `effort_days`, `total_cost`, `cost_complete`,
`missing_rate_resources`, `issues`, `node(id)`, `assignment(task, resource)`, `dependency(id)`
and `tasks()`. A `NodeResult` has `start`, `finish` (naive datetimes), `duration_days`,
`effort_days`, `cost`, `status` (`scheduled` or `unscheduled`) and `reason`. `LevelingResult`
has `result`, `delays_days`, `unresolved` and `finish_delta_days`.

## Errors and issue codes

`pp.PlannerError` is the base of `ValidationFailed(issues)`, `NotFound`, `Conflict`,
`Cancelled`. An `Issue` has `severity` (`error`, `warning`, `info`), `code`, `message`,
`object_type`, `object_id` and `field`. Main codes: `TIME_UNITLESS`, `TIME_BAD_UNIT`,
`SIZING_AMBIGUOUS`, `NODE_SIZING_NOT_ALLOWED`, `DUPLICATE_ID`, `NODE_PARENT_DANGLING`,
`DEP_DANGLING`, `DEP_SELF`, `DEP_GROUP_ENDPOINT`, `DEP_DUPLICATE`, `DEP_CYCLE`,
`ASSIGN_PERCENT_RANGE`, `DUPLICATE_ASSIGNMENT`, `RESOURCE_NEGATIVE_RATE`, `COST_MISSING_RATE`
(warning), `TASK_UNSIZED` and `TASK_NO_CAPACITY` (warnings from `validate`, errors on a schedule
result), and the `CAL_*` calendar codes (`CAL_START_MOVED` is info: a project start on a
non-working day moves to the next working day). The messages you see in `planner check` for
plan files use their own codes; see [`format/reference.md`](format/reference.md).

## Performance

Scheduling a 10,000-task project takes about 0.9 s (target 2 s); see
[`performance.md`](performance.md).
