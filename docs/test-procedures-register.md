# Test procedures — requirements register (M4)

One procedure per test objective (#174–#207), grouped by feature. They use these fixtures, created by R01 in `tests/fixtures/plans/`:
- `register`: 41 requirements and 2 assumptions (ASM-001, ASM-002), the titles Commercial, Project › Schedule, Technical › Reading room, one note, the columns Origin and Category, and the two unarranged requirements TEC-031 and TEC-032. This is the S8 example content.
- `legacy-requirements`: `requirements/L0.md` and `L1.md`, `Type`, `Parent(s)` and task `requirements:`.
- `renovation` and `sprints`, converted to the new layout.

**Execution:**
- **pytest:** `tests/acceptance_v2/test_register*.py` (R12) drives the CLI, the service app (`httpx`) and the files in a temporary Git clone of the fixture.
- **Playwright:** `e2e/tests/register*.spec.ts` (R14) drives `planner view` in Chrome with the existing `e2e/helpers` (temporary copy, Git, `startPlanner`).
- **Manual:** the checklist at the end (R15).

---

## #159 See requirements as a register

**TO #174 — The register shows requirements, titles and notes as arranged**
- *Preconditions:* `register` fixture; viewer open on View ▸ Requirements.
- *Steps:*
  1. Read the row order and indents.
  2. Collapse *Reading room*, then expand it.
  3. Right-click PRJ-004 and choose *Show more info* (#365).
- *Expected:*
  - The rows match `register.yaml` in order and indent (aria-level).
  - Titles are bold with a toggle, notes are marked, and requirements show their ID.
  - The collapsed title shows *(6)* and hides its rows.
  - The details panel lists ID, Level, Requirement type, Statement, Source, Status and Rationale.
- *Execution:* automated, Playwright `register-view.spec.ts`, plus a screenshot compared with the S8 wireframe at R13.
- *Run by:* R14.

**TO #175 — New requirements appear at the bottom, each exactly once**
- *Preconditions:* (a) `register` fixture with `rows` emptied; (b) `register` fixture as is.
- *Steps:*
  1. Build the snapshot for (a).
  2. For (b), append REQ-900 to `requirements.yaml`.
- *Expected:*
  - (a): every requirement appears unindented, in file order.
  - (b): REQ-900 comes last, unindented, with `arranged: false`, and no counter or marker field exists in the snapshot.
  - Every ID appears exactly once in `register.rows`.
- *Execution:* automated, pytest `test_register_view.py`.
- *Run by:* R12.

**TO #176 — A register entry for a missing requirement is left out and reported**
- *Preconditions:* `register` fixture, with a row `{req: GONE-001}` added.
- *Steps:* `planner check`, and build the snapshot.
- *Expected:*
  - `check` reports `REGISTER_UNKNOWN_ID` with the file, line and `GONE-001`.
  - The snapshot has no row for it and lists it in the not-shown items; all other rows are present.
- *Execution:* automated, pytest `test_register_view.py`.
- *Run by:* R12.

**TO #177 — The register shows no tasks or coverage**
- *Preconditions:* the `renovation` fixture, converted.
- *Steps:* open the Requirements view, and read the status bar.
- *Expected:*
  - No task rows, "no task", "without task", "coverage" or "tasks without requirement" text.
  - The status bar shows only requirement, title and note counts.
  - The snapshot has no `uncovered` or coverage fields.
- *Execution:* automated, Playwright `register-view.spec.ts` and pytest `test_register_view.py`.
- *Run by:* R14, R12.

## #160 Add titles and notes to the register

**TO #178 — The owner adds, renames and deletes titles and notes**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Select COM-002, choose Title and click + Element, then type "Payment terms" and press Enter.
  2. Add a note in the same way.
  3. Double-click the new title and rename it "Payments".
  4. Delete the "Commercial" title.
  5. Reload.
- *Expected:*
  - The title and note appear where they were inserted, and the rename shows.
  - After the delete, COM-001 and COM-002 are one level shallower and still present.
  - After reload everything is the same, and `register.yaml` shows the changes.
- *Execution:* automated, Playwright `register-arrange.spec.ts`.
- *Run by:* R14.

**TO #179 — Titles and notes are never mistaken for requirements**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. As an agent, append `- {title: Agent title}` and `- {note: Agent note}` to `register.yaml`.
  2. Build the snapshot and run `planner check`.
  3. Add, rename and delete a title through `planner edit`.
- *Expected:*
  - Both rows are in `register.rows` with kind title or note and no `id`.
  - `counts.requirements` is unchanged.
  - `requirements.yaml` is byte-identical before and after step 3.
- *Execution:* automated, pytest `test_register_edit.py`.
- *Run by:* R12.

## #161 Arrange the register

**TO #180 — The owner moves rows and indents several at once**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Shift-click PRJ-004 to PRJ-010 (already one level under Schedule), then click Outdent.
  2. Click Indent; then click Indent again (refused: deeper than one level below the row above, nothing changes).
  3. Move the "Schedule" title down with Alt+↓.
- *Expected:*
  - All selected rows change indent together, and the refused indent changes nothing.
  - "Schedule" moves with its nested rows.
  - `requirements.yaml` is unchanged (`git diff` is empty for it).
- *Execution:* automated, Playwright `register-arrange.spec.ts`.
- *Run by:* R14.

**TO #181 — The outline stays well formed**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Run `planner edit indent-rows` on a row already one level deeper than the row above.
  2. Run `move-rows` with PRJ-004 to the end.
- *Expected:*
  - Step 1 makes no change and reports why.
  - After step 2, PRJ-004 appears once, at the end; `register.yaml` contains it once.
- *Execution:* automated, pytest `test_register_edit.py`.
- *Run by:* R12.

**TO #182 — The arrangement is kept in the plan files**
- *Preconditions:* `register` fixture in a Git clone.
- *Steps:*
  1. In the viewer, indent two rows.
  2. Stop and restart the viewer.
  3. Clone the repository to a second folder (after a commit) and build its snapshot.
- *Expected:*
  - Same arrangement after the restart and in the second clone.
  - `git diff register.yaml` shows exactly the two changed lines.
- *Execution:* automated, Playwright `register-arrange.spec.ts` for the restart, and pytest `test_register_files.py` for the clone and the diff.
- *Run by:* R14, R12.

## #162 Tag rows in columns I define

**TO #183 — The owner defines columns and tags any row**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Click + in the header and add "Responsible".
  2. Rename it "Owner" from the header menu, then move it left.
  3. Type "Ana" on a requirement, "City" on a title and "x" on a note; change one and clear one.
- *Expected:*
  - The column is added, renamed and moved.
  - The values show on all three row kinds, and the cleared cell is empty.
  - `register.yaml` columns and tags match, and `requirements.yaml` is unchanged.
- *Execution:* automated, Playwright `register-fields.spec.ts`.
- *Run by:* R14.

**TO #184 — Removing a column removes only its tags**
- *Preconditions:* `register` fixture.
- *Steps:* header menu ▸ Remove column on Category; cancel, then confirm.
- *Expected:*
  - Cancel changes nothing.
  - Confirm removes the column and its tags; every other line of `register.yaml` is unchanged.
  - Empty cells show nothing, with no warning icon.
- *Execution:* automated, Playwright `register-fields.spec.ts`.
- *Run by:* R14.

**TO #185 — Columns and tags written by an agent appear in the register**
- *Preconditions:* viewer open on `register`.
- *Steps:* write a new column `{id: phase, name: Phase}` and a `phase: A` tag into `register.yaml` on disk.
- *Expected:*
  - Within 5 s the column appears in the declared order, with the value.
  - The value can then be edited in the viewer.
- *Execution:* automated, Playwright `register-live.spec.ts`; also checked by hand at R13.
- *Run by:* R14.

## #163 Change a requirement in the register

**TO #186 — The owner corrects a requirement in the register**
- *Preconditions:* `register` fixture in Git.
- *Steps:* change PRJ-004's statement (in the row), status and requirement type (in the panel), then reload.
- *Expected:*
  - The values persist.
  - `git diff` touches only the lines of PRJ-004's entry in `requirements.yaml`.
- *Execution:* automated, Playwright `register-fields.spec.ts`, using the git helper.
- *Run by:* R14.

**TO #187 — A requirement's ID cannot be changed**
- *Preconditions:* `register` fixture, with the viewer and the service.
- *Steps:*
  1. In the viewer, try to edit the ID in the row and in the panel.
  2. Send `set_field {field: id}` to `/api/edit`.
- *Expected:*
  - The ID is not editable in the UI.
  - The API answers `400` and the file is unchanged.
- *Execution:* automated, pytest `test_register_service.py` and Playwright `register-fields.spec.ts`.
- *Run by:* R12, R14.

**TO #188 — A change by an agent shows in the register**
- *Preconditions:* viewer open on `register`, with PRJ-004 selected.
- *Steps:* rewrite PRJ-004's statement in `requirements.yaml` on disk, then do the same for TEC-012 while it is not selected.
- *Expected:* within 5 s the row and the panel show the new text in both cases.
- *Execution:* automated, Playwright `register-live.spec.ts`; also checked by hand at R13.
- *Run by:* R14.

## #164 Write or delete a requirement in the register

**TO #189 — The owner writes a new requirement where it belongs**
- *Preconditions:* `register` fixture; TEC-031 and TEC-032 exist.
- *Steps:* select TEC-013, choose Requirement, click + Element, type a statement and press Enter, set its level in the panel, then reload.
- *Expected:*
  - The new row is TEC-033, below TEC-013 at the same indent, also after reload.
  - It is in `requirements.yaml` and placed in `register.yaml`.
  - pytest: with prefix REQ and no requirement above, the ID is REQ-001; a retired TEC-040 makes the next ID TEC-041.
  - Choosing Assumption gives ASM-003 (after ASM-001 and ASM-002), stored with `kind: assumption` and shown with the assumption marker.
- *Execution:* automated, Playwright `register-fields.spec.ts` and pytest `test_register_edit.py` for the ID rule.
- *Run by:* R14, R12.

**TO #190 — The owner deletes a requirement after confirming**
- *Preconditions:* `register` fixture.
- *Steps:* select PRJ-010 and click *Delete requirement…*; cancel; repeat and confirm; then add a new requirement under PRJ-005.
- *Expected:*
  - The dialog names PRJ-010, and cancel changes nothing.
  - On confirm, PRJ-010 is gone from both files and listed in `retired_ids`.
  - The new requirement is PRJ-011, not PRJ-010.
- *Execution:* automated, Playwright `register-fields.spec.ts` and pytest `test_register_edit.py`.
- *Run by:* R14, R12.

## #165 Edits made in the viewer are saved to the plan files

**TO #191 — Every viewer edit is in the files at once, as a small change**
- *Preconditions:* `register` fixture in Git, with comments and blank lines kept in both files.
- *Steps:* through `/api/edit`, send one of each operation, checking the file right after each answer; then run `planner check`.
- *Expected:*
  - After each `200`, the file already holds the change.
  - `git diff` after each operation touches only the concerned record's or row's lines, and comments and spacing are byte-identical.
  - `check` reports no new problem.
  - Property tests of R05 cover random edits.
- *Execution:* automated, pytest `test_register_service.py`.
- *Run by:* R12.

**TO #192 — Edits by the owner and an agent in the same file are both kept**
- *Preconditions:* service running on `register`.
- *Steps:* as an agent, change TEC-012 in `requirements.yaml`; then POST `set_field` on PRJ-004 with the fingerprint from the earlier snapshot.
- *Expected:*
  - `200`, and the file holds both changes.
  - The next snapshot shows both.
- *Execution:* automated, pytest `test_register_service.py`.
- *Run by:* R12.

**TO #193 — An edit that clashes with an agent's change is not lost**
- *Preconditions:* service running on `register`, with the viewer open and PRJ-004 being edited.
- *Steps:* as an agent, change PRJ-004's statement on disk; the owner then saves their own statement.
- *Expected:*
  - The API answers `409` with *yours* and *theirs*.
  - The file and the view hold the agent's text.
  - The viewer shows a message naming PRJ-004, with the owner's text and *Copy*.
- *Execution:* automated, pytest `test_register_service.py` and Playwright `register-live.spec.ts`.
- *Run by:* R12, R14.

**TO #194 — Saving works even if a plan file was read-only**
- *Preconditions:* `register` fixture, with `requirements.yaml` and `register.yaml` set read-only (`os.chmod`, which is the Windows read-only attribute).
- *Steps:* POST one requirement edit and one register edit.
- *Expected:*
  - Both answer `200` and both files hold the changes.
  - With a file held under an exclusive lock that is released after 3 s, the edit answers `200` once the lock is gone, and the file holds the change.
  - With a lock held for 40 s, the API answers `503` after 30 s, the viewer resends automatically and shows *Saving…*, and the change is in the file once the lock is released. No failure message is shown at any point (D53).
- *Execution:* automated, pytest `test_register_service.py`.
- *Run by:* R12.

## #166 "Requirement type" is named plainly

**TO #195 — The requirement type has its own plain name**
- *Preconditions:* converted docs and the `register` fixture.
- *Steps:* search `docs/format/reference.md`, `guide.md` and the example plans for the field; open a requirement in the viewer.
- *Expected:*
  - The docs and examples use `requirement_type` and never `Type:`.
  - The panel label reads "Requirement type".
- *Execution:* automated, pytest `test_register_docs.py` and Playwright `register-view.spec.ts`.
- *Run by:* R12, R14.

**TO #196 — A record still using Type keeps working**
- *Preconditions:* `requirements.yaml` with one record using `type: Functional`, and the `legacy-requirements` fixture.
- *Steps:* build the snapshot and run `planner check`.
- *Expected:*
  - The requirement type shows "Functional".
  - `check` reports `REQ_TYPE_RENAMED` with the file, line and ID.
- *Execution:* automated, pytest `test_register_legacy.py`.
- *Run by:* R12.

## #167 Requirements and tasks hold no links

**TO #197 — Requirements and tasks carry no links, and nothing reports coverage**
- *Preconditions:* the converted fixtures and docs.
- *Steps:*
  1. grep the docs, examples and fixtures (`legacy-requirements` excepted) for `Parent(s)` and task `requirements:`.
  2. Run `planner check` and look at its gaps.
  3. Open a task's details in the viewer.
- *Expected:*
  - No matches.
  - No coverage lines in the `check` output or gaps.
  - The task details have no Requirements row.
- *Execution:* automated, pytest `test_register_docs.py` and Playwright `register-view.spec.ts`.
- *Run by:* R12, R14.

**TO #198 — An older plan with links still opens**
- *Preconditions:* `legacy-requirements` fixture.
- *Steps:* build the snapshot and run `planner check`.
- *Expected:*
  - The plan is built and its tasks are scheduled.
  - Each task `requirements:` and each `Parent(s)` is reported once as `LINK_NOT_USED`, with the file and item.
  - The not-shown count includes them.
- *Execution:* automated, pytest `test_register_legacy.py`.
- *Run by:* R12.

## #168 All requirements in one file, with the level as a field

**TO #199 — All requirements live in one file, each with its level**
- *Preconditions:* `register` fixture, with one record without `level`.
- *Steps:* build the snapshot and run `planner check`.
- *Expected:*
  - All records are read from `requirements.yaml`, and each has its `level`.
  - The record without a level shows an empty level and no problem.
- *Execution:* automated, pytest `test_register_view.py`.
- *Run by:* R12.

**TO #200 — A plan with level files still opens**
- *Preconditions:* `legacy-requirements` fixture.
- *Steps:* build the snapshot and run `planner check`; run `planner migrate`; build again.
- *Expected:*
  - Before the migration: requirements are shown, and `REQ_LEGACY_LEVEL_FILES` is reported.
  - After the migration: `requirements.yaml` and `register.yaml` exist and the `L*.md` files are removed.
  - Every ID is unchanged, the levels come from the old file names, and `Type` became `requirement_type`.
  - `check` reports no legacy problem.
- *Execution:* automated, pytest `test_register_legacy.py`.
- *Run by:* R12.

## #169 Add any kind of row with one "+ Element" button

**TO #201 — One "+ Element" button adds a row of the chosen type**
- *Preconditions:* `register` fixture, viewer freshly opened.
- *Steps:*
  1. Check the type drop-down.
  2. Click + Element with PRJ-005 selected.
  3. Choose Note and add again.
  4. Clear the selection and add.
- *Expected:*
  - The type is Requirement at first, and the drop-down offers Requirement, Assumption, Title and Note.
  - The new requirement is below PRJ-005 at its indent, with focus in its text.
  - The type stays Note after use.
  - With no selection, the row is added at the end.
- *Execution:* automated, Playwright `register-arrange.spec.ts`.
- *Run by:* R14.

**TO #202 — An empty new row can be dropped**
- *Preconditions:* `register` fixture in Git.
- *Steps:* click + Element, then press Esc without typing.
- *Expected:* the row disappears, and `git status` shows no change.
- *Execution:* automated, Playwright `register-arrange.spec.ts`.
- *Run by:* R14.

## #170 Arrange rows with the keyboard and by dragging

**TO #203 — The owner selects and arranges rows from the keyboard**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Shift-click to select three rows, then Ctrl-click one away.
  2. Press Tab, Shift+Tab, Alt+↓ and Alt+↑.
  3. Edit a cell and press Tab.
- *Expected:*
  - The toolbar shows "2 selected".
  - Each key gives the same `register.yaml` as the matching button.
  - Tab while editing moves to the next field and doesn't indent.
- *Execution:* automated, Playwright `register-arrange.spec.ts`.
- *Run by:* R14.

**TO #204 — The owner drags rows by a handle that is easy to find**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Measure a handle's bounding box.
  2. Drag "Schedule" below "Technical".
  3. Drag a row to where it would be two levels deeper than the row above.
- *Expected:*
  - The handle glyph is at least 14 px, 25% over the first proposal's 11 px.
  - A drop indicator shows during the drag, and the row moves with its nested rows.
  - The too-deep drop is refused and nothing changes.
  - Manual: the owner confirms the handle is easy to see and grab.
- *Execution:* partly automated (Playwright `register-arrange.spec.ts`), partly manual (checklist item M1).
- *Run by:* R14, R15.

## #171 Edit a requirement in its row or in the details panel

**TO #205 — The owner fixes wording in the row and other fields in the panel**
- *Preconditions:* `register` fixture.
- *Steps:*
  1. Double-click PRJ-004's text, type, then press Esc.
  2. Do it again and press Enter.
  3. Open the row's details (right-click, *Show more info*), change Status in the panel and Tab out.
  4. Press ✕.
- *Expected:*
  - Esc restores the text, and Enter saves it.
  - The status is saved when the field is left.
  - ✕ closes the panel.
  - The panel offers *Delete requirement…*.
- *Execution:* automated, Playwright `register-fields.spec.ts`.
- *Run by:* R14.

**#365 — Opening the details panel**
- *Preconditions:* `register` fixture; viewer open on View ▸ Requirements.
- *Steps:*
  1. Double-click PRJ-004's ID, then its statement (Esc), then click and double-click one of its tags (Esc).
  2. Right-click PRJ-010 and choose *Show more info*; press Esc; right-click the *Reading room* title.
  3. With the title selected, press the toolbar's *Details* button; select PRJ-004, then Ctrl-click PRJ-010.
  4. Press *Details* again, then click PRJ-004.
- *Expected:*
  - A double-click edits the field in place and never opens the panel; a single click on a tag only selects the row.
  - The row menu has *Show more info*, which opens the panel on the row; on a title it is disabled.
  - The *Details* button opens the panel empty (its labels, no values) with no requirement selected; it then shows PRJ-004, and is empty again with several rows selected.
  - Pressed again, *Details* closes the panel, and a click then only selects.
- *Execution:* automated, Playwright `register-details.spec.ts`.
- *Run by:* R14.

**#344 — Changing the kind of a row**
- *Preconditions:* `register` fixture; viewer open on View ▸ Requirements.
- *Steps:*
  1. Right-click the note *Clarify the retention percentage…* and choose *Change to ▸ Requirement*.
  2. Right-click the new requirement and choose *Assumption*, then right-click it again and choose *Title*.
  3. Select PRJ-001 and Shift-click PRJ-002, then right-click PRJ-002.
- *Expected:*
  - The menu lists Title, Note, Requirement and Assumption, the row's own kind checked and disabled.
  - The note becomes a requirement with a new ID, its text as the statement, at the same place and indent.
  - It then becomes an assumption with the same ID, then a title with the same text; its ID is retired.
  - With several rows selected every kind is disabled.
- *Execution:* automated, Playwright `register-kind.spec.ts`.
- *Run by:* R14.

**TO #206 — The row and the details panel always agree**
- *Preconditions:* `register` fixture, with PRJ-004 selected.
- *Steps:* edit the statement in the row, then in the panel; then, as an agent, change it on disk.
- *Expected:* the row and the panel show the same text after each step, and the ID is not editable in the panel.
- *Execution:* automated, Playwright `register-live.spec.ts`.
- *Run by:* R14.

## #172 Suggest tags already used in a column

**TO #207 — Tag cells suggest the values already used in their column**
- *Preconditions:* `register` fixture, with Origin values RFT and Design and Category values that include "Commercial".
- *Steps:*
  1. Type "D" in an empty Origin cell.
  2. Type "Co" in Origin.
  3. Type "Owner review" in Origin and press Enter.
- *Expected:*
  - Step 1 suggests Design; choosing it fills the cell.
  - Step 2 suggests nothing from Category.
  - Step 3 is accepted as typed.
- *Execution:* automated, Playwright `register-fields.spec.ts`.
- *Run by:* R14.

---

## Manual test checklist (R15, the owner)

- **M1 (#204):** On your usual screen, the drag handles are easy to see and to grab.
- **M2 (#174, #185, #188):** With an agent editing `requirements.yaml` in another window, arrange and tag about 20 rows for ten minutes. Nothing you or the agent did is lost, and every conflict message makes sense.
- **M3 (§5.3):** Run the scenario end to end. An agent extracts requirements from a brief; you add titles, indent groups, and tag Origin and Category. The `git diff` reads like a hand edit.
- **M4 (#200):** Run `planner migrate` on one of your own older plans. The result opens and reads correctly.
