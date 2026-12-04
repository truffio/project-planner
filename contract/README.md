# Viewer snapshot contract

The only interface between the Python side (snapshot builder T09, service T06) and the Vue viewer (T07, T11–T15). The service builds one JSON **snapshot** of the computed plan and pushes **events** when it changes; the viewer only displays it.

| File | What it is |
|---|---|
| [`snapshot.schema.json`](snapshot.schema.json) | **The source of truth.** JSON Schema (draft 2020-12) of the snapshot and of the event payloads. |
| [`events.md`](events.md) | HTTP endpoints (`GET /api/snapshot`, `GET /api/events`) and the Server-Sent Events (`recalculating`, `ready`, `branch`, `error`). |
| [`gen_types.py`](gen_types.py) | Generates the types below from the schema. Standard library only. |
| `../src/project_planner/snapshot/types.py` | Generated Python `TypedDict`s (the builder returns a `Snapshot`). |
| `../viewer/src/contract/snapshot.ts` | Generated TypeScript types (the viewer imports from here). |
| [`examples/`](examples/) | Example snapshots, schema-valid, made by [`examples/make_examples.py`](examples/make_examples.py). |

## Changing the contract

The contract is fixed for the parallel work of the implementation plan (§3, §7). **Changes go through the coordinator**: ask, don't edit. When a change is agreed:

1. Edit `snapshot.schema.json` (bump `meta.schema_version` for an incompatible change).
2. `python contract/gen_types.py` — rewrites both generated files. Never edit them by hand.
3. Update `examples/make_examples.py` and run it: `python contract/examples/make_examples.py`.
4. `pytest tests/snapshot_contract` — every example validates; regenerating gives no diff (`gen_types.py --check` and `make_examples.py --check` do the same checks).

The generator supports only the schema features the contract uses (objects with `additionalProperties: false`, `$ref` to `$defs`, `anyOf`, type lists, string `enum`/`const`, arrays, string maps) and fails loudly on anything else. Keys must be valid Python identifiers (hence `pred`/`succ`, not `from`/`to`).

## Conventions

- **Display-ready values.** The viewer does layout, zoom bucketing and formatting only — never planning calculations. Everything a screen shows (S1–S9 in `docs/ui/`) is in the snapshot already computed, including plain-language explanations (`Flag.text`, `results.reason`, `Problem.message` / `fallback_text`).
- **Decimals are strings** (`DecimalString`), already rounded by the builder: days and money to 2 places (half-to-even, totals from unrounded parts, D9), percent up to 2, rates and work in report units up to 6 (D13). They are not padded: the viewer formats `"5"` as `5.00` or `$4,200.00`. Money is in `project.settings.currency`; `work` and person `rate` are in `project.settings.cost_report_unit`.
- **Dates** are `YYYY-MM-DD`; **datetimes** are plan-local `YYYY-MM-DDTHH:MM` without time zone. A finish is the end of the last working period (`…T17:00`), never the next morning (D7). Milestones have `start == finish`. `meta.generated_at` and `last_change.time` are real moments with an offset.
- **Working vs calendar span.** `duration_days` / `working_span_days` are working days; `calendar_days` / `calendar_span_days` are elapsed calendar dates (inclusive). Label them differently.
- **Incomplete never looks complete.** Totals carry `finish_complete`, `effort_complete`, `cost_complete`; a rollup with incomplete descendants has an `incomplete` flag and `cost_complete: false`; its `cost` is the known part (shown with `*`). A leaf with no dates has `start`/`finish` null and a `reason`.
- **Ids, not copies.** Rows, people, requirements, deliverables, sprints and backlog items are referenced by id; build lookup maps once per snapshot.
- **Optional keys** (`?:` in TypeScript, `NotRequired` in Python) are simply absent when empty: `flags`, `inputs.needs`, `inputs.assignments`, `results.people`, `structures`, `requirements`, `deliverables`, provenance, dependency `lag` (absent = 0).

## Choices worth knowing

- **Rows** are the flattened WBS in display order (depth-first, siblings in plan order) with `parent` and `depth`, so the viewer can expand/collapse without rebuilding a tree. Kinds: `group`, `task`, `milestone`, `sprint_series`, `track`. Backlog items are never rows (D31).
- **Gantt marks.** Every dated row draws one mark from its own `results` (group / sprint-series span, task bar, milestone diamond). The top-level `bars` list holds only the **sprint bars of track rows** (several per row, with `load`, `capacity`, `state` room/full/over/no_capacity and `forecast`). Repeating one bar per row would add about 1 MB to a 10,000-task snapshot for no new information.
- **Dependencies** are listed once, top-level, as entered (type, signed `lag` with its unit, `lag_days`, provenance); a row's dependencies are those whose `succ` is the row. Entries that could not be used are not here but in `problems`.
- **One day axis.** `calendar.start`…`calendar.end` (whole weeks around the plan) is shared by the Gantt shading (`calendar.non_working` spans: weekend, holiday, non-working exception) and every daily series: `loading.people[].avg` / `peak`, `team.named`, `team.needs`. Index 0 is `calendar.start`; non-working dates are `null` (no capacity, never counted).
- **Loading summaries are computed by the viewer** from the daily values, for whatever period is on screen or in a zoom bucket — that is bucketing, not planning: *average* = mean of `avg` over the working days of the period; *peak* = max of `peak` (or `avg` where `peak` is absent); *assigned work* = sum of `avg` / 100 person-days (× `count` for a role). The three stay separate figures (spec §7.7). `peak` is sent only when it differs from `avg` (part-day work); overloads (`> 100`) come pre-computed per person with the contributing tasks.
- **Team loading** is FTE per day: `named` (people and role counts, track members during their sprints) and `needs` (unnamed staffing needs, D37/D42) as separate series; `% of team` = FTE / `team_size` × 100. Bucket value = mean over working days; the peak bucket is found by the viewer.
- **Requirements** come as records in tree order with `parents`, `children`, `tasks` (implementing rows) and `uncovered`; `tasks_without_requirement` is informational.
- **Sprint board.** `sprints.series[]` carries the summary figures (`sprint_length`, `focus_factor`, `backlog_days`, `unplaced_days`, `unestimated`, per-track `capacity_per_sprint`, `sprints_needed`, `finish`) and the grid (`sprints[]`: track × index with dates, capacity, load, room, state, `forecast`, cards). `sprints.backlog[]` is the whole backlog in order with `placement` explicit / forecast / none; the backlog column shows items whose placement is not `explicit`.
- **States.** `meta.state`: `ready` (nothing missing), `incomplete` (gaps or entries not used), `empty` (no plan), `recalculating` (placeholder before the first build; see events.md).
- **Project info** settings each carry `value`, `default` (true when not set in the files, or when an invalid value fell back to the default — the matching entry is in `problems`) and `file` to edit.

## Changes agreed at integration (T17, #146)

Kept at `schema_version` 1.0 (nothing released yet; builder and viewer ship together):

- **`Sprint.start` / `finish` nullable.** A sprint of a series that cannot be scheduled keeps its grid cell (capacity, load, cards) with null dates; the board shows "no dates". `Bar.start` / `finish` stay required: such a sprint has no bar.
- **`Need.percent`** (optional, absent = 100). `Need.count` is the head count as entered (not FTE).
- **`Provenance.note`** (optional): free text recorded with the value; the details panel shows it after the source.
- **`Problem.fallback: "reported"`**: warnings about an entry used as written (e.g. `proposed` without `by`, `source` without `ref`) are listed in `problems` with `fallback_text` "used as written". They do not count in `totals.counts.not_shown` and do not make the plan incomplete; the status chip names them ("· 1 warning") and opens the same list.
- No structure totals field (rows carry their tags; not needed by any screen yet).

## Examples

| File | Shows |
|---|---|
| `renovation.json` | The wireframe story: library renovation, 14 nodes, *Permit approval wait* (waiting task, no people), *Strip-out* without sizing, *Electrical rewiring* with only a staffing need (both gaps), Jo Okafor at 130 %, a role with head count, holidays and a working Saturday, requirements tree with one uncovered requirement, a deliverable, structure tags, every provenance kind. State `incomplete`. |
| `sprints.json` | A sprint series with tracks A (3 people) and B (2 people), 2-week sprints, 80 % focus, a holiday sprint (21.6 pd), B11 loads 22 / 24 / 26.5 pd against 24 pd (room / full / over), forecast sprints A5–A7 and B4, an unestimated item, phases after the series end. |
| `bad-entries.json` | The renovation plus two entries not used: a dependency on an unknown ID (left out) and `hours_per_day: 25` (default used). State `incomplete`. |
| `empty.json` | A folder with no plan. State `empty`. |
| `large-1k.json` | 1,000 generated rows (compact JSON, about 0.64 MB), for scrolling and find work. `make_examples.large(...)` makes bigger ones: 10,832 rows with 100 people over 3.5 years is about 6.5 MB raw, 0.4 MB gzipped. |

The examples are hand-specified plans; `make_examples.py` derives their figures from whole-day schedules so each is self-consistent (renovation dates were checked against the engine). It is a stand-in for the real builder, not a scheduler.
