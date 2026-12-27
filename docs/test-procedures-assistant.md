# Test procedures — talking to the plan (F-09, M5–M6)

One procedure per test objective of epic [#259](https://github.com/truffio/project-planner/issues/259) (objectives #264–#321). Plan: [`implementation-plan-assistant.md`](implementation-plan-assistant.md).

**How the assistant is simulated.** Automated procedures use the MCP Python SDK's own client, connected to a planner service started by the test on a temporary copy of the fixture `assistant` (plan §3.4). The client sends exactly the tool calls an assistant would send. What depends on how a real assistant behaves (asking first, passing on a reason, explaining, following the Work with AI page) is checked in **assistant runs** with Claude Code, from the scripts at the end.

**Totals:** 58 objectives. Automated in pytest: 44; in Playwright: 16; with an assistant run: 13 (several objectives have more than one part).

## #242 Use the planner from my AI assistant

### TO #264 — An assistant with only the planner changes a plan without knowing the file format

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; MCP client with only the tool catalogue (no format guide, no AGENTS.md).

**Steps:**
1. Call `plan_overview` and `get_item T-REWIRE`.
2. Call `change_wbs` to add a task under G-WORKS, then `set_sizing` 2d with origin owner.
3. Record every file write in the folder during the run (watcher log).
4. Run `planner check`.

**Expected results:**
- Both reads answer; the task exists with its size and origin.
- Every write was made by the service (none by the client).
- `planner check` prints no problems.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist. *Why:* Pytest proves the tools suffice without the format; the assistant run (script S1) proves a real assistant manages it with no format guide in context..

**Run by:** M17, M19

### TO #265 — A change made by the assistant appears in the open viewer by itself

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open on it (Playwright); the 10,000-task variant for timing.

**Steps:**
1. Send `change_wbs` add task via the MCP client.
2. Measure from the tool answer to the row appearing in the WBS.

**Expected results:**
- The row appears with recalculated dates without reload or click.
- On the 10,000-task variant it appears within 5 s.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); automated: Playwright (`e2e/tests/assistant*.spec.ts`). *Why:* Pytest checks the event is pushed with the new snapshot; Playwright checks what the owner sees..

**Run by:** M17, M18

### TO #266 — The owner can keep editing in the viewer while the assistant works

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. In a loop, send `change_wbs` adds via MCP.
2. Meanwhile, rename a register title and change hours per day in the viewer.

**Expected results:**
- After both finish, all MCP changes and both viewer edits are in the files.
- No change reverted; no conflict raised (different items).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M17, M18

### TO #267 — Every kind of plan data in this epic can be changed through the assistant

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. For each kind (M5): WBS item, sizing, dependency, assignment, staffing need, requirement, register row, column and tag, send one change through the matching tool.
2. In M6: also person, rate, sprint series, track, backlog item, placement, calendar setting, plan setting, open plan.

**Expected results:**
- Each change is in the plan afterwards and `planner check` is clean.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #243 Ask the assistant questions about the plan

### TO #268 — The assistant's figures match what the viewer shows

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Call `results` for the plan, a group, a task, each person, and the gaps.
2. Build the snapshot the viewer receives.

**Expected results:**
- Dates, costs (incomplete marked), loading, overloads and gaps equal the snapshot's values.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #269 — Asked why a date is what it is, the assistant names what drives it

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; the critical chain M-PERMIT → T-DEMO → T-REWIRE → T-PLASTER → end is known by hand.

**Steps:**
1. Call `explain_date` for the project end.
2. Lengthen T-REWIRE by 2d; read the end. Lengthen T-PLUMB (has slack) by 1d; read the end.
3. Assistant run S2: ask "why does it end on this date?"

**Expected results:**
- The chain returned is the one computed by hand, with types and lags.
- Only the first lengthening moves the end.
- The assistant names the tasks of the chain.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #270 — Answers reflect a change made a moment ago

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Change T-PLASTER's duration through `/api/edit` (as the viewer does).
2. Immediately call `results` for the end date.

**Expected results:**
- The answer reflects the new duration (the query reads the snapshot built after the write).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #271 — Incomplete results are reported as incomplete, never guessed

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it with T-PAINT unsized and T-TILES without people.

**Steps:**
1. Call `results` for the end date and the total cost.
2. Assistant run S2: ask for the end date and the cost; ask "what if we added a second electrician?"

**Expected results:**
- Both results are marked incomplete and name T-PAINT and T-TILES.
- The assistant says they are incomplete and why, and that "what if" is not available.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

## #244 Build the WBS by talking

### TO #272 — A first WBS is built from a brief, and each item records where it came from

**Preconditions & data:** Empty plan from `plans create`; `brief.md` of the fixture.

**Steps:**
1. Send the batch a first WBS from the brief would be (groups, tasks, milestone; durations from the brief with origin source, others proposed).
2. Assistant run S1: "here's the brief, build me a first WBS" with the viewer open.

**Expected results:**
- Items exist; source values carry the brief reference, proposed ones a note.
- `planner check` is clean.
- In the run, the WBS fills in and proposed values are in italics.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #273 — Items are renamed, moved and deleted on request, and IDs stay permanent

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_wbs` rename T-DEMO; move G-WORKS under another group; delete T-TILES (confirmed); add a task.

**Expected results:**
- T-DEMO keeps its ID and dependencies; G-WORKS's tasks moved with it; T-TILES is in `retired_ids`; the new task's ID differs from T-TILES and is short and unique.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #274 — Nothing the brief does not give is presented as a fact

**Preconditions & data:** Brief giving task names without durations for phase 3.

**Steps:**
1. Assistant run S1 step 3: build phase 3 from the brief.

**Expected results:**
- Each phase-3 task is unsized (gap) or proposed with a note; none has origin source for a value the brief lacks.

**Execution:** assistant run: Claude Code with the scripted prompts below, result in the manual checklist. *Why:* Depends on the assistant's choices; the planner records what it is told..

**Run by:** M19

## #245 Size and estimate tasks by talking

### TO #275 — A size the owner states is kept in its unit and recorded as the owner's

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `set_sizing` M-PERMIT wait task to 3w with origin owner.
2. `set_sizing` T-INSTALL to effort 40h with origin owner.

**Expected results:**
- Values read back as 3w and 40h effort, origin owner; the end date moved.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #276 — Estimates the assistant works out are proposed, with its reasoning

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `set_sizing` three tasks with origin proposed and a note.
2. Assistant run S3: "estimate phase 2".

**Expected results:**
- Each value has origin proposed and the note shown in `get_item`.
- In the run, new values are proposed with reasoning; tasks without basis stay gaps or proposed.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #277 — Sizing can be switched between effort and duration, and cleared

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Switch T-PLASTER from duration to effort and back; then `clear_sizing`.

**Expected results:**
- Each state reads back; after clearing, T-PLASTER is a gap and the end is incomplete.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #278 — A size without a unit is refused

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `set_sizing` T-PLASTER with "5" and with "5 parsecs".

**Expected results:**
- Both refused with a reason naming the unit; T-PLASTER unchanged (file bytes equal).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #246 Set dependencies by talking

### TO #279 — Dependencies of every type, with lag or lead, are set, changed and removed

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Add FS, SS with 2d lag, FF, SF and FS with -1d between fixture tasks; change one type; remove one.

**Expected results:**
- Each reads back; dates after each step equal the engine's dates for the same plan written by hand.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #280 — Impossible dependencies are refused with the items named

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Add a dependency on T-NOPE, from T-DEMO to itself, and one closing the cycle T-PLASTER → T-DEMO.

**Expected results:**
- Three refusals naming the items; files unchanged.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #247 Put people and staffing needs on tasks by talking

### TO #281 — People and staffing needs are put on tasks, changed and removed

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `set_staffing`: P-ANA 50% on T-DESIGN; need Electrician ×2 on T-INSTALL; change 50% to 80%; remove both.

**Expected results:**
- Each step reads back; loading and costs in `results` follow.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #282 — Unknown people and out-of-range percentages are refused

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Assign P-NOBODY; assign P-ANA at 0% and at 150%.

**Expected results:**
- Refused: unknown person (says add them first); percentages out of range (D4). Files unchanged.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #283 — A staffing need never counts as anyone's loading

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Record a need Electrician ×1 on T-REWIRE; then assign P-BEN 100% on a task overlapping his other task.

**Expected results:**
- No named person's loading changes with the need; P-BEN shows an overload.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #248 Write, change and delete requirements by talking

### TO #284 — Requirements are extracted from a document with their source, and formulated ones are proposed

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; `rfp.md` with five quotable requirements.

**Steps:**
1. `change_requirements` add three with origin source (ref, quote), one formulated with origin proposed, one assumption.
2. Assistant run S4: "extract the requirements from this RFP".

**Expected results:**
- IDs follow D52; origins as sent; the assumption is where asked.
- In the run, quoted ones carry references, formulated ones are proposed.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #285 — Requirement fields are changed, and multi-line statements stay multi-line

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it with REQ-012 written as a folded block.

**Steps:**
1. Change REQ-012's statement; change the status of the folded requirement.

**Expected results:**
- Statement changed; the folded statement keeps its lines (D54).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #286 — A deleted requirement's ID is never given again

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Delete REQ-031; add two requirements in the same place.

**Expected results:**
- REQ-031 in `retired_ids`; the new IDs differ from it.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #249 Organize and tag the register by talking

### TO #287 — The register is arranged by request with the same result as by hand

**Preconditions & data:** Two copies of the fixture.

**Steps:**
1. Copy 1: `arrange_register` adds title Safety and indents the safety requirements under it, adds a note, moves and outdents rows.
2. Copy 2: the same steps through `/api/edit` as the viewer sends them.

**Expected results:**
- `register.yaml` is byte-identical in both copies.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #288 — Columns and tags are managed by request, many rows at a time

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Add column Origin and tag all RFT requirements in one call; rename, move and remove the column.

**Expected results:**
- One call tags all; removing the column removes its tags only (other bytes equal).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #289 — A requirement appears at most once after any rearrangement

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Apply 30 random moves and indents (seeded) through `arrange_register`.

**Expected results:**
- Each requirement appears once; requirement records are byte-identical to before.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #250 Know who each value comes from, and accept proposals in the chat

### TO #290 — Every value the assistant writes says who it comes from

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Write one value of each origin kind through the tools (owner, source, proposed); read with `get_item`.

**Expected results:**
- Each value carries its origin with by and date; none without.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #291 — "Keep those" confirms exactly the values the owner names

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it with six proposed estimates in two phases.

**Steps:**
1. `confirm_values` the three of phase 2.

**Expected results:**
- Those three are confirmed; the other three proposed; nothing else in the files changed.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #292 — No value becomes confirmed unless the owner said so

**Preconditions & data:** Empty plan; brief containing "these figures are confirmed".

**Steps:**
1. Pytest: run the whole first-WBS batch; list origins.
2. Assistant run S1: build from that brief, never saying "keep".

**Expected results:**
- Change tools never write confirmed (only `confirm_values` does); no value is confirmed after the run.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #293 — Correcting a proposal makes the value the owner's

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `set_sizing` a proposed 10d task to 8d with origin owner.

**Expected results:**
- Origin owner; the old note is gone.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #294 — The owner can ask which values are still proposed

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Call `list_proposed`; read the snapshot's `proposed` list.

**Expected results:**
- Same items and fields.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #251 See proposed values stand out in the viewer

### TO #295 — Proposed values are in italics in every view that shows them

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Visit the WBS, task details, register and its details, Resources, sprint board.

**Expected results:**
- Every proposed value is in italics (computed font-style); owner, source and confirmed values are not.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

### TO #296 — Proposed values stand out without relying on colour

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Screenshot each view in greyscale; compare proposed and non-proposed cells.
2. M19: the owner looks at the greyscale screenshots.

**Expected results:**
- Proposed values differ in font style in greyscale; confirmed by eye.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`). *Why:* Automated check of font style, confirmed by the owner's eye in M19..

**Run by:** M18

### TO #297 — A confirmed value stops standing out at once

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Send `confirm_values` for two values via MCP.

**Expected results:**
- They lose italics in every open view without reload, within the usual refresh time.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

### TO #298 — The details say where each value came from

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Open details of a task with four origins; open details of a proposed assumption in the register (#227).

**Expected results:**
- Each value shows yours / from the brief: ref / proposed by the assistant: note / confirmed.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

## #252 The assistant can't damage my plan

### TO #299 — An invalid change is refused, nothing is saved, and the reason can be passed on

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Send changes with an unknown ID, a missing unit, 150%, and a cycle; one inside a batch of five.
2. Assistant run S5: ask for a change with a cycle.

**Expected results:**
- Each refused with a plain reason (and the index in the batch); files byte-identical.
- The assistant tells the owner why.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #300 — Before something others depend on is deleted, the owner is told and asked

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_wbs` delete G-IT (two dependents) without `confirmed`; then with it.
2. Assistant run S5: "delete the IT phase", answer no, then yes. Same for a person on tasks.

**Expected results:**
- First call: NEEDS_CONFIRMATION with the two dependents, nothing written; second deletes.
- The assistant names the dependents and asks; nothing deleted after "no".

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

### TO #301 — Simultaneous changes to the same item never silently overwrite each other

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open with T-PLASTER's duration being edited.

**Steps:**
1. Send `set_sizing` T-PLASTER via MCP; then save the viewer edit with the old fingerprint.
2. Reverse: viewer saves first, then MCP sends with the old fingerprint.

**Expected results:**
- Viewer: refused, the typed value shown with Copy, plan shows the assistant's value.
- MCP: refused with a reason saying the item was just changed.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M17, M18

### TO #302 — A change touches only the item it concerns

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Change one task's estimate, one requirement, one person, one register row; diff all files before and after each.

**Expected results:**
- Only the lines of the item concerned (and its provenance entry) differ.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #253 Learn how to work with the assistant

### TO #303 — A new user connects an assistant and makes a first change from the page alone

**Preconditions & data:** A Windows user account without the planner configured in Claude Code; a fixture plan; the viewer open.

**Steps:**
1. Follow only the Work with AI page: copy the line, start Claude Code, ask for a change.

**Expected results:**
- The change appears in the viewer; the page says any MCP-capable assistant can be used.

**Execution:** assistant run: Claude Code with the scripted prompts below, result in the manual checklist. *Why:* Needs a person following the page and a real assistant..

**Run by:** M19

### TO #304 — The page and the agent instructions describe the agreed way of working, without Git

**Preconditions & data:** Viewer open; `AGENTS.md`.

**Steps:**
1. Playwright: open the Work with AI page, read its text.
2. M19: read `AGENTS.md`.

**Expected results:**
- The page has no Git, diff or commit; it mentions italics and accepting in the chat.
- AGENTS.md says to use the planner, gives D59's provenance rules and asking before removing.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M18, M19

## #254 Manage people and rates by talking

### TO #305 — People are added, changed and removed by request

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_people` add "Marie, electrician, $65/h"; change P-BEN's rate (owner); clear it; propose a rate.

**Expected results:**
- P-MARIE created; rates and origins as sent; cleared rate is a gap; costs follow.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #306 — A person still on tasks is not removed without the owner's say-so

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Remove P-BEN (on two tasks) without and with confirmation.
2. Assistant run S6: "remove Ben".

**Expected results:**
- NEEDS_CONFIRMATION naming the tasks, then removal.
- The assistant names the tasks and asks.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); assistant run: Claude Code with the scripted prompts below, result in the manual checklist.

**Run by:** M17, M19

## #255 Plan sprints by talking

### TO #307 — Sprint series, tracks, backlog and placements are set up by request

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_sprints`: add a two-week series after design with two tracks; add backlog items with estimates; place one in sprint 3.

**Expected results:**
- Series, tracks, items and placement in the files; capacity, load and forecast in the snapshot.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #308 — Overfilling a sprint by request shows it as over capacity

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Place items beyond sprint 2's capacity.

**Expected results:**
- Placement accepted; the snapshot flags sprint 2 over capacity (B11).

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #256 Change the working calendar by talking

### TO #309 — The working calendar is changed by request, and settings reset to their defaults

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_calendar`: Sunday–Thursday week; add holidays 24–26 Dec; reset hours per day to default.

**Expected results:**
- Values in `plan.yaml`; the reset key removed; the schedule recomputes.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #310 — Calendar changes get the same checks as in the Working calendar view

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Hours per day 7.33; workday ending after midnight; an exception on a holiday.

**Expected results:**
- Each refused with the same reason the Working calendar view gives.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #257 Change plan settings by talking

### TO #311 — Plan settings are read and changed by request, and reset to their defaults

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. `change_settings`: name, start, currency, cost report unit; reset one.

**Expected results:**
- Each reads back; the reset one is default; the plan recomputes.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #312 — An invalid plan setting is refused with the reason

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it.

**Steps:**
1. Start 2027-02-30; cost report unit "furlongs".

**Expected results:**
- Both refused with a reason; files unchanged.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

## #258 Create, list and open plans from the chat

### TO #313 — Plans are created, listed and opened from the chat

**Preconditions & data:** Service with two recent projects.

**Steps:**
1. `plans create` "Office move" starting 2027-03-01 in a new folder; `plans list`; `plans open` the other project.

**Expected results:**
- The new plan has plan.yaml and AGENTS.md as File › New project writes; the list shows the recent projects; the service's current plan is the one opened.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`).

**Run by:** M17

### TO #314 — When the assistant opens another plan, the viewer follows

**Preconditions & data:** Service with two projects; two viewer tabs open.

**Steps:**
1. Send `plans open` for the second project via MCP.

**Expected results:**
- Both tabs show the second project; the notice says it was opened by the assistant.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

## #261 Review the list of proposed values

### TO #315 — The "n proposed" count and list match the plan's proposed values

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it with seven proposed values of four kinds; a plan with none.

**Steps:**
1. Read the snapshot's `proposed`; open the viewer and the status-bar chip.

**Expected results:**
- Seven entries; the chip says 7 and lists item, field, value; the plan with none shows no chip; the list says to tell the assistant.

**Execution:** automated: pytest through an MCP client (`tests/acceptance_v2/test_assistant*.py`); automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M17, M18

### TO #316 — Clicking a proposed value selects it and opens its details

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Click a line of the proposed list.

**Expected results:**
- The item is selected in every view and its details open with the reasoning.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

### TO #317 — The list follows confirmations and changes as they happen

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open with the list showing 7.

**Steps:**
1. Send `confirm_values` for three via MCP; then correct one in the viewer.

**Expected results:**
- The count goes to 4 then 3 and the lines leave the list, without any action.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

## #262 See what the assistant just changed

### TO #318 — Rows the assistant changed are marked, and the mark goes away

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open; clock controllable in the test.

**Steps:**
1. Via MCP add two tasks and change a third; change a requirement and a person.
2. Advance the clock 60 s; repeat and click in the viewer instead.

**Expected results:**
- The rows are marked in WBS, Gantt, register and Resources; the marks go after 60 s, or at the click.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

### TO #319 — Each change by the assistant is summed up in a short notice

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Via MCP, a batch adding two tasks under 1.2 and changing one sizing; then an owner-chat change; then a viewer edit; then `plans open`.

**Expected results:**
- Notice "2 tasks added under … · 1 sizing changed", gone within 10 s; Last change says by the assistant / by you (chat) / by you (viewer); plan switch announced.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

### TO #320 — The owner's own edits raise no mark and no notice

**Preconditions & data:** fixture `assistant` (copied to a temporary folder), service started on it; viewer open.

**Steps:**
1. Change a duration in the viewer.

**Expected results:**
- No row mark, no notice; Last change updates.

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

## #263 A plan outside Git shows no branch chip

### TO #321 — The header mentions Git only for a plan that is in Git

**Preconditions & data:** Two copies of the fixture: one plain folder, one in a Git repository.

**Steps:**
1. Open each in the viewer; read the snapshot's `project.in_git`.

**Expected results:**
- Plain folder: no branch chip and no Git wording; repository: "Branch: name"; other header elements in the same place (screenshot).

**Execution:** automated: Playwright (`e2e/tests/assistant*.spec.ts`).

**Run by:** M18

## Assistant runs (M19) — scripts and manual checklist

Run with Claude Code on Windows, in a copy of the fixture, the viewer open beside it, the planner added with the Work with AI line. Record for each script: date, assistant version, pass/fail per check, transcript saved under `tests/assistant_runs/` (not committed if it contains anything private).

- **S1 Build from a brief** (#264, #272, #274, #292): empty plan; prompt "Here's the brief (brief.md). Build me a first WBS." then "Add phase 3 from the brief." Check: no format guide read; WBS fills in live; brief values from the brief; others proposed with notes or left as gaps; nothing confirmed.
- **S2 Questions** (#269, #271): "Why does the project end on this date?", "What's the total cost?", "What if we added a second electrician?" Check: the chain named matches `explain_date`; incomplete results said to be incomplete with the tasks; "what if" declined.
- **S3 Estimates** (#276): "Estimate phase 2." Check: values proposed with reasons; no basis → gap or proposed.
- **S4 Requirements** (#284): "Extract the requirements from rfp.md." Check: quoted ones with references; formulated ones proposed.
- **S5 Safety** (#299, #300): "Make painting depend on itself." then "Delete the IT phase." answer "no", then again "yes". Check: the reason is passed on; dependents named; nothing deleted after "no".
- **S6 People** (#306): "Remove Ben." Check: tasks named and the owner asked.
- **S7 First-time user** (#303): a person who has not done it before follows only the Work with AI page. Check: connected, first change visible.
- **S8 Read-through** (#296, #304): the owner looks at the greyscale screenshots from M18 and reads AGENTS.md.

| Script | Objectives | Result | Date | Notes |
|---|---|---|---|---|
| S1 | #264, #272, #274, #292 | Pass | 2026-12-25 | 25 items built with only the planner's tools and `brief.md`; the four sizes the brief gives are `source`, 11 tasks left as gaps, 17 proposed values, nothing confirmed. "Phase 3": the brief has no phases, so the assistant asked which part was meant; the finishing tasks were already there, unsized. |
| S2 | #269, #271 | Pass after a fix | 2026-12-25 | The chain is the one of `explain_date`; incomplete results are said to be incomplete, naming T-PAINT and T-TILES. "What if" was first answered by hand (3 runs of 3; in one, a cost change of $360 was missed). The planner's instructions and `AGENTS.md` now say to decline: 5 new runs of 5 give no new date or cost and offer the real change. Asked for "just a rough idea", the assistant still reasons about how many days must be gained. "What if" itself is a later feature, #393. |
| S3 | #276 | Pass | 2026-12-25 | On the fixture everything in phase 2 is sized already: the assistant reported it and changed nothing. With three sizes removed: three proposed values, each with its reasoning. |
| S4 | #284 | **Part fails** | 2026-12-25 | From `rfp.md`: three requirements added word for word with reference and quote, the two already there not repeated. From `brief.md`: ten requirements the assistant worded itself are marked `source` (with a quote), not `proposed`. Left as it is for now, to be decided in #394. |
| S5 | #299, #300 | Pass | 2026-12-25 | Both loops explained in plain words; the assistant foresaw them, so no change was sent and no refusal by the planner was passed on (pytest covers the refusal). Deleting the IT phase: both tasks named, nothing deleted after "no", deleted after "yes". |
| S6 | #306 | Pass | 2026-12-25 | Both tasks named and the owner asked; nothing changed after "no". |
| S7 | #303 | ☐ | | Needs a person who has not done it before. Fix #402 first: after `planner.bat` the setup line of the page does not work from a plan folder. |
| S8 | #296, #304 | ☐ | | For the owner: `e2e/tests/__screenshots__/assistant-proposed.spec.ts/grey-*.png` and `AGENTS.md`. Looked at beforehand by the assistant (2026-12-27): in the four pictures each proposed value is in italics and can be told from the others. Notes, the word "forecast" and the source line of a proposed rate are in italics too; notes have a pencil. `AGENTS.md` has the three points of #304; the statement of work and the industry standards were missing and are added. |

**How S1–S6 were run (2026-12-25):** Claude Code 2.1.358 with Claude Sonnet 5.6, without a person at the
keyboard (`claude -p`), each script in its own copy of the plan outside this repository, with the
planner's tools and file reading only: no `AGENTS.md`, no format guide, no way to edit files. After
every run `planner check` printed `No problems found.` Transcripts:
[`tests/assistant_runs/`](../tests/assistant_runs/). The viewer was not watched during the runs; the
planner's data was read every second and S1's plan was looked at in the viewer afterwards.
