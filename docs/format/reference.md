# Plan-file format — reference (v0.2)

Every file, key, type, unit and default of a plan folder. For a walkthrough, read
[`guide.md`](guide.md) first. The machine-readable form is the JSON Schema
[`src/project_planner/planfiles/schema/planfiles.schema.json`](../../src/project_planner/planfiles/schema/planfiles.schema.json);
what a loaded plan becomes in Python is [`src/project_planner/planfiles/model.py`](../../src/project_planner/planfiles/model.py).
Calculation rules are in [`functional-spec.md` §7](../functional-spec.md#7-calculation-rules).

Contents: [1 Folder](#1-the-plan-folder) · [2 Format version](#2-format-version) ·
[3 General rules](#3-general-rules) · [4 plan.yaml](#4-planyaml) · [5 WBS items](#5-wbs-items) ·
[6 Provenance](#6-provenance) · [7 Structures and deliverables](#7-structures-and-deliverables) ·
[8 Sprint series](#8-sprint-series) · [9 Backlog](#9-backlog) · [10 Requirements and register](#10-requirements) ·
[11 Order](#11-order) · [12 Entries that cannot be used](#12-entries-that-cannot-be-used) ·
[13 Loaded model](#13-what-the-loader-produces)

## 1. The plan folder

A plan is a folder, normally the root of a Git repository (D40). The checked-out branch is the
current plan (D19).

| Path | Required | Holds |
|---|---|---|
| `plan.yaml` | **yes** | `format`, `project`; usually `calendar`, `people`, `structures`, `deliverables`. May hold every section except the requirements and the register. |
| `wbs/*.yaml` | no | One top-level WBS item per file (normally a group), files read in file-name order: `10-design.yaml`, `20-build.yaml`… |
| `backlog.yaml` | no | `backlog` |
| `sprints.yaml` | no | `sprint_series` |
| `requirements.yaml` | no | `requirements`: the requirement and assumption records ([§10](#10-requirements)) |
| `register.yaml` | no | `columns`, `rows`, `sow_columns`, `sow_rows`, `std_columns`, `std_rows`, `retired_ids`: how the records are arranged in the register, the statement of work and the industry standards, and their tag columns ([§10](#the-register-registeryaml)) |
| `requirements/L*.md` | no | **Old layout (format 0.1) only:** requirement records in ReqViewer level files. Still read and reported; `planner migrate` converts them ([§10](#old-layout-format-01)) |

- Files are read in this order: `plan.yaml`, `wbs/*.yaml` (by file name), `backlog.yaml`,
  `sprints.yaml`, `requirements.yaml`, `requirements/L*.md` (`L0.md`, `L1.md`… natural order),
  `register.yaml`. Problems, duplicate IDs and the default record order follow it.
- There are no include directives: files are found by these names only. Any other file
  (`README.md`, `brief.md`, `wbs/notes.txt`, sub-folders of `wbs/`, `*.yml`) is ignored.
- A section may appear in `plan.yaml` **and** in its own file; the lists are then joined,
  `plan.yaml` first (`wbs` items of `plan.yaml` come before the `wbs/` files). The requirements
  and the register are the exception: they are only ever in `requirements.yaml` and
  `register.yaml` (in `plan.yaml`, `requirements` is an unknown key).
- IDs are unique across the whole folder and references work across files.
- A folder without `plan.yaml` holds no plan (the viewer says "No plan found").

Files are UTF-8 YAML 1.1 as read by PyYAML's safe loader. Use spaces, not tabs. Comments (`#`)
are welcome. Anchors and aliases are not part of the format.

**Format 0.2** (D53) is the format of this layout: `plan.yaml` says `format: "0.2"`. It differs
from 0.1 only in how requirements are written. Records moved from `requirements/L*.md` to
`requirements.yaml`, `register.yaml` was added, `Type` became `requirement_type`, and
requirements and tasks no longer link to anything (no parent links, no requirement IDs on tasks;
D48, D49). A folder that declares `format: "0.1"` still opens: it is read as written and
reported (`FORMAT_OLDER`, warning), and `planner migrate` converts it and sets `"0.2"`. The
version the toolkit writes is `FORMAT_VERSION` in `src/project_planner/planfiles/model.py`
(`"0.2"`); the versions it reads are `SUPPORTED_FORMAT_VERSIONS` (`"0.1"`, `"0.2"`), the older
of them `OLDER_FORMAT_VERSIONS`.

## 2. Format version

`plan.yaml` starts with `format: "0.2"` (quote it: unquoted `0.2` is a number, which is accepted
but `0.10` would read as `0.1`).

- The version has the form `MAJOR.MINOR`. This toolkit reads exactly the versions it lists
  (`SUPPORTED_FORMAT_VERSIONS`, today `0.1` and `0.2`) and writes `0.2`, the current version.
  `0.1` is an older version: the folder is read as written and reported (`FORMAT_OLDER`,
  warning), and `planner migrate` converts it to `0.2` ([§10](#old-layout-format-01)).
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
- Units are lower case. Weeks and months are not accepted for durations, effort or lags in format 0.2
  (they would need a conversion the entered value could not keep).
- The value and unit are kept exactly as written and shown as entered; results are given in
  working days (§7.2).

## 4. plan.yaml

### Top level

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `format` | text | yes | — (`FORMAT_MISSING`, read as `0.2`) | Format version ([§2](#2-format-version)) |
| `project` | mapping | yes | — | [Project settings](#project) |
| `calendar` | mapping | no | all defaults | [Shared calendar](#calendar) |
| `people` | list | no | `[]` | [People and rates](#people) |
| `structures` | list | no | `[]` | [Structures](#structures) |
| `deliverables` | list | no | `[]` | [Deliverables](#deliverables) |
| `wbs` | list of WBS items | no | `[]` | Top-level WBS items written in this file ([§5](#5-wbs-items)) |
| `backlog` | list of epics | no | `[]` | Backlog written in this file ([§9](#9-backlog)) |
| `sprint_series` | list | no | `[]` | Sprint series written in this file ([§8](#8-sprint-series)) |
| `retired_ids` | list of IDs | no | `[]` | IDs of deleted plan items, never given again ([New IDs](#new-ids)) |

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
| `structure` | mapping structure ID → tag | all | `{}` | At most one tag per structure (D42) ([§7](#7-structures-and-deliverables)) |
| `provenance` | [provenance map](#6-provenance) | all | `{}` | Where each value comes from |

Rules:

- A task has `duration` **or** `effort`, or neither (allowed: it is flagged as missing sizing and
  the result is incomplete; nothing is assumed). Both at once is a problem (`SIZING_CONFLICT`).
- An effort task needs at least one person to be scheduled; needs never count (D42). A duration
  task without people is valid (a waiting time such as a permit approval) and is never flagged.
- Groups and milestones have no `duration`, `effort`, `people` or `needs`. Groups have no `after`:
  dependencies attach to tasks and milestones only (D5).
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
| `kind` | `owner` \| `source` \| `proposed` \| `confirmed` | yes | |
| `ref` | text | for `source` | Where in the project definition: document and section, e.g. `brief.md §4` |
| `quote` | text | no | Quotation from the source |
| `by` | text | for `proposed` and `confirmed` | Who stated, proposed or confirmed it (`owner`, `assistant`, `estimator-agent`); for `source`, optionally who extracted it |
| `date` | date | no | When stated, proposed or confirmed. The key in a plan file is `date` (the snapshot contract calls the same value `on`) |
| `note` | text | no | Reasoning, assumption, or what was proposed before confirmation |

- **owner**: stated by the owner, in a conversation with the assistant or typed in the viewer
  (D67); shown as "yours". Written `{kind: owner, by: owner, date: …}`.
- **source**: taken from the project definition; a source claim without `ref` is reported
  (`SOURCE_WITHOUT_REF`) and the value is still used.
- **proposed**: an estimate or assumption made by an author; never presented as a fact.
- **confirmed**: a proposal the owner accepted. It is written only on the owner's word: by an
  author, or by the toolkit's `confirm_values` when the owner accepts named proposals, which
  turns `{kind: proposed, by, date, note}` into `{kind: confirmed, by: owner, date, note}` (the
  note kept). The toolkit never changes a kind otherwise, even when a proposed value equals the
  source; a value the owner states is `owner`, not `confirmed`.
- A value without provenance has none recorded (shown as "—"); nothing is assumed.
- Entry records override the item's record for that list.

**Origins.** A change made through the toolkit (the viewer, `planner edit`, the assistant's
tools) gives each value an *origin*: `{kind: owner}`, `{kind: source, ref, quote?}` or
`{kind: proposed, note}` (`contract/edit.schema.json`, `Origin`). The toolkit writes it as the
value's provenance entry and adds `by` (`owner` for kind `owner` and for every edit in the
viewer; `assistant` for the assistant's tools) and `date` (the day of the change):

```yaml
provenance:
  effort: {kind: owner, by: owner, date: 2026-12-12}
  duration: {kind: proposed, by: assistant, date: 2026-12-12, note: "two days per room"}
  item: {kind: source, ref: "brief.md §3", quote: "rewire the whole house", by: assistant, date: 2026-12-12}
```

Adding an item writes its origin as the entry `item`; setting a value writes it as the entry of
that key (or as the record of that list entry), and setting a value without an origin removes
the entry, which described the old value. A requirement or assumption has one record for the
whole record. `confirmed` is never an origin.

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

Requirements and assumptions are **records** in `requirements.yaml` (D50, D53). How they are
shown is in `register.yaml`: a hand-arranged outline of records, titles and notes, with the
owner's tag columns (D45, D52). Records and rows hold no links: no parents, no children and no
tasks (D48, D49). Indentation in the register is layout only. Both files are optional; neither
holds anything else, and neither may be written in `plan.yaml`.

The customer's **statement of work** (SOW, #359) is kept the same way: its items are records of
`requirements.yaml` with `kind: sow`, arranged in an outline of their own in `register.yaml`
(`sow_columns`, `sow_rows`), shown in the viewer's *Statement of work* view. A SOW item is never
a row of the requirements register, and a requirement or assumption is never a row of the
statement of work. Linking SOW items to requirements is not part of the format yet.

The requirements of **industry standards** (#363) are kept the same way again: records with
`kind: standard`, arranged in a third outline (`std_columns`, `std_rows`), shown in the viewer's
*Industry standards* view. The viewer adds a standard from a [standard file](#standard-files)
under a title naming it, and tags every row of it with that name in the tag column `Standard`
(the column is matched by name, case ignored); that tag says which standard a row belongs to.

### Records (`requirements.yaml`)

```yaml
requirements:
  # Project (RFT-2026-114 §4)
  - id: PRJ-004
    kind: requirement
    level: L0
    requirement_type: Constraint
    statement: >-
      Phase A shall be complete within six weeks of contract award.
    rationale: The city needs the reading room back for the exams.
    status: Approved
    provenance: {kind: source, ref: "RFT-2026-114 §4.2", quote: "six weeks"}
    verification: Inspection

  - id: ASM-001
    kind: assumption
    statement: The library stays closed to the public for the whole of the works.
    status: Open
    provenance: {kind: proposed, by: requirements-agent}
```

The file is a mapping with one key, `requirements`: a list of records, in the order the author
chose. Comments and blank lines between records are welcome and are kept by every edit.

| Key | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `id` | ID | yes | | Permanent and unique in the plan folder ([§3](#3-general-rules)). Never renamed or reused, also after the record is deleted ([New IDs](#new-ids)). |
| `kind` | `requirement` \| `assumption` \| `sow` \| `standard` | no | `requirement` | An assumption is a record like any other, marked as an assumption in the register. A `sow` record is an item of the customer's statement of work: it is arranged in `sow_rows`, not in `rows`. A `standard` record is a requirement of an industry standard: it is arranged in `std_rows`. The kind of a `sow` or `standard` record cannot be changed by an edit. |
| `level` | text | no | — | Free text such as `L0`, `L1` (a number is read as its text). Optional: a record without a level is shown with an empty level, not reported. |
| `requirement_type` | text | no | — | Free text such as `Functional`, `Constraint`, `Feature`; shown as "Requirement type" (D46). |
| `statement` | text | yes | | What is required (or assumed). Use `>-` for several lines: the viewer and `planner edit` keep those lines as written, and a longer text given as one line is wrapped to their width. |
| `rationale` | text | no | — | Why. |
| `status` | text | no | — | Free text: `Draft`, `Approved`, `Open`… |
| `provenance` | provenance record | no | — | **One** [provenance record](#6-provenance) for the record as a whole (not a map of keys): `{kind: source, ref: "brief.md §2"}`, `{kind: proposed, by: requirements-agent}`, `{kind: confirmed, by: owner}`. |
| any other key | any value | no | | Kept and shown as written, in file order (`verification: Inspection`; a list or mapping in YAML flow style). Never interpreted, never reported as unknown. |

- `type`, `parents` and the old parent field are not keys of a record: they belong to the old
  layout ([below](#old-layout-format-01)), whose links are no longer used.
- The **lines of a record** are its list entry: from the line of its `-` to its last line of
  content, without the blank lines and the comment lines (indented no deeper than the `-`) that
  follow it. They give the record's line (the `-` line) and its [fingerprint](#fingerprints).

### The register (`register.yaml`)

```yaml
# Requirements register: one row per line, in display order.
columns:
  - {id: origin, name: Origin}
  - {id: category, name: Category}

rows:
  - {title: Commercial, tags: {origin: RFT}}
  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}
  - {note: "Clarify the retention percentage with the city before bidding.", indent: 1}
  - {req: COM-002, indent: 1, tags: {origin: RFT, category: Commercial}}

retired_ids: [PRJ-006, PRJ-007]
```

| Key | Type | Default | Meaning |
|---|---|---|---|
| `columns` | list of `{id, name}` | `[]` | Tag columns, in display order. `id` is a stable ID used as the key in `tags` (unique among the columns; not a plan item ID). `name` is the header; renaming a column changes only `name`. |
| `rows` | list of rows | `[]` | The register, in display order. Requirements and assumptions only. |
| `sow_columns` | list of `{id, name}` | `[]` | The tag columns of the statement of work, as `columns` (their IDs are separate from those of `columns`). |
| `sow_rows` | list of rows | `[]` | The statement of work, in display order: SOW items (`kind: sow`), titles and notes. Read by the same rules as `rows`, with `sow_columns` as its columns. |
| `std_columns` | list of `{id, name}` | `[]` | The tag columns of the industry standards, as `columns` (their IDs are separate from those of the other outlines). |
| `std_rows` | list of rows | `[]` | The industry standards, in display order: requirements of standards (`kind: standard`), titles and notes. Read by the same rules as `rows`, with `std_columns` as its columns. |
| `retired_ids` | list of IDs | `[]` | IDs of deleted records, of both outlines. Never given again ([New IDs](#new-ids)). |

A **row** is a flow mapping written on **one line**, with exactly one of `req`, `title` or
`note`:

| Key | Type | Default | Meaning |
|---|---|---|---|
| `req` | ID | | The row shows the record with this ID (a requirement or an assumption). |
| `title` | text (not empty) | | A heading, shown in bold, that can be collapsed. |
| `note` | text (not empty) | | Free text that is not a requirement. |
| `indent` | whole number ≥ 0 | `0` | Outline level, `0` at the left margin. |
| `tags` | mapping column ID → text | `{}` | One free-text value per declared column; a missing or empty value shows an empty cell. |

Rules, applied to the rows in written order:

1. A row that cannot be used is left out and reported (see [Problems](#problems)): no or
   several of `req`/`title`/`note`, empty text, a `req` that no record has
   (`REGISTER_UNKNOWN_ID`), a record already shown by an earlier row (`DUPLICATE_ENTRY`: the
   first row is kept).
2. **Indent:** the first row kept has indent `0`; each next row kept has at most the indent of
   the row kept before it plus one. A deeper indent is reported and clamped to that maximum,
   and the clamped value counts for the rows after it. Rows left out do not take part.
3. **Unarranged records:** every record that no row names is shown after the last row,
   unindented, without tags, in `requirements.yaml` order. Nothing marks or counts them. Every
   record therefore appears in the register exactly once; a folder without `register.yaml` shows
   all records this way.
4. A row's **index** is its 0-based position in the `rows` list as written, counting the rows
   left out (indexes of the rows shown may skip numbers). Unarranged records have no index. An
   edit addresses a row by `{index, fingerprint}`.
5. Tags are free text: a number or `true` is shown as written; `null` is an empty value. A tag
   for an undeclared column is reported and left out.

### Fingerprints

A fingerprint is a short hash of the exact text of one item, so an edit never overwrites an item
someone else has just changed (D51, D52). The loader, the snapshot and the edit layer all use
`project_planner.planfiles.fingerprint`.

- **Lines.** A file is cut into lines at `\r\n`, `\r`, `\n` and the other YAML line breaks
  (`U+0085`, `U+2028`, `U+2029`), where the YAML parser counts lines. Line endings are not part
  of the lines.
- **An item's lines.** A record: its list entry, as above (the `-` line to its last line of
  content; when the `-` stands alone on a line, that line). A register row: its one line.
- **Plan items** (the toolkit's changes, M01). A WBS item, sprint series, track or backlog item:
  its list entry (or, for the item of a `wbs/` file, the whole file), **without** the lines of
  the entries of its `items` (for a series, of its `tracks`), so that a change to a child does
  not change its parent's fingerprint. A person: its entry in `people`. The project: the
  `project` block of `plan.yaml` (its key line and the lines indented under it); the calendar
  likewise.
- **Fingerprint.** The item's lines, each followed by `\n` (so the text ends with `\n`, also
  for the last line of a file without a final line break), encoded as UTF-8 and hashed with
  SHA-1; the fingerprint is the first **12** hex characters, lower case. For the row
  `  - {req: COM-001, indent: 1}` it is the SHA-1 of `"  - {req: COM-001, indent: 1}\n"`.
- So a file saved with CRLF gives the same fingerprints as with LF. Every other character
  counts: indentation, spaces, quotes and comments inside the item.

| Function | Signature |
|---|---|
| fingerprint of a text | `fingerprint(lines_text: str) -> str` (normalises line endings, adds a missing final `\n`) |
| lines of a file | `split_lines(text: str) -> list[str]` |
| first line of an entry | `entry_start(lines, value_line: int) -> int` |
| lines of entries | `entry_span(lines, first: int, stop: int) -> tuple[int, int]`, `entry_spans(lines, starts, end) -> list[tuple[int, int]]` |
| fingerprint of lines | `fingerprint_lines(lines, span) -> str` |

### New IDs

A record added in the viewer or with `planner edit` gets its ID by this rule
(`project_planner.planfiles.ids.new_record_id(kind, above, used_ids) -> str`):

1. **Prefix:** the ID of the nearest record **of the same kind** above the insertion point, in
   display order (titles and notes do not count), without its trailing number: `TEC-` from
   `TEC-013`, `L1-ELEC-` from `L1-ELEC-002`. Records whose ID does not end in a number are
   passed over. With no such record above: `REQ-` for a requirement, `ASM-` for an assumption,
   `SOW-` for a statement-of-work item, `STD-` for a requirement of a standard.
2. **Number:** one more than the highest number ever used with exactly that prefix, counting
   every ID of the plan folder and `retired_ids` (an ID counts when it is the prefix followed by
   digits only; prefixes are case-sensitive). `1` when the prefix has never been used.
3. **Width:** the number is padded with zeros to the width of the highest number used with that
   prefix as written (`TEC-032` → `TEC-033`, `R9` → `R10`); 3 digits when the prefix has never
   been used (`REQ-001`). A number that outgrows its width gets longer (`TEC-999` → `TEC-1000`).

Deleting a record moves its ID to `retired_ids`, so it is never given again: with `PRJ-010`
deleted, the next `PRJ-` ID is still `PRJ-011`.

**Plan items** added through the toolkit (D52, M01) get their IDs by the same rule, applied per
kind:

| Kind | Above means | Prefix with none above |
|---|---|---|
| WBS task, group, milestone | items of the same kind before the insertion point in WBS order ([§11](#11-order)) | `T-`, `G-`, `M-` |
| Sprint series | series before it in `sprint_series` order | `S-` |
| Backlog epic, feature, sub-feature | items of the same level before it in backlog order | `E-`, `F-`, `SF-` |

- Items whose ID does not end in a number are passed over, as for records: in a plan written as
  `T-DEMO`, `T-REWIRE`, the first new task is `T-001`.
- "Every ID of the plan folder" counts both retired lists: `retired_ids` of `register.yaml`
  (records) and of `plan.yaml` (plan items).
- A **track** gets the first capital letter `A`…`Z` that is not an ID in the folder and that no
  ID of the form letter-and-digits uses (its sprints would be `B1`, `B2`…); after `Z`, the rule
  above with prefix `TR`.
- A **person** keeps the rule of the Resources view: `P-` and the first word of the name in
  capitals (`P-MARIE`), made unique (`P-MARIE-2`) against every ID and both retired lists.

Deleting a WBS item, sprint series, track, backlog item or person through the toolkit moves its
ID (and those of the items deleted with it) to `retired_ids` in `plan.yaml`, a list of IDs at the
top level, written on one line (`retired_ids: [T-TILES, G-IT]`). An entry that is not an ID is
reported (`BAD_VALUE`) and left out.

### Standard files

A standard file holds one industry standard (#363), to import into a plan (*View › Industry
standards › Import standard…*) or saved from one (*Save standard…*). It is a YAML file, named
after the standard: its name without the extension is the standard's name
(`Provincial regulation.yaml`).

| Key | Type | Required | Meaning |
|---|---|---|---|
| `requirements` | list of records | yes, not empty | The standard's requirements, written as the records of `requirements.yaml` (`statement` required; `id` is how its rows name it; `level`, `requirement_type` and any other field as text). `kind` and `provenance` are not read. |
| `columns` | list of `{id, name}` | no | The tag columns its rows use. |
| `rows` | list of rows | no | Its outline, as `rows` of `register.yaml`: titles, notes and rows naming the file's records, with `indent` and `tags`. Rows that cannot be used are left out; records no row names come last, at the first level. |

**Import.** The file is added as one change, all of it or nothing:

- a title naming the standard is added at the end of `std_rows`; a name already used gets
  ` (2)`, ` (3)`…;
- the file's rows follow it, one level deeper; every record gets a new `STD-` ID
  ([New IDs](#new-ids)) and `provenance: {kind: source, ref: <standard name>}`; the file's IDs
  are not kept;
- the tag columns are added to `std_columns` when no column has that name (matched by name), and
  the column `Standard` likewise; every row of the standard but its title is tagged with the
  standard's name in it.

Importing the same file twice adds a second copy, with new IDs. A file without the
`requirements` list or with no record, with a record without `statement`, or that is not YAML, is
refused.

**Save.** The rows tagged with the standard's name in `Standard` are written in order, moved left
so that the first is at the first level, with the columns they use (not `Standard`) and their
records as they are in `requirements.yaml`. The plan's title of the standard is not written.

### New WBS files

A top-level WBS item added (or moved to the top level) goes into `plan.yaml`'s `wbs` list when
the item it follows, or, put first, the item it precedes, is written there. Otherwise it gets a
file of its own, `wbs/<number>-<name>.yaml`:

- `<name>` is the item's name in lower case, every run of characters other than `a`–`z` and
  `0`–`9` replaced by `-`, at most 40 characters (the ID in lower case when nothing is left).
- `<number>` makes the file name sort (files are read by name) directly after the file of the
  item it follows and before the next file: halfway between the two files' leading numbers
  when a whole number lies between them (`10-…`, `20-…` → `15-…`), else the number of the file
  it follows with `5` appended (`10-…`, `11-…` → `105-…`); after the last file, its number plus
  10 (`30-…` → `40-…`); before the first file, half its number; with no file yet, `10`. The
  number is padded with zeros to the width of its neighbours' numbers (`05-…` before `10-…`).
- A child goes into the file of its parent. A move across files moves the item's lines (with
  everything under it) and changes nothing else in either file; a `wbs/` file whose item moves
  under a group, or is deleted, is removed.

### Old layout (format 0.1)

Before format 0.2, requirements were ReqViewer level files `requirements/L0.md`, `L1.md`… with
fenced `req` and `asm` blocks of `Field: value` lines (with a `Type` field and a parent field
naming parent IDs), and tasks listed the requirements they implement in a `requirements` list.
Such a folder still opens (D35):

- The level files are read after `requirements.yaml` (if both exist, IDs stay unique across
  them). Each block is a record: `req` → `requirement`, `asm` → `assumption`; `ID` → `id`;
  `Statement` (or `Assumption`) → `statement`; `Level`, else the file's level (`L1.md` → `L1`)
  → `level`; `Type` → `requirement_type`; `Rationale` → `rationale`; `Status` → `status`;
  `Confirmed by` → `{kind: confirmed, by, ref: <Source>}`, else `Proposed by` →
  `{kind: proposed, by}`, else `Source` → `{kind: source, ref}`; every other field is kept
  under its name in lower case with spaces as `_` (`Affects` → `affects`). Section markers and
  `###` headings are not records.
- The parent field (or a `parents` key) and a task's or milestone's `requirements` list (with
  its `provenance.requirements`) are ignored and reported once each (`LINK_NOT_USED`); a parent
  field holding `—` is no link and is not reported.
- Records of level files are not in the register file: they are shown as unarranged records,
  and the register cannot be edited until the plan is migrated.
- `planner migrate <folder>` writes `requirements.yaml` with the records in reading order (the
  mapping above), writes `register.yaml` with one unindented `{req: ID}` row per record in that
  order, deletes the level files, removes the task `requirements` and sets `format: "0.2"`.
  Every ID is kept.

### Problems

Problems of the requirements and the register (see [§12](#12-entries-that-cannot-be-used) for
the general rule). Errors unless marked as warnings.

| Situation | Code | What is done instead |
|---|---|---|
| `format` is an older supported version (`"0.1"`) | `FORMAT_OLDER` (warning) | Read as written, old layout included |
| Records read from `requirements/L*.md` (once per file) | `REQ_LEGACY_LEVEL_FILES` (warning) | Records used as written; register not editable until `planner migrate` |
| A record uses `type` (or a level file's `Type`) | `REQ_TYPE_RENAMED` (warning) | Read as `requirement_type`; if both are written, `requirement_type` is used |
| A parent field or `parents` on a record; a `requirements` list on a task or milestone | `LINK_NOT_USED` (warning) | Ignored (left out), once per entry |
| Record without `id` | `MISSING_KEY` | Record left out |
| Record without `statement` | `MISSING_KEY` | Record kept with an empty statement |
| Record ID used before (another record or any plan item) | `DUPLICATE_ID` | The later record left out |
| `kind` not `requirement`, `assumption`, `sow` or `standard` | `BAD_VALUE` | `requirement` used |
| Row without exactly one of `req`, `title`, `note`, or with empty text | `BAD_VALUE` | Row left out |
| Row names an ID that no record has | `REGISTER_UNKNOWN_ID` | Row left out |
| A row of one outline (`rows`, `sow_rows`, `std_rows`) names a record of another (a SOW item in `rows`, a requirement in `std_rows`…) | `REGISTER_UNKNOWN_ID` | Row left out (the message says which outline the record belongs to) |
| Record named by two rows | `DUPLICATE_ENTRY` | The later row left out |
| `indent` not a whole number ≥ 0 | `BAD_VALUE` | `0` used |
| `indent` deeper than the row above plus one (or than `0` for the first row) | `OUT_OF_RANGE` | That maximum used |
| Tag for a column not declared | `UNKNOWN_REF` | That tag left out |
| Tag value that is a list or mapping | `BAD_VALUE` | That tag left out |
| Column without `id` or `name`, or with an `id` used before | `MISSING_KEY` / `DUPLICATE_ENTRY` | Column left out |
| `retired_ids` entry that is not an ID | `BAD_VALUE` | Entry left out |
| Unknown key in `register.yaml` or in a row or column | `UNKNOWN_KEY` (warning) | Key ignored |

The JSON Schema (`requirementsFile`, `registerFile`) checks the shape of both files; what it
cannot express (unique record IDs, indent steps, declared tag columns, row IDs that exist) is
checked by `project_planner.planfiles.schema.rule_errors(kind, data, known_ids=…)`, with the
same JSON paths (`rows/7/indent`).

## 11. Order

The WBS shows items in this order; the displayed WBS number (`1.2.3`) follows it and may change,
IDs never do.

1. Top level: the items of `plan.yaml` `wbs:` in written order, then each `wbs/*.yaml` file in
   file-name order, then sprint series without `parent` in `sprint_series` order.
2. Inside a group: its `items` in written order, then the sprint series whose `parent` is that
   group, in `sprint_series` order.
3. Inside a sprint series: its tracks in written order.

Backlog order is file order, depth first. Requirement records are shown in the order of
`requirements.yaml`, arranged by the rows of `register.yaml` ([§10](#the-register-registeryaml));
records of old level files (`L0.md`, `L1.md`… natural order) come after them.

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
| `format` an older supported version (`"0.1"`) | `FORMAT_OLDER` (warning) | Read as written; `planner migrate` converts it ([§10](#old-layout-format-01)) |
| Requirement records and the register | | See the problems table in [§10](#problems) |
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

Everything else (provenance, structure tags, needs, deliverables, series,
tracks, placements, backlog, requirement records, file and line of every item, defaults used,
problems) is in the `LoadedPlan` fields of the same names.
