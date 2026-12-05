# Project Planner

An AI-first, domain-agnostic project planning toolkit. AI agents (Claude and others) and the
owner write a project's plan as human-readable files in a folder under Git: features and
requirements, a work breakdown structure (WBS), estimates, people, dependencies, where every
value came from. The toolkit checks those files, calculates the schedule, resource loading and
labour cost, and shows the plan of the checked-out branch in a local, **read-only** browser
viewer that updates as the files change.

- **The files are the truth.** Nothing is stored anywhere else; the viewer never writes.
- **Nothing is invented.** A missing estimate, person or rate is a visible gap, not a guess.
  Every value can carry its provenance: `source`, `proposed` by someone, or `confirmed`.
- **Any domain.** Software, construction, events: the format has no domain words.

## Install

Python 3.11 or newer. From a checkout, build the viewer once (needs Node 20.19+), then install:

```
python tools/build_viewer.py
pip install .
```

Or install a released wheel, which already contains the viewer and needs no Node:
`pip install project_planner-<version>-py3-none-any.whl`. Without the viewer build, `planner view`
serves a placeholder page (the API still works).

## Use

```
planner check path/to/plan     # agents and people: list every problem in the files
planner view  path/to/plan     # the owner: open the live viewer in the browser
```

`planner check` lists all problems in one pass, with file, line, item and field, what is
expected and what was done instead. Exit code 1 if any is an error (`--json` for tools):

```text
$ planner check my-plan
plan.yaml:22: error UNKNOWN_REF T-DOOR.after: item T-HINGES does not exist; this reference is left out (expected: the ID of an existing task, milestone or sprint series; left out)
plan.yaml:25: error NEGATIVE_VALUE T-FLOOR.duration: duration '-2d' is negative; the task is unsized (expected: a duration >= 0 with a unit, such as '2d' or '40h'; left out)
2 errors, 0 other problems.

$ planner check my-plan        # after fixing them
No problems found.
```

`planner view` serves the viewer on `http://127.0.0.1:8765/` (`--port`, `--no-browser`; Ctrl+C
stops it), recalculates when a file is saved, and follows the branch you check out. Gaps (a task
without sizing, a person without a rate) are not problems for `check`; the viewer flags them
and marks the totals incomplete.

## A plan folder

```
my-plan/
  plan.yaml            required: project, calendar, people and rates (may hold the whole plan)
  wbs/10-design.yaml   one top-level group per file, in file-name order
  wbs/20-build.yaml
  backlog.yaml         optional: estimated backlog for sprint planning
  sprints.yaml         optional: sprint series, tracks, capacity
  requirements/L0.md   optional: requirements, one ReqViewer file per level
  requirements/L1.md
```

There are no include directives: files are found by name, IDs are unique across the folder and
references work across files. Start with the [format guide](docs/format/guide.md); it includes a
complete worked example (`tests/fixtures/plans/renovation`).

## The views

| View | Shows |
|---|---|
| WBS + Gantt | The work breakdown beside the time axis, scrolling together; zoom on screen; dependencies, milestones, bars with start and finish |
| Details panel | One item: sizing, people, dates, cost, predecessors, provenance, requirements |
| Columns, find, project info | Choose columns, find an item, project settings and totals |
| Loading per person / team | Each person's load over time, overloads shown honestly (130 % is 130 %); staffing needs |
| Requirements tree | Features and requirements with their tasks; coverage gaps |
| Sprints | Sprint series on the Gantt, sprint load, sprints needed, board |
| Status bar | Branch, last change, problems, items not shown |

## Documentation

| Document | What it is |
|---|---|
| [`docs/format/guide.md`](docs/format/guide.md) | How to write a plan, step by step, with a complete example |
| [`docs/format/reference.md`](docs/format/reference.md) | Every key, rule and problem code of format v0.1 |
| [`AGENTS.md`](AGENTS.md) | Instructions for AI agents working on plans |
| [`docs/functional-spec.md`](docs/functional-spec.md) | What the product must do (v2.0) |
| [`docs/decisions.md`](docs/decisions.md) | Every design decision (D1 and on) |
| [`docs/ui/ui-proposal.md`](docs/ui/ui-proposal.md) | The agreed screens and wireframes |
| [`docs/architecture-options.md`](docs/architecture-options.md), [`docs/implementation-plan.md`](docs/implementation-plan.md) | Chosen architecture and the build plan |
| [`docs/test-objectives.md`](docs/test-objectives.md), [`docs/test-procedures.md`](docs/test-procedures.md) | User-level test objectives and how each is run |
| [`docs/engine.md`](docs/engine.md) | The scheduling engine's Python API |
| [`docs/performance.md`](docs/performance.md) | Benchmarks (10,000 tasks) |
| [`viewer/README.md`](viewer/README.md), [`contract/`](contract/README.md) | Viewer development and the snapshot contract |

## Development

```
pip install -e ".[dev]"                  # tools: pytest, hypothesis, ruff, mypy ...
python -m pytest -q -m "not slow"        # unit, property, acceptance, service, docs (~ a minute)
python -m pytest -q -m perf -s           # performance benchmarks
python -m pytest -q -m slow              # builds and installs the wheel (needs network)
python -m ruff check src tests && python -m mypy
cd viewer && npm ci && npm test          # viewer unit and component tests
cd e2e && npm ci && npm run e2e          # browser user-story tests
```

`npm run dev:mock` in `viewer/` runs the viewer against a mock service without Python.

## Status and backlog

The agreed direction is spec v2.0 ([`docs/functional-spec.md`](docs/functional-spec.md)); the
older desktop design (SQLite, CSV, Tkinter; spec v1.4) is superseded, and only its scheduling
engine is kept ([`docs/engine.md`](docs/engine.md)). Work is tracked as user-level features in
six epics: [#2 write a plan as files](https://github.com/truffio/project-planner/issues/2),
[#7 shape the work](https://github.com/truffio/project-planner/issues/7),
[#14 calculate the plan](https://github.com/truffio/project-planner/issues/14),
[#20 view the plan](https://github.com/truffio/project-planner/issues/20) and
[#36 plan technical work in sprints](https://github.com/truffio/project-planner/issues/36) and
[#158 organize project requirements in a register](https://github.com/truffio/project-planner/issues/158), in
milestones [M1](https://github.com/truffio/project-planner/milestone/1) (files, validation,
schedule, WBS + Gantt viewer), [M2](https://github.com/truffio/project-planner/milestone/2)
(staffing, loading, structures, sprints) and [M3](https://github.com/truffio/project-planner/milestone/3)
(cost, deliverables, requirements tree) and [M4](https://github.com/truffio/project-planner/milestone/4)
(requirements register, small edits in the viewer, requirements and tasks without links; decisions
D44–D50 in [`docs/decisions.md`](docs/decisions.md)). All issues:
<https://github.com/truffio/project-planner/issues>. Deferred: planning skills (D24), resource
leveling (D25), progress tracking (D26), tablet and remote viewing (D18).
