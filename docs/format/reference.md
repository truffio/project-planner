# Plan-file format — reference (v0.1)

Every file, key, type, unit and default of a plan folder. For a walkthrough, read
[`guide.md`](guide.md) first. The machine-readable form is the JSON Schema
[`src/project_planner/planfiles/schema/planfiles.schema.json`](../../src/project_planner/planfiles/schema/planfiles.schema.json);
what a loaded plan becomes in Python is [`src/project_planner/planfiles/model.py`](../../src/project_planner/planfiles/model.py).
Calculation rules are in [`functional-spec.md` §7](../functional-spec.md#7-calculation-rules).

Contents: [1 Folder](#1-the-plan-folder) · [2 Format version](#2-format-version) ·
[3 General rules](#3-general-rules) · [4 plan.yaml](#4-planyaml) · [5 WBS items](#5-wbs-items) ·
[6 Provenance](#6-provenance) · [7 Structures and deliverables](#7-structures-and-deliverables) ·
[8 Sprint series](#8-sprint-series) · [9 Backlog](#9-backlog) · [10 Requirements](#10-requirements) ·
[11 Order](#11-order) · [12 Entries that cannot be used](#12-entries-that-cannot-be-used) ·
[13 Loaded model](#13-what-the-loader-produces)

## 1. The plan folder

A plan is a folder, normally the root of a Git repository (D40). The checked-out branch is the
current plan (D19).

| Path | Required | Holds |
|---|---|---|
| `plan.yaml` | **yes** | `format`, `project`; usually `calendar`, `people`, `structures`, `deliverables`. May hold every section. |
| `wbs/*.yaml` | no | One top-level WBS item per file (normally a group), files read in file-name order: `10-design.yaml`, `20-build.yaml`… |
| `backlog.yaml` | no | `backlog` |
| `sprints.yaml` | no | `sprint_series` |
| `requirements/L*.md` | no | Requirement records in ReqViewer format ([§10](#10-requirements)) |

- There are no include directives: files are found by these names only. Any other file
  (`README.md`, `brief.md`, `wbs/notes.txt`, sub-folders of `wbs/`, `*.yml`) is ignored.
- A section may appear in `plan.yaml` **and** in its own file; the lists are then joined,
  `plan.yaml` first (`wbs` items of `plan.yaml` come before the `wbs/` files).
- IDs are unique across the whole folder and references work across files.
- A folder without `plan.yaml` holds no plan (the viewer says "No plan found").

Files are UTF-8 YAML 1.1 as read by PyYAML's safe loader. Use spaces, not tabs. Comments (`#`)
are welcome. Anchors and aliases are not part of the format.

## 2. Format version

`plan.yaml` starts with `format: "0.1"` (quote it: unquoted `0.1` is a number, which is accepted
but `0.10` would read as `0.1`).

- The version has the form `MAJOR.MINOR`. This toolkit reads exactly the versions it lists
  (`SUPPORTED_FORMAT_VERSIONS`, today `0.1`) and writes `0.1`.
- A **minor** version may add optional keys and files; it never changes the meaning of existing
  ones. A **major** version may. Until 1.0, any change of minor version may still break.
- An unknown version is reported (`FORMAT_UNSUPPORTED`, naming the version found and the versions
  supported); the folder is still read as the current version, so the plan stays visible.
- A missing `format` is reported (`FORMAT_MISSING`) and read as the current version.
- Section files carry no `format` key: the folder has one version.

## 3. General rules

| Topic | Rule |
|---|---|
| IDs | Text of letters, digits, `_`, `.`, `-`, starting with a letter or digit (`T-REWIRE`, `g1`, `L1-ELEC-001`). Case-sensitive. Unique across the folder among every item with an `id` (WBS items, people, structures, deliverables, series, tracks, backlog items, requirement records), plus the sprint IDs derived from tracks. Never derived from names or positions: renaming or moving an item keeps its ID. |
| Names | Any text. Quote it when it contains `:` followed by a space, starts with a special character, or looks like a number or date. |
| Dates | `YYYY-MM-DD`, unquoted is fine (`start: 2027-03-01`). |
| Times | `"HH:MM"`, **always quoted** (unquoted `10:30` is read by YAML as a number). |
| Numbers | Written in decimal (`7.5`, `55`, `0.8`). The loader uses the number as written (exact decimal), never a binary float. |
| Time quantities | A number and a unit, kept as written ([below](#time-quantities)). A bare number is refused because its unit would be a guess. |
| Percent | A number > 0 meaning a percentage: `80` is 80%. At most 100 unless the toolkit's maximum is raised (D4). |
| Text fields | `objective`, `description`, `note`, `quote`: free text; use YAML `>` or `|` blocks for several lines. |
| Unknown keys | Not part of the format: reported as warnings (`UNKNOWN_KEY`) and ignored. |

### Time quantities

| Used for | Units accepted | Sign | Examples |
|---|---|---|---|
| Task `duration` (working time) | `h`, `hour`, `hours` · `d`, `day`, `days` | ≥ 0 | `5d`, `40h`, `2.5 days`, `0.5d` |
| Task `effort` (person time) | same | ≥ 0 | `12d` (12 person-days), `40h` |
| Dependency `lag` (working time) | same | signed | `2d`, `-1d`, `+4h`, `-0.5d` |
| Backlog `estimate` (person time) | `pd` or `d` (person-days) · `h` (person-hours) | ≥ 0 | `16pd`, `84h` |
| Sprint `sprint_length` (calendar) | `w`, `week`, `weeks` (whole weeks) | ≥ 1 | `2w`, `3 weeks` |

- Days are working days (person-days for effort): one day = the calendar's `hours_per_day`.
- Units are lower case. Weeks and months are not accepted for durations, effort or lags in v0.1
  (they would need a conversion the entered value could not keep).
- The value and unit are kept exactly as written and shown as entered; results are given in
  working days (§7.2).

## 4. plan.yaml

### Top level

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `format` | text | yes | — (`FORMAT_MISSING`, read as `0.1`) | Format version ([§2](#2-format-version)) |
| `project` | mapping | yes | — | [Project settings](#project) |
| `calendar` | mapping | no | all defaults | [Shared calendar](#calendar) |
| `people` | list | no | `[]` | [People and rates](#people) |
| `structures` | list | no | `[]` | [Structures](#structures) |
| `deliverables` | list | no | `[]` | [Deliverables](#deliverables) |
| `wbs` | list of WBS items | no | `[]` | Top-level WBS items written in this file ([§5](#5-wbs-items)) |
| `backlog` | list of epics | no | `[]` | Backlog written in this file ([§9](#9-backlog)) |
| `sprint_series` | list | no | `[]` | Sprint series written in this file ([§8](#8-sprint-series)) |

### project

| Key | Type | Required | Default | Rule |
|---|---|---|---|---|
| `id` | ID | yes | — | |
| `name` | text | yes | — | |
| `description` | text | no | — | |
| `start` | date | yes | — | If it is not a working day, work starts at the next working boundary and this is reported as information (D7). |
| `currency` | text | no | `USD` | Three upper-case letters (D9). One currency per project, no conversion. |
| `cost_report_unit` | `person_hours` \| `person_days` \| `person_years` | no | `person_days` | How work and rates are reported (D10). Never changes amounts or dates. |

### calendar

One calendar for every person and task (§7.5). All keys are optional; omitted keys take their
default. All values are checked together; an invalid value is reported and replaced by its
default (D35), each invalid key named.

| Key | Type | Default | Rule |
|---|---|---|---|
| `hours_per_day` | number | `8` | > 0 and ≤ 24, a whole number of minutes (`7.5` yes, `7.333` no) |
| `working_days_per_year` | whole number | `220` | 1 to 366; used for person-year reporting only |
| `working_weekdays` | list of `Mon` `Tue` `Wed` `Thu` `Fri` `Sat` `Sun`, or text such as `"Mon-Fri"`, `"Sun-Thu"`, `"Mon, Wed, Fri"` | `[Mon, Tue, Wed, Thu, Fri]` | At least one. Ranges wrap past Sunday. |
| `workday_start` | `"HH:MM"` | `"09:00"` | `workday_start` + `hours_per_day` must not pass midnight |
| `holidays` | list of `{date, name}` (or bare dates) | `[]` | Nonworking dates; unique |
| `exceptions` | list of `{date, kind, name}` | `[]` | `kind`: `working` or `nonworking`; unique dates; not on a holiday |

```yaml
calendar:
  hours_per_day: 7.5
  working_weekdays: "Mon-Fri"
  workday_start: "08:30"
  holidays:
    - {date: 2027-04-05, name: Easter Monday}
  exceptions:
    - {date: 2027-04-10, kind: working, name: Saturday shift}
```

### people

| Key | Type | Required | Default | Rule |
|---|---|---|---|---|
| `id` | ID | yes | | |
| `name` | text | yes | | |
| `role` | text | no | — | E.g. `Electrician`. Free text, compared with staffing-need roles for display only. |
| `hourly_rate` | number ≥ 0 | no | **none** (missing) | Cost per working hour in the project currency. Missing makes costs incomplete and is flagged; `0` is a valid rate. Never invented. |
| `description` | text | no | — | |
| `provenance` | [provenance map](#6-provenance) | no | — | e.g. `{hourly_rate: {kind: source, ref: "quote.md"}}` |

## 5. WBS items

A WBS item is a mapping. Top-level items are in `plan.yaml` `wbs:` and in `wbs/*.yaml` (one per
file, the file's whole content). Children are in `items:`.

| Key | Type | Applies to | Default | Meaning |
|---|---|---|---|---|
| `id` | ID | all | required | |
| `name` | text | all | required | |
| `type` | `group` \| `task` \| `milestone` | all | `group` if `items` is present, else `task` | Milestones must say `type: milestone`; an empty group must say `type: group`. |
| `items` | list of WBS items | group | `[]` | Children, in display order |
| `objective` | text | all | — | What the item must achieve |
| `description` | text | all | — | |
| `duration` | [time quantity](#time-quantities) ≥ 0 | task | — | Duration-based sizing: working time; people do not change it. |
| `effort` | time quantity ≥ 0 | task | — | Effort-based sizing: person time; duration = effort ÷ sum of allocations. |
| `people` | list of person entries | task | `[]` | Named assignments ([below](#people-entries)) |
| `needs` | list of need entries | task | `[]` | Staffing needs: role and count, before people are named ([below](#needs)) |
| `after` | list of dependency entries | task, milestone | `[]` | Predecessors ([below](#dependencies)) |
| `requirements` | list of requirement IDs | task, milestone | `[]` | Requirements the item implements ([§10](#10-requirements)) |
| `structure` | mapping structure ID → tag | all | `{}` | At most one tag per structure (D42) ([§7](#7-structures-and-deliverables)) |
| `provenance` | [provenance map](#6-provenance) | all | `{}` | Where each value comes from |

Rules:

- A task has `duration` **or** `effort`, or neither (allowed: it is flagged as missing sizing and
  the result is incomplete; nothing is assumed). Both at once is a problem (`SIZING_CONFLICT`).
- An effort task needs at least one person to be scheduled; needs never count (D42). A duration
  task without people is valid (a waiting time such as a permit approval) and is never flagged.
- Groups and milestones have no `duration`, `effort`, `people` or `needs`. Groups have no `after`
  and no `requirements`: dependencies attach to tasks and milestones only (D5).
- Group dates, effort and cost are derived from their descendants (§7.1).

### People entries

`people: [P-ANA]` (100%), or mappings:

| Key | Type | Required | Default |
|---|---|---|---|
| `person` | person ID | yes | |
| `percent` | percent | no | `100` |
| `provenance` | provenance record | no | the item's `provenance.people` |

One person at most once per task. Each assignment is active over the whole task (§7.3).

### Needs

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `role` | text | yes | | e.g. `Plasterer`, `Backend developer` |
| `count` | whole number ≥ 1 | no | `1` | Number of people |
| `percent` | percent | no | `100` | Allocation of each |
| `provenance` | provenance record | no | the item's `provenance.needs` | |

A need is shown on its task and as a separate part of team loading (D37). It is never an
assignment, never in a named person's loading and never capacity for scheduling (D42). It costs
nothing.

### Dependencies

`after: [T-DEMO]` means finish-to-start with no lag. The mapping form:

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `item` | ID of a task, milestone or sprint series | yes | | The predecessor |
| `type` | `FS` \| `SS` \| `FF` \| `SF` | no | `FS` | Which ends are linked (§7.4) |
| `lag` | signed time quantity | no | `0d` | Positive postpones, negative allows earlier; working time |
| `provenance` | provenance record | no | the item's `provenance.after` | |

```yaml
after:
  - T-DEMO
  - {item: T-PERMIT, type: SS, lag: 2d}
  - {item: T-REWIRE, lag: -0.5d}
```

- One dependency per pair of items. Its ID is `"<predecessor>-><successor>"` (`T-DEMO->T-REWIRE`).
- A dependency on a group, on itself, on an unknown ID, or forming a loop is a problem naming
  every item involved (§7.4).
- Depending on a sprint series means depending on the series as a whole: `FS` waits for the end of
  its last sprint, `SS` for the start of its first ([§8](#8-sprint-series)).

## 6. Provenance

Any value can say where it comes from (REQ-005). On an item (WBS item, person, deliverable,
series, track, backlog item), `provenance` maps the **name of a key of that item** to a
provenance record; the key `item` stands for the item as a whole. On an entry of `after`,
`people`, `needs` or track `members`, `provenance` is a single record for that entry.

```yaml
- id: T-REWIRE
  effort: 12d
  after:
    - {item: T-DEMO, provenance: {kind: proposed, by: planner-agent}}
  provenance:
    effort: {kind: proposed, by: estimator-agent, note: "1.5 days per room"}
    item: {kind: source, ref: "brief.md §2"}
```

Provenance record:

| Key | Type | Required | Meaning |
|---|---|---|---|
| `kind` | `source` \| `proposed` \| `confirmed` | yes | |
| `ref` | text | for `source` | Where in the project definition: document and section, e.g. `brief.md §4` |
| `quote` | text | no | Quotation from the source |
| `by` | text | for `proposed` and `confirmed` | Who proposed or confirmed it (`estimator-agent`, `owner`); for `source`, optionally who extracted it |
| `date` | date | no | When proposed or confirmed |
| `note` | text | no | Reasoning, assumption, or what was proposed before confirmation |

- **source**: taken from the project definition; a source claim without `ref` is reported
  (`SOURCE_WITHOUT_REF`) and the value is still used.
- **proposed**: an estimate or assumption made by an author; never presented as a fact.
- **confirmed**: accepted by the owner. Only an author changes `proposed` to `confirmed`; the
  toolkit never changes a kind, even when a proposed value equals the source.
- A value without provenance has none recorded (shown as "—"); nothing is assumed.
- Entry records override the item's record for that list.

## 7. Structures and deliverables

### Structures

Alternative top-level views of the same work (technical, contractual, management…), recorded per
item and shown as an optional column (D38). Tags never change schedule, loading or cost.

```yaml
structures:
  - id: contractual
    name: Contract lot
    tags: [Lot 1, Lot 2, Lot 3]
```

| Key | Type | Required | Meaning |
|---|---|---|---|
| `id` | ID | yes | Used as key in items' `structure` |
| `name` | text | yes | Column header |
| `tags` | list of text | no | Allowed tags. Without it, any text is allowed. |

On a WBS item: `structure: {contractual: Lot 2, technical: Electrical}`. One tag per structure per
item (D42). An item without a tag in a structure takes the tag of its nearest ancestor that has
one. Unknown structure IDs and tags outside `tags` are problems (the tag is left out).

### Deliverables

| Key | Type | Required | Meaning |
|---|---|---|---|
| `id` | ID | yes | |
| `name` | text | yes | |
| `description` | text | no | |
| `produced_by` | list of task (or milestone) IDs | no | The work producing it. A deliverable with none is flagged. |
| `milestone` | milestone ID | no | Marks its delivery; its date is the deliverable's date. Without it, the latest finish of `produced_by`. |
| `provenance` | provenance map | no | |

## 8. Sprint series

A sprint series is a WBS element made of periodic, fixed-length sprints on one or more parallel
tracks (D31, D32). Series are listed under `sprint_series` (in `sprints.yaml` or `plan.yaml`).

```yaml
sprint_series:
  - id: DEV
    name: Development sprints
    parent: G-DEV
    sprint_length: 2w
    after: [M-BACKLOG]
    focus_factor: 0.8
    tracks:
      - id: A
        name: Portal team
        members:
          - {person: P-A1, percent: 100}
    placements:
      A1: [SF-A01, SF-A02]
```

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `id` | ID | yes | | Other items depend on the series with `after: [DEV]` |
| `name` | text | yes | | |
| `description` | text | no | | |
| `parent` | group ID | no | top level | The WBS group the series sits in ([§11](#11-order)) |
| `sprint_length` | whole calendar weeks (`2w`) | yes | | Each sprint covers that many weeks |
| `start` | date | no | | Fixed first day. Give `start` **or** `after`, not both. |
| `after` | list of dependency entries | no | | Predecessors of the series' first sprints |
| `focus_factor` | number, > 0 and ≤ 1 | no | `1` | Share of capacity usable for backlog work |
| `tracks` | list of tracks | yes (≥ 1) | | Teams running in parallel |
| `placements` | mapping sprint ID → list of backlog item IDs | no | `{}` | Explicit placements (D33) |
| `provenance` | provenance map | no | | |

Track:

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `id` | ID | yes | | Short is best: sprint IDs are built from it |
| `name` | text | yes | | |
| `description` | text | no | | |
| `members` | list of person entries | no | `[]` | The team; `percent` default 100. Empty: no capacity, flagged; no team size is assumed. |
| `provenance` | provenance map | no | | |

Semantics:

- **Sprint IDs** are the track ID followed by the sprint number from 1: track `A` has sprints
  `A1`, `A2`… They share the folder's ID space.
- **Timing.** All tracks start together, at the first working boundary after the predecessors
  (`after`), on `start`, or at the project start. Sprint *n* starts `(n − 1) × sprint_length`
  calendar weeks after the first and covers `sprint_length` calendar weeks; sprints follow each
  other without gaps. The series ends when the last sprint of its longest track ends.
- **Capacity** of a sprint = Σ over members (working days of the sprint × percent / 100) ×
  `focus_factor`, in person-days. A holiday in the sprint removes one day per person.
- **Load** of a sprint = sum of the estimates of the backlog items in it. Placed items stay where
  they are placed (D33). Placing one item in two sprints is a problem (`MULTIPLE_PLACEMENTS`);
  it then counts in neither. Placements name backlog items without sub-items.
- **Forecast.** The other estimated items are forecast in backlog order into the following sprints
  ([§9](#9-backlog) `track`). This gives the number of sprints per track and the end of the
  series; forecast sprints and placements are marked as such. Unestimated items are flagged and
  not counted.
- In the WBS and Gantt, the series is a group with one row per track holding one bar per sprint;
  track members count in loading during each sprint (D32). Backlog items are not WBS lines.

## 9. Backlog

The technical backlog: epics → features → sub-features (D31). Written under `backlog` (in
`backlog.yaml` or `plan.yaml`). The level comes from the depth: top-level entries are epics,
their `items` features, theirs sub-features. Backlog order is file order, depth first.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `id` | ID | yes | |
| `name` | text | yes | |
| `description` | text | no | |
| `estimate` | `pd`/`d` or `h` quantity ≥ 0 | no | Only on items **without** `items` (the smallest items). An estimate on an item with sub-items is a problem (`ESTIMATE_NOT_LEAF`) and is left out, so nothing counts twice. Totals of epics and features are the sums of their smallest items. |
| `track` | track ID | no | Forecast this item (and its sub-items, unless they say otherwise) only into that track's sprints. Without a track in the item or its ancestors, an item is forecast into the first series' tracks. |
| `items` | list | no (epics and features only) | Sub-items |
| `provenance` | provenance map | no | e.g. `{estimate: {kind: proposed, by: tech-lead-agent}}` |

## 10. Requirements

Project requirements are Markdown files in `requirements/`, in the format of `truffio/ReqViewer`
(D36), so the same folder feeds both tools: level files `requirements/L0.md`, `L1.md`… with
fenced `req` (requirement) and `asm` (assumption) blocks of `Field: value` lines, optional
`<!-- BEGIN SECTION X -->` / `<!-- END SECTION X -->` markers and `### <ID>` headings.

````markdown
### L1-ELEC-001

```req
ID: L1-ELEC-001
Type: Functional
Statement: All the wiring shall be replaced with an installation that passes the inspection.
Rationale: The old wiring cannot be certified.
Parent(s): L0-REN-001
Source: brief.md §2
Status: Approved
```
````

Fields read by the toolkit (others are kept and shown as written):

| Field | Meaning |
|---|---|
| `ID` | Requirement ID (ReqViewer pattern: upper-case words and a number, `L1-ELEC-001`) |
| `Type` | `Feature` for L0 features grouping requirements; `Functional`, `Constraint`… |
| `Statement` / `Assumption` | The text (`Assumption` in `asm` blocks) |
| `Parent(s)` | Parent IDs, comma-separated; `—` for none. Needs → features → requirements. |
| `Level` | Optional; otherwise the file's level (`L0`, `L1`…) |
| `Status` | Free text (`Draft`, `Approved`, `Open`) |
| `Source` | Reference in the project definition (`brief.md §2`) or a need ID: provenance *source* |
| `Proposed by` | Author of a proposed requirement: provenance *proposed* |
| `Confirmed by` | Who confirmed it: provenance *confirmed* (takes precedence) |

- Tasks and milestones link to requirements with `requirements: [L1-ELEC-001, …]`; the link is
  written on the task only. An unknown requirement ID is a problem (the link is left out).
- A requirement with no task and a task with no requirement are traceability gaps, shown in the
  Requirements view; tasks without requirements are informational only (B08).
- The toolkit does not judge wording: a vague requirement is accepted as written.

## 11. Order

The WBS shows items in this order; the displayed WBS number (`1.2.3`) follows it and may change,
IDs never do.

1. Top level: the items of `plan.yaml` `wbs:` in written order, then each `wbs/*.yaml` file in
   file-name order, then sprint series without `parent` in `sprint_series` order.
2. Inside a group: its `items` in written order, then the sprint series whose `parent` is that
   group, in `sprint_series` order.
3. Inside a sprint series: its tracks in written order.

Backlog order is file order, depth first. Requirement records are read L0, L1… (natural order),
each file in order.

## 12. Entries that cannot be used

The plan is never invalid (D35). An entry that cannot be used as written is **left out** or its
value is replaced by its **default**; everything else is still calculated and shown. Each case is
a problem with file, line, item, field, what is wrong and what is expected. `planner check`
lists all of them in one pass.

| Situation | Code | What is done instead |
|---|---|---|
| File is not readable YAML | `YAML_SYNTAX` | That file is left out; other files are used |
| File has the wrong top-level shape | `FILE_SHAPE` | File left out |
| No `plan.yaml` but other plan files | `PLAN_FILE_MISSING` | No plan |
| `format` missing / unknown | `FORMAT_MISSING` / `FORMAT_UNSUPPORTED` | Read as the current version |
| Unknown key | `UNKNOWN_KEY` (warning) | Key ignored |
| Item without `id` or `name`, or `project` without `start` | `MISSING_KEY` | Item left out (a missing project `start` or `id` leaves no plan to calculate) |
| Duplicate ID | `DUPLICATE_ID` | The later item (in reading order) left out |
| Calendar value invalid | engine `CAL_*` code | Default used for that key |
| `currency` / `cost_report_unit` invalid | `BAD_VALUE` | Default used |
| Bare number, unknown unit, negative sizing | `UNITLESS` / `BAD_UNIT` / `NEGATIVE_VALUE` | That sizing left out (task unsized) |
| Both `duration` and `effort` | `SIZING_CONFLICT` | Both left out (task unsized) |
| Sizing, people or needs on a group or milestone | `SIZING_NOT_ALLOWED` | Those keys left out |
| Percent ≤ 0 or above the maximum | engine `ASSIGN_PERCENT_RANGE` / `OUT_OF_RANGE` | That assignment or need left out |
| Same person twice on a task, same predecessor twice | `DUPLICATE_ENTRY` | The later entry left out |
| Reference to an unknown ID | `UNKNOWN_REF` | That reference left out |
| Reference of the wrong kind (person in `after`, group as predecessor) | `WRONG_REF_KIND` / engine `DEP_GROUP_ENDPOINT` | That reference left out |
| Self-dependency, loop | engine `DEP_SELF` / `DEP_CYCLE` | Left out / the loop's items are not scheduled |
| `focus_factor` outside (0, 1] | `OUT_OF_RANGE` | Default used (1) |
| Item placed in two sprints | `MULTIPLE_PLACEMENTS` | Counted in neither |
| Estimate on an item with sub-items | `ESTIMATE_NOT_LEAF` | That estimate left out |
| `source` without `ref`; `proposed`/`confirmed` without `by` | `SOURCE_WITHOUT_REF` / `PROVENANCE_MISSING_BY` | Reported only; the value is used |

Missing inputs that the format allows (a task without sizing, an effort task without people, a
person without a rate, a track without members, an unestimated backlog item) are **gaps**, not
problems: they are flagged on the item and make the results incomplete. Nothing is invented.

## 13. What the loader produces

`planfiles.model.LoadedPlan`: an engine `Project` plus metadata (see the module docstring).

| Plan files | Engine `Project` |
|---|---|
| `project`, `calendar` | `Project` fields, `Calendar` |
| `people` | `Resource(id, name, hourly_rate)` |
| WBS group / task / milestone | `WbsNode` (`order` = position after [§11](#11-order)) |
| sprint series, track | `WbsNode` of kind `group` (sprints are added by the sprint layer) |
| task `people` | `Assignment(task, person, percent)` |
| `after` | `Dependency("<pred>-><succ>", pred, succ, type, lag)`; with a series at either end it is kept in `LoadedPlan.series_dependencies` instead |

Everything else (provenance, requirement links, structure tags, needs, deliverables, series,
tracks, placements, backlog, requirement records, file and line of every item, defaults used,
problems) is in the `LoadedPlan` fields of the same names.
