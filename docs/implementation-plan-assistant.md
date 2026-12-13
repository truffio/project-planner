# Implementation plan — talking to the plan (F-09, M5–M6)

Date: 2026-12-12 · Branch `plan/talk-to-the-plan` · Epic [#259](https://github.com/truffio/project-planner/issues/259)

## 1. Inputs and assumptions

- **Features:** #242–#253 and UI features #261–#263 (milestone M5); #254–#258 (M6).
- **Test objectives:** #264–#321 (58). Their procedures are in [`test-procedures-assistant.md`](test-procedures-assistant.md).
- **Decisions:** D55–D66 in [`decisions.md`](decisions.md). Spec F-09 (REQ-049 to REQ-056), scenario 5.4, acceptance B14–B20.
- **UI:** round 7, screens S10–S12, agreed ([`ui/ui-proposal.md`](ui/ui-proposal.md)).
- **Architecture:** option B of [`architecture-options-assistant.md`](architecture-options-assistant.md) (D66). The MCP tools are served by the planner service; a `planner mcp` stdio bridge connects stdio assistants; one process writes every change.
- **Existing code** this plan builds on: the pure edit layer (`src/project_planner/edits`: register, calendar and people operations, fingerprints, exact rewrites, D52), the service (`service/`: `/api/edit`, guard, watcher, project switching), the snapshot builder, the engine.
- **Assumptions:**
  - Claude Code on Windows is the reference assistant for hands-on checks.
  - The MCP Python SDK (`mcp`) is added as a dependency; its HTTP transport can be mounted in the existing Starlette app (checked by the spike in M02).
  - M6 features (#254–#258) are planned here but come after M5; their tasks are marked M6 and can be held back without blocking M5.
- **Branches:** each task works on `task/Mnn-<short>` from `feat/talk-to-the-plan`, made from `dev` once this plan is merged (D54). The feature branch goes into `dev` at the end.

## 2. Architecture recap

```mermaid
flowchart LR
  AI1[Assistant, stdio] -- stdio --> BR["planner mcp (bridge)"]
  BR -- "HTTP + token" --> MCP
  AI2[Assistant, HTTP] -- "HTTP + token" --> MCP
  subgraph S["planner service (127.0.0.1)"]
    MCP["/mcp tools"] --> OPS
    API["/api/edit"] --> OPS["edit layer: all plan data, batches, confirmation"]
    MCP --> Q["queries + driving chain"]
    OPS -- "one lock per folder" --> W[atomic writes]
    SN[snapshot in memory] --> Q
    W --> EV["change event: author, items, summary"]
  end
  W --> F[(plan files)]
  F -- watcher --> SN
  EV --> V[Viewer]
  SN --> V
  V --> API
```

- **One writer:** the viewer's `/api/edit` and the assistant's `/mcp` tools call the same edit layer under the same lock; a change made by hand in the files is still picked up by the watcher.
- **Author:** each write carries its author (`assistant`, `owner-chat`, `owner-viewer`); the service pushes it with the change, so the viewer marks the assistant's changes (#262).
- **Access:** `/mcp` accepts only requests with the token from `.planner/service.json` and no browser origin (as the guard does for `/api/edit`, D52).
- **Bridge:** `planner mcp` finds the folder's service through `.planner/service.json`, starts `planner view --no-browser` in the background if none answers, then relays stdio to HTTP. The service stops after an idle time with no viewer and no assistant connected.

## 3. Contract (wave 0)

Fixed before anyone builds, by M01 and M02. Changes after wave 0 go through the coordinator.

### 3.1 Plan-change operations (M01, `contract/edit.schema.json`)

Existing operations (register, requirements, calendar, people) stay. New ones, each with `{op, …}` and, for a value, an **origin**:

| Area | Operations |
|---|---|
| WBS items | `add_item {kind: group\|task\|milestone, parent, after?, name, description?}` → `{created_id}` · `set_item {id, name?, description?}` · `move_item {id, parent, after?}` · `delete_item {id, confirmed?}` |
| Sizing | `set_sizing {id, effort?\|duration?, unit kept as given, origin}` · `clear_sizing {id}` |
| Dependencies | `add_dependency {from, to, type: FS\|SS\|FF\|SF, lag?, origin?}` · `set_dependency {from, to, type?, lag?}` · `remove_dependency {from, to}` |
| Staffing | `set_assignment {task, person, percent, origin?}` · `remove_assignment {task, person}` · `set_need {task, role, count, origin?}` · `remove_need {task, role}` |
| Sprints (M6) | series, tracks, backlog items, placements: `add_series`, `set_series`, `remove_series {confirmed?}`, `add_track`, `set_track`, `remove_track`, `add_backlog_item`, `set_backlog_item`, `move_backlog_item`, `delete_backlog_item {confirmed?}`, `place_item {item, series, track, sprint}`, `unplace_item` |
| Settings (M6) | `set_setting {key: name\|start\|currency\|cost_report_unit, value\|null}` |
| Provenance | `confirm_values {values: [{item, field}]}`: proposed → confirmed; nothing else |
| Batch | `batch {ops: [...]}`: applied in order on the texts in memory; all written, or none (the first refusal is returned with its index) |

- **Origin** (D59): `{kind: owner}`, `{kind: source, ref, quote?}` or `{kind: proposed, note}`; the planner adds `by` and `date`. Written as the `provenance` entry for the key, as today. `owner` is a **new provenance kind** (format reference §provenance; loader and viewer accept it; shown as "yours").
- **Confirmation** (D65): a delete or removal that others depend on, without `confirmed: true`, is refused with `NEEDS_CONFIRMATION {dependents: [{id, name, how}]}` and nothing is written.
- **Identity and conflicts:** items by ID with an optional fingerprint; a different fingerprint is a conflict (409), as D52.
- **IDs:** new WBS items get IDs by the D52 rule applied per kind (`T-`, `G-`, `M-` and the nearest prefix); deleted WBS IDs go to `retired_ids` in `plan.yaml`.
- **File placement:** a new item is written into the file of its parent; a move across files moves its lines; nothing else in either file changes.

### 3.2 Events and snapshot (M01)

- `contract/events.md`: the `changed` event gains `author: assistant|owner-chat|owner-viewer|file`, `items: [{id, kind, change: added|changed|deleted}]`, `summary` (plain words, for the notice).
- `snapshot.schema.json`: every value that carries provenance gives `origin {kind, by?, date?, note?, ref?}`; requirements and assumptions too (#227); new `proposed: [{item, field, value, note}]` (the "n proposed" list, #261); `project.in_git: bool` (#263).

### 3.3 MCP tool catalogue (M02, `contract/mcp-tools.md` and `contract/mcp-tools.json`)

About fifteen tools, each with an input schema and a description that carries the rules (origins; ask before confirming or deleting; nothing invented):

| Tool | Does | Milestone |
|---|---|---|
| `plan_overview` | name, dates, counts, gaps, problems | M5 |
| `find` | items by name, ID or kind | M5 |
| `get_item` | one item with its values, origins, dependencies, people, results | M5 |
| `results` | dates, costs, loading and overloads, gaps, for the plan, a group or a person | M5 |
| `explain_date` | the driving chain of an item's start or finish | M5 |
| `list_proposed` | values still proposed | M5 |
| `change_wbs` | add, rename, describe, move, delete WBS items | M5 |
| `set_sizing` | effort or duration, clear | M5 |
| `set_dependencies` | add, change, remove | M5 |
| `set_staffing` | assignments and needs | M5 |
| `change_requirements` | add, change, delete requirements and assumptions | M5 |
| `arrange_register` | titles, notes, moves, indents, columns, tags | M5 |
| `confirm_values` | accept proposed values the owner named | M5 |
| `change_people` | people and rates | M6 |
| `change_sprints` | series, tracks, backlog, placements | M6 |
| `change_calendar` | working week, hours, holidays, exceptions | M6 |
| `change_settings` | plan settings | M6 |
| `plans` | list, open, create | M6 |

Every change tool takes a list of changes and applies it as one batch. Answers are short JSON with plain-words messages (`reason`, `dependents`), so the assistant can pass them on.

### 3.4 Fixture (M01)

`tests/fixtures/plans/assistant/`: the renovation plan with `brief.md`, values of all four origins (owner, source, proposed, confirmed), a task with dependents, a person on two tasks, a sprint series, and requirements with an assumption; plus a copy generator for a 10,000-task variant (perf).

## 4. Workstreams and ownership

| Workstream | Tasks | Owns |
|---|---|---|
| **WS0 Contract** | M01, M02 | M01: `contract/edit.schema.json`, `contract/events.md`, `contract/snapshot.schema.json`, `contract/examples/**`, `src/project_planner/snapshot/types.py`, `viewer/src/contract/**`, `docs/format/reference.md` (provenance, IDs), `src/project_planner/planfiles/{model,values}.py`, `planfiles/schema/`, `src/project_planner/edits/_provenance.py` (new), `tests/fixtures/plans/assistant/**`, `tests/*_contract/`. M02: `contract/mcp-tools.*`, `src/project_planner/mcp/__init__.py`, `mcp/transport.py`, `pyproject.toml` (the `mcp` dependency), `tests/mcp/test_transport.py` |
| **WS1 Edit layer** | M03, M04, M05, M07 | M03: `src/project_planner/edits/wbs/**`, `tests/edits/wbs/**`. M04: `edits/staffing.py`, `edits/settings.py`, `edits/confirm.py`, `tests/edits/test_{staffing,settings,confirm}*`. M05: `edits/sprints/**`, `tests/edits/sprints/**`. M07: `edits/api.py`, `edits/__init__.py`, `edits/batch.py`, `edits/dependents.py`, `tests/edits/test_{batch,dependents}*` |
| **WS2 Questions** | M06 | `src/project_planner/queries/**` (new), `src/project_planner/engine/driving.py` (new), `tests/queries/**` |
| **WS3 Snapshot** | M08 | `src/project_planner/snapshot/` except `types.py`, `tests/snapshot/` |
| **WS4 Service and MCP** | M09, M10, M13, M14 | M09: `src/project_planner/service/**` (static excepted), `tests/service/`. M10: `mcp/bridge.py`, `src/project_planner/cli.py`, `tests/mcp/test_bridge*`. M13: `mcp/server.py`, `mcp/tools/{read,wbs,sizing,dependencies,staffing,requirements,register,confirm}.py`, `tests/mcp/test_tools_m5*`. M14: `mcp/tools/{people,sprints,calendar,settings,plans}.py`, `tests/mcp/test_tools_m6*` |
| **WS5 Viewer** | M11, M12 | M11: `viewer/src/components/provenance/**` (new), `viewer/src/stores/proposed.ts`, value cells in `viewer/src/views/**`, the status-bar chip. M12 (after M11): `viewer/src/stores/changes.ts`, `viewer/src/components/shell/**`, row marks in `viewer/src/views/**`, the conflict banner |
| **WS6 Docs** | M15 | `viewer/src/dialogs/ai-guide/**`, `AGENTS.md`, `docs/format/guide.md`, `README.md`, `docs/assistant.md` (new) |
| **WS7 Tests** | M17, M18 | M17: `tests/acceptance_v2/test_assistant*.py`, `tests/acceptance_v2/mcp_client.py`. M18: `e2e/tests/assistant*.spec.ts`, `e2e/helpers/mcp.ts`, `e2e/tests/__screenshots__/assistant*` |
| **Coordinator** | M16, M19 | `feat/talk-to-the-plan`, cross-cutting fixes, version and release notes, assistant scenario runs |

M11 and M12 both touch `viewer/src/views/**`; M12 starts after M11 is merged, so they never edit the same files at once.

## 5. Waves

```mermaid
flowchart TB
  subgraph W0[Wave 0 · contract]
    M01[M01 change contract, events, snapshot, fixture]
    M02[M02 tool catalogue + transport spike]
  end
  subgraph W1[Wave 1 · build, 9 in parallel]
    M03[M03 WBS, sizing, dependencies]
    M04[M04 staffing, settings, confirm]
    M05[M05 sprints and backlog · M6]
    M06[M06 queries + driving chain]
    M07[M07 batch + two-step deletion]
    M08[M08 snapshot: origins, proposed, in_git]
    M09[M09 service: /mcp, token, one lock, author events]
    M10[M10 planner mcp bridge]
    M11[M11 viewer: italics, origins, proposed list]
  end
  subgraph W2[Wave 2]
    M12[M12 viewer: change marks, notice, conflicts, no branch chip]
    M13[M13 MCP tools, M5 set]
  end
  subgraph W3[Wave 3]
    M14[M14 MCP tools, M6 set]
    M15[M15 Work with AI page, AGENTS.md, guide]
    M16[M16 integration + hands-on with Claude Code]
  end
  subgraph W4[Wave 4]
    M17[M17 Python acceptance via MCP client]
    M18[M18 browser user-story tests]
  end
  subgraph W5[Wave 5]
    M19[M19 assistant scenario runs, owner review, release]
  end
  W0 --> W1 --> W2 --> W3 --> W4 --> W5
```

## 6. Tasks

| Task | Title | WS | Wave | Depends on | Model | Effort | Features | Test objectives |
|---|---|---|---|---|---|---|---|---|
| M01 ([#323](https://github.com/truffio/project-planner/issues/323)) | Plan-change contract: operations, origins, confirmation, batch, events, snapshot, fixture | WS0 | 0 | — | Opus 5.5 | xhigh | #242–#252, #254–#258, #261–#263 | — |
| M02 ([#324](https://github.com/truffio/project-planner/issues/324)) | MCP tool catalogue and transport spike | WS0 | 0 | — | Opus 5.5 | high | #242, #243, #253 | — |
| M03 ([#325](https://github.com/truffio/project-planner/issues/325)) | Edit layer: WBS items, sizing, dependencies | WS1 | 1 | M01 | Opus 5.5 | xhigh | #244, #245, #246 | #273, #275–#280 |
| M04 ([#326](https://github.com/truffio/project-planner/issues/326)) | Edit layer: staffing, plan settings, confirming values | WS1 | 1 | M01 | Opus 5.5 | high | #247, #250, #257 | #281–#283, #291, #293, #311, #312 |
| M05 ([#327](https://github.com/truffio/project-planner/issues/327)) | Edit layer: sprints and backlog (M6) | WS1 | 1 | M01 | Sonnet 5.5 | high | #255 | #307, #308 |
| M06 ([#328](https://github.com/truffio/project-planner/issues/328)) | Questions: read layer and the driving chain | WS2 | 1 | M01 | Opus 5.5 | high | #243, #250 | #268–#271, #294 |
| M07 ([#329](https://github.com/truffio/project-planner/issues/329)) | Batches and two-step deletion | WS1 | 1 | M01 | Opus 5.5 | high | #244, #252, #254 | #299, #300, #302 |
| M08 ([#330](https://github.com/truffio/project-planner/issues/330)) | Snapshot: origins everywhere, proposed list, in_git | WS3 | 1 | M01 | Sonnet 5.5 | high | #250, #251, #261, #263 | #290, #315 |
| M09 ([#331](https://github.com/truffio/project-planner/issues/331)) | Service: /mcp endpoint, token, one lock, author events, idle stop | WS4 | 1 | M01, M02 | Opus 5.5 | high | #242, #252, #258, #262 | #265, #266, #301 |
| M10 ([#332](https://github.com/truffio/project-planner/issues/332)) | `planner mcp` stdio bridge with background start | WS4 | 1 | M02 | Opus 5.5 | high | #242, #253 | #264 (connection part) |
| M11 ([#333](https://github.com/truffio/project-planner/issues/333)) | Viewer: proposed values in italics, origins, "n proposed" list | WS5 | 1 | M01 | Sonnet 5.5 | high | #251, #261, #227 | #295–#298, #315–#317 |
| M12 ([#334](https://github.com/truffio/project-planner/issues/334)) | Viewer: change marks, notice, last change, conflicts, no branch chip | WS5 | 2 | M01, M11 | Sonnet 5.5 | high | #262, #263, #252, #258 | #318–#321, #314 |
| M13 ([#335](https://github.com/truffio/project-planner/issues/335)) | MCP tools, M5 set | WS4 | 2 | M03, M04, M06, M07, M09 | Opus 5.5 | high | #242–#252 | #264, #267, #272, #274, #284–#289, #292 |
| M14 ([#336](https://github.com/truffio/project-planner/issues/336)) | MCP tools, M6 set | WS4 | 3 | M05, M13 | Sonnet 5.5 | high | #254–#258 | #305, #306, #309, #310, #313 |
| M15 ([#337](https://github.com/truffio/project-planner/issues/337)) | Work with AI page, agent instructions, format guide | WS6 | 3 | M10, M13 | Sonnet 5.5 | medium | #253 | #303, #304 |
| M16 ([#338](https://github.com/truffio/project-planner/issues/338)) | Integration and hands-on check with Claude Code | Coord. | 3 | M03–M13 | Opus 5.5 | high | all | — |
| M17 ([#339](https://github.com/truffio/project-planner/issues/339)) | Python acceptance suite through an MCP client | WS7 | 4 | M16, M14 | Sonnet 5.5 | high | #242–#258 | 44 objectives (see procedures) |
| M18 ([#340](https://github.com/truffio/project-planner/issues/340)) | Browser user-story tests | WS7 | 4 | M16 | Sonnet 5.5 | high | #242, #251–#253, #258, #261–#263 | #265, #266, #295–#298, #301, #304, #314–#321 |
| M19 ([#341](https://github.com/truffio/project-planner/issues/341)) | Assistant scenario runs, owner review and release | Coord. | 5 | M15, M17, M18 | Opus 5.5 | high | all | 13 objectives with an assistant part, and the eye check of #296 |

In short, on models: **Opus** where a mistake spreads or hides (the contract, byte-exact rewrites across files, the driving chain, the security and single lock of the service, process start on Windows, tool descriptions that steer the assistant, integration); **Sonnet** for well-specified operations, screens, docs and test suites; **Haiku** none: no mechanical task is big enough for its own branch.

## 7. Coordination rules (every task)

1. **Stay in your paths** (§4). Anything outside them: say so on your task issue; the coordinator decides.
2. **The contract is fixed** after wave 0; it changes only through the coordinator, who tells every dependent task.
3. **One branch per task:** `task/Mnn-<short>` from `feat/talk-to-the-plan`. No push to shared branches, no merge, no rebase of others' work.
4. **Stop what you start:** every `planner view`, `planner mcp`, Vite or Playwright process you start is stopped by its process ID before you finish. A background service started by the bridge in a test is stopped by the test.
5. **Tests with the code:** run the targeted tests (`python tools/affected_tests.py`); the full regression runs on GitHub Actions.
6. **Report deviations** from the plan, the contract or a wireframe on your task issue.
7. **Commit messages** reference the task issue and end with the session's attribution lines.

## 8. Test strategy

- **Implementation tests** are listed on each task issue:
  - unit tests for every new operation (valid, refused, conflict), with property tests that untouched lines stay byte-identical and that edit-then-load gives the expected plan;
  - batch tests (all or nothing, refusal index), two-step deletion, ID retirement across files;
  - the driving chain against hand-computed chains for all dependency types and lags;
  - service tests: token and origin refusals, one lock shared by `/api/edit` and `/mcp`, author on events, idle stop;
  - bridge tests: start, reuse, relay, stop, on Windows and Linux;
  - contract tests: tool schemas against the catalogue, snapshot and events against Python and TypeScript types;
  - Vitest component tests for the viewer pieces.
- **User-story procedures** for the 58 objectives are in [`test-procedures-assistant.md`](test-procedures-assistant.md):
  - **Automated, pytest through an MCP client** (M17): the planner side of 44 objectives. The client is the SDK's own client connected to a test service, sending the tool calls an assistant would send.
  - **Automated, Playwright** (M18): 16 objectives on what the viewer shows; the assistant's changes are sent by the same MCP client from the test.
  - **Assistant runs** (M19): 13 objectives whose result depends on how an assistant behaves (asking before deleting, passing on a reason, explaining a date, following the Work with AI page). Run with Claude Code from a written script of prompts; results recorded in the manual checklist. Several objectives have both an automated and an assistant part.
  - **Manual only:** none beyond the assistant runs; #296 (no reliance on colour) is automated with a greyscale screenshot comparison and confirmed by eye in M19.
- **Regression:** the full suites (pytest, Vitest, Playwright) must pass at M16 and M19.

## 9. Risks and questions for review

- **The SDK's HTTP transport inside the Starlette app** (event loop, streaming, shutdown) is the main unknown; M02's spike settles it before wave 1. Fallback: run the MCP endpoint on a second port in the same process.
- **Background start on Windows** (detached process, port file, stale `service.json` after a crash): M10 owns it; fallback is the bridge serving in-process (option A behaviour) when the service cannot start.
- **Exact rewrites across WBS files** (moving a group from one file to another) are the hardest edit; M03 is Opus at xhigh and has property tests.
- **Tool descriptions steer behaviour** we cannot unit-test (asking before deleting, origins): the assistant runs in M19 check them, and the planner enforces what it can (`NEEDS_CONFIRMATION`).
- **Questions for the reviewer:**
  1. Is `kind: owner` the right name for a value the owner stated (shown as "yours")? The alternative is `confirmed` with `by: owner`, which would make "yours" and "accepted proposal" indistinguishable.
  2. Deleted WBS IDs in `retired_ids` of `plan.yaml`: acceptable, or a separate `retired_ids` per WBS file?
  3. Should M6 tasks (M05, M14) start in wave 1 and 3 as planned, or wait until M5 is released?
  4. The proposed figures from the test objectives (5 s, 60 s, 10 s) are used in the procedures; confirm them.

## 10. How to run (once built)

```bash
# viewer and service, as today
planner view path/to/plan
# connect Claude Code (in the plan folder)
claude mcp add planner -- planner mcp
# tests
python tools/affected_tests.py          # locally, targeted
python -m pytest tests/acceptance_v2 -k assistant
cd e2e && npx playwright test assistant
```
