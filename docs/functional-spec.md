# AI-first Project Planning Toolkit — Functional Specification

Version: 2.0 draft  
Date: 2026-12-03  
Status: Problem discovery closed on 2026-12-03; UI first cut agreed the same day. Decisions D16–D38 are in [`decisions.md`](decisions.md). Amended 2026-12-05 for the requirements register and viewer edits (D44–D46, F-08). Amended 2026-12-12 for talking to the plan through an AI assistant (D55–D65, F-09). This document describes intended functionality only; it does not choose technologies (see the *Parked for later* list in `decisions.md`).

Supersedes: [`Project_Planner_Functional_Specification.md`](../Project_Planner_Functional_Specification.md) v1.4 (desktop Tkinter / SQLite). Where the two conflict, this document applies (D20). The v1.4 calculation rules are carried over in Section 7 (D22).

Origin: expands [`ai_first_requirements.md`](ai_first_requirements.md) (2026-12-03). Its requirement IDs (REQ-001 to REQ-027) are kept here; passages changed by a decision say so.

---

## 1. Purpose

A domain-agnostic, AI-first project planning toolkit. AI agents turn a project definition (a conversation, a brief, an RFP) into structured planning files: features, requirements, a work breakdown structure (WBS), estimates, staffing, dependencies, deliverables and milestones. The human owner reviews and adjusts the same files. The toolkit validates the files, calculates the schedule, loading and cost from them, and shows the result in a local browser viewer.

The toolkit has four parts:

1. **A planning file format.** Human-readable, documented, versioned. The files are the single source of truth (D23).
2. **The calculation engine.** The existing Python engine: validation, scheduling, loading and cost (D22).
3. **A local viewer.** A web page run on the owner's PC, reading the files in the current folder (D18, D19).
4. **Planning skills.** Instructions that teach any AI agent to produce good planning files (D24).

The toolkit works regardless of who authored the files: an AI agent, the owner, or another program (REQ-003).

*Amended (D55, D56, D62):* the main way to use the toolkit is talking to an AI assistant from any chat app. The toolkit offers the assistant operations to read and change every part of the plan, and the assistant changes the plan only through them. People look at the plan in the viewer, make small edits there, and talk to the assistant; they are not expected to read or edit the files, which remain the only store of the plan.

## 2. Users and roles

| Role | Who | Does | Does not |
|---|---|---|---|
| Owner | One person (the user) | Gives project definitions to agents; reviews, edits and accepts plans; reads the viewer; decides what is merged | — |
| AI agent | Claude and other AI agents, possibly several in parallel | Reads and writes planning files following the format and the planning skills. *Amended (D55, D56): an AI assistant the user talks to in any chat app; reads the plan, answers questions and changes the plan through the toolkit's operations* | Present a proposed value as a fact (REQ-005); invent missing data (REQ-016); mark a value confirmed unless the user says so (D59) |
| Other programs | Scripts, converters | Read and write planning files | — |

A human team may use the toolkit later; multi-user features are outside this version (D16). *Confirmed by D58: one user for now; later whoever works on a project, invited by the owner.*

## 3. Operating situation

- Everything runs locally on the owner's PC: files, engine and viewer (D18). Tablet, phone and remote access are deferred.
- A project lives in a folder under Git. The checked-out branch is the current state of the project; the viewer shows whatever is in the folder (D19).
- Agents typically work on a branch. The owner reviews their work by checking out the branch and looking at it in the viewer and as a Git diff, then merges or discards it. Concurrent edits by several agents are resolved through Git, not by the toolkit.
- Files may be edited at any time by any author. Derived results are recomputed automatically when the files change (D23).
- *Amended (D60):* for now plans are plain local files and the toolkit does not use Git for them; the two points above about branches and Git review are suspended. Version control, undo and "what if" are future upgrades (D60, D63).
- *Amended (D55):* for now the owner starts the AI assistant from a shell in the project folder; later any chat app, with the files in the cloud.

## 4. Concepts and terminology

Two different things are called "requirements":
- **Toolkit requirements** (`REQ-nnn` in this document) describe what the toolkit must do.
- **Project requirements** are items inside a planning file, describing what a planned project must deliver. The toolkit stores and traces them; it does not judge them.

Terms used for the contents of planning files:

| Term | Meaning |
|---|---|
| Project definition | The source material: brief, RFP, conversation notes. Narrative; may be kept as Markdown alongside the planning files. |
| Feature | A group of user-facing project requirements. |
| Project requirement | A uniquely identified, verifiable statement of what the project must deliver. |
| WBS node | A group (summary), task or milestone in a hierarchy (Section 7.1). |
| Task | An atomic schedulable work item. |
| Deliverable | An output produced by one or more tasks. |
| Milestone | A zero-duration event. |
| Sprint series | A WBS element made of periodic, fixed-length sprints on one or more parallel tracks (D31, D32). |
| Track | A team running its own sequence of sprints within a sprint series. |
| Backlog item | An epic, feature or sub-feature of technical work; the smallest items carry an estimate and are placed in sprints. Not a WBS line (D31). |
| Staffing need | An estimated requirement for a role and a count (for example "2 backend developers"), before named people are chosen. |
| Assignment | A named person allocated to a task at a percentage (Section 7.3). |
| Provenance | Whether a value is **source-derived** (with a reference to where in the project definition it comes from) or **proposed** (an estimate or assumption made by an author), and who authored it. *Amended (D59): a value the user states in the conversation is recorded as the user's; a value the AI works out is proposed; the user may accept proposed values in the conversation, which makes them confirmed.* |

Every item has a stable ID. IDs do not change when names, positions or files change (REQ-002, REQ-025).

## 5. Main scenarios

### 5.1 From definition to plan (main story)

1. The owner gives an agent a project definition.
2. Using the planning skills, the agent writes features and project requirements, each with provenance. On a branch.
3. The same or another agent derives a WBS that covers the requirements, adds dependencies, staffing needs and estimates, all marked *proposed* unless the source states them.
4. The owner opens the viewer on that branch. It shows the WBS and the Gantt, flags tasks missing estimates or staffing, flags overloads, and shows the project completion date as incomplete while inputs are missing.
5. The owner corrects two estimates directly in the files, or asks an agent to. The viewer updates.
6. The owner merges the branch. That plan is now the current state.

### 5.2 Edge cases

| Situation | Expected behaviour |
|---|---|
| A file does not follow the format | The entry is left out or defaulted and everything else is still shown; the viewer says which items were not used and why; validation reports every problem with file, item and field. *Amended: see D35.* |
| A task has no estimate, or an effort task has no assignment | The task is flagged with the missing input; the project result is marked incomplete; nothing is invented (REQ-008, REQ-016). |
| A dependency points to a missing ID, to itself, or forms a cycle | Explicit validation error identifying every node involved (Section 7.4). |
| A requirement has no task, or a task traces to no requirement | Listed as a missing traceability link (REQ-027). *Amended: not a gap and not shown anywhere; requirements are objectives and by default have no tasks. Links between requirements and work come with the traceability redesign (D48).* |
| The register outline refers to a requirement ID that no longer exists | The row is left out and reported as an item not used; the rest of the register is shown (D35). *Proposed default.* |
| A file is changed by an agent while the owner edits the register in the viewer | The viewer applies its change to the file as it is now; it never overwrites another author's change. *Proposed default.* |
| Two agents change the same item on different branches | Resolved by Git when merging; the toolkit reads whatever results. |
| The owner switches branch | The viewer shows the newly checked-out files and recomputes. |
| A person is over-allocated | Loading above 100% is shown and flagged; nothing is levelled automatically (D25). |

### 5.3 Organizing the requirements register *(added, D45)*

1. An agent extracts 120 requirements from an RFP into the requirement files. The owner opens the Requirements view: all 120 appear flat, unindented, in file order.
2. The owner adds the titles "Commercial", "Project" and "Technical", selects the fifteen commercial requirements and indents them under "Commercial", and so on. Each change is saved to the outline file at once; the Git diff shows small changes to that file only.
3. The owner adds a column "Origin" and tags rows "RFT" or "Design", directly in the view or by asking an agent.
4. Later an agent adds five requirements. They appear at the bottom, unindented, until the owner moves them.

### 5.4 Building a plan by talking to the assistant *(added, D55–D65)*

1. The owner opens the viewer on a plan and, in a chat app, tells the assistant: "Here's the brief for the office move. Build me a first WBS."
2. The assistant reads the brief and creates phases and tasks. Durations stated in the brief are recorded as source; those it works out are proposed. The WBS fills in in the viewer as each change is saved, and proposed values stand out.
3. The owner asks "why does it end in June?". The assistant reads the calculated plan and explains what drives the end date.
4. The owner says "permits take 3 weeks, not 6". The value is recorded as the owner's and the end date moves.
5. The owner says "the other estimates look fine, keep them"; they become confirmed.
6. The owner says "delete the IT phase". The assistant says two tasks depend on it and asks before deleting.
7. The owner says "tag the safety requirements 'Regulatory' and put them under a title 'Safety'". The register changes accordingly.

## 6. Toolkit requirements

### F-01 — AI-first authoring

- REQ-001: Accept documented, human-readable project definition files. *(Format: YAML is the working assumption; the schema is defined as work progresses, D28.)* *Amended (D62): people are not expected to read or edit the files; being human-readable is no longer a requirement in itself.*
- REQ-002: Validate schema and stable IDs without requiring a graphical editor.
- REQ-003: Load files authored by AI agents, humans or other programs.
- REQ-004: Support AI-assisted extraction of requirements, WBS and assumptions from conversations, briefs and RFPs. External AI agents writing compliant files is the mechanism in this version (D17); an AI built into the toolkit is deferred. *Amended (D55, D56): the assistant stays outside the toolkit but works through the toolkit's operations (F-09), not by writing the files.*
- REQ-005: Distinguish proposed estimates and assumptions from source-derived facts, recording provenance for each value.
- REQ-006: Support direct manual editing and Git version control. The checked-out branch is the current state (D19). *Amended (D60, D62): version control is a future upgrade; manual editing of the files stays possible but is not a goal.*
- REQ-028: The files are the only source of truth. No other store may hold planning data that the files do not (D23). *Added.*

### F-02 — Progressive WBS definition

- REQ-007: Define a hierarchical WBS before estimation or staffing.
- REQ-008: Accept incomplete tasks and identify missing calculation inputs.
- REQ-009: Support multiple WBS structures or top-level groupings, including technical, contractual and management work.
- REQ-010: Atomic tasks support objectives, descriptions, estimates, dependencies, resources, deliverables and milestones.
- REQ-011: Support effort-based and duration-based sizing, preserving entered units (Section 7.2).
- REQ-012: Support FS, SS, FF and SF dependencies with signed lead/lag (Section 7.4).

### F-03 — Resources, scheduling and costs

- REQ-013: Support named people, rates, the shared calendar and fractional parallel allocations.
- REQ-014: Distinguish estimated staffing needs (roles and counts) from named assignments.
- REQ-015: Reuse the existing Python engine to calculate task dates, project completion, loading, overloads and labour costs (D22).
- REQ-016: Flag incomplete inputs and results rather than invent missing data.
- REQ-017: Provide dependency-only scheduling. *Amended by D25: resource leveling is outside this version; overloads are shown, not resolved.*
- REQ-029: Recompute derived results automatically when the files change, and indicate while a recomputation is pending (D23). *Added; replaces v1.4 explicit Calculate (D6).*

### F-04 — Visualization-first local viewer

- REQ-018: Provide hierarchical WBS and Gantt views in the first milestone.
- REQ-019: Synchronize task selection across visible views.
- REQ-020: Allow single-view focus and simultaneous configurable panes or pages.
- REQ-021: Provide resource allocation, loading and overload charts.
- REQ-022: Provide cost, task detail and requirements traceability views in subsequent releases.
- REQ-023: Refresh views when the files change, including on branch switch; identify pending or stale calculations.
- REQ-024: Editing is done mainly in the files, by hand or through an AI agent. The viewer may make small edits where one or two clicks are easier than a conversation, first in the requirements register (F-08); each such edit is written to the one file it concerns. *Amended: see D44 (supersedes D30).*
- REQ-030: The viewer runs locally on the owner's PC in a web browser, reading the folder it is started on (D18). *Added.*
- REQ-031: The viewer shows which branch and folder it is displaying, and which items could not be used. *Added.*
- REQ-035: The screens, navigation and controls follow the agreed UI first cut ([`ui/ui-proposal.md`](ui/ui-proposal.md), D29). *Added.*

### F-05 — Traceability and deliverables

- REQ-025: Link features, project requirements and tasks using stable IDs. *Amended: the links are kept in a separate traceability file, many to many by ID; neither requirements nor tasks hold links (D49).*
- REQ-026: Support task deliverables and milestone links.
- REQ-027: Display traceability and identify missing links, in a Requirements tree view (needs → requirements → WBS tasks), not in the WBS or Gantt. Requirements use the ReqViewer Markdown format. *Amended: see D36.* *Amended: all requirements in one file, the level being a field (D50).* *Amended: the Requirements view becomes the requirements register (F-08, D45); how traceability is shown and recorded is being redesigned by the owner and is outside the register work. Requirements are objectives with no tasks by default: no tasks are shown under them and no "no task" flag or count appears anywhere (D48).*

### F-08 — Requirements register *(added, D44–D46)*

- REQ-042: Show project requirements as a register: an outline whose rows are requirements, titles or free-text entries.
- REQ-043: Let the owner arrange the outline by hand: add, rename and delete titles and free-text rows, move rows, and indent or outdent one or several selected rows, in the viewer, through an agent or in the files. Indentation is layout only and never changes a requirement's links (D45).
- REQ-044: Keep the outline apart from the requirement records, which it refers to by ID. A requirement not yet in the outline is shown at the bottom, unindented, in file order, until it is moved.
- REQ-045: Let the owner declare any number of register columns and give each row (requirement, title or text) a free-text tag value per column, in the viewer, through an agent or in the files. Tags are shown only; filtering and sorting by tag come later.
- REQ-047: Let the owner write a new requirement and change an existing one directly in the register, besides having an agent do it; such small edits are a convenience, the toolkit stays AI-first (D47).
- REQ-048: A requirement appears at most once in the outline; grouping it in several ways is done with tag columns (D45).
- REQ-046: Name a requirement's own type plainly as its requirement type, distinct from the kind of a register row (requirement, title, text) (D46).

### F-09 — Talking to the plan *(added, D55–D65)*

- REQ-049: Offer AI assistants, in any chat app, operations to read and change every kind of plan data: the WBS (groups, tasks, milestones), sizing and estimates, dependencies, people and staffing needs on tasks, people and rates, sprints, the requirements register, the working calendar and the plan settings (D55, D56).
- REQ-050: Let the assistant read what the toolkit calculates (dates and what drives them, costs, loading, overloads, gaps, problems), so it can answer questions about the plan and see the effect of its changes (D57).
- REQ-051: Check every change before saving it, as viewer edits are checked; refuse an invalid change with a reason the assistant can pass on; never overwrite a change made meanwhile by someone else to the same item (D65).
- REQ-052: Record who each value comes from: what the user states is the user's, what the assistant works out is proposed, what comes from a document is source; the assistant marks values confirmed only when the user says so (D59).
- REQ-053: Save a change straight away; the viewer shows it without any action, and proposed values stand out (D59, D61).
- REQ-054: Before a change that removes or breaks something, tell the assistant what depends on it, so it can ask the user first (D65).
- REQ-055: Let the assistant create a new plan, list plans and open one (D65).
- REQ-056: Keep the rules of the plan (permanent IDs, units, provenance, nothing invented, gaps left as gaps) in the operations, so the assistant does not need to know the file format (D65).
- Order of delivery (D64): first the WBS, the requirements register and answering questions; then people, rates and sprints; last the working calendar and plan settings.

### F-07 — Sprint planning *(added, D31–D34)*

- REQ-036: Record a technical backlog of epics, features and sub-features; the smallest items carry an estimate in person-days or hours, with provenance.
- REQ-037: Define sprint series in the WBS: sprint length, start or predecessors, and parallel tracks, each with its team.
- REQ-038: Calculate each sprint's capacity from the track's people, allocation and calendar, optionally less a focus factor.
- REQ-039: Place backlog items in sprints in the files; show each sprint's load against capacity and flag overloaded sprints and unestimated items.
- REQ-040: Forecast unplaced items into following sprints in backlog order; derive the number of sprints needed and the end of each series; let other WBS items depend on that end.
- REQ-041: Show sprint series in the WBS and Gantt with one row per track and one bar per sprint; show the backlog and sprints on a read-only sprint board.

### F-06 — Planning skills *(added; deferred by D24)*

*Deferred 2026-12-03 (D24): kept as the intended direction, not in the current backlog or milestones.*

- REQ-032: Provide planning skills that guide an AI agent from a project definition to compliant planning files. Initial set: extract features and requirements; derive and order the WBS; shape the approach or architecture to fit the work; estimate; build staffing and schedule inputs.
- REQ-033: Skills produce files that validate, record provenance for every value (REQ-005), and leave missing inputs flagged rather than invented (REQ-016).
- REQ-034: Skills work alongside the existing software-product skills (discovery, backlog, test objectives, architecture, implementation plan) when the planned project is a technical product.

### Proposed milestones

1. M1: First version of the file format and validation; engine adapter; automatic recomputation; read-only viewer with synchronized WBS and Gantt. *Amended: planning skills removed, see D24.*
2. M2: Resource loading and overload views, team loading; staffing needs distinct from assignments; sprint planning (F-07).
3. M3: Costs, task details, deliverables and traceability views.
4. Later: planning skills (D24); resource leveling with a before/after review workflow (D25); progress tracking and Kanban (D26); broader browser editing with validated write-back (small register edits come first, D44); undo in the viewer (D47); filtering and sorting the register by tag (D45); an AI built into the toolkit; tablet and remote access (D18); additional resource types; a human team. *Amended (D64): talking to the plan (F-09) comes in the order of D64; version control, undo and "what if" come after it (D60, D63); files in the cloud and invited users later (D55, D58).*

## 7. Calculation rules

Carried over from v1.4 (D22). The rules are unchanged; only references to the desktop interface, SQLite and explicit recalculation are amended.

### 7.1 Work breakdown structure

| Type | Meaning | Scheduling behaviour |
|---|---|---|
| Group / summary | Organizes child groups, tasks and milestones | Dates derived from scheduled descendants |
| Task | Work with a defined duration or effort | Scheduled using calendar and dependencies |
| Milestone | A zero-duration project event | Has one scheduled instant and consumes no resource capacity |

The WBS supports nested groups. Each node has a stable unique ID, a name, a node type, a parent reference and a sibling order. IDs remain stable when names or positions change; the displayed WBS number may change. *Amended (D23): nodes are added, moved and deleted by editing the files, not through an interface.*

There is no imposed task-count limit. Large WBS views shall not require every row to be rendered at once. Performance targets, measured on representative projects of 1,000, 10,000 and 50,000 tasks: scheduling a 10,000-task project in under 2 seconds; results for 1,000 and 50,000 tasks measured and reported.

Group start is the earliest scheduled start of its descendants; group finish is their latest scheduled finish. Group span is not the sum of child durations. Group effort aggregates leaf task effort without counting nested summaries twice. Dependencies attach to tasks and milestones only, not to groups; a dependency on a group is a validation error identifying the group (D5).

### 7.2 Task sizing

Each task has a name, stable ID, WBS parent, sizing mode, sizing value and unit, zero or more assignments, and zero or more dependencies. Calculated fields include start, finish, working duration, total effort, and validation or overload status.

**Time units.** Duration, effort and dependency offsets are entered as a value with a unit of hours or days; days convert using the calendar's working hours per day. Entered values and units are preserved and never changed by calculation. Effort in days means person-days. Calculated outputs (durations, effort, assignment work, offsets, project working span) are reported in working days, fractional days allowed. Elapsed calendar span is reported in calendar days and labelled distinctly.

**Duration-based tasks.** The duration is defined; assignments do not change it. `total_effort_hours = D × sum(assignment_fractions)`. An unassigned duration task can be scheduled and contributes no loading.

**Effort-based tasks.** Total person-hours are defined. `working_duration_hours = total_effort_hours / sum(assignment_fractions)`. Example: 40 person-hours, one person at 80% and another at 20%, eight-hour days: five working days; contributions 32 and 8 person-hours. An effort task without positive assigned capacity is unschedulable, with an explanation; the engine does not invent assignments or assume one full-time person.

### 7.3 Assignments, rates and cost

A task may have several assigned people, each with their own constant percentage. All assignments are active over the same task interval during working time. The engine does not redistribute effort, alter percentages or assume interchangeable people. One person appears at most once per task. An individual percentage is greater than 0% and no greater than a configurable maximum (default 100%); total loading across tasks may exceed 100% and stays visible (D4).

Each resource has an hourly rate. `assignment_hours = task_working_duration_hours × assignment_fraction`; `assignment_cost = assignment_hours × hourly_rate`; `task_cost = sum(assignment_cost)`. Contributions are calculated individually before summing; hours are never split equally or rates averaged. Group cost sums descendant leaf tasks once; project cost sums all leaf tasks; milestones cost nothing. Nonworking days and lag incur no cost. Overlapping assignments each contribute their own hours and cost.

Missing rates are flagged and an incomplete estimate is never presented as a complete total. An explicit zero rate is valid. One currency per project (default USD), no conversion, nonnegative rates, exact decimal arithmetic, display and export rounded to 2 decimals half-to-even, totals from unrounded contributions (D9). Work and rates can be reported in person-hours, person-days (default) or person-years; the unit changes presentation only (D10).

### 7.4 Dependencies

A task or milestone may have several predecessors and successors. Each dependency references stable endpoint IDs, one relationship type and a signed working-time offset.

| Relationship | Zero-offset constraint |
|---|---|
| Finish-to-start (FS) | Successor start is no earlier than predecessor finish |
| Start-to-start (SS) | Successor start is no earlier than predecessor start |
| Finish-to-finish (FF) | Successor finish is no earlier than predecessor finish |
| Start-to-finish (SF) | Successor finish is no earlier than predecessor start |

Positive offsets postpone the successor boundary; negative offsets allow it earlier. Offsets use the shared calendar. All incoming constraints are satisfied together; no constraint is treated as an equality, and negative lag never moves a task before the project start. Invalid endpoints, self-dependencies and cycles are explicit errors identifying every node involved; all cycles are rejected.

### 7.5 Shared calendar

One calendar applies to every resource and task. It is project data, defined in the planning files. *Amended (D23): previously set through a calendar initialisation function.*

| Parameter | Default | Rule |
|---|---|---|
| Working hours per day | 8 | Greater than 0, at most 24 |
| Working days per year | 220 | Whole number, 1 to 366; used for person-year reporting |
| Working weekdays | Monday–Friday | At least one |
| Workday start time | 09:00 | Start plus hours per day does not pass midnight |
| Holidays | None | Unique dates |
| Date exceptions | None | Unique dates, each working or nonworking |

Omitted parameters take their defaults. All parameters are validated together; if any is invalid, the calendar is rejected and each invalid parameter is identified. Work and offsets count working time only; nonworking dates contribute no progress or capacity. A task may span a weekend or holiday without being split.

Working time is calculated at one-minute precision; effort-derived durations round up to the next working minute. Intervals run from start up to, not including, finish. Day values are exact and displayed to 2 decimals. A finish on a day boundary is displayed as the end of the last working period (for example "Monday 17:00"). If the project start falls on a nonworking day, scheduling begins at the next working boundary and this is reported (D7, D11).

### 7.6 Schedule calculation

The engine calculates a forward schedule from the project start, without restricting resource use to 100%. The result includes: start and finish for each task and milestone; derived group dates and effort; project completion (latest finish); project working span and elapsed calendar span; resource loading and overload intervals; assignment, task, group and project cost with completeness status; errors for items that cannot be scheduled.

A completion date is not reported as valid while required tasks remain unscheduled; a partial result is identified as incomplete. *Amended (D23): results are recomputed automatically when the files change; while a recomputation is pending, displayed results are marked as such.* Fixed dates, deadlines and backward scheduling are outside this version.

### 7.7 Resource loading

`loading_percent = sum(allocation_percent of the resource's active tasks)` at each working instant. Loading is never capped at 100% or averaged in a way that hides brief overloads (two overlapping tasks at 80% and 50% show 130%, flagged). The viewer shows each person's loading over time with a 100% reference line and the tasks contributing to an overload. Daily or weekly summaries distinguish average loading, peak loading and assigned work. Nonworking periods are not available capacity.

### 7.8 Resource leveling — deferred

Outside this version (D25). The engine's existing leveling and its rules (D1: whole tasks delayed in dependency order, no splitting, assignments preserved) are kept for later. Leveling will be an operation that takes the plan and writes changes to the plan; the workflow for reviewing before and after is still to be designed.

## 8. Acceptance scenarios

### 8.1 Calculation (carried over from v1.4)

| ID | Scenario | Expected behaviour |
|---|---|---|
| A01 | 40-hour effort task, allocations 80% and 20%, eight-hour days | Five working days; individual efforts 4 and 1 person-days |
| A02 | Five-day duration task; allocation changes from 50% to 100% | Duration stays five days; effort and loading change |
| A03 | Same person at 80% and 50% on overlapping tasks | 130% shown and flagged |
| A04 | Working duration crosses a holiday | No work or capacity on the holiday; finish moves accordingly |
| A05 | Each dependency type with positive and negative lag | Constraint honoured in working time |
| A06 | Task with several predecessors | All constraints honoured together |
| A13 | Effort task with no positive allocation | Task unschedulable; project result incomplete |
| A14 | Dependency cycle or dangling reference | Clear validation error; no valid schedule claimed |
| A16 | 40-hour effort task; Alice 80% at $100/h, Bob 20% at $50/h | $3,200 and $400; task $3,600 |
| A17 | Nested WBS with several costed tasks | Group and project costs sum leaf tasks once |
| A18 | A resource rate changes in the files | Costs recomputed; dates unchanged |
| A20 | Assigned resource has no rate | Missing rate identified; total marked incomplete |
| A21 | 16-hour duration task; Alice 75% at $100/h, Bob 25% at $60/h | 12 h/$1,200 and 4 h/$240; total $1,440 |
| A24 | Same task as 40 hours and as 5 days, eight-hour days | Identical results in days; entered values kept |
| A25 | Cost report unit switched | Work and rate shown in that unit; amounts and dates unchanged |
| A26 | Calendar with 7.5 hours per day and 250 days per year | A 5-day task lasts 37.5 working hours; person-years use 250 days |
| A27 | Calendar with an invalid parameter combination | Calendar rejected; each invalid parameter identified |

Retired: A07, A08, A19 (leveling, deferred by D25); A09–A12 (CSV replacement import, SQLite save/load, D20); A15 (explicit Calculate, replaced by B03); A22–A23 (desktop launch and job cancellation, D20).

### 8.2 Files, viewer and skills (new)

| ID | Scenario | Expected behaviour |
|---|---|---|
| B01 | Valid planning files written by an agent | Files validate; the viewer shows WBS and Gantt |
| B02 | Planning file with a schema error | Error names the file, item and field; no results presented as valid |
| B03 | A task estimate is edited in the files while the viewer is open | Results recompute without any explicit action; pending state visible meanwhile |
| B04 | The owner checks out another branch | The viewer shows that branch's plan and names the branch |
| B05 | Tasks without estimates or staffing | Each missing input flagged; completion date marked incomplete |
| B06 | A proposed estimate and a source-derived value | The viewer distinguishes them and shows the source reference |
| B07 | Task selected in the WBS | Same task highlighted in the Gantt and other visible views |
| B08 | Requirement with no task; task with no requirement | Both listed as missing traceability links. *Superseded by D48: neither is a gap or shown anywhere.* |
| B09 | Staffing need without named assignment | Shown as a need, distinct from assignments; not counted as a named person's loading |
| B11 | A sprint holds 26.5 pd for 24 pd capacity | Sprint flagged over capacity on the board and in the Gantt |
| B12 | 274 pd of backlog, capacities 24 and 16 pd per sprint | Sprints needed and series end shown; dependent phases move when the backlog grows |
| B13 | A dependency points to an unknown ID | Dependency left out, plan still shown, item listed as not used (D35) |
| B14 | The user asks the assistant to build a WBS from a brief (F-09) | Tasks appear in the viewer as they are saved; values from the brief are source, those worked out by the assistant are proposed and stand out |
| B15 | The user states an estimate in the conversation | The value is recorded as the user's, not proposed; dates and costs recompute |
| B16 | The user says "keep those estimates" | The proposed values named become confirmed; no other value changes |
| B17 | The user asks "why does the project end on this date?" | The assistant answers from the calculated plan (what drives the date) |
| B18 | The user asks to delete a phase other tasks depend on | The assistant is told what depends on it and asks the user before deleting |
| B19 | The assistant makes an invalid change (unknown ID, missing unit) | Nothing is saved; the reason is given to the assistant |
| B20 | The user edits a task in the viewer while the assistant changes the same task | Neither change silently overwrites the other; the later one is refused and says why |
| B10 | *(Deferred, D24)* An agent follows the planning skills from a project definition | Produced files validate, every value has provenance, missing inputs are flagged, not invented |

## 9. Outside this version

Planning skills (D24), resource leveling (D25), progress tracking, actual work and Kanban (D26), baselines, critical path display, browser editing, an AI built into the toolkit, tablet and phone viewing and remote hosting (D18), multi-user features and a human team (D16, D58), version control of plans, undo of AI changes and "what if" questions (D60, D63), files in the cloud (D55), per-resource calendars, task splitting, fixed dates, deadlines and backward scheduling, non-labour costs.
