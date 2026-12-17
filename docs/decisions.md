# Project Planner — Decision Record

D1–D15 record the decisions on the v1.4 specification (resolved 2026-10-01). D16 onwards record the AI-first pivot agreed in problem discovery on 2026-12-03; they apply to [`functional-spec.md`](functional-spec.md) v2.0, which supersedes v1.4. Decisions marked *Superseded* no longer apply.

Configuration constants and project settings reside in:
- **Application-level limits:** `engine/config.py`
- **Per-project parameters:** Calendar and project settings in `engine.model.Calendar` and `engine.model.Project`

## Summary

| ID | Decision | Status | Spec § | Setting(s) |
|----|----------|--------|--------|-----------|
| D1 | Leveling priority and tie-breaking | Confirmed, 2026-10-01 | 10 | None (behavioral rule) |
| D2 | CSV schema and omitted settings | Superseded by D20 | 12.3 | None (format specification) |
| D3 | Named project storage and Save As | Superseded by D20, D23 | 3.2 | None (behavioral rule) |
| D4 | Individual allocation range | Confirmed, 2026-10-01 | 5.4 | `MAX_ASSIGNMENT_PERCENT = 100` |
| D5 | Dependencies on summary groups | Confirmed, 2026-10-01 | 4.2 | None (behavioral rule) |
| D6 | Immediate vs. explicit recalculation | Superseded by D23 | 8 | None (behavioral rule) |
| D7 | Precision, boundaries, rounding, and time units | Confirmed, 2026-10-01 | 5.1, 6 | `DAYS_DISPLAY_DECIMALS = 2` |
| D8 | Performance targets and test sizes | Confirmed, 2026-10-01 | 4.1 | None (benchmark targets) |
| D9 | Currency and monetary rounding | Confirmed, 2026-10-01 | 5.5 | Project `currency = "USD"` (default) |
| D10 | Cost reporting unit | Confirmed, 2026-10-01 | 5.5 | Project `cost_report_unit = "person_days"` (default) |
| D11 | Calendar parameters: working hours and days per year | Confirmed, 2026-10-01 | 6 | Calendar: `hours_per_day = 8`, `working_days_per_year = 220`, `working_weekdays = Mon–Fri`, `workday_start = 09:00` |
| D16 | Users: owner plus AI agents | Confirmed, 2026-12-03 | 2 | — |
| D17 | AI agents work outside the toolkit | Confirmed, 2026-12-03 | 1, REQ-004 | — |
| D18 | Local viewer, PC only | Confirmed, 2026-12-03 | 3, REQ-030 | — |
| D19 | Checked-out branch is the current state | Confirmed, 2026-12-03 | 3, REQ-006 | — |
| D20 | v1.4 desktop/SQLite/CSV scope dropped | Confirmed, 2026-12-03 | All | — |
| D21 | Unrealised v1.4 backlog replaced | Confirmed, 2026-12-03 | 6 | — |
| D22 | Engine calculation rules carried over | Confirmed, 2026-12-03 | 7 | — |
| D23 | Files are the single source of truth; automatic recomputation | Confirmed, 2026-12-03 | 3, 7.6, REQ-028/029 | — |
| D24 | Planning skills are a deliverable | Deferred, 2026-12-03 | F-06 | — |
| D25 | Resource leveling deferred | Confirmed, 2026-12-03 | 7.8, REQ-017 | — |
| D26 | Progress tracking deferred | Confirmed, 2026-12-03 | 9 | — |
| D27 | No project-specific references in toolkit docs | Confirmed, 2026-12-03 | — | — |
| D28 | File schema defined as work progresses | Confirmed, 2026-12-03 | REQ-001 | — |
| D29 | Viewer screens agreed (UI first cut) | Confirmed, 2026-12-03 | F-04, docs/ui | — |
| D30 | All views read-only, sprint board included | Confirmed, 2026-12-03 | REQ-024 | — |
| D31 | Two levels of planning: WBS/Gantt and sprints | Confirmed, 2026-12-03 | F-07 | — |
| D32 | Sprint series, tracks and capacity | Default, 2026-12-03 | F-07 | — |
| D33 | Sprint filling: placements plus forecast | Default, 2026-12-03 | F-07 | — |
| D34 | Estimates in person-days | Default, 2026-12-03 | F-07 | — |
| D35 | Entries that cannot be used never block the view | Confirmed, 2026-12-03 | REQ-002, B02 | — |
| D36 | Requirements in ReqViewer format, shown as a tree | Default, 2026-12-03 | F-05 | — |
| D37 | Team loading in full-time equivalents | Default, 2026-12-03 | REQ-021 | — |
| D38 | Several structures as an optional column | Default, 2026-12-03 | REQ-009 | — |

---

## D1 — Leveling priority and tie-breaking

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §10.

**Decision:** Tasks shall be placed one at a time in dependency order. When several tasks are ready (all predecessors scheduled), priority goes to the earliest dependency-only start, then WBS display order, then node ID. Leveling shall produce a preview that the user may apply or discard. The user shall also be able to reset the schedule to the dependency-only (unleveled) state.

**Rationale:** Serial placement with deterministic tie-breaking ensures reproducible results. Preview-apply-discard-reset gives users full control over when to accept leveling changes. No optimality or minimum-project-duration guarantee is implied.

**Configuration:** None (behavioral rule).

---

## D2 — CSV schema and omitted settings

**Status:** *Superseded by D20 (2026-12-03): the CSV format is no longer the planning format.*

**Spec reference:** §12.3.

**Decision:** Import and export shall use a single record-type CSV format. The `PROJECT` and `CALENDAR` records are mandatory in the file. All other record types (holidays, exceptions, resources, assignments, dependencies, and result records on export) are optional. Omitted settings in the `CALENDAR` record take their documented defaults. No information shall ever be taken silently from the previous project.

**Rationale:** One CSV format simplifies implementation and use. Mandatory project and calendar records ensure a valid import context. Documented defaults for optional settings allow users to omit rows they have not configured, and the import summary shall list every default applied.

**Configuration:** None (format specification).

---

## D3 — Named project storage and Save As

**Status:** *Superseded by D20 and D23 (2026-12-03): projects are folders of files under Git, not named records in SQLite.*

**Spec reference:** §3.2.

**Decision:** Multiple named projects shall be stored in one SQLite database. The user shall be able to create new, save, save-as (creating a new named project from the current working project), load, list, and delete named projects. A project picker shall allow selection of projects to load.

**Rationale:** Named storage in a single file allows users to maintain multiple planning scenarios without file-system clutter. Save As supports creating variants without overwriting the original.

**Configuration:** None (behavioral rule).

---

## D4 — Individual allocation range

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §5.4.

**Decision:** Each assignment shall have a user-entered percentage. Individual assignment percentages shall be greater than 0% and no greater than a configurable maximum, which defaults to 100%. Total resource loading across tasks shall be allowed to exceed 100% and shall remain visible.

**Rationale:** A minimum of 0% (exclusive) prevents zero-effort assignments. The configurable maximum defaults to 100% but can be extended for testing cases where overload detection is required even before leveling. Allowing task-level loading to exceed 100% shows all overloads transparently.

**Configuration:** `MAX_ASSIGNMENT_PERCENT = 100`.

---

## D5 — Dependencies on summary groups

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §4.2.

**Decision:** Dependencies shall not be attached to summary groups. Attempting to create a dependency with a group as an endpoint shall produce a validation error identifying the group.

**Rationale:** Summary group dates are derived from their descendants; fixing a group's dates independently would conflict with that derivation. Expanding group endpoints to their leaf tasks is deferred to a later version.

**Configuration:** None (behavioral rule).

---

## D6 — Immediate vs. explicit recalculation

**Status:** *Superseded by D23 (2026-12-03): derived results recompute automatically when files change.*

**Spec reference:** §8.

**Decision:** Schedule recalculation shall happen only when the user explicitly requests it through a `schedule()` action. Edits to calendar, task sizing, dependencies, assignments, or project start shall mark affected calculated results stale. Rate edits are the exception: they shall recalculate affected costs immediately without changing dates or requiring an explicit `schedule()` call.

**Rationale:** Explicit recalculation gives users control over when expensive calculations run. Immediate cost refresh on rate edits follows decision 6 in the spec (A18) and avoids showing stale costs while dates remain valid.

**Configuration:** None (behavioral rule).

---

## D7 — Precision, boundaries, rounding, and time units

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §5.1, §6.

**Decision:** 

- **Internal precision:** Working time shall be calculated at one-minute precision. Effort-based task durations shall be rounded up to the next whole working minute.
- **Boundary convention:** Task intervals run from their start up to, but not including, their finish. A finish that falls on a day boundary shall be displayed as the end of the last working period (e.g., "Monday 17:00"), not as the start of the next working day.
- **Rounding for display:** Day values shall be calculated exactly and displayed to 2 decimal places.
- **Time units:** Task duration, effort, and dependency offsets are entered as a value with a unit of either hours or days, as chosen by the user. The entered value and unit are preserved as entered and shall not be changed by calculation. Planning calculation outputs are reported in working days with fractional days permitted. The elapsed calendar span is reported in calendar days and labeled distinctly.

**Rationale:** Minute-precision working time balances accuracy with computational efficiency. Effort rounding-up ensures tasks do not appear to finish before the last assigned minute. The half-open interval `[start, finish)` makes finish-to-start successors with zero lag begin exactly at the predecessor finish. Preserving user-entered units prevents implicit conversion that could confuse planning decisions. Day-based outputs provide a familiar scale for project planning.

**Configuration:** `DAYS_DISPLAY_DECIMALS = 2`.

---

## D8 — Performance targets and test sizes

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §4.1.

**Decision:** The application shall be benchmarked on three representative project sizes: 1,000, 10,000, and 50,000 tasks. Performance targets are:
- Scheduling a 10,000-task project shall take under 2 seconds.
- Leveling a 10,000-task project shall take under 30 seconds.
- Results for the 1,000- and 50,000-task sizes shall be measured and reported.

**Rationale:** Three representative sizes show scalability across a realistic range. The 10k-task targets ensure acceptable responsiveness for interactive use. Measuring all three sizes identifies where performance degrades.

**Configuration:** None (benchmark targets).

---

## D9 — Currency and monetary rounding

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §5.5.

**Decision:** Each project shall have one currency, with a default code of USD, and no exchange-rate conversion. Rates shall be nonnegative. Monetary calculations shall use exact decimal arithmetic at full precision. Displayed and exported amounts shall be rounded to 2 decimals using round-half-to-even. Totals shall be computed from unrounded contributions, not by summing rounded values.

**Rationale:** One currency per project simplifies cost calculation. Exact decimal arithmetic avoids floating-point rounding errors that accumulate across cost calculations. Round-half-to-even (banker's rounding) is the standard for financial reporting. Computing totals from unrounded values ensures the displayed total matches the sum of individual contributions exactly.

**Configuration:** Project `currency = "USD"` (default).

---

## D10 — Cost reporting unit

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §5.5.

**Decision:** Cost reports shall present assigned work and the corresponding rate in a reporting unit chosen by the user: person-hours (man-hours), person-days (man-days), or person-years (man-years). The default reporting unit is person-days, set per project. Each report may select a different unit. The reporting unit shall change only how work and rates are presented. It shall not change calculated cost amounts, dates, or the user's entered task units.

**Rationale:** Different stakeholders prefer different units for work reporting. Defaulting to person-days aligns with common project-planning practice. Unit-independent costs ensure every unit reports the same total cost, even though the work quantity and rate display change. This gives users flexibility in reporting without ambiguity about the underlying economics.

**Configuration:** Project `cost_report_unit = "person_days"` (default).

---

## D11 — Calendar parameters: working hours and days per year

**Status:** Confirmed by the user, 2026-10-01.

**Spec reference:** §6.

**Decision:** At the start of a project, the user shall configure calendar parameters through a single calendar initialisation function. These parameters are project data, not fixed constants. They shall be saved with the project and included in CSV import and export. The user may edit these parameters later through calendar editing.

Calendar parameters and defaults:

| Parameter | Default | Validation |
|-----------|---------|-----------|
| Working hours per day | 8 | Greater than 0 and no more than 24 |
| Working days per year | 220 | Whole number greater than 0 and no more than 366; used for person-year cost reporting |
| Working weekdays | Monday–Friday | At least one weekday |
| Workday start time | 09:00 | Start time plus working hours per day shall not pass midnight |
| Holidays | None | Unique dates |
| Date exceptions | None | Unique dates, each marked working or nonworking |

Changes to working hours per day, weekdays, start time, holidays, or exceptions shall mark the schedule stale. Changes to working days per year affect only person-year cost reporting and shall not mark the schedule stale.

**Rationale:** Making calendar parameters user-configurable at project start allows teams to model their own working patterns (e.g., 7.5-hour days, a Sun–Thu week, or region-specific holidays). Saving with the project ensures a schedule's dates remain valid when the calendar is revisited later. Marking scheduling-relevant changes stale prevents silent schedule drift; working-days-per-year is cost-reporting-only and does not require recalculation.

**Configuration:** 
- Calendar `hours_per_day = 8` (default)
- Calendar `working_days_per_year = 220` (default)
- Calendar `working_weekdays = Mon–Fri` (default)
- Calendar `workday_start = 09:00` (default)
- Calendar `holidays = None` (default)
- Calendar `exceptions = None` (default)

## D12 — One open workspace per database file

**Status:** *Superseded by D20 (2026-12-03): SQLite workspaces are no longer the storage model.* Originally confirmed 2026-10-01 (review follow-up, T51 finding 1).
**Spec reference:** §2 (single-user local application), §3.2.
**Decision:** A database file may be opened by only one `Workspace` at a time; a second `open_workspace()` on the same file fails with a clear `Conflict`. In addition, every write checks the workspace revision it expects and raises `Conflict` if the stored revision differs (defence in depth).
**Rationale:** Simultaneous multi-user editing is out of scope; two silently diverging workspaces were shown to corrupt the database.
**Configuration:** None (behavioral rule).

## D13 — CSV precision for work quantities and per-unit rates

**Status:** Confirmed by the user, 2026-10-01 (review follow-up, T50 G4).
**Spec reference:** §5.5, §12.2.
**Decision:** CSV export keeps `work_qty` and `rate_per_unit` at up to 6 decimals (trailing zeros stripped); day values and money stay at 2 decimals.
**Rationale:** Person-year quantities need more than 2 decimals to be meaningful.
**Configuration:** None.

## D14 — Floats in the public time constructors

**Status:** Confirmed by the user, 2026-10-01 (review follow-up, T51 known item).
**Spec reference:** §5.1.
**Decision:** `pp.hours()` / `pp.days()` accept a `float` only if its shortest `repr` has at most 6 decimal places (e.g. `-0.5`, `1.25`); other floats (e.g. `0.1 + 0.2`) raise `TypeError` suggesting a string. The engine-level `hours()` / `days()` keep rejecting all floats.
**Rationale:** Convenient literals in notebooks without silently storing binary-float artefacts.
**Configuration:** None.

## D15 — Review follow-up scope

**Status:** Confirmed by the user, 2026-10-01. *Partly superseded by D21 (2026-12-03): the "UI phase" no longer exists; batches C–E are re-evaluated against the new specification.*
**Decision:** Fix review batches A (data integrity) and B (engine/CSV correctness) before the UI phase. Batches C (reporting), D (efficiency) and E (background file operations, schedule-job progress/cancel) are deferred to the UI phase. See `docs/review_code.md` and `docs/review_spec_conformance.md`.

---

# AI-first pivot — decisions of 2026-12-03

Agreed with the user in problem discovery on [`ai_first_requirements.md`](ai_first_requirements.md). Specification: [`functional-spec.md`](functional-spec.md) v2.0.

## D16 — Users: owner plus AI agents

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §2.
**Decision:** The toolkit has one human user, the owner, working with AI agents (Claude and others) to which work is delegated. A human team may come later; multi-user features are outside this version.

## D17 — AI agents work outside the toolkit

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §1, REQ-004.
**Decision:** Any AI agent (Claude and others) or person authors the planning files following the documented format. The toolkit validates, calculates and displays; it does not embed an AI in this version.

## D18 — Local viewer, PC only

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §3, REQ-030.
**Decision:** Files, engine and viewer all run locally on the owner's PC; the viewer is a web page reading the folder it is started on. Tablet (iPad) and phone viewing, and any remote hosting, are deferred. *Changes the baseline:* the original document did not fix the device.
**Rationale:** Files live on the PC. Viewing from another device implies the files or a server live somewhere else (possibly a VPS); that is a later decision.

## D19 — The checked-out branch is the current state

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §3, REQ-006, REQ-023.
**Decision:** The viewer shows the files in the project folder, whatever branch is checked out. Agents work on branches; the owner reviews and merges or discards through Git. Conflicts between authors are resolved by Git, not by the toolkit.

## D20 — v1.4 desktop scope dropped

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** whole document.
**Decision:** The Tkinter desktop interface, SQLite as storage, named-project storage, CSV replacement import as the planning format, and workspace locking no longer apply. Where v1.4 and v2.0 conflict, v2.0 applies. Supersedes D2, D3 and D12. What happens to the existing SQLite and CSV code is an implementation question (parked).

## D21 — Unrealised v1.4 backlog replaced

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §6.
**Decision:** Work planned for v1.4 but not done (the Tkinter UI, review batches C–E deferred by D15, the `*.md5` plan files) is not carried out as planned. The new requirements replace it; batches C–E are kept only where they still affect the engine.

## D22 — Engine calculation rules carried over

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §7, §8.1.
**Decision:** The calculation rules implemented in the existing engine (WBS roll-up, sizing, units, assignments, cost, dependencies, calendar, precision, loading) stay in force unchanged, together with D1, D4, D5 and D7–D11, D13, D14. Bugs are fixed as they are found.

## D23 — Files are the single source of truth; automatic recomputation

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §3, §7.6, REQ-028, REQ-029.
**Decision:** The planning files are the current state of the project. Agents and the owner read and write them. Everything derived from them (dates, loading, costs, missing-input and traceability flags) is recomputed automatically whenever the files change. Supersedes D6.

## D24 — Planning skills are a deliverable

**Status:** Deferred by the user, 2026-12-03: the skills are for the future, not part of the current backlog. **Spec reference:** F-06 (REQ-032 to REQ-034).
**Decision:** The AI layer is a set of planning skills that teach agents to produce good planning files: extracting features and requirements, deriving and ordering the WBS, shaping the approach or architecture, estimating, and building staffing and schedule inputs. The existing software-product skills are reused when the planned project is a technical product.
**Rationale:** The user's answer: new skills will be needed to order tasks, create an architecture that meets the tasks, estimate time and build a schedule.

## D25 — Resource leveling deferred

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §7.8, REQ-017.
**Decision:** Leveling is outside this version. When it returns, it is an operation that takes the plan as input and writes changes to the plan in the files. How the owner sees the before and the after, rather than only the overwritten result, is still to be designed. Overloads remain visible meanwhile. The engine's leveling code and D1 are kept for later.

## D26 — Progress tracking deferred

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §9.
**Decision:** This version covers planning only. Task status, actual work, progress and Kanban come later.

## D27 — No project-specific references

**Status:** Confirmed by the user, 2026-12-03.
**Decision:** The toolkit and its documents stay domain-agnostic and do not name the projects it may later be applied to.

## D28 — File schema defined as work progresses

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** REQ-001.
**Decision:** YAML is the working assumption for structured files and Markdown for narrative. The exact schema and file layout are worked out incrementally rather than fixed up front.

## D29 — Viewer screens agreed

**Status:** Confirmed by the user, 2026-12-03 (UI first cut). **Spec reference:** F-04; [`ui/ui-proposal.md`](ui/ui-proposal.md).
**Decision:** WBS left and Gantt right share rows and scroll vertically together; the Gantt scrolls sideways on its own; time zoom is an on-screen control in the lower-right corner (also in the loading views). Views (WBS + Gantt, WBS only, Gantt only, loading per person, team loading, requirements, sprint board) are chosen from a View pull-down menu; WBS columns from a Columns dialog. The header shows project, branch and status only. Task details open on double-click and come in M1. Where a value came from is not shown on the main view; it is an optional *Source* column and appears in the details panel. A read-only Project info popover shows the settings; find by name or ID is available.

## D30 — All views read-only

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** REQ-024.
**Decision:** Every view, the sprint board included, is static. The plan changes only by editing the files, by hand or through an AI agent. No drag-and-drop.

## D31 — Two levels of planning

**Status:** Confirmed by the user, 2026-12-03. **Spec reference:** §4, F-07.
**Decision:** The WBS and Gantt carry the management view: phases, deliverables, milestones, fixed-duration items, and sprint series. Technical work is scoped as a backlog of epics, features and sub-features; the smallest items are estimated and placed in sprints. Individual backlog items are not WBS lines; a sprint series appears in the WBS, with one row per track holding one bar per sprint. Phases such as integration, acceptance and validation can depend on the end of a sprint series.
**Rationale:** The user's way of scoping technical work: estimate features, fill periodic sprints, see how many sprints are needed, and manage milestones at the phase level.

## D32 — Sprint series, tracks and capacity

**Status:** Default proposed by Claude, accepted pending objection, 2026-12-03. **Spec reference:** F-07.
**Decision:** A sprint series has a sprint length, a start (or predecessors) and one or more tracks. Tracks run in parallel; each has its own team. Capacity per sprint is calculated from the track's named people, their allocation and the calendar, optionally reduced by a focus factor. Track members count in the loading views during each sprint.

## D33 — Sprint filling: placements plus forecast

**Status:** Default, 2026-12-03. **Spec reference:** F-07.
**Decision:** Items explicitly placed in a sprint stay there. The rest of the estimated backlog is forecast into the following sprints in backlog order, which gives the number of sprints needed and the end of the series. Forecast sprints are marked as such. Items without an estimate are flagged and not counted.

## D34 — Estimates in person-days

**Status:** Default, 2026-12-03. **Spec reference:** F-07.
**Decision:** Backlog items are estimated in person-days (hours accepted, as for task sizing), so sprint load connects to capacity, loading and cost. Story points are not supported in this version.

## D35 — Entries that cannot be used never block the view

**Status:** Confirmed by the user, 2026-12-03 ("the plan is never invalid"). **Spec reference:** REQ-002, §5.2, B02.
**Decision:** An entry the toolkit cannot use as written (a dependency on an unknown ID, a value out of range, an unreadable file) is left out or replaced by its documented default, and everything else is still shown. The status chip says how many items were not used; clicking it lists file, item, problem and what was done instead. No overlay blocks the view. Validation for agents still reports every problem. *Amends §5.2 and B02.*

## D36 — Requirements in ReqViewer format, shown as a tree

**Status:** Default, 2026-12-03. **Spec reference:** F-05, REQ-025, REQ-027.
**Decision:** Project requirements follow the Markdown level-file format of `truffio/ReqViewer` (`requirements/L0.md`, `L1.md` … with `req` blocks; links written in the records), so the same files feed both tools. Traceability is shown in a Requirements tree view (needs → requirements → WBS tasks), not in the WBS or Gantt. Tasks serving no requirement are listed for information only. *Refines D28: requirements are Markdown, not YAML.* How the two tools share code is parked.

## D37 — Team loading in full-time equivalents

**Status:** Default, 2026-12-03. **Spec reference:** REQ-021, §7.7.
**Decision:** Besides loading per person, a Team loading view shows the whole team over time, as people (FTE: two people at 50% count as one) or as a percentage of the team, with unnamed staffing needs shown separately. A breakdown on clicking a bar may come later.

## D38 — Several structures as an optional column

**Status:** Default, 2026-12-03. **Spec reference:** REQ-009.
**Decision:** Alternative top-level structures (technical, contractual, management) are recorded per WBS item and shown as an optional column; there is no structure picker.

## D39 — Architecture: local Python service and Vue front end

**Status:** Confirmed, 2026-12-03. **Spec reference:** architecture-options.md.
**Decision:** Option B of [`architecture-options.md`](architecture-options.md), with Vue 3 instead of React (owner's preference). The engine is kept unchanged. A tolerant YAML loader and a sprint layer sit above it, and SQLite/CSV are retired. A Starlette service watches the folder (watchfiles) and pushes changes to a Vue 3 + TypeScript viewer (Vite, TanStack Virtual; our own Gantt and loading charts). The built viewer ships inside the Python package, so running it needs only Python. `planner check` and `planner view` are the commands. Supersedes the Tkinter/no-Node constraint (D20).

## D40 — Plan file layout

**Status:** Default (recommended by Claude, owner had no preference), 2026-12-03. **Spec reference:** D28, REQ-006.
**Decision:** A plan is a folder. `plan.yaml` is required and holds the project, calendar, people and rates; it may hold everything for a small plan. Larger plans move sections into files found by convention, with no include directives: `wbs/*.yaml` (one file per top-level group, ordered by file name, e.g. `10-design.yaml`), `backlog.yaml`, `sprints.yaml`, and `requirements/` (ReqViewer levels). IDs are unique across the folder, and references work across files.
**Why:** agents working on different phases edit different files, so Git merges rarely conflict; small files are easy for an agent to read whole; only the changed file is re-read; a one-file plan stays possible.

## D41 — Speed targets

**Status:** Confirmed, 2026-12-03. **Spec reference:** #16, #22, #33.
**Decision:** On a 10,000-task plan: results on screen within 5 s of saving a file; WBS expand, collapse and scroll, and find, respond within 0.5 s.

## D42 — Structures and staffing needs

**Status:** Default accepted, 2026-12-03. **Spec reference:** REQ-009, #12, #17.
**Decision:** A task carries at most one tag per structure (technical, contractual, management). A staffing need ("2 developers") is shown and counted in team loading but never counts as capacity for scheduling effort tasks.

## D43 — A reference to a missing task does not make the schedule incomplete

**Status:** Confirmed by the owner, 2026-12-04. **Spec reference:** #3, D35, TO #52.
**Decision:** A dependency on a task that does not exist must not break the schedule: the missing task is treated as completed, so the dependency is satisfied and the rest of the plan is scheduled as usual. The finish date and totals are shown as complete (they stay incomplete only for real gaps, such as unsized tasks or missing rates). The unusable entry is still reported: in `planner check`, the status chip ("N items not shown") and the not-shown list.

## D44 — The viewer may make small edits to the plan files

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** REQ-024, D30.
**Decision:** The viewer may write small changes to the plan files when one or two clicks are easier than a conversation with an agent (first in the Requirements view: add, move and indent rows, define tag columns, edit tag values). Other views may follow. The files stay the only store, and editing them by hand or through an agent remains the main way to change a plan. A change made in the viewer is written to the one file it concerns, so it shows as a small Git diff. *Supersedes D30 ("all views read-only, no drag-and-drop").*

## D45 — Requirements register: a hand-built outline with tag columns

**Status:** Confirmed by the owner, 2026-12-05; file format to be proposed. **Spec reference:** F-05, D36.
**Decision:** The Requirements view shows a register: an outline whose rows are requirements, titles or free text, arranged and indented by hand (in the viewer, through an agent or in the file). Indentation is layout only: it never sets or implies `Parent(s)`. The outline is kept in its own file, separate from the requirement records, which it refers to by ID. A requirement not yet in the outline (for example one just added to the requirement files) is shown at the bottom, unindented, in file order, until it is moved. The register has any number of columns declared by the owner, holding tag values per row; for now tags are only shown (filtering and sorting by tag may come later). Replaces the tag-grouping experiment of issue #157.

## D46 — "Type" names the requirement type only

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** §10 of the format reference.
**Decision:** A requirement's `Type` field is renamed to make plain that it is the requirement type (`Functional`, `Constraint`…). Register rows get their own field for the kind of entry (requirement, title, text). Exact names are to be proposed; the rename affects the ReqViewer format (D36).

## D47 — Requirements can be written and changed in the viewer

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** REQ-047, D44.
**Decision:** Besides arranging the register, the owner may change a requirement's text and fields and write a new requirement from scratch in the Requirements view. The toolkit stays AI-first; these are small edits that are quicker by hand. In practice the owner expects to edit through the viewer or an agent, rarely in the files. Undo in the viewer is left for later (when the interface is polished); until then Git is the way back.

## D48 — Requirements are objectives: no tasks, and no "no task" gap anywhere

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** REQ-027, B08, D36.
**Decision:** A requirement is a pure objective. By default it has no task, and that is normal, not a gap. Nowhere in the toolkit (the Requirements view, the gaps, `planner check`, the counts) is a requirement flagged or counted as having "no task", and no tasks are shown under requirements. The list of tasks serving no requirement goes with it. Work is linked to requirements by implementation and, later, by the redesigned traceability (still open). *Amends D36 and B08 everywhere.*

## D49 — Traceability lives in its own file; no links in requirements or tasks

**Status:** Confirmed by the owner, 2026-12-05 (direction; the file itself is designed later). **Spec reference:** REQ-025, REQ-027, D36.
**Decision:** Requirements and tasks hold no relationship data. Tasks no longer name the requirements they serve (`requirements:` is removed from the format), and requirement records no longer carry `Parent(s)`. Traceability will be a separate file that links two sets of items by their unique IDs, many to many (for example requirements to tasks, or requirements to requirements), designed when traceability is taken up. *Amends D36 and §10 of the format reference; settles the `Parent(s)` part of the open traceability point.*

## D50 — All requirements in one file; the level is a field

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** D36, D40, REQ-047.
**Decision:** All project requirements live in a single requirements file instead of one file per level (`requirements/L0.md`, `L1.md`…). A requirement's level (`L0`, `L1`…) becomes a field of the record. A requirement written in the viewer goes into that file. *Amends D36 and D40 (the ReqViewer level-file layout no longer applies); the file's name and format are settled in the architecture.*

## D51 — Saving from the viewer always works

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** D44, #165.
**Decision:** An edit made in the viewer is always saved: the plan files are kept writable, and a read-only file is not a reason to refuse an edit. The only case where the viewer does not save is a conflict with another author's change to the same item while the owner was editing it; the owner's text is then shown so it is not lost. How files are kept writable is settled in the architecture.

## D52 — Requirements register architecture: YAML records and one edit layer

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** F-08, D44–D51; [`architecture-options-register.md`](architecture-options-register.md) option B.
**Decision:**
- **Files:** requirements are kept in `requirements.yaml` at the plan's root, read by the plan loader with the plan's `provenance` records. The register (rows, indents, tag columns, `retired_ids`) is in `register.yaml`, one row per line. ReqViewer is no longer used.
- **Writes:**
  - The viewer writes through `POST /api/edit`, accepted only from its own origin with a session token.
  - A shared edit layer re-renders only the record or row concerned. Writes are atomic, with the read-only flag cleared (D51).
  - Every edit is checked against the item's fingerprint, so another author's change is never overwritten.
- **Commands:** `planner edit` exposes the same operations to agents. `planner migrate` converts `requirements/L*.md` plans.
- **New IDs:** the prefix of the nearest requirement above plus the next number never used with it (`REQ` when there is none).

*Amends D36 and D40 (file layout); settles the parked register and write-safety topics.*

## D53 — Implementation plan review: format v0.2, assumptions, locks, branches

**Status:** Confirmed by the owner, 2026-12-05. **Spec reference:** D52; [`implementation-plan-register.md`](implementation-plan-register.md) §9.
**Decision:**
- **Format:** the plan format becomes **v0.2** with the new requirements layout, and `planner migrate` sets it.
- **Assumptions stay a kind of element** (`kind: assumption`) beside requirements, titles and notes. The **+ Element** type drop-down offers Assumption, and assumptions get their own ID prefix (`ASM-` by default).
- **Rows without an ID:** titles and notes are addressed by position plus fingerprint.
- **Deleting by hand:** an agent that deletes a requirement by hand adds its ID to `retired_ids`.
- **Locked files:** a lock is a short, one-off event, so a save is retried until it succeeds and is never shown as failed.
- **Branches:** work on the register stays off `main`. Plan and implementation pull requests go into `feat/requirements-register`.

## D54 — After the register's release: IDs, multi-line text, branches, visual design

**Status:** Confirmed by the owner, 2026-12-07. **Spec reference:** D52, D53; features #229, #230.
**Decision:**
- **A register row naming an ID that `requirements.yaml` does not have** stays an error, for now: the row is left out and the problem is reported.
- **Multi-line text stays multi-line.** A statement (or other text value) written over several lines is shown and edited over several lines in the viewer, and saved in the style it had: a folded block (`>-`) stays folded with the owner's lines, a literal block (`|-`) stays literal. Editing never turns it into one line (#230).
- **Branches:** `main` is kept production-ready. `dev` was made from `main` on 2026-12-07; every feature branches from `dev` and its pull request goes into `dev`. `dev` goes into `main` when the owner says so. This replaces the branch rule of D53.
- **Visual design:** the viewer takes the design drawn in Paper ("alpine": white, evergreen accent, amber only for what needs attention), feature #229.

# Talking to the plan — decisions of 2026-12-12

Agreed with the owner in problem discovery on the feature "an AI assistant changes all plan data through the toolkit" (discussion in progress).

## D55 — The main way to work is talking to an AI, from any chat app

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** §1, §2, F-01, REQ-004; D16, D17.
**Decision:** The toolkit is used mainly by talking to an AI assistant: the owner says in plain words what to create or change, or asks a question, and the assistant does it. Any chat app should be able to do this, not only an assistant started in a shell in the project folder, so that people other than the owner can use the toolkit without a terminal. The toolkit therefore offers its operations to AI assistants itself, as an MCP server that is part of the toolkit. The AI still runs outside the toolkit (D17 holds); what changes is that it works through the toolkit rather than by writing the files.
**For now:** the plan files are local and the owner starts the assistant from a shell in the project folder. **Later:** the files live in the cloud.

## D56 — AI assistants change a plan only through the toolkit's operations

**Status:** Confirmed by the owner, 2026-12-12 (target; the move is gradual). **Spec reference:** F-01, REQ-003, REQ-006; AGENTS.md.
**Decision:** In the end an AI assistant changes a plan only through the toolkit's operations, not by editing the files. The owner can still change things by hand in the viewer. The operations therefore cover every kind of plan data, including what no view can edit today (the WBS, tasks, estimates, assignments, dependencies, sprints, plan settings). *Amends D17 ("authors the planning files following the documented format") and, once in place, the "write the files directly" rule of AGENTS.md.*

## D57 — The assistant answers questions about the plan

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** F-03, F-04, §7.
**Decision:** Besides changing the plan, the assistant can read it, including what the toolkit calculates (dates and what drives them, costs, loading, overloads, gaps, problems), so it can answer questions such as "why does the project end on 14 March?" or "who is overloaded in April?" and can see the effect of a change it made.

## D58 — One user for now; several people later

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** §2; D16.
**Decision:** For now one person works on a plan. Later, whoever works on a project may use it, and the owner may invite people to a plan; multi-user work is a future upgrade and is not designed now. *Confirms D16 for this version.*

## D59 — Who a value comes from: what the user says is theirs, what the AI makes up is proposed

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** REQ-005, REQ-016; AGENTS.md.
**Decision:**
- A value the user states in the conversation ("set design to 5 days") is recorded as the user's.
- A value the AI works out itself ("estimate phase 2") is recorded as **proposed**.
- A value taken from a document stays **source**.
- The user can accept proposed values in the conversation ("OK, keep those"); they then become **confirmed**.
- In the viewer, everything proposed **stands out** clearly: proposed values are shown in **italics** in every view (agreed in UI round 7, S10, 2026-12-12).

*Amends the "never write `confirmed`" rule of AGENTS.md: the assistant may record a confirmation that the user gives in the conversation, never on its own.*

## D60 — No version control of plans for now

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** §3, REQ-006; D19.
**Decision:** For now plans are plain local files and the toolkit does not use Git for them: no branches, commits or diffs in the workflow. Version control (history, going back, trying a variant) is a future upgrade. *Suspends D19 and the review-by-`git diff` workflow of §3 for this version.*

## D61 — AI changes take effect at once

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** D23.
**Decision:** What the assistant does at the user's request is written to the plan straight away; the viewer shows it as soon as it is saved. There is no separate "proposal to accept" step for changes (values the AI makes up are still marked proposed, D59).

## D62 — People use the viewer and the conversation, not the files

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** §1, F-01, REQ-001, REQ-006.
**Decision:** People are not expected to read or edit the plan files: they look at the plan in the viewer, make small edits there, and talk to the assistant, which changes the files. Editing a file by hand remains possible but is not a goal. The files remain the only store of the plan (D23). *Amends REQ-001 and REQ-006: a human-readable, hand-editable format is no longer a requirement in itself.*

## D63 — No undo and no "what if" for now

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** §9; D60, D61.
**Decision:** This version has no undo of AI changes and no "what if" questions that work out a change without keeping it. Both are future features. The owner accepts that a change made by the assistant is reversed only by asking for the opposite change.

## D64 — What comes first

**Status:** Confirmed by the owner, 2026-12-12 (order of people and sprints is a default). **Spec reference:** F-09.
**Decision:** The order in which the assistant's abilities are delivered:
1. **Building and changing the WBS** (groups, tasks, milestones, sizing and estimates, dependencies, people and staffing needs on tasks), **organizing the requirements register** (requirements and assumptions, titles and notes, moving and indenting, tag columns and tags), and **answering questions** about the plan.
2. People and rates, and sprints (series, tracks, backlog, placements). *Default.*
3. **Last:** the working calendar and the plan settings, which change rarely and can already be changed by hand (the calendar in the viewer).

## D65 — How the assistant behaves with the plan (defaults)

**Status:** Default, 2026-12-12 (proposed in discussion, not contested). **Spec reference:** F-09.
**Decision:**
- The assistant can create a new plan, list plans and open one, since a user without a shell needs this.
- Before a change that removes or breaks something (deleting a phase other tasks depend on, removing a person on tasks), the assistant is told what depends on it and asks the user first.
- The assistant does not need to know the file format: the operations carry the rules (permanent IDs, units, provenance, nothing invented, gaps left as gaps).
- Every change is checked before it is saved, as viewer edits are; a refused change comes with a reason the assistant can pass on.
- A change never overwrites a change made meanwhile by someone else (in the viewer or another conversation) to the same item.
- The viewer keeps showing the plan and refreshes on its own while the assistant works.

## D66 — Talking to the plan: the MCP server is part of the planner service

**Status:** Confirmed by the owner, 2026-12-12. **Spec reference:** F-09; [`architecture-options-assistant.md`](architecture-options-assistant.md) option B.
**Decision:**
- **Where:** the planner service (the one behind the viewer) offers the MCP tools over local HTTP at `/mcp`, beside `/api/edit`. A small `planner mcp` stdio bridge finds the service for the folder, starts it in the background if none runs, and relays assistants that only speak stdio. The service stops after an idle time when no assistant or viewer is left.
- **One writer:** every change, from the viewer or the assistant, goes through the service and the same edit layer under the same lock; after each write the service pushes the change with its author to the viewer (#262). Hand edits of the files are still picked up by watching.
- **Access:** the endpoint accepts local connections presenting the token the service writes to `.planner/service.json` at start, and refuses browser pages (origin check), as `/api/edit` does (D52).
- **Edit layer:** extended to all plan data in the style of D52 (exact line rewrites, fingerprints, nothing written on refusal), with batches applied all-or-nothing, the origin of each value (D59), and two-step deletion (`NEEDS_CONFIRMATION`, D65).
- **Tools:** about fifteen, grouped by subject, each taking a list of changes; their descriptions carry the rules. Built with the official MCP Python SDK.
- **Questions** read the snapshot kept in memory; a new engine function gives the chain that drives a date (#243).

*Settles the parked MCP topics (D55). Accepted: the planner trusts the assistant's word on who a value comes from.*

## D67 — Implementation plan review: owner provenance, retired WBS IDs, M6 timing, figures

**Status:** Confirmed by the owner, 2026-12-12 (defaults of the plan accepted). **Spec reference:** D59, D66; [`implementation-plan-assistant.md`](implementation-plan-assistant.md) §9.
**Decision:**
- A value the owner states is recorded with provenance **`kind: owner`** (shown as "yours"); `confirmed` stays for proposals the owner accepted.
- Deleted WBS item IDs go to **`retired_ids` in `plan.yaml`** and are never given again.
- The M6 tasks run as planned (M05 in wave 1, M14 in wave 3).
- Figures: an assistant's change shows in the viewer **within 5 s** on a 10,000-task plan (#242); the change mark goes after **60 s**, the notice closes **within 10 s** (#262).

## Still open

- Talking to the plan (D55–D67): none blocking. The order of people and sprints (D64) and the behaviour defaults (D65) may be overridden.

- Traceability: the separate link file of D49 (its format, and what can be linked to what) is designed when the owner takes traceability up; it may follow the register layout but is not enforced by it.
- D24 — scope and initial list of planning skills, when they are brought back.
- D32–D34, D36–D38 are defaults taken to keep moving; the user may override them.
- Overloads stay visible while leveling is deferred (assumed in REQ-021 and §7.7; not explicitly confirmed).
- Before/after review workflow for leveling (when D25 is revisited).

## Parked for later

Technology and implementation topics raised during discovery, for `/architecture-options`:

- Exact YAML schema and file layout; how multiple WBS structures map to each other (REQ-009).
- Staffing-need semantics and how needs become assignments (REQ-014).
- Viewer framework; how the viewer detects file changes and branch switches.
- Fate of the SQLite persistence, workspace and CSV import/export code.
- Leveling before/after workflow (a Git branch is one candidate).
- Where files and viewer live for tablet or remote access (possibly a VPS).
- An AI built into the toolkit.
- How the viewer reuses or embeds ReqViewer for the Requirements tree (D36).
- Register outline file: name, layout and format of rows, indents, columns and tag values (D45). *Settled: D52.*
- How the viewer writes its edits safely while agents may edit the same files (D44). *Settled: D52.*
- How the ID of a requirement written in the viewer is given (D47), and the name and format of the single requirements file (D50). *Settled: D52.*
- Exact field names for the requirement type and the register row kind (D46), and the effect on the ReqViewer format.
- Sprint file layout; how forecast sprints are computed by the engine (D33).
- MCP server (D55): whether it runs on its own or inside `planner view`; one tool per operation or grouped; how the edit layer is extended to tasks and the other plan data; how the assistant finds the plan folder. *Settled: D66.*
- Files in the cloud (D55): where they live, how they are reached, and what replaces a local Git repository.
