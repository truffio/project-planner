# Writing a plan — guide (format v0.1)

This guide teaches you, an AI agent or a person, to write a project plan that the planning
toolkit can check, calculate and show. Follow the steps in order; each adds one part of the
example plan, a house renovation. The [complete example](#complete-example) at the end is a
working plan folder (it is also the test fixture `tests/fixtures/plans/renovation`). Every key
is described in [`reference.md`](reference.md).

You need no other document. To check what you write you need the `planner` command (install the
toolkit with `pip install .` from its repository, or from a released wheel; it needs Python 3.11
or newer). Without it, follow the guide and have the owner run the check.

## The rules that matter most

1. **The files are the plan.** Nothing else holds planning data. Write everything in the files.
2. **Never invent a value.** If the source does not give an estimate, a person or a rate, either
   propose one and mark it `proposed` with your name, or leave it out. A missing value is flagged
   by the toolkit; an invented one is a silent error.
3. **Say where each value comes from** with `provenance`: `source` (with a `ref` to the document
   and section), `proposed` (with `by`), or `confirmed` (by the owner).
4. **IDs are forever.** Give every item a short, stable ID (`T-REWIRE`). Never rename an ID to
   follow a name change; never reuse one. References use IDs only.
5. **Quote times** (`"08:00"`) and **write units** on every duration (`5d`, `40h`).

## Quick start — the smallest plan

A complete plan in one file. Save it as `plan.yaml` in an empty folder and run
`planner check <folder>`: it reports no problems. Everything else in this guide adds to it.

<!-- complete: plan.yaml -->

```yaml
format: "0.1"
project:
  id: SHED
  name: Garden shed
  start: 2027-05-03          # a Monday
people:
  - {id: P-JO, name: Jo, role: Builder, hourly_rate: 40}
wbs:
  - id: G-BUILD
    name: Build
    items:
      - id: T-BASE
        name: Lay the base
        effort: 2d
        people: [P-JO]
      - id: T-DRY
        name: Concrete dries
        duration: 3d
        after: [T-BASE]
      - id: M-READY
        name: Base ready
        type: milestone
        after: [T-DRY]
```

## Step 1 — the folder and plan.yaml

A plan is a folder (normally a Git repository). Only `plan.yaml` is required. Start it with the
format version and the project:

```yaml
format: "0.1"

project:
  id: RENO
  name: House renovation
  start: 2027-03-01
  currency: EUR
```

`currency` defaults to `USD` and `cost_report_unit` to `person_days`; leave out what you do not
need. A small plan can live entirely in `plan.yaml` under a `wbs:` key. For a larger plan, put each
top-level group in its own file under `wbs/`, named so that the file-name order is the WBS order:

```
plan.yaml
wbs/10-preparation.yaml
wbs/20-works.yaml
wbs/30-finishing.yaml
requirements/L0.md
requirements/L1.md
```

Separate files let several agents work on different phases without Git conflicts. There are no
include directives: the toolkit finds the files by their names. A file in `wbs/` is one group
(`id`, `name`, `items` at its top level, not a list); the same group under `wbs:` in `plan.yaml`
is an entry of a list. Do both for the same ID and the second is reported as a duplicate.

## Step 2 — the calendar

One calendar applies to everyone. Every key is optional (defaults: 8 hours a day from 09:00,
Monday to Friday, 220 working days a year, no holidays):

```yaml
calendar:
  hours_per_day: 8
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:00"
  holidays:
    - {date: 2027-04-05, name: Easter Monday}
  exceptions:
    - {date: 2027-04-10, kind: working, name: Saturday shift}
```

## Step 3 — people and rates

```yaml
people:
  - id: P-ANA
    name: Ana
    role: Electrician
    hourly_rate: 55
    provenance:
      hourly_rate: {kind: source, ref: "brief.md §6", quote: "the electrician charges 55 an hour"}
```

`hourly_rate` is per working hour in the project currency. If you do not know a rate, leave it
out: costs will be shown as incomplete, which is the truth. `0` means free, not unknown.

## Step 4 — the WBS: groups, tasks and milestones

Each file in `wbs/` holds one top-level group. Children go under `items`, in display order.

```yaml
id: G-PREP
name: Preparation
items:
  - id: T-SURVEY
    name: Site survey
    objective: Know the state of the walls, wiring and pipes before any work.
    duration: 2d
    people: [P-DAN]
  - id: M-PERMIT
    name: Permit granted
    type: milestone
    after: [T-PERMIT-WAIT]
```

- An item with `items` is a group; otherwise it is a task, unless you write `type: milestone`.
  Groups can contain groups. An empty group needs `type: group`.
- Names that contain `: ` (colon and space) or start with a special character must be in quotes.
- You can write the structure first (groups, tasks with `objective` and `description`,
  milestones) and add estimates and people later. Tasks without sizing are flagged, not refused.

## Step 5 — sizing: duration or effort

Give a task **either** `duration` **or** `effort`, with a unit: `h` (hours) or `d` (working days,
`hours_per_day` hours each). The value is kept exactly as you wrote it.

- `duration: 15d` — the task takes 15 working days whoever works on it. Use it for waiting times
  (a permit approval, drying) and fixed-length work. A duration task may have no people.
- `effort: 12d` — 12 person-days of work. Its length follows from the people: one person at 100%
  takes 12 days, two at 100% take 6. An effort task with nobody on it cannot be scheduled and is
  flagged; staffing needs do not count.

## Step 6 — people on tasks, and staffing needs

```yaml
people:
  - {person: P-EVA, percent: 100}
  - {person: P-CARA, percent: 50}
```

`people: [P-DAN]` is short for 100%. When you know the kind of person but not who, write a need
instead; it is shown and counted in team loading, but it is not a person and gives no capacity:

```yaml
needs:
  - {role: Plasterer, count: 2, provenance: {kind: proposed, by: staffing-agent}}
```

## Step 7 — dependencies

Write predecessors on the successor, under `after`. A plain ID is finish-to-start with no lag:

```yaml
after:
  - T-DEMO                                   # starts when T-DEMO finishes
  - {item: T-DEMO, type: SS, lag: 1d}        # starts 1 working day after T-DEMO starts
  - {item: T-REWIRE, lag: 2d}                # 2 working days after T-REWIRE finishes
```

Types: `FS` finish-to-start (default), `SS` start-to-start, `FF` finish-to-finish, `SF`
start-to-finish. `lag` may be negative (`-1d`) to allow overlap. Depend on tasks and milestones,
never on groups; never create loops.

## Step 8 — provenance

Every item can say where its values come from. `provenance` maps a key of the item to a record:

```yaml
provenance:
  duration: {kind: source, ref: "brief.md §4", quote: "approval takes about three weeks"}
  effort: {kind: proposed, by: estimator-agent, note: "about 1.5 days per room, 8 rooms"}
  people: {kind: confirmed, by: owner}
```

Use `item` for the item as a whole. Entries of `after`, `people` and `needs` can carry their own
`provenance` record. Only the owner confirms: change `proposed` to `confirmed` (keep the old
proposer in `note`) when the owner accepts a value.

## Step 9 — requirements and traceability

Requirements are Markdown files in `requirements/`, one per level, in ReqViewer format. Features
(level 0) group the requirements (level 1) through `Parent(s)`. Mark provenance with `Source:`,
`Proposed by:` or `Confirmed by:`.

````markdown
### L1-ELEC-002

```req
ID: L1-ELEC-002
Type: Functional
Statement: Each room shall have at least four double sockets.
Parent(s): L0-REN-001
Proposed by: requirements-agent
Status: Draft
```
````

Link tasks to the requirements they implement: `requirements: [L1-ELEC-001, L1-ELEC-002]`. A
requirement without a task shows as a coverage gap; a task without a requirement (a waiting time,
management work) is fine.

## Step 10 — structures and deliverables

Alternative views of the same work (trade, contract lot, management) are structures. Declare them
in `plan.yaml` and tag items, at most one tag per structure; children inherit their group's tag:

```yaml
structures:
  - {id: contractual, name: Contract lot, tags: [Lot 1, Lot 2, Lot 3]}
```

```yaml
structure: {technical: Electrical, contractual: Lot 2}
```

Deliverables name the work that produces them and, optionally, the milestone marking them:

```yaml
deliverables:
  - id: D-PERMIT
    name: Building permit
    produced_by: [T-PERMIT-APP, T-PERMIT-WAIT]
    milestone: M-PERMIT
```

## Step 11 — sprints and a backlog (technical work)

For technical work planned in sprints, add a `backlog.yaml` (epics → features → sub-features,
estimates in `pd` or `h` on the smallest items) and a `sprints.yaml` with a sprint series: its
sprint length in weeks, its predecessors, its tracks (teams) and the items you place explicitly.
Other WBS items depend on the series' end with `after: [DEV]`. See
[`reference.md` §8–9](reference.md#8-sprint-series) and the fixture `tests/fixtures/plans/sprints`.

## Step 12 — check your work

Run `planner check <folder>` (or `python -m project_planner check <folder>`; `--json` prints the
problems as JSON). It reads every file, lists every problem in one pass, and exits with 1 if
there is any error, 0 otherwise. A clean run prints:

```text
No problems found.
```

A problem line reads `file:line: severity CODE item.field: message (expected: ...; what was done)`:

```text
wbs/20-build.yaml:7: error UNKNOWN_REF T-BOARD.after: item T-HINGES does not exist; this reference is left out (expected: the ID of an existing task, milestone or sprint series; left out)
plan.yaml:25: error NEGATIVE_VALUE T-FLOOR.duration: duration '-2d' is negative; the task is unsized (expected: a duration >= 0 with a unit, such as '2d' or '40h'; left out)
2 errors, 0 other problems.
```

Fix what the `expected` part says, run again, and repeat until it prints `No problems found.`
Warnings (such as `UNKNOWN_KEY`, a misspelt key that was ignored) deserve a look too.

`planner check` reports **problems in the files**. It does not report **gaps**: a task without
sizing, an effort task without people, a person without a rate. Those are allowed (nothing is
invented) and `check` stays silent about them; the viewer flags them and shows the results as
incomplete. So a clean check does not mean the plan is complete: compare the plan with the source
document and say in your hand-over which values are missing. `planner view <folder>` opens the
WBS, the Gantt and the gaps in a browser (read-only).

Before you hand over, check:

- [ ] `format: "0.1"` and `project` with `id`, `name`, `start`.
- [ ] `planner check` prints `No problems found.`
- [ ] Every ID is unique in the folder; every reference points to an existing ID.
- [ ] Every duration, effort and lag has a unit; times are quoted.
- [ ] Every effort task has people, or the owner is told it has none; nothing is invented to fill it.
- [ ] Every estimate and assumption has provenance.
- [ ] You changed only the files you were asked to.

## Common mistakes

| Mistake | What happens | Do this |
|---|---|---|
| `duration: 5` | Refused (`UNITLESS`): the unit would be a guess; the task is unsized. | `5d` or `40h`. |
| `workday_start: 08:00` unquoted | YAML reads a number, not a time. | `"08:00"`. |
| Both `duration` and `effort` | Both dropped (`SIZING_CONFLICT`). | Keep one. |
| `effort` with no `people` | Cannot be scheduled; a gap. | Name a person, or leave it as a gap. A `needs` entry does not make it schedulable. |
| Dependency on a group, itself, or in a loop | Reference left out. | Depend on tasks or milestones; write predecessors under `after` of the successor. |
| Same ID twice | The later item is left out (`DUPLICATE_ID`). | Give every item its own ID. IDs are unique across all files. |
| Changing an ID to match a rename | Breaks references and history. | Keep the ID, change `name`. |
| Milestone without `type: milestone` | Read as a task without sizing. | Add `type: milestone`. |
| `sizing`, `people` or `after` on a group | Left out (`SIZING_NOT_ALLOWED`). | Put them on the tasks inside. |
| `requirements: [L1-X-001]` with no such requirement | `UNKNOWN_REF`. | Add the requirement to `requirements/`, or drop the link. |
| Invented rate or estimate with no provenance | A silent error in costs and dates. | Leave it out, or write it with `provenance` `proposed` and `by`. |
| Misspelt key (`durration`) | `UNKNOWN_KEY` warning; the value is ignored. | Fix the spelling. |
| `percent: 0.5` meaning half | That is 0.5%. | `percent: 50`. |

## Complete example

The renovation plan in full. Copy these files into a folder to try them. Expected results: no
problems; finish Wednesday 2027-04-28 16:00; cost 12,800.00 EUR (see the fixture's `README.md`).

<!-- file: plan.yaml -->

```yaml
# House renovation: the complete worked example of docs/format/guide.md.
format: "0.1"

project:
  id: RENO
  name: House renovation
  description: Rewire, renew the bathroom and redecorate a two-storey house.
  start: 2027-03-01
  currency: EUR
  cost_report_unit: person_days

calendar:
  hours_per_day: 8
  working_days_per_year: 220
  working_weekdays: [Mon, Tue, Wed, Thu, Fri]
  workday_start: "08:00"
  holidays:
    - {date: 2027-04-05, name: Easter Monday}
  exceptions:
    - {date: 2027-04-10, kind: working, name: Saturday shift}

people:
  - id: P-ANA
    name: Ana
    role: Electrician
    hourly_rate: 55
    provenance:
      hourly_rate: {kind: source, ref: "brief.md §6", quote: "the electrician charges 55 an hour"}
  - id: P-BEN
    name: Ben
    role: Plumber
    hourly_rate: 50
    provenance:
      hourly_rate: {kind: confirmed, by: owner, date: 2027-02-15}
  - id: P-CARA
    name: Cara
    role: Carpenter
    hourly_rate: 45
    provenance:
      hourly_rate: {kind: proposed, by: estimator-agent, note: typical local rate}
  - id: P-DAN
    name: Dan
    role: Site manager
    hourly_rate: 60
  - id: P-EVA
    name: Eva
    role: Painter
    hourly_rate: 40

structures:
  - id: technical
    name: Trade
    tags: [Building, Electrical, Plumbing, Finishes]
  - id: contractual
    name: Contract lot
    tags: [Lot 1, Lot 2, Lot 3]
  - id: management
    name: Management
    tags: [Permits, Site works, Handover]

deliverables:
  - id: D-PERMIT
    name: Building permit
    produced_by: [T-PERMIT-APP, T-PERMIT-WAIT]
    milestone: M-PERMIT
  - id: D-ELEC-CERT
    name: Electrical safety certificate
    description: Signed by the inspector; needed for the insurance.
    produced_by: [T-REWIRE, T-INSPECT]
    milestone: M-HANDOVER
    provenance:
      item: {kind: source, ref: "brief.md §5"}
```

<!-- file: wbs/10-preparation.yaml -->

```yaml
id: G-PREP
name: Preparation
structure: {management: Permits}
items:
  - id: T-SURVEY
    name: Site survey
    objective: Know the state of the walls, wiring and pipes before any work.
    duration: 2d
    people: [P-DAN]
    provenance:
      duration: {kind: source, ref: "brief.md §3", quote: "a two-day survey"}

  - id: T-PERMIT-APP
    name: Permit application
    description: Fill in and file the building permit application with the survey report.
    effort: 1d
    people:
      - {person: P-DAN, percent: 50}
    after: [T-SURVEY]
    provenance:
      effort: {kind: proposed, by: planner-agent}

  - id: T-PERMIT-WAIT
    name: Permit approval wait
    description: The council reviews the application. Nobody works on it.
    duration: 15d
    after: [T-PERMIT-APP]
    provenance:
      duration: {kind: source, ref: "brief.md §4", quote: "approval takes about three weeks"}

  - id: M-PERMIT
    name: Permit granted
    type: milestone
    after: [T-PERMIT-WAIT]
```

<!-- file: wbs/20-works.yaml -->

```yaml
id: G-WORKS
name: Building works
structure: {management: Site works}
items:
  - id: T-DEMO
    name: Strip-out and demolition
    duration: 3d
    people: [P-CARA]
    after: [M-PERMIT]
    structure: {technical: Building, contractual: Lot 1}
    provenance:
      duration: {kind: proposed, by: estimator-agent}

  - id: T-REWIRE
    name: Electrical rewiring
    objective: Replace all wiring, sockets and the distribution board.
    effort: 12d
    people:
      - {person: P-ANA, percent: 100}
    after: [T-DEMO]
    requirements: [L1-ELEC-001, L1-ELEC-002]
    structure: {technical: Electrical, contractual: Lot 2}
    provenance:
      effort: {kind: proposed, by: estimator-agent, note: "about 1.5 days per room, 8 rooms"}
      requirements: {kind: proposed, by: planner-agent}

  - id: T-PLUMB
    name: Bathroom plumbing
    effort: 6d
    people: [P-BEN]
    after:
      - {item: T-DEMO, type: SS, lag: 1d, provenance: {kind: proposed, by: planner-agent, note: "bathroom is stripped first"}}
    requirements: [L1-BATH-001]
    structure: {technical: Plumbing, contractual: Lot 2}
    provenance:
      effort: {kind: confirmed, by: owner, date: 2027-02-15, note: "proposed by estimator-agent"}

  - id: T-PLASTER
    name: Plastering
    duration: 4d
    needs:
      - {role: Plasterer, count: 2, provenance: {kind: proposed, by: staffing-agent}}
    after: [T-REWIRE, T-PLUMB]
    structure: {technical: Building, contractual: Lot 1}
    provenance:
      duration: {kind: proposed, by: estimator-agent}
```

<!-- file: wbs/30-finishing.yaml -->

```yaml
id: G-FINISH
name: Finishing
items:
  - id: T-PAINT
    name: Painting
    effort: 6d
    people:
      - {person: P-EVA, percent: 100}
      - {person: P-CARA, percent: 50}
    after: [T-PLASTER]
    requirements: [L1-FIN-001]
    structure: {technical: Finishes, contractual: Lot 3}
    provenance:
      effort: {kind: proposed, by: estimator-agent}
      people: {kind: confirmed, by: owner}

  - id: T-INSPECT
    name: Electrical inspection
    duration: 4h
    people: [P-DAN]
    after:
      - {item: T-REWIRE, lag: 2d, provenance: {kind: source, ref: "brief.md §5", quote: "the inspector needs two working days' notice"}}
    requirements: [L1-ELEC-001]
    structure: {technical: Electrical, management: Handover}
    provenance:
      duration: {kind: source, ref: "brief.md §5", quote: "the inspection takes half a day"}

  - id: T-CLEAN
    name: Final cleaning
    duration: 1d
    people: [P-CARA]
    after: [T-PAINT]
    structure: {management: Handover}
    provenance:
      duration: {kind: proposed, by: estimator-agent}

  - id: M-HANDOVER
    name: Handover
    type: milestone
    after: [T-CLEAN, T-INSPECT]
    structure: {management: Handover}
```

<!-- file: requirements/L0.md -->

````markdown
# Level 0: what the renovation must achieve

<!-- BEGIN SECTION SCOPE -->

### L0-REN-001

```req
ID: L0-REN-001
Type: Feature
Statement: The house shall have safe, modern electrics.
Rationale: The original installation is unsafe and uninsurable.
Parent(s): —
Source: brief.md §2
Status: Approved
```

### L0-REN-002

```req
ID: L0-REN-002
Type: Feature
Statement: The bathroom shall be renewed.
Rationale: The pipes leak and the room is cold.
Parent(s): —
Source: brief.md §2
Status: Approved
```

### L0-REN-003

```req
ID: L0-REN-003
Type: Feature
Statement: The rooms shall be pleasant to live in.
Rationale: The owners want to move in straight after the works.
Parent(s): —
Proposed by: requirements-agent
Status: Draft
```

### L0-ASM-001

```asm
ID: L0-ASM-001
Assumption: The load-bearing walls need no reinforcement.
Rationale: Nothing in the brief mentions structural damage; the survey will tell.
Affects: L0-REN-002
Proposed by: survey-agent
Status: Open
```

<!-- END SECTION SCOPE -->
````

<!-- file: requirements/L1.md -->

````markdown
# Level 1: requirements per trade

<!-- BEGIN SECTION ELECTRICAL -->

### L1-ELEC-001

```req
ID: L1-ELEC-001
Type: Functional
Statement: All the wiring shall be replaced with an installation that passes the electrical inspection.
Rationale: The old wiring cannot be certified.
Parent(s): L0-REN-001
Source: brief.md §2
Status: Approved
```

### L1-ELEC-002

```req
ID: L1-ELEC-002
Type: Functional
Statement: Each room shall have at least four double sockets.
Rationale: Modern use; the old rooms have one socket each.
Parent(s): L0-REN-001
Proposed by: requirements-agent
Status: Draft
```

<!-- END SECTION ELECTRICAL -->

<!-- BEGIN SECTION BATHROOM -->

### L1-BATH-001

```req
ID: L1-BATH-001
Type: Functional
Statement: The bathroom water pipes shall be replaced.
Rationale: The pipes leak.
Parent(s): L0-REN-002
Source: brief.md §2
Confirmed by: owner
Status: Approved
```

### L1-HEAT-001

```req
ID: L1-HEAT-001
Type: Functional
Statement: The bathroom shall have underfloor heating.
Rationale: The room is cold; the brief makes it depend on the budget.
Parent(s): L0-REN-002
Source: brief.md §2
Status: Draft
```

<!-- END SECTION BATHROOM -->

<!-- BEGIN SECTION FINISHES -->

### L1-FIN-001

```req
ID: L1-FIN-001
Type: Functional
Statement: The rooms shall look nice and bright.
Rationale: Wording kept as the owner said it.
Parent(s): L0-REN-003
Proposed by: requirements-agent
Status: Draft
```

<!-- END SECTION FINISHES -->
````

<!-- file: brief.md -->

````markdown
# Renovation brief

Fictional project definition used by the format guide. It is the source that
plan values and requirements cite as `brief.md §n`.

## 1. Purpose

We bought a two-storey house built in the 1970s and want to move in by the end of April.

## 2. Scope

- Replace all the electrical wiring, which is the original copper-and-rubber installation.
- Renew the bathroom: new pipes, and underfloor heating if the budget allows.
- Make the rooms nice to live in: plaster where needed and paint everything.

## 3. Survey

Before anything else we want a two-day survey of the walls, wiring and pipes.

## 4. Permit

The council must approve the works. The clerk said approval takes about three weeks
after the application is filed. Nothing structural may start before that.

## 5. Inspection

The electrical work must be inspected before we move in; the inspection takes half a
day and the inspector needs two working days' notice. The insurance asks for the
electrical safety certificate.

## 6. Budget

The electrician charges 55 an hour. Other trades are still to be quoted.
````
