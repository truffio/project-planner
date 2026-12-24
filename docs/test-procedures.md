# Test procedures — user-story tests

One procedure per test objective (issues labelled `test-objective`). Fixtures live in `tests/fixtures/plans/` (made in T01). *Expected results* are the objective's *Demonstrated when* list. Browser procedures run `planner view` on a copy of the fixture in a temporary Git repository.

## [#2](https://github.com/truffio/project-planner/issues/2) Write a plan as files

### [#3](https://github.com/truffio/project-planner/issues/3) Write a project plan in the documented file format

#### TO [#44](https://github.com/truffio/project-planner/issues/44) — uthor can write a complete plan from the format guide alone

- **Preconditions & data:** Format guide `docs/format/guide.md`; fixture `renovation` (= the guide example); a fresh Haiku 5.5 session given only the guide.
- **Steps:**
  1. Run `planner check tests/fixtures/plans/renovation`.
  2. Give the fresh agent only the guide and the brief: plan a garage conversion with 3 groups, 8 tasks, a milestone, 2 people and dependencies; save to a temporary folder.
  3. Run `planner check` on it, then `planner view` and look at the WBS.
- **Expected results:**
  - The guide's complete example plan is accepted without any problem reported.
  - A new plan written from the guide alone (project, calendar, a few groups, tasks, a milestone, people, dependencies) is accepted and shown in the viewer.
  - Every item shown carries the ID its author wrote.
- **Execution:** pytest + manual — tests/acceptance_v2/test_format.py::test_guide_example_is_clean; steps 2–3 manual (judges whether the guide is enough)
- **Run by:** T20 ([#149](https://github.com/truffio/project-planner/issues/149)), T21 ([#150](https://github.com/truffio/project-planner/issues/150))

#### TO [#45](https://github.com/truffio/project-planner/issues/45) — wrote the files makes no difference

- **Preconditions & data:** Fixture `renovation`; a helper that rewrites it with different key order, quoting and spacing.
- **Steps:**
  1. Build snapshots of the original and the rewritten copy.
  2. Compare all calculated parts (rows' results, loading, costs, gaps), ignoring `meta`.
- **Expected results:**
  - Two plans with identical content but different authorship (hand-written vs generated, different key order or spacing allowed by the format) give identical dates, loading and costs.
  - Nothing in the results or the viewer depends on who wrote the files, other than the 'last change' author shown in the status bar.
- **Execution:** pytest — `tests/acceptance_v2/test_format.py::test_authorship_makes_no_difference`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#46](https://github.com/truffio/project-planner/issues/46) — files alone reproduce the plan

- **Preconditions & data:** Fixture `renovation` committed in a temporary Git repository; HOME pointed at an empty folder.
- **Steps:**
  1. Build a snapshot.
  2. Clone the repository to a second folder; delete any cache the toolkit made.
  3. Build a snapshot there and compare.
- **Expected results:**
  - A fresh clone of the project folder, opened on another machine or after removing anything the toolkit may have generated, shows the same dates, loading, costs and gaps.
  - No setting that changes results exists outside the project files.
- **Execution:** pytest — `tests/acceptance_v2/test_format.py::test_fresh_clone_reproduces`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#47](https://github.com/truffio/project-planner/issues/47) — ming or moving an item keeps its identity

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Build a snapshot.
  2. In the YAML, rename task `T-REWIRE` and move it under another group.
  3. Build again and compare the task's ID, dependencies, requirement links and WBS number.
- **Expected results:**
  - Renaming a task and moving it under another group leaves its ID, its dependencies and its links to requirements intact.
  - Only its displayed WBS number changes.
- **Execution:** pytest — `tests/acceptance_v2/test_format.py::test_rename_and_move_keep_identity`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#48](https://github.com/truffio/project-planner/issues/48) — s can be edited and merged with ordinary tools

- **Preconditions & data:** Fixture `renovation` in a temporary Git repository.
- **Steps:**
  1. Branch `a`: change one task's duration. Branch `b`: change another task's estimate.
  2. Merge `b` into `a`; run `check_folder`.
  3. Run `git diff` for the estimate change.
  4. Manual: open a plan file in a text editor and read it.
- **Expected results:**
  - A text editor shows the files as readable text.
  - Two branches that change different tasks merge in Git without conflict, and the merged plan is accepted.
  - A Git diff of an estimate change shows just that change in a readable form.
- **Execution:** pytest + manual — tests/acceptance_v2/test_format.py::test_git_merge_and_diff; readability manual
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147)), T21 ([#150](https://github.com/truffio/project-planner/issues/150))

#### TO [#49](https://github.com/truffio/project-planner/issues/49) — an written for an unknown format version is reported

- **Preconditions & data:** Fixture `renovation` with `format: 9.9`, and the original.
- **Steps:**
  1. Run `planner check` on both.
- **Expected results:**
  - A plan declaring an unknown format version is reported as such, naming the version found and the versions supported.
  - A plan declaring the current version is accepted silently.
- **Execution:** pytest (CLI) — `tests/cli/test_check.py::test_unknown_format_version`
- **Run by:** T10 ([#139](https://github.com/truffio/project-planner/issues/139))

### [#4](https://github.com/truffio/project-planner/issues/4) Validate planning files and get precise errors

#### TO [#50](https://github.com/truffio/project-planner/issues/50) — gent can check its own files without the viewer

- **Preconditions & data:** Fixtures `bad-entries` and `renovation`; viewer not running.
- **Steps:**
  1. Run `planner check bad-entries`.
  2. Run `planner check renovation`.
- **Expected results:**
  - Checking a folder without the viewer lists every problem in one pass (not only the first).
  - A folder with no problems is reported as having none.
- **Execution:** pytest (CLI) — `tests/cli/test_check.py::test_lists_all_problems_and_clean`
- **Run by:** T10 ([#139](https://github.com/truffio/project-planner/issues/139))

#### TO [#51](https://github.com/truffio/project-planner/issues/51) —  problem points to the exact place and says what is expected

- **Preconditions & data:** Fixture `four-problems` (duplicate ID, unknown reference, negative duration, unknown unit).
- **Steps:**
  1. Run `check_folder`.
  2. Fix the problems one at a time, checking after each fix.
- **Expected results:**
  - A plan seeded with a duplicate ID, a reference to an unknown ID, a negative duration and an unknown unit reports four problems, each with file, item ID, field, what is wrong and what is expected.
  - Fixing each one removes exactly that problem from the next check.
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_problem_locations`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#52](https://github.com/truffio/project-planner/issues/52) — Results built without an unusable entry say so

- **Preconditions & data:** Fixture `bad-entries`.
- **Steps:**
  1. Open the viewer.
  2. Read the status chip and the finish date and totals in the status bar and Project info.
- **Expected results:**
  - With one unusable entry, the viewer still shows results and the status says entries were not used (B13).
  - A dependency on a missing task is treated as completed (D43): the finish date and totals are still shown as complete; the unusable entry is reported only by the status chip and the not-shown list.
- **Execution:** Playwright — `e2e/tests/not-shown.spec.ts — 'results say entries were not used'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#5](https://github.com/truffio/project-planner/issues/5) Record where each value comes from (proposed or from the source)

#### TO [#53](https://github.com/truffio/project-planner/issues/53) — owner can tell proposed values from source facts

- **Preconditions & data:** Fixture `renovation` (estimates marked from brief, proposed and confirmed; provenance on assumptions, requirements, dependencies, staffing).
- **Steps:**
  1. Open the viewer; Columns… → tick Source → Apply.
  2. Read the Source column.
  3. Double-click a source-derived task and a proposed task; read the details.
- **Expected results:**
  - With the Source column shown, each sized task reads 'from brief', 'proposed' or 'confirmed'.
  - The task details show the source reference (document and section or quotation) for a source-derived value, and the proposer for a proposed one.
  - Estimates, assumptions, requirements, dependencies and staffing can each carry this marking.
- **Execution:** Playwright — `e2e/tests/provenance.spec.ts — 'source column and details'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#54](https://github.com/truffio/project-planner/issues/54) — owner can confirm a proposed value

- **Preconditions & data:** Fixture `renovation`, viewer open.
- **Steps:**
  1. Edit the file to mark a proposed estimate as confirmed by the owner; save.
  2. Watch the Source column.
  3. Check in the snapshot that a proposed value equal to the brief's value stays 'proposed'.
- **Expected results:**
  - Marking a proposed estimate as confirmed in the file changes its Source to 'confirmed' in the viewer.
  - The toolkit never changes a proposed value into a source-derived one by itself.
- **Execution:** Playwright — `e2e/tests/provenance.spec.ts — 'confirming a value'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#55](https://github.com/truffio/project-planner/issues/55) — urce claim without a reference is caught

- **Preconditions & data:** Snippet plan with a value marked source-derived and no reference.
- **Steps:**
  1. Run `check_folder`.
- **Expected results:**
  - A value marked source-derived with no reference is reported by validation, naming the item and field.
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_source_claim_without_reference`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#6](https://github.com/truffio/project-planner/issues/6) Capture features and project requirements with stable IDs

#### TO [#56](https://github.com/truffio/project-planner/issues/56) — irements are recorded in the ReqViewer format

- **Preconditions & data:** Fixture `renovation/requirements` (L0.md, L1.md in ReqViewer format); ReqViewer installed.
- **Steps:**
  1. Build a snapshot.
  2. Run `reqviewer --root` on the same folder.
  3. Read the requirement records in the snapshot.
- **Expected results:**
  - A requirements folder in ReqViewer's format (levels L0, L1 …) is read by the toolkit.
  - The same folder produces a ReqViewer page with no format findings.
  - Each requirement shows its ID, statement and provenance; features group their requirements.
- **Execution:** pytest — `tests/acceptance_v2/test_requirements.py::test_reqviewer_format`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#57](https://github.com/truffio/project-planner/issues/57) — s link to requirements, and broken links are caught

- **Preconditions & data:** Fixture `renovation`; a copy with one task naming an unknown requirement.
- **Steps:**
  1. Build the snapshot; read the task's links and the requirements tree data.
  2. Run `check_folder` on the copy.
- **Expected results:**
  - A task naming two existing requirements shows both in its details and in the requirements tree.
  - A task naming an unknown requirement ID is reported by validation.
- **Execution:** pytest — `tests/acceptance_v2/test_requirements.py::test_task_links_and_unknown_reference`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#58](https://github.com/truffio/project-planner/issues/58) — quirement can point to its source document

- **Preconditions & data:** Fixture `renovation` (one requirement cites `brief.md` §2; one is vaguely worded).
- **Steps:**
  1. Build the snapshot; read the requirement's source.
  2. Run `check_folder`.
- **Expected results:**
  - A requirement citing a section of a Markdown brief in the project folder shows that reference.
  - A vague or badly worded requirement is accepted as written; the toolkit raises no quality warning.
- **Execution:** pytest — `tests/acceptance_v2/test_requirements.py::test_source_document_and_no_quality_judgement`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

## [#7](https://github.com/truffio/project-planner/issues/7) Shape the work

### [#8](https://github.com/truffio/project-planner/issues/8) Build a WBS hierarchy, with milestones, before any estimate

#### TO [#59](https://github.com/truffio/project-planner/issues/59) — an with structure only is valid and viewable

- **Preconditions & data:** Fixture `structure-only`.
- **Steps:**
  1. Run `check_folder`; build the snapshot; read rows and flags.
- **Expected results:**
  - A plan of nested groups, tasks (with objectives and descriptions) and milestones, without estimates or people, is shown in the WBS with correct hierarchy and order.
  - Each task is flagged as missing sizing; nothing is flagged as an error.
- **Execution:** pytest — `tests/acceptance_v2/test_shape.py::test_structure_only_plan`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#60](https://github.com/truffio/project-planner/issues/60) — p figures are derived, never added up naively

- **Preconditions & data:** Fixture `calc/groups`.
- **Steps:**
  1. Build the snapshot; read group spans, efforts and the milestone.
- **Expected results:**
  - A group with two overlapping 5-day tasks spans 5 days, not 10.
  - A group's effort equals the sum of its leaf tasks, with nested groups not counted twice.
  - A milestone has zero duration and adds no loading.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_group_rollups`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#61](https://github.com/truffio/project-planner/issues/61) — pendency on a group is refused with the group named

- **Preconditions & data:** Snippet with a dependency on a group.
- **Steps:**
  1. Run `check_folder`; build the snapshot.
- **Expected results:**
  - A dependency whose endpoint is a group is reported, naming the group (D5).
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_dependency_on_group`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#62](https://github.com/truffio/project-planner/issues/62) — ,000-task plan schedules in under 2 seconds

- **Preconditions & data:** Generated plan folders of 1k, 10k and 50k tasks (`tools/plan_to_yaml.py`).
- **Steps:**
  1. Time load + schedule, best of 3 (single run for 50k).
- **Expected results:**
  - The 10,000-task benchmark plan schedules in under 2 seconds on the owner's PC.
  - Timings for 1,000 and 50,000 tasks are recorded.
- **Execution:** pytest (perf) — `tests/perf/test_v2_perf.py::test_schedule_10k`
- **Run by:** T16 ([#145](https://github.com/truffio/project-planner/issues/145))

### [#9](https://github.com/truffio/project-planner/issues/9) Size tasks by effort or duration, in hours or days

#### TO [#63](https://github.com/truffio/project-planner/issues/63) — rt and duration tasks follow the agreed rules

- **Preconditions & data:** Fixtures `calc/A01`, `calc/A02`.
- **Steps:**
  1. Build snapshots; read durations and per-person contributions.
- **Expected results:**
  - A 40-hour effort task shared 80% / 20% on eight-hour days lasts 5 working days, with 32 h and 8 h contributions (A01).
  - A 5-day duration task keeps 5 days when allocation goes from 50% to 100%; its effort changes (A02).
  - Results are shown in working days, fractional days allowed.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_A01_A02_sizing`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#64](https://github.com/truffio/project-planner/issues/64) — red values and units are kept as written

- **Preconditions & data:** Fixture `calc/A24` (same task in h and in d).
- **Steps:**
  1. Build both; compare results and the shown entries.
- **Expected results:**
  - A task entered as '40h' and the same task entered as '5d' (eight-hour days) give identical results, and each still shows its own entry (A24).
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_A24_units_kept`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#65](https://github.com/truffio/project-planner/issues/65) — ffort task with nobody on it is flagged, not guessed

- **Preconditions & data:** Fixture `calc/A13`.
- **Steps:**
  1. Build the snapshot; read the task's dates, flags and explanation, and the project completion state.
- **Expected results:**
  - An effort task with no assignment has no dates, is flagged, and its explanation says people are missing (A13).
  - The project completion is marked incomplete as a result.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_A13_effort_without_people`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#10](https://github.com/truffio/project-planner/issues/10) Link tasks with FS/SS/FF/SF dependencies and lead/lag

#### TO [#66](https://github.com/truffio/project-planner/issues/66) — four dependency types honour their lead or lag

- **Preconditions & data:** Fixtures `calc/A05`, `calc/A06`.
- **Steps:**
  1. Build snapshots; read start/finish for each relationship and offset.
- **Expected results:**
  - FS, SS, FF and SF each with +2 d and −1 d offsets produce the boundaries the spec defines, counted in working time (A05).
  - A task with three predecessors starts no earlier than the latest constraint (A06).
  - A negative lag never moves a task before the project start.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_A05_A06_dependency_types`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#67](https://github.com/truffio/project-planner/issues/67) — s and broken dependencies are refused clearly

- **Preconditions & data:** Fixture `calc/A14` (self-dependency, unknown ID, three-task loop).
- **Steps:**
  1. Run `check_folder`; build the snapshot.
- **Expected results:**
  - A self-dependency, a dependency on an unknown ID, and a three-task loop are each reported, naming every task involved (A14).
  - The tasks in the loop show no dates claimed as valid.
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_A14_cycles_and_references`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#11](https://github.com/truffio/project-planner/issues/11) See what's missing in an incomplete plan

#### TO [#68](https://github.com/truffio/project-planner/issues/68) — y gap is listed and nothing is invented

- **Preconditions & data:** Fixture `gaps` (missing sizing, effort task without people, person without rate).
- **Steps:**
  1. Build the snapshot; read each task's flags and the gaps list; search results for defaults.
- **Expected results:**
  - A plan with a task missing sizing, an effort task without people and a person without a rate shows each gap on its task, saying what is missing.
  - The owner can see the complete list of gaps in one place.
  - No default duration, person or rate appears anywhere in the results.
- **Execution:** pytest — `tests/acceptance_v2/test_gaps.py::test_every_gap_listed`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#69](https://github.com/truffio/project-planner/issues/69) — rtial plan never looks complete

- **Preconditions & data:** Fixture `gaps`, viewer open.
- **Steps:**
  1. Read the status chip, finish date and cost totals.
  2. Fill the last gap in the file; save; watch the viewer.
- **Expected results:**
  - With gaps present, the status says 'Incomplete', the finish date and cost totals are marked incomplete, and scheduled tasks still show their dates.
  - Filling the last gap removes every 'incomplete' marker without any other action.
- **Execution:** Playwright — `e2e/tests/gaps.spec.ts — 'partial plan never looks complete'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#12](https://github.com/truffio/project-planner/issues/12) Organise work under several top-level structures

#### TO [#70](https://github.com/truffio/project-planner/issues/70) —  can be tagged with several structures and still counted once

- **Preconditions & data:** Fixture `renovation` (tags in three structures) and a copy without tags.
- **Steps:**
  1. Build both; compare totals; read the structure field in the rows.
- **Expected results:**
  - A plan with tasks tagged in three structures shows the tag in the Structure column when it is chosen.
  - Schedule, loading and cost totals are identical with or without structure tags.
- **Execution:** pytest — `tests/acceptance_v2/test_shape.py::test_structures_counted_once`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#13](https://github.com/truffio/project-planner/issues/13) Define deliverables and link them to tasks and milestones

#### TO [#71](https://github.com/truffio/project-planner/issues/71) — verables link to the work that produces them

- **Preconditions & data:** Fixture `renovation` (deliverable linked to two tasks and a milestone); copies with an unknown task link and a deliverable without tasks.
- **Steps:**
  1. Build snapshots; run `check_folder` on the copies.
- **Expected results:**
  - A deliverable linked to two tasks and a milestone shows the milestone's date.
  - A link to an unknown task is reported; a deliverable with no producing task is flagged.
- **Execution:** pytest — `tests/acceptance_v2/test_shape.py::test_deliverables`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

## [#14](https://github.com/truffio/project-planner/issues/14) Calculate the plan

### [#15](https://github.com/truffio/project-planner/issues/15) Define the working calendar

#### TO [#72](https://github.com/truffio/project-planner/issues/72) — working calendar shapes the dates as defined

- **Preconditions & data:** Fixtures `calc/defaults`, `calc/A04`, `calc/A26`.
- **Steps:**
  1. Build snapshots; read settings with default flags, finishes and working hours.
- **Expected results:**
  - A plan with no calendar settings uses 8 h, Monday–Friday, 09:00, 220 days per year, and the Project info marks them as defaults.
  - A task crossing a holiday finishes one working day later and counts no work on the holiday (A04).
  - With 7.5 h days and 250 days per year, a 5-day task lasts 37.5 working hours (A26).
  - A finish on a day boundary is shown as the end of that working day (e.g. 'Monday 17:00').
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_calendar_A04_A26_and_defaults`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#73](https://github.com/truffio/project-planner/issues/73) — mpossible calendar is reported and the plan still shows

- **Preconditions & data:** Fixture `calc/A27`.
- **Steps:**
  1. Run `check_folder`; build the snapshot; read the not-used list.
- **Expected results:**
  - A calendar with 25 hours per day and no working weekdays reports both settings (A27).
  - The plan is still shown, and the entries-not-used list says the defaults were used (D35).
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_A27_impossible_calendar`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#74](https://github.com/truffio/project-planner/issues/74) — oject starting on a non-working day is handled and explained

- **Preconditions & data:** Fixture `calc/start-saturday`.
- **Steps:**
  1. Build the snapshot; read the first task's start and the explanation.
- **Expected results:**
  - A project starting on a Saturday schedules its first task on Monday 09:00 and says so.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_start_on_non_working_day`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#16](https://github.com/truffio/project-planner/issues/16) Get an up-to-date schedule automatically when files change

#### TO [#75](https://github.com/truffio/project-planner/issues/75) — ng a file is enough to update the results

- **Preconditions & data:** Fixture `renovation` and the generated 10k folder, each in a temporary Git repository; service running.
- **Steps:**
  1. Open the viewer; change one task's duration in the file and save.
  2. Measure time from save to the `ready` push and to the new dates on screen (10k).
- **Expected results:**
  - Changing a duration in a file, with the viewer open, updates the task's dates and the project finish without any click.
  - On a 10,000-task plan, results reflect the change within 5 seconds of saving (proposed bound).
  - Results include start and finish for each task and milestone, group dates, the completion date, and working span and calendar span labelled distinctly.
- **Execution:** Playwright + pytest (perf) — `e2e/tests/live.spec.ts — 'save updates results'; tests/perf/test_v2_perf.py::test_save_to_snapshot_10k`
- **Run by:** T17 ([#146](https://github.com/truffio/project-planner/issues/146)), T16 ([#145](https://github.com/truffio/project-planner/issues/145))

#### TO [#76](https://github.com/truffio/project-planner/issues/76) — lts are never shown as current while being recalculated

- **Preconditions & data:** Fixture `renovation`; service started with a test delay on recalculation; fixture `calc/A13`.
- **Steps:**
  1. Save a change; read the status and the previous results during the delay.
  2. Open `calc/A13`; read the completion date.
- **Expected results:**
  - Immediately after a change, the status reads 'Recalculating…' until the new results are shown; the previous results stay visible meanwhile.
  - A plan with unscheduled required tasks shows no completion date claimed as valid.
- **Execution:** Playwright — `e2e/tests/live.spec.ts — 'recalculating is shown'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#77](https://github.com/truffio/project-planner/issues/77) — duling ignores capacity and keeps overloads visible

- **Preconditions & data:** Fixture `calc/A03` and the carried-over scenario fixtures.
- **Steps:**
  1. Build snapshots; read dates and loading.
- **Expected results:**
  - Two overlapping tasks for one person at 80% and 50% keep their dependency-only dates, and 130% is shown (A03).
  - The carried-over calculation scenarios A01–A06, A13, A14, A24 and A26 all hold.
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_A03_dependency_only_and_carried_over`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#17](https://github.com/truffio/project-planner/issues/17) Staff tasks with role needs, then named people

#### TO [#78](https://github.com/truffio/project-planner/issues/78) —  needs come first, named people later

- **Preconditions & data:** Fixture `calc/B09` (need for 2 developers, then named people at 60%/40%).
- **Steps:**
  1. Build snapshots before and after naming people; read needs, assignments and personal loading.
- **Expected results:**
  - A task with a need for '2 developers' and no named person shows the need, not an assignment.
  - Adding two named people at 60% and 40% shows those assignments with their percentages and rates.
  - The need does not appear in any named person's loading (B09).
- **Execution:** pytest — `tests/acceptance_v2/test_calc.py::test_B09_needs_vs_assignments`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#79](https://github.com/truffio/project-planner/issues/79) — cation limits and duplicates are enforced

- **Preconditions & data:** Snippets with 0%, 120% and a duplicate assignment.
- **Steps:**
  1. Run `check_folder`.
- **Expected results:**
  - An assignment of 0% and one of 120% (with the default maximum of 100%) are each reported.
  - The same person assigned twice to one task is reported.
- **Execution:** pytest — `tests/acceptance_v2/test_check.py::test_allocation_limits_and_duplicates`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#18](https://github.com/truffio/project-planner/issues/18) See each person's loading and overloads

#### TO [#80](https://github.com/truffio/project-planner/issues/80) —  person's loading shows overloads at their true value

- **Preconditions & data:** Fixture `calc/A03`, viewer open.
- **Steps:**
  1. View → Loading per person; read the overlap days.
  2. Open the overload detail.
- **Expected results:**
  - Loading per person shows 130% on the overlap days for a person at 80% and 50% on overlapping tasks, flagged, with the 100% line visible (A03).
  - The overload detail lists both tasks with their percentages and dates.
  - Weekends and holidays are not shown as available capacity.
- **Execution:** Playwright — `e2e/tests/loading.spec.ts — 'overload at true value'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#81](https://github.com/truffio/project-planner/issues/81) — aries keep average, peak and assigned work apart

- **Preconditions & data:** Fixture `calc/week-summary` (one 130% day, four 50% days).
- **Steps:**
  1. Build the snapshot; read the weekly summary.
  2. In the browser, zoom and scroll the loading view.
- **Expected results:**
  - A week with one 130% day and four 50% days shows average 66%, peak 130% and assigned work in person-days as three separate figures.
  - Zooming the time axis (on-screen control) and scrolling sideways work as in the Gantt.
- **Execution:** pytest + Playwright — `tests/acceptance_v2/test_calc.py::test_period_summaries; e2e/tests/loading.spec.ts — 'zoom and scroll'`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147)), T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#19](https://github.com/truffio/project-planner/issues/19) Estimate labour cost per task, group and project

#### TO [#82](https://github.com/truffio/project-planner/issues/82) — s follow each person's own hours and rate

- **Preconditions & data:** Fixtures `calc/A16`, `calc/A17`, `calc/A21`.
- **Steps:**
  1. Build snapshots; read task, group and project costs and their rounding.
- **Expected results:**
  - 40 h effort with Alice 80% at $100/h and Bob 20% at $50/h costs $3,200 + $400 = $3,600 (A16).
  - A 16 h duration task with Alice 75% at $100/h and Bob 25% at $60/h costs $1,440 (A21).
  - Group and project costs equal the sum of leaf tasks; milestones cost nothing (A17).
  - Amounts are shown to 2 decimals and totals come from unrounded contributions.
- **Execution:** pytest — `tests/acceptance_v2/test_cost.py::test_A16_A17_A21`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#83](https://github.com/truffio/project-planner/issues/83) — ging a rate changes costs, not dates

- **Preconditions & data:** Fixture `calc/A18`.
- **Steps:**
  1. Build; raise one rate in the file; build again; compare costs and dates.
- **Expected results:**
  - Raising one person's rate in the file changes the affected costs and totals; no start or finish moves (A18).
- **Execution:** pytest — `tests/acceptance_v2/test_cost.py::test_A18_rate_change`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#84](https://github.com/truffio/project-planner/issues/84) — ing rates make the total visibly incomplete

- **Preconditions & data:** Fixture `calc/A20` and a copy with a rate of 0.
- **Steps:**
  1. Build both; read totals and flags.
- **Expected results:**
  - A person with no rate makes the project total show as incomplete, naming the missing rate (A20).
  - A person with a rate of 0 gives zero cost and no warning.
- **Execution:** pytest — `tests/acceptance_v2/test_cost.py::test_A20_missing_and_zero_rate`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#85](https://github.com/truffio/project-planner/issues/85) — reporting unit changes the presentation only

- **Preconditions & data:** Fixture `calc/A25`.
- **Steps:**
  1. Build with each `cost_report_unit`; compare quantities, rates, amounts and dates.
- **Expected results:**
  - Switching the unit changes work quantities and rates shown, while every cost amount and date stays the same (A25).
- **Execution:** pytest — `tests/acceptance_v2/test_cost.py::test_A25_report_unit`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

## [#20](https://github.com/truffio/project-planner/issues/20) View the plan

### [#21](https://github.com/truffio/project-planner/issues/21) Open the viewer on a project folder and see which branch it shows

#### TO [#86](https://github.com/truffio/project-planner/issues/86) — viewer opens on any project folder and names the branch

- **Preconditions & data:** Fixture `renovation` in a temporary Git repository on branch `feature/x`.
- **Steps:**
  1. Run `planner view`; read the header.
  2. Record every network request during the test.
- **Expected results:**
  - Starting the viewer on a project folder opens the plan in a browser on the same PC.
  - The header names the folder and the checked-out branch.
  - It works with the network disconnected.
- **Execution:** Playwright — `e2e/tests/shell.spec.ts — 'opens folder and names branch'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#87](https://github.com/truffio/project-planner/issues/87) — viewer cannot change the plan

- **Preconditions & data:** Fixture `renovation` in a temporary Git repository.
- **Steps:**
  1. Hash every file.
  2. Use every view, menu entry and dialog; try dragging bars and cards.
  3. Hash again; run `git status --porcelain`.
  4. List the service's routes.
- **Expected results:**
  - After using every view, menu and dialog, the project folder's files are byte-for-byte unchanged (Git shows no change).
- **Execution:** Playwright + pytest (service) — `e2e/tests/readonly.spec.ts; tests/service/test_readonly.py`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148)), T06 ([#135](https://github.com/truffio/project-planner/issues/135))

#### TO [#88](https://github.com/truffio/project-planner/issues/88) — mpty folder explains what to do and waits

- **Preconditions & data:** Fixture `empty`.
- **Steps:**
  1. Run `planner view`; read the page.
  2. Copy `renovation` into the folder; wait.
- **Expected results:**
  - On an empty folder, the viewer shows 'No plan found' with a link to the format guide.
  - Copying a valid plan into the folder makes it appear without restarting the viewer.
- **Execution:** Playwright — `e2e/tests/empty-folder.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#22](https://github.com/truffio/project-planner/issues/22) Browse the WBS

#### TO [#89](https://github.com/truffio/project-planner/issues/89) — WBS shows the plan's hierarchy and key figures

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Expand and collapse groups; read the rows and status flags.
- **Expected results:**
  - Groups expand and collapse; WBS numbers are shown.
  - Each row shows name, sizing as entered, duration, effort, start, finish and status, with gaps and overloads flagged in the status column.
- **Execution:** Playwright — `e2e/tests/main.spec.ts — 'WBS rows'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#90](https://github.com/truffio/project-planner/issues/90) — sing a 10,000-task WBS stays fluid

- **Preconditions & data:** Generated 10k folder.
- **Steps:**
  1. Expand/collapse a group, scroll 1,000 rows; measure time to render.
  2. Manual: browse for a minute on the owner's PC.
- **Expected results:**
  - Expanding or collapsing a group and scrolling a 10,000-task WBS respond within half a second on the owner's PC (proposed bound).
- **Execution:** Playwright + manual — e2e/tests/perf.spec.ts — 'WBS 10k'
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148)), T21 ([#150](https://github.com/truffio/project-planner/issues/150))

### [#23](https://github.com/truffio/project-planner/issues/23) See the Gantt

#### TO [#91](https://github.com/truffio/project-planner/issues/91) — Gantt shows bars, milestones, groups, dependencies and non-working days

- **Preconditions & data:** Fixture `renovation` (holiday, milestone, dependencies).
- **Steps:**
  1. Read the Gantt's drawn items through the test hook; toggle dependency lines; compare a screenshot with the reviewed baseline.
- **Expected results:**
  - Each scheduled task has a bar from start to finish, each milestone a diamond, each group a span.
  - Dependency lines can be shown and hidden.
  - Weekends and holidays are shaded.
- **Execution:** Playwright — `e2e/tests/gantt.spec.ts — 'drawn items'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#92](https://github.com/truffio/project-planner/issues/92) — t dates are results, not inputs

- **Preconditions & data:** Fixture `renovation`; fixture `gaps`.
- **Steps:**
  1. Drag a bar; compare dates before and after.
  2. Open `gaps`, and trigger a recalculation; read the Gantt's marks.
- **Expected results:**
  - Dragging a bar does nothing.
  - While recalculating or with gaps, the Gantt shows that results are pending or incomplete.
- **Execution:** Playwright — `e2e/tests/gantt.spec.ts — 'results not inputs'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#24](https://github.com/truffio/project-planner/issues/24) Select a task once and see it in every view

#### TO [#93](https://github.com/truffio/project-planner/issues/93) — cting a task selects it everywhere

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Select in WBS, then in Gantt, loading per person and requirements tree; check the others.
  2. Select a task inside a collapsed group from the requirements tree.
- **Expected results:**
  - Selecting a task in the WBS highlights it in the Gantt, and the reverse (B07).
  - Selecting a task in loading per person or the requirements tree selects it in the WBS and Gantt.
  - A selected task inside a collapsed group or off screen is revealed and scrolled into view.
- **Execution:** Playwright — `e2e/tests/selection.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#25](https://github.com/truffio/project-planner/issues/25) Viewer follows file edits and branch switches

#### TO [#94](https://github.com/truffio/project-planner/issues/94) — viewer follows edits and branch switches by itself

- **Preconditions & data:** Fixture `renovation` in a temporary Git repository with a second branch.
- **Steps:**
  1. Edit a file; watch the page (no reload).
  2. `git checkout` the other branch; read header and notice.
  3. Check selection, scroll and zoom after each update.
- **Expected results:**
  - Editing a file while the viewer is open updates the views without a page reload, with a pending indication meanwhile (B03).
  - Checking out another branch shows its name and its plan, with a brief notice of the switch (B04).
  - Selection, scroll position and zoom are kept across the update when the task still exists.
- **Execution:** Playwright — `e2e/tests/live.spec.ts — 'edits and branch switches'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#95](https://github.com/truffio/project-planner/issues/95) — gent editing while the owner watches never leaves a broken view

- **Preconditions & data:** Fixture `renovation`, viewer open.
- **Steps:**
  1. Write a half-written file (truncated YAML); read the page.
  2. Write the corrected file.
  3. Write ten files within one second; count recalculations.
- **Expected results:**
  - Saving a file with an unreadable section keeps every other part of the plan visible and lists the problem.
  - Saving the corrected file restores the full plan without any action.
- **Execution:** Playwright — `e2e/tests/live.spec.ts — 'half-written file'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#26](https://github.com/truffio/project-planner/issues/26) Switch views from the View menu

#### TO [#96](https://github.com/truffio/project-planner/issues/96) — View menu switches between all views

- **Preconditions & data:** Fixture `sprints` (has every view's data).
- **Steps:**
  1. Open each view from the View menu (the views have no keyboard shortcut, #364).
  2. Edit a file and switch branch; check the view stays.
- **Expected results:**
  - Each view is reached from the View menu; Ctrl+digit does not switch views.
  - WBS only uses the full width for columns; Gantt only for the timeline.
  - The chosen view is kept when the plan updates or the branch changes.
- **Execution:** Playwright — `e2e/tests/menu.spec.ts — 'views'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#97](https://github.com/truffio/project-planner/issues/97) — View menu reaches the secondary controls

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Use Columns…, zoom in/out/fit, expand/collapse all, dependency lines from the View menu.
- **Expected results:**
  - Each of Columns…, zoom in / out / fit, expand all, collapse all and show dependency lines works from the menu.
- **Execution:** Playwright — `e2e/tests/menu.spec.ts — 'secondary controls'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#27](https://github.com/truffio/project-planner/issues/27) Inspect a task's details

#### TO [#98](https://github.com/truffio/project-planner/issues/98) — le-clicking a task explains it in full

- **Preconditions & data:** Fixture `gaps` and `renovation`.
- **Steps:**
  1. Click a row; double-click it; close with ✕ and with Esc.
  2. Double-click the effort task without people; read the banner.
  3. Double-click a costed task; read inputs, results, links and file.
- **Expected results:**
  - A single click only selects; a double-click opens the details; ✕ or Esc closes them.
  - For an effort task with no people, the banner says in plain words why it is not scheduled.
  - Inputs (sizing, dependencies, needs, assignments) show as entered, each with its source or proposer; the file is named.
  - Results show dates, duration, effort and, when available, per-person work, rate and cost adding up to the task cost; linked requirements and deliverables are listed.
- **Execution:** Playwright — `e2e/tests/details.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#28](https://github.com/truffio/project-planner/issues/28) Browse requirements as a tree with their tasks

#### TO [#99](https://github.com/truffio/project-planner/issues/99) — irements can be browsed as a tree down to the tasks

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. View → Requirements; expand the tree; select a record; select a task in it, then in the WBS.
- **Expected results:**
  - The requirements view shows needs → requirements by level → implementing WBS tasks.
  - Selecting a record shows its type, statement, parents, source, status, children, tasks and file.
  - Selecting a task there selects it in the WBS and Gantt, and the reverse.
- **Execution:** Playwright — `e2e/tests/requirements.spec.ts — 'tree and detail'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#100](https://github.com/truffio/project-planner/issues/100) — rage gaps are visible without false alarms

- **Preconditions & data:** Fixture `renovation` (one requirement without a task; 'Permit approval wait' without requirement).
- **Steps:**
  1. Turn on 'only items without coverage'; read flags and the informational list.
- **Expected results:**
  - A requirement with no implementing task is flagged, and the 'only items without coverage' filter shows exactly such items (B08).
  - 'Permit approval wait', which serves no requirement, appears in the informational list, not as a warning.
- **Execution:** Playwright — `e2e/tests/requirements.spec.ts — 'coverage'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#29](https://github.com/truffio/project-planner/issues/29) Scroll the WBS and Gantt together and the timeline sideways

#### TO [#101](https://github.com/truffio/project-planner/issues/101) — WBS and Gantt scroll together vertically

- **Preconditions & data:** Generated 1k folder.
- **Steps:**
  1. Scroll the WBS; scroll the Gantt; compare row positions.
  2. Collapse and expand a group; compare bar and row positions.
- **Expected results:**
  - Scrolling the WBS and scrolling the Gantt each move both panes by the same rows.
  - After collapsing and expanding a group, each bar is still level with its WBS row.
- **Execution:** Playwright — `e2e/tests/scroll.spec.ts — 'vertical sync'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#102](https://github.com/truffio/project-planner/issues/102) — timeline scrolls sideways on its own and keeps its place

- **Preconditions & data:** Fixture `renovation` in a temporary Git repository.
- **Steps:**
  1. Scroll the Gantt sideways; read WBS column positions.
  2. Edit a file and switch branch; read both scroll positions.
- **Expected results:**
  - Scrolling the Gantt horizontally leaves the WBS columns where they are.
  - After a file change or a branch switch, the vertical and horizontal positions are kept.
- **Execution:** Playwright — `e2e/tests/scroll.spec.ts — 'horizontal'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#30](https://github.com/truffio/project-planner/issues/30) Zoom the time axis from an on-screen control

#### TO [#103](https://github.com/truffio/project-planner/issues/103) — on-screen zoom changes the time scale only

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Use −, +, the slider, Fit and Ctrl + wheel; read the scale name and visible range; compare row and column sizes.
- **Expected results:**
  - − and + step the scale; the slider moves through Day, Week, Month and Quarter; the current scale is named.
  - Fit shows the whole project across the visible width.
  - Ctrl + mouse wheel zooms; the View menu offers the same as shortcuts.
  - Rows and columns are unchanged by zooming.
- **Execution:** Playwright — `e2e/tests/zoom.spec.ts — 'time scale only'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#104](https://github.com/truffio/project-planner/issues/104) — zoom control is the same everywhere and never hides the scale

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. In the Gantt and both loading views, read the control's position and markup; at each zoom level check the control's box does not overlap any scale label.
- **Expected results:**
  - The control is present, identical, in the lower-right corner of the Gantt, loading per person and team loading.
  - At every zoom level the date labels of the time scale are fully visible.
- **Execution:** Playwright — `e2e/tests/zoom.spec.ts — 'same control, scale visible'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#31](https://github.com/truffio/project-planner/issues/31) Choose and order the WBS columns

#### TO [#105](https://github.com/truffio/project-planner/issues/105) — owner chooses and orders the WBS columns

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Columns… → tick Effort, People, Source; untick Start; Apply.
  2. Move Status before Duration.
  3. Try to untick WBS number and Name.
  4. Show every column once.
- **Expected results:**
  - Ticking Effort, People and Source and unticking Start shows exactly that set after Apply.
  - Moving Status before Duration changes the order accordingly.
  - WBS number and Name cannot be removed.
  - Every listed column (sizing, source, duration, effort, start, finish, people, cost, structure, status, task ID, file) can be shown.
- **Execution:** Playwright — `e2e/tests/columns.spec.ts — 'choose and order'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#106](https://github.com/truffio/project-planner/issues/106) — column choice is kept and can be reset

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Change columns; stop and restart `planner view`; reload.
  2. Reset to default.
- **Expected results:**
  - After closing and restarting the viewer on the same folder, the chosen columns are shown.
  - Reset to default restores the standard set.
- **Execution:** Playwright — `e2e/tests/columns.spec.ts — 'kept and reset'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#32](https://github.com/truffio/project-planner/issues/32) See the project settings

#### TO [#107](https://github.com/truffio/project-planner/issues/107) — ect info shows the settings behind the results

- **Preconditions & data:** Fixture `calc/defaults`.
- **Steps:**
  1. Open Project info from the Project menu and from the project name; read it; try to edit.
- **Expected results:**
  - Project info opens from the Project menu and from the project name.
  - It shows project start, working weekdays and hours, working days per year, holidays, exceptions, currency, cost report unit, format version, folder and branch.
  - Settings that took their default are marked; nothing can be edited, and the file to edit is named.
- **Execution:** Playwright — `e2e/tests/project-info.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#33](https://github.com/truffio/project-planner/issues/33) Find a task by name or ID

#### TO [#108](https://github.com/truffio/project-planner/issues/108) —  jumps to any task by name or ID

- **Preconditions & data:** Fixture `renovation`.
- **Steps:**
  1. Find 'rewir'; find by ID; choose a match inside a collapsed group; find 'zzz'.
- **Expected results:**
  - Typing 'rewir' lists 'Electrical rewiring'; typing its ID lists it too.
  - Choosing a match expands its groups, scrolls it into view and selects it in every view.
  - A search with no match says there is none.
- **Execution:** Playwright — `e2e/tests/find.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#109](https://github.com/truffio/project-planner/issues/109) —  is immediate on large plans

- **Preconditions & data:** Generated 10k folder.
- **Steps:**
  1. Type a name letter by letter; measure the time for the match list to update.
  2. Manual: try it on the owner's PC.
- **Expected results:**
  - On the 10,000-task plan, the match list updates within half a second of each keystroke (proposed bound).
- **Execution:** Playwright + manual — e2e/tests/perf.spec.ts — 'find 10k'
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148)), T21 ([#150](https://github.com/truffio/project-planner/issues/150))

### [#34](https://github.com/truffio/project-planner/issues/34) See which entries could not be used, without losing the view

#### TO [#110](https://github.com/truffio/project-planner/issues/110) — d entry never hides the rest of the plan

- **Preconditions & data:** Fixture `bad-entries` (unknown dependency ID and a 25-hour day).
- **Steps:**
  1. Open the viewer; check that both panes show the whole plan and nothing covers them; read the status chip.
- **Expected results:**
  - With a dependency on an unknown ID and a 25-hour working day in the files, both panes still show the whole plan; nothing covers them (B13).
  - The status chip reads '2 items not shown' (or equivalent).
- **Execution:** Playwright — `e2e/tests/not-shown.spec.ts — 'B13'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#111](https://github.com/truffio/project-planner/issues/111) — owner can see what was not used and what was done instead

- **Preconditions & data:** Fixture `bad-entries`, viewer open.
- **Steps:**
  1. Click the status chip; read the list.
  2. Fix one entry in the file; save; read the list and the item.
- **Expected results:**
  - The list shows, for each entry, file, item, what is wrong, and 'left out' or 'default used'.
  - Fixing one entry in the file removes it from the list and restores the item, with no action in the viewer.
- **Execution:** Playwright — `e2e/tests/not-shown.spec.ts — 'list and fix'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#35](https://github.com/truffio/project-planner/issues/35) See the whole team's loading over time

#### TO [#112](https://github.com/truffio/project-planner/issues/112) — team's loading curve shows the staffing shape

- **Preconditions & data:** Fixture `calc/team` (two people at 50%, a peak period).
- **Steps:**
  1. View → Team loading; read bars; switch to % of team; read the peak label.
- **Expected results:**
  - Team loading shows a bar per period; two people at 50% in a period count as one.
  - Switching to '% of team' rescales the same bars to percentages.
  - The peak period and value are labelled.
- **Execution:** Playwright — `e2e/tests/team-loading.spec.ts — 'FTE and % of team'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#113](https://github.com/truffio/project-planner/issues/113) — med needs and sprint teams are counted visibly

- **Preconditions & data:** Fixtures `calc/team-needs` and `sprints`.
- **Steps:**
  1. Build snapshots; read the needs part and track contributions.
  2. In the browser, exclude needs.
- **Expected results:**
  - A need for 2 developers adds a separate part to the bars in its period; excluding needs removes exactly that part.
  - A track of 3 people at 100% adds 3 FTE during each of its sprints.
- **Execution:** pytest + Playwright — `tests/acceptance_v2/test_team_loading.py; e2e/tests/team-loading.spec.ts — 'needs'`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147)), T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#114](https://github.com/truffio/project-planner/issues/114) — team curve zooms and scrolls through time

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. Zoom Month → Week; scroll through the project; read bucket sizes.
- **Expected results:**
  - Zooming from Month to Week turns each bar into a week; scrolling moves through the project.
- **Execution:** Playwright — `e2e/tests/team-loading.spec.ts — 'zoom and scroll'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

## [#36](https://github.com/truffio/project-planner/issues/36) Plan technical work in sprints

### [#37](https://github.com/truffio/project-planner/issues/37) Record the technical backlog with estimates

#### TO [#115](https://github.com/truffio/project-planner/issues/115) — technical backlog is recorded with estimates

- **Preconditions & data:** Fixture `sprints` (2 epics, 6 features, 4 sub-features, pd and h estimates).
- **Steps:**
  1. Build the snapshot; read estimates, totals and provenance.
- **Expected results:**
  - A backlog of 2 epics, 6 features and 4 sub-features, estimated in days and hours, shows each estimate as entered.
  - Each epic's and feature's total equals the sum of its smallest items, counted once.
  - Each estimate shows whether it is from the source or proposed, and by whom.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_backlog_totals`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#116](https://github.com/truffio/project-planner/issues/116) — nestimated item is flagged and left out of totals

- **Preconditions & data:** Fixture `sprints` with one unestimated item.
- **Steps:**
  1. Build the snapshot; open the sprint board; read the flag and total.
- **Expected results:**
  - An item without an estimate is flagged on the sprint board, and the backlog total excludes it while saying one item is unestimated.
- **Execution:** pytest + Playwright — `tests/acceptance_v2/test_sprints.py::test_unestimated; e2e/tests/sprint-board.spec.ts — 'unestimated'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#117](https://github.com/truffio/project-planner/issues/117) — log items do not appear as WBS lines

- **Preconditions & data:** Fixture `sprints` (40 backlog items).
- **Steps:**
  1. Open the main view; list the WBS rows.
- **Expected results:**
  - With a 40-item backlog, the WBS shows the sprint series and its tracks, and none of the 40 items as rows.
- **Execution:** Playwright — `e2e/tests/main.spec.ts — 'backlog not in WBS'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#38](https://github.com/truffio/project-planner/issues/38) Define a sprint series with parallel tracks

#### TO [#118](https://github.com/truffio/project-planner/issues/118) — rint series lays out periodic sprints on parallel tracks

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. Build the snapshot; read sprint names, dates and teams per track.
- **Expected results:**
  - A series of 2-week sprints with tracks A and B, starting after a milestone, gives sprints A1, A2 … and B1, B2 … starting together, each 10 working days, without gaps.
  - Each track shows its team.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_series_layout`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#119](https://github.com/truffio/project-planner/issues/119) — r phases follow the end of the sprint series

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. Read integration testing's start.
  2. Add one sprint's worth of backlog; build again.
- **Expected results:**
  - Integration testing set to follow the series end starts the working day after the last sprint ends.
  - Adding a sprint's worth of backlog moves integration testing later by one sprint.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_phase_after_series`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#39](https://github.com/truffio/project-planner/issues/39) Know each sprint's capacity from its team

#### TO [#120](https://github.com/truffio/project-planner/issues/120) — nt capacity comes from the team and the calendar

- **Preconditions & data:** Fixture `sprints` (3 people at 100%, 10-day sprints, 80% focus, a holiday in one sprint).
- **Steps:**
  1. Build the snapshot; read capacities.
- **Expected results:**
  - A track of 3 people at 100% in a 10-day sprint has 30 pd capacity; with an 80% focus factor, 24 pd, and the factor is shown.
  - A sprint containing a holiday has one day less per person.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_capacity`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

#### TO [#121](https://github.com/truffio/project-planner/issues/121) — ack with nobody on it is flagged, not guessed

- **Preconditions & data:** Fixture `sprints` with a track without people.
- **Steps:**
  1. Build the snapshot; read the track's capacity and flags.
- **Expected results:**
  - A track with no people shows no capacity and a flag; no default team size is assumed.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_track_without_people`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#40](https://github.com/truffio/project-planner/issues/40) Place items in sprints and see each sprint's load

#### TO [#122](https://github.com/truffio/project-planner/issues/122) —  sprint's load is shown against its capacity

- **Preconditions & data:** Fixture `sprints` (B11: 22, 24 and 26.5 pd against 24 pd).
- **Steps:**
  1. Build the snapshot; read load states.
  2. Open the sprint board and the Gantt; read the flags.
- **Expected results:**
  - Sprints holding 22, 24 and 26.5 pd against 24 pd capacity read 'room for 2 pd', 'full' and 'over capacity' respectively (B11).
  - The overloaded sprint is flagged on the board and on its Gantt bar.
  - Items not placed stay in the backlog column.
- **Execution:** pytest + Playwright — `tests/acceptance_v2/test_sprints.py::test_B11_loads; e2e/tests/sprint-board.spec.ts — 'B11'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#123](https://github.com/truffio/project-planner/issues/123) — ing an item twice is reported

- **Preconditions & data:** Fixture `sprints` with an item placed in A2 and B3.
- **Steps:**
  1. Run `check_folder`; build the snapshot; read both sprint totals.
- **Expected results:**
  - An item placed in A2 and B3 is reported, naming both sprints, and counted in neither total until fixed.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_placed_twice`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#41](https://github.com/truffio/project-planner/issues/41) Know how many sprints are needed and when development ends

#### TO [#124](https://github.com/truffio/project-planner/issues/124) — toolkit tells how many sprints are needed and when development ends

- **Preconditions & data:** Fixture `sprints` (B12: 274 pd, capacities 24 and 16 pd).
- **Steps:**
  1. Build the snapshot; read sprints needed, end date, placements.
  2. Open the sprint board; compare forecast and explicit styling.
- **Expected results:**
  - With 274 pd of estimated backlog and capacities of 24 and 16 pd per sprint, the board shows the number of sprints needed per track and the end date (B12).
  - Explicit placements stay where they are; the rest fills the following sprints in backlog order.
  - Forecast sprints and forecast placements look different from explicit ones.
- **Execution:** pytest + Playwright — `tests/acceptance_v2/test_sprints.py::test_B12_forecast; e2e/tests/sprint-board.spec.ts — 'forecast'`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147)), T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#125](https://github.com/truffio/project-planner/issues/125) — ing the backlog moves the end of development and what follows

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. Build; add items worth one more sprint on the track that finishes last; build again; compare series end and dependants.
- **Expected results:**
  - Adding items worth one more sprint on the track that finishes last adds one sprint to its forecast, moves the series end by one sprint length, and moves integration testing, acceptance and go-live by the same amount.
- **Execution:** pytest — `tests/acceptance_v2/test_sprints.py::test_backlog_growth_moves_dependants`
- **Run by:** T18 ([#147](https://github.com/truffio/project-planner/issues/147))

### [#42](https://github.com/truffio/project-planner/issues/42) See sprint series in the WBS and Gantt

#### TO [#126](https://github.com/truffio/project-planner/issues/126) — nts appear in the Gantt as one row per track

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. Open the main view; read the series group, track rows and sprint bars through the Gantt test hook; compare a screenshot.
- **Expected results:**
  - The series is a WBS group; tracks A and B are two rows; row A holds bars A1 … A7 side by side.
  - Each bar shows its load against capacity; overloaded sprints are marked.
  - Dependencies on the series start or end are drawn like other dependencies.
- **Execution:** Playwright — `e2e/tests/sprints-gantt.spec.ts`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

### [#43](https://github.com/truffio/project-planner/issues/43) Browse the backlog and sprints on the sprint board

#### TO [#127](https://github.com/truffio/project-planner/issues/127) — sprint board shows how the technical work is packaged

- **Preconditions & data:** Fixture `sprints`.
- **Steps:**
  1. View → Sprint board; read the summary, backlog column and grid; scroll sideways; select an item.
- **Expected results:**
  - The summary line gives sprint length, tracks, total backlog, capacity per sprint per track, sprints needed and the development end.
  - The backlog column lists unplaced items by epic and feature with estimates; unestimated ones are flagged.
  - Sprints are laid out with tracks as rows and sprints as columns in time order, each with dates, load bar and cards; later sprints are reached by scrolling sideways.
  - Selecting an item shows its details.
- **Execution:** Playwright — `e2e/tests/sprint-board.spec.ts — 'board'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

#### TO [#128](https://github.com/truffio/project-planner/issues/128) — sprint board cannot be used to change the plan

- **Preconditions & data:** Fixture `sprints` in a temporary Git repository.
- **Steps:**
  1. Drag a card; check files with `git status`.
  2. Move an item to another sprint in the file; save; read the board.
- **Expected results:**
  - Dragging a card does nothing, and no file changes.
  - Moving an item to another sprint in the file moves its card on the board without any action.
- **Execution:** Playwright — `e2e/tests/sprint-board.spec.ts — 'read only'`
- **Run by:** T19 ([#148](https://github.com/truffio/project-planner/issues/148))

## Manual checklist

Run by the owner with the coordinator in T21.

- [ ] TO #44: a fresh agent given only the format guide writes a garage-conversion plan that `planner check` accepts and the viewer shows sensibly.
- [ ] TO #48: a plan file reads clearly in a text editor; a Git diff of an estimate change is one readable line.
- [ ] TO #90: browsing the 10,000-task plan for a minute feels fluid on the owner's PC.
- [ ] TO #109: find on the 10,000-task plan feels immediate.
- [ ] Each screen compared with its agreed wireframe (S1–S9): nothing missing, nothing extra.
