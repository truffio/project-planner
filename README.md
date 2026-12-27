# Project Planner

An AI-first, domain-agnostic project planning toolkit. AI agents (Claude and others) and the
owner write a project's plan as human-readable files in a folder (under Git if you like): features and
requirements, a work breakdown structure (WBS), estimates, people, dependencies, where every
value came from. The toolkit checks those files, calculates the schedule, resource loading and
labour cost, and shows the plan in a local browser viewer that updates as the files change (in a
Git repository, the plan of the checked-out branch). In the viewer the owner edits the
requirements register, the calendar and the people; an AI assistant changes the rest through the
planner.

- **The files are the truth.** Nothing is stored anywhere else. The viewer and the assistant's
  tools write the files through the same checked edits as `planner edit`.
- **Talk to the plan.** Any AI assistant that can use MCP servers can read and change the plan
  through the planner (`planner mcp`), and the viewer shows each change as it is saved. Setup:
  [`docs/assistant.md`](docs/assistant.md).
- **Nothing is invented.** A missing estimate, person or rate is a visible gap, not a guess.
  Every value can carry its provenance: `owner`, `source`, `proposed` by someone, or `confirmed`.
- **Any domain.** Software, construction, events: the format has no domain words.

## Start

On Windows, double-click **`planner.bat`** in this folder, or type `planner` in a terminal opened here
(PowerShell: `.\planner`). The viewer opens in your browser; open or create a plan from its File menu.
To stop the planner, close its window.

New here? Open one of the [ten example projects](examples/plans/README.md) in `examples/plans`.

The first start prepares what is missing, which takes a minute or two and needs the internet, Python
3.11 or newer, and Node 20.19 or newer. After an update of this folder it rebuilds the viewer by
itself. If the planner is already running, it only opens the browser on it. For an icon on the
desktop: right-click `planner.bat`, then Send to › Desktop (create shortcut).

## Install

This is for using `planner` from any folder, or on another system.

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
planner                        # open the viewer: the plan in the current folder, else the start screen
planner check path/to/plan     # agents and people: list every problem in the files
planner view  path/to/plan     # the owner: open the live viewer in the browser
planner edit  path/to/plan OPERATION ...   # change the requirements register from the command line
planner migrate path/to/plan   # convert a plan of format 0.1 to format 0.2
planner mcp   # started by an AI assistant: connects it to the plan in the current folder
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

`planner edit` runs one edit of the register with the same checks as the viewer: add or delete a
requirement or assumption, change a field, add, move or indent rows, set tags, manage tag
columns. Rows are addressed by index (optionally with a fingerprint, so an edit never overwrites
someone else's change); files are written atomically. `planner edit <folder> --help` lists the
operations. `planner migrate` converts an old plan (requirements in `requirements/L*.md`, links
to tasks, format 0.1) into `requirements.yaml` and `register.yaml`, keeps every ID, drops the
links (it lists them) and sets `format: "0.2"`; it does nothing on a plan already converted.

## A plan folder

```
my-plan/
  plan.yaml            required: project, calendar, people and rates (may hold the whole plan)
  wbs/10-design.yaml   one top-level group per file, in file-name order
  wbs/20-build.yaml
  backlog.yaml         optional: estimated backlog for sprint planning
  sprints.yaml         optional: sprint series, tracks, capacity
  requirements.yaml    optional: requirements and assumptions, each with its provenance
  register.yaml        optional: how they are arranged: titles, notes, indent, tag columns
```

There are no include directives: files are found by name, IDs are unique across the folder and
references work across files. Start with the [format guide](docs/format/guide.md); it includes a
complete worked example (`tests/fixtures/plans/renovation`).

## The views

| View | Shows |
|---|---|
| Gantt (and WBS) | The work breakdown beside the time axis, scrolling together, with a divider you drag to share the width; zoom on screen; dependencies, milestones, bars with start and finish. **WBS** shows the table alone |
| Details panel | One item: sizing, people, dates, cost, predecessors, provenance |
| Columns, find, project info | Choose columns, find an item, project settings and totals |
| Working calendar | The working week, workday hours, holidays and exceptions, and the year month by month; edit them in place (only the setting's lines in `plan.yaml` change) |
| Resources | The people with role, hourly rate (a missing rate is a gap), rate source, tasks and peak load; add, edit or remove people; staffing needs listed apart |
| Loading per person / team | Each person's load over time, overloads shown honestly (130 % is 130 %); staffing needs |
| Requirements register | The requirements and assumptions in the owner's own outline, with titles, notes and tag columns; small edits write the two requirements files. No links to tasks (traceability will come in its own file) |
| Sprints | Sprint series on the Gantt, sprint load, sprints needed, board |
| Status bar | Branch, last change, problems, items not shown |

## Documentation

| Document | What it is |
|---|---|
| [`CHANGELOG.md`](CHANGELOG.md) | Release notes: what changed in each version |
| [`docs/format/guide.md`](docs/format/guide.md) | How to write a plan, step by step, with a complete example |
| [`docs/format/reference.md`](docs/format/reference.md) | Every key, rule and problem code of format v0.2 |
| [`AGENTS.md`](AGENTS.md) | Instructions for AI agents working on plans |
| [`docs/assistant.md`](docs/assistant.md) | Connect an AI assistant to a plan (setup, what to say) |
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
python -m pytest -q -n auto -m "not slow" # unit, property, acceptance, service, docs (everything)
python -m pytest -q -m perf -s           # performance benchmarks
python -m pytest -q -m slow              # builds and installs the wheel (needs network)
python -m ruff check src tests && python -m mypy
cd viewer && npm ci && npm test          # viewer unit and component tests
cd e2e && npm ci && npm run e2e          # browser user-story tests
```

**After a change, run only the tests it can affect**: `python tools/affected_tests.py` (uncommitted
changes; `--base <branch or commit>` for more, `--list` to see the selection). It follows the
imports of the Python and viewer code, runs Python tests in parallel and prints a short result.
The full regression run is done by GitHub Actions on every pull request into `main` or
`feat/*` (`.github/workflows/tests.yml`).

`npm run dev:mock` in `viewer/` runs the viewer against a mock service without Python.

## Status and backlog

The agreed direction is spec v2.0 ([`docs/functional-spec.md`](docs/functional-spec.md)); the
older desktop design (SQLite, CSV, Tkinter; spec v1.4) is superseded, and only its scheduling
engine is kept ([`docs/engine.md`](docs/engine.md)). Work is tracked as user-level features in
seven epics: [#2 write a plan as files](https://github.com/truffio/project-planner/issues/2),
[#7 shape the work](https://github.com/truffio/project-planner/issues/7),
[#14 calculate the plan](https://github.com/truffio/project-planner/issues/14),
[#20 view the plan](https://github.com/truffio/project-planner/issues/20) and
[#36 plan technical work in sprints](https://github.com/truffio/project-planner/issues/36) and
[#158 organize project requirements in a register](https://github.com/truffio/project-planner/issues/158) and
[#259 talk to the plan through an AI assistant](https://github.com/truffio/project-planner/issues/259), in
milestones [M1](https://github.com/truffio/project-planner/milestone/1) (files, validation,
schedule, WBS + Gantt viewer), [M2](https://github.com/truffio/project-planner/milestone/2)
(staffing, loading, structures, sprints) and [M3](https://github.com/truffio/project-planner/milestone/3)
(cost, deliverables) and [M4](https://github.com/truffio/project-planner/milestone/4)
(requirements register, small edits in the viewer, requirements and tasks without links; decisions
D44–D50 in [`docs/decisions.md`](docs/decisions.md)), [M5](https://github.com/truffio/project-planner/milestone/5)
(talking to the plan: the WBS, the register and questions through an AI assistant; D55–D65) and
[M6](https://github.com/truffio/project-planner/milestone/6) (talking to the plan: people, sprints,
calendar, settings, opening plans). All issues:
<https://github.com/truffio/project-planner/issues>. Deferred: planning skills (D24), resource
leveling (D25), progress tracking (D26), tablet and remote viewing (D18).
