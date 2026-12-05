# Implementation plan — requirements register (M4)

Status: **for review** (pull request #208 into `feat/requirements-register`). Merging the pull request is the go-ahead for `/implement`. Nothing has been built yet. Review answers of 2026-12-05 are applied (§9, D53).

## 1. Inputs and assumptions

- **Backlog:** epic [#158](https://github.com/truffio/project-planner/issues/158). The plan covers features #159–#172 in milestone M4. Feature #173 (choose or edit a new requirement's ID) is later and not planned here.
- **Test objectives:** #174–#207 (34), summarised in [`test-objectives.md`](test-objectives.md). Their procedures are in [`test-procedures-register.md`](test-procedures-register.md).
- **Decisions:** D44–D52 in [`decisions.md`](decisions.md). The spec is F-08 (REQ-042–048) and scenario §5.3 in [`functional-spec.md`](functional-spec.md).
- **Agreed UI:** screen S8 in [`ui/ui-proposal.md`](ui/ui-proposal.md), with the wireframes `register-pc.svg`, `register-pc-states.svg` and `register-pc-alternatives.svg`.
- **Architecture:** option B of [`architecture-options-register.md`](architecture-options-register.md) (D52), on top of the toolkit's architecture (D39).
- **Existing code** is the M1–M3 toolkit (release 2.0.0):
  - **Python:** `planfiles` (YAML loader with line numbers), `links` (requirements read through ReqViewer, plus deliverables and structures), `snapshot` (builder and types), `service` (Starlette, watcher, read-only middleware) and `cli` (`check`, `view`).
  - **Vue viewer:** `viewer/src`, including `views/requirements` (the tree, which is being replaced).
  - **Tests:** pytest, Vitest and Playwright (`e2e/`).
- **Assumed:**
  - Windows, Python 3.11 or later, Node 20 or later for building the viewer.
  - Up to 1,000 requirements and 1,500 register rows per plan.
  - One owner with one viewer tab; a second tab is treated like an agent.

## 2. Architecture recap

```mermaid
flowchart LR
  V["Viewer: Requirements register (S8)"] -- "POST /api/edit (origin + token)" --> G[Write guard]
  CLI["planner edit · planner migrate"] --> L
  G --> L["Edit layer (project_planner/edits)"]
  L -- "re-render one record / one row" --> F[("requirements.yaml · register.yaml")]
  A[Agents] -- edit by hand --> F
  F -- watcher --> P[planfiles loader] --> S[Snapshot builder] -- events --> V
  P --> C[planner check]
```

- **Files:** `requirements.yaml` holds the records and `register.yaml` holds the arrangement, tag columns and retired IDs. Both sit at the plan root and are read by the plan loader.
- **Old layouts:** a plan with `requirements/L*.md` files still opens. They are read by a small fallback reader and reported (D35). `requirements:` on tasks and `Parent(s)` on requirements are ignored and reported (D49).
- **Plan format v0.2** (D53): the new requirements layout raises the plan format version; `planner migrate` sets it, and v0.1 plans still open and are reported.
- **Writes:**
  - Every write goes through the edit layer. Its pure functions turn *(file text, operation)* into *new text* and change only the lines of the record or row concerned.
  - The service applies edits one at a time, re-reads the file first, and checks the item's **fingerprint**.
  - It writes atomically (a temporary file, then `os.replace`), clearing the read-only flag first (D51). If another program holds the file locked, it retries until the write succeeds (D53).
- **Who may write:** the guard accepts writes only on `POST /api/edit`, from the viewer's own origin, with the session token the server put in the page.
- **Refresh:** the watcher rebuilds the snapshot as for any other change. The viewer shows an edit at once and then reconciles with the new snapshot.
- **Coverage removed:** no task links, no "no task" flags and no coverage anywhere (D48). ReqViewer is removed.

## 3. Contract (wave 0)

Fixed before anyone builds, by R01 and R02. Changes after wave 0 go through the coordinator.

**`requirements.yaml`** (R01; reference §10 rewritten):

```yaml
requirements:
  - id: PRJ-004                    # required, permanent, unique in the plan
    kind: requirement              # requirement (default) | assumption: assumptions stay a kind of element (D53)
    level: L0                      # optional, free text such as L0, L1…
    requirement_type: Constraint   # optional (D46); shown as "Requirement type"
    statement: >-                  # required
      Phase A shall be complete within six weeks of contract award.
    rationale: …                   # optional
    status: Approved               # optional, free text
    provenance: {kind: source, ref: "RFT-2026-114 §4.2", quote: "…"}   # as for every plan value
    # any other key is kept and shown as written
```

**`register.yaml`** (R01):

```yaml
columns:
  - {id: origin, name: Origin}           # id stable, name shown
rows:                                    # one row per line, in display order
  - {title: Commercial, tags: {origin: RFT}}
  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}
  - {note: "Clarify the retention percentage…", indent: 1}
retired_ids: [PRJ-010]
```

Rules:
- `indent` defaults to 0 and is at most the indent of the previous row plus one. Anything deeper is reported and clamped.
- A `req` whose ID is missing from `requirements.yaml` is left out and reported.
- A requirement listed twice keeps its first row; the other is reported.
- Requirements not in `rows` are shown after the last row, unindented, in file order.
- Tags are free text, one value per column.

**Fingerprint** (R01, `planfiles/fingerprint.py`): the first 12 hex characters of the SHA-1 of the item's exact source lines, with line endings normalised to `\n`. A requirement's lines are its list entry; a row's lines are its single line. The loader, the snapshot and the edit layer all use this one function.

**New ID rule** (R01, implemented by R05):
- Take the prefix of the nearest record **of the same kind** above the insertion point. The prefix is the ID minus its trailing number, for example `TEC-` from `TEC-013`; it is `REQ-` for a requirement and `ASM-` for an assumption when there is no record of that kind above.
- Add 1 to the highest number ever used with that prefix, counting current and retired IDs, and keep the width of the existing numbers (`TEC-033`).

**Snapshot** (R02):
- **`requirements.records[]`:** `id, kind, level, requirement_type, statement, fields{…}, file, line, fingerprint`.
- **`register`:**
  - `columns[] {id, name}`
  - `rows[] {index, kind: req|title|note, id?, text?, indent, tags{}, fingerprint, arranged: bool}`. `arranged` is false for requirements shown at the bottom.
  - `counts {requirements, titles, notes}`
- **Removed:** `uncovered`, `tasks_without_requirement`, the row `requirements` and all coverage counts.
- **Legacy entries** are problems with the codes `REQ_LEGACY_LEVEL_FILES`, `REQ_TYPE_RENAMED`, `LINK_NOT_USED` and `REGISTER_UNKNOWN_ID`. R02 fixes the names, and R03 uses them.

**Edit API** (R02, `contract/edit.schema.json`): `POST /api/edit` with `{"token", "op", …}`.

| Area | Operations |
|---|---|
| Rows | `add_row {kind: title\|note, after, indent, text}` · `set_row_text {row, text}` · `delete_rows {rows}` · `move_rows {rows, after}` · `indent_rows {rows, delta: +1\|-1}` |
| Requirements | `add_requirement {after, indent, statement, kind: requirement\|assumption}` → `{created_id}` · `set_field {id, field, value}` (refused for `id`) · `delete_requirement {id}` (moves the ID to `retired_ids`) |
| Tags and columns | `set_tag {row, column, value\|null}` · `add_column {name, at?}` · `rename_column {id, name}` · `move_column {id, to}` · `remove_column {id}` |

- **Row identity:** a row is addressed as `{index, fingerprint}`, and a requirement as `{id, fingerprint}`. The server re-reads the file and finds the row at `index`. If the fingerprint differs there, it looks for a single row with that fingerprint; if there is none, the answer is `409`.
- **Answers:**
  - `200 {ok, created_id?}`
  - `409 {conflict: {item, yours, theirs}}`: the item was changed by someone else, and the viewer shows *yours* with *Copy*.
  - `400 {problem}`: an invalid operation.
  - `403`: the guard refused the request.
  - `503 {retry}`: the file is still locked after the service's own retries for 30 s; the viewer then resends automatically. A lock is a short, one-off event, so a save is **retried until it succeeds** and never shown as failed; the owner only sees *Saving…* while it waits (D53).

**Fixtures** (R01):
- `renovation` and `sprints` converted to the new layout.
- New `register` fixture: 41 requirements and 2 assumptions, titles, notes, two columns and the S8 example content.
- New `legacy-requirements` fixture: `L*.md` files, `Type`, `Parent(s)` and task `requirements:`.

## 4. Workstreams and ownership

| Workstream | Owns |
|---|---|
| **WS0 Contract** | R01: `docs/format/reference.md` §1 and §10, `src/project_planner/planfiles/model.py` (requirement and register types), `planfiles/schema/`, `planfiles/fingerprint.py`, `tests/fixtures/plans/**`, `tests/planfiles_contract/`. R02: `contract/**`, `src/project_planner/snapshot/types.py`, `viewer/src/contract/**`, `tests/snapshot_contract/` |
| **WS1 Plan files** | R03: `planfiles/loader.py`, `planfiles/requirements.py` (new), `planfiles/legacy_requirements.py` (new), `src/project_planner/links/**`, `pyproject.toml` (dependencies), `tests/planfiles/`, `tests/links/`. R04: `src/project_planner/snapshot/` except `types.py`, `tests/snapshot/` |
| **WS2 Edit layer** | R05: `src/project_planner/edits/**`, `tests/edits/**`. R06: `src/project_planner/migrate/**`, `src/project_planner/cli.py`, `tests/cli/` |
| **WS3 Service** | R07: `src/project_planner/service/**` (static excepted), `tests/service/` |
| **WS4 Viewer** | R08: `viewer/src/views/requirements/` (base files), `viewer/src/stores/edits.ts`, `viewer/src/dialogs/details/` (requirement lines only). R09: `viewer/src/views/requirements/arrange/**`. R10: `viewer/src/views/requirements/fields/**`, `viewer/src/views/requirements/columns/**` |
| **WS5 Docs** | R11: `docs/format/guide.md`, `AGENTS.md`, `README.md`, `examples/**`, and `docs/format/reference.md` outside §1 and §10 |
| **WS6 Tests** | R12: `tests/acceptance_v2/test_register*.py`, `tests/acceptance_v2/test_requirements.py`. R14: `e2e/tests/register*.spec.ts`, `e2e/tests/requirements.spec.ts`, `e2e/helpers/**`, `e2e/tests/__screenshots__/register*` |
| **Coordinator** | R13 and R15: the integration branch, cross-cutting fixes, version and release notes |

## 5. Waves

```mermaid
flowchart LR
  subgraph W0[Wave 0 · contract]
    R01[R01 Format, model, fixtures]
    R02[R02 Snapshot and edit-API contract]
  end
  subgraph W1[Wave 1]
    R03[R03 Loader: requirements and register]
    R04[R04 Snapshot: register, no coverage]
    R05[R05 Edit layer]
    R08[R08 Register view and edit client]
  end
  subgraph W2[Wave 2]
    R06[R06 planner edit / migrate]
    R07[R07 Write guard and /api/edit]
    R09[R09 Arranging rows]
    R10[R10 Fields, tags, columns]
  end
  subgraph W3[Wave 3]
    R11[R11 Docs and examples]
    R12[R12 Python acceptance]
    R13[R13 Integration and hands-on]
  end
  subgraph W4[Wave 4]
    R14[R14 Browser user-story tests]
  end
  subgraph W5[Wave 5]
    R15[R15 Owner review and release]
  end
  W0 --> W1 --> W2 --> W3 --> W4 --> W5
```

Parallel tasks per wave: wave 0 has 2, wave 1 has 4, wave 2 has 4 and wave 3 has 3; waves 4 and 5 have 1 each.

## 6. Tasks

| Task | Title | WS | Wave | Depends on | Model | Effort | Features | Test objectives |
|---|---|---|---|---|---|---|---|---|
| R01 ([#209](https://github.com/truffio/project-planner/issues/209)) | Plan-file format, model and fixtures for requirements and the register | WS0 | 0 | — | Opus 5.5 | xhigh | #159, #161, #162, #164, #166, #167, #168 | — |
| R02 ([#210](https://github.com/truffio/project-planner/issues/210)) | Snapshot and edit-API contract | WS0 | 0 | — | Opus 5.5 | high | #159, #165, #169–#172 | — |
| R03 ([#211](https://github.com/truffio/project-planner/issues/211)) | Loader: requirements.yaml and register.yaml; old layouts and links reported; ReqViewer removed | WS1 | 1 | R01, R02 | Opus 5.5 | high | #159, #166, #167, #168 | #176, #179, #196, #198, #199, #200 |
| R04 ([#212](https://github.com/truffio/project-planner/issues/212)) | Snapshot: register section, fingerprints, no coverage | WS1 | 1 | R01, R02 | Sonnet 5.5 | high | #159, #167 | #175, #177, #197 |
| R05 ([#213](https://github.com/truffio/project-planner/issues/213)) | Edit layer: operations, exact rewrites, ID allocation | WS2 | 1 | R01, R02 | Opus 5.5 | xhigh | #160–#165, #169 | #181, #189, #190, #191 |
| R08 ([#214](https://github.com/truffio/project-planner/issues/214)) | Register view: outline, columns, details panel, edit client | WS4 | 1 | R02 | Sonnet 5.5 | high | #159, #167, #171 | #174, #177 |
| R06 ([#215](https://github.com/truffio/project-planner/issues/215)) | `planner edit` and `planner migrate` | WS2 | 2 | R03, R05 | Sonnet 5.5 | high | #161, #164, #167, #168 | #200 |
| R07 ([#216](https://github.com/truffio/project-planner/issues/216)) | Write guard and `POST /api/edit` | WS3 | 2 | R02, R05 | Opus 5.5 | high | #165 | #187, #192, #193, #194 |
| R09 ([#217](https://github.com/truffio/project-planner/issues/217)) | Arranging rows: + Element, selection, keyboard, drag, titles and notes | WS4 | 2 | R08 | Sonnet 5.5 | high | #160, #161, #169, #170 | #178, #180, #182, #201, #202, #203, #204 |
| R10 ([#218](https://github.com/truffio/project-planner/issues/218)) | Fields, tags and columns: in-row and panel editing, suggestions, delete, conflicts | WS4 | 2 | R08 | Sonnet 5.5 | high | #162, #163, #164, #165, #171, #172 | #183, #184, #186, #189, #190, #193, #205, #206, #207 |
| R11 ([#219](https://github.com/truffio/project-planner/issues/219)) | Format guide, agent instructions, README and examples | WS5 | 3 | R06 | Sonnet 5.5 | medium | #166, #167, #168 | #195 |
| R12 ([#220](https://github.com/truffio/project-planner/issues/220)) | Python acceptance suite for the register | WS6 | 3 | R03–R07 | Sonnet 5.5 | high | #159–#168 | #175, #176, #179, #181, #182, #187, #189–#200 |
| R13 ([#221](https://github.com/truffio/project-planner/issues/221)) | Integration and hands-on check | Coord. | 3 | R03–R10 | Opus 5.5 | high | all | #185, #188 |
| R14 ([#222](https://github.com/truffio/project-planner/issues/222)) | Browser user-story tests (Playwright) | WS6 | 4 | R13 | Sonnet 5.5 | high | #159–#165, #169–#172 | #174, #177, #178, #180, #182–#190, #193, #195, #197, #201–#207 |
| R15 ([#223](https://github.com/truffio/project-planner/issues/223)) | Owner review and release | Coord. | 5 | R11, R12, R14 | Opus 5.5 | high | all | #204 (manual part) |

Reasons for the models and effort levels are on each task issue. In short:
- **Opus:** wherever a mistake spreads or hides. That means the contract, the loader's tolerance rules, the byte-exact edit layer, the security and concurrency of the write path, and integration.
- **Sonnet:** well-specified screens, commands and test suites.
- **Haiku:** none. There is no mechanical task big enough to be worth its own branch; the fixture conversion is part of R01.

## 7. Coordination rules (every task)

1. **Stay in your paths:** edit only your owned paths (§4). If something outside them needs to change, say so on your task issue; the coordinator decides.
2. **The contract is fixed:** it changes only through the coordinator, and then every task depending on it is told on its issue.
3. **One branch per task:** commit only on your own branch `task/Rnn-<short>`. No push to shared branches, no merge, no rebase of others' work.
4. **Stop what you start:** stop every process you start (`planner view`, Vite, Playwright servers). A server left running blocks ports for everyone else.
5. **Tests with the code:** a task is done when its implementation tests pass, along with the existing suites in its paths. Tests broken by the removal of coverage or ReqViewer are fixed by the task that owns them.
6. **Report deviations:** tell the plan or a wireframe apart from the code in a comment on your task issue. Silent differences are bugs.
7. **Commit messages** reference the task issue and end with the session's attribution lines.

## 8. Test strategy

- **Implementation tests** are listed on each task issue. They cover:
  - unit tests for pure logic: fingerprints, the ID rule, each edit operation, the readers;
  - property tests for the edit layer: untouched lines are byte-identical, edit then load gives the expected plan, IDs are never reused;
  - contract tests between the snapshot, the edit API and the viewer types;
  - integration tests: the service with real files, the guard, locked and read-only files;
  - Vitest component tests for the viewer.
- **User-story procedures:** there is one for each of the 34 objectives, in [`test-procedures-register.md`](test-procedures-register.md).
  - **Automated:** 33 objectives, in pytest (`tests/acceptance_v2/test_register*.py`, R12) and Playwright (`e2e/tests/register*.spec.ts`, R14). Several are covered at both levels.
  - **Partly manual:** 1, the visibility of the drag handle (#204). Its size is measured automatically, and the owner confirms it is easy to see in the manual checklist (R15).
- **Regression:** the full existing suites (pytest, Vitest, Playwright) must pass at R13. The old requirements-tree tests are removed with the tree (#99 and #100 are superseded).

## 9. Questions settled in review (2026-12-05, D53)

1. **Plan format:** raised to **v0.2**. `planner migrate` sets it, and v0.1 plans still open and are reported (R01, R03, R06).
2. **Titles and notes** are addressed by **position plus fingerprint**; no `key` is stored. The edit answers `409` if the row can't be found.
3. **Deleting by hand:** an agent that deletes a requirement by hand adds its ID to `retired_ids`, and `planner edit` does it automatically. This rule goes into AGENTS.md (R11).
4. **Assumptions stay** as a kind of element, `kind: assumption`. The **+ Element** type drop-down offers Requirement, Assumption, Title and Note. Assumptions get their own ID prefix (`ASM-` by default) and are shown with an assumption marker (R01, R05, R08, R09).
5. **Locked files:** a lock is a short, one-off event, so the save is retried until it succeeds. The service retries for 30 s with backoff, and the viewer keeps resending after that. The owner sees *Saving…*, never a failure (R07, R10).
6. **Branches:** nothing is done on `main`. This plan merges into `feat/requirements-register`. The build happens on `impl/requirements-register`, branched from `feat/requirements-register`, and its pull request goes back into `feat/requirements-register`. Whether and when it reaches `main` is the owner's decision.

## Remaining risks

- **Agents writing unusual YAML.** An agent may write YAML in a style the edit layer doesn't produce. The first viewer edit of such a record re-renders only that record, so the diff stays small.
- **Locked files on Windows.** Antivirus scanners and sync clients can hold a file briefly; the retries cover that.

## 10. How to run (once built)

```text
pip install -e .[dev]
planner migrate <old-plan-folder>                  # once, for plans in the old layout
planner check <folder>
planner view <folder>                              # View ▸ Requirements
planner edit <folder> move-rows --rows 7,8 --after 3   # same operations as the viewer, for agents
pytest -m "not perf"; (cd viewer; npm test); (cd e2e; npm run e2e)
```
