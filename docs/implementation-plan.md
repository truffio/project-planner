# Implementation plan — AI-first planning toolkit

Status: **for review** (pull request). Nothing is implemented until it is merged; then `/implement` runs it.

## 1. Inputs and assumptions

- Spec [`functional-spec.md`](functional-spec.md) v2.0, decisions D16–D39 in [`decisions.md`](decisions.md), UI [`ui/ui-proposal.md`](ui/ui-proposal.md) (all screens agreed), backlog #2–#43 (37 features), 85 test objectives #44–#128 ([`test-objectives.md`](test-objectives.md)), architecture Option B with Vue 3 ([`architecture-options.md`](architecture-options.md), D39).
- Existing code: the engine (`src/project_planner/engine/`, 634 tests) is kept **unchanged**; SQLite, CSV and the workspace API are retired (T08).
- The plan covers all three milestones. Most tasks serve M1; T05 and T15 are mainly M2, T14 mainly M3. Running only M1 means skipping T05/T15/T14 and the sprint and requirements procedures.
- Proposed bounds from the test objectives are used as targets until you confirm them: save → screen ≤ 5 s on 10,000 tasks; WBS expand/collapse/scroll and find ≤ 0.5 s.
- Open rules defaulted (please confirm): a task carries at most one tag per structure (#12); a staffing need never counts as capacity for scheduling (#17).

## 2. Architecture recap

```mermaid
flowchart LR
  F[(Plan folder: YAML + ReqViewer Markdown + .git)] --> L[planfiles: tolerant loader<br/>T03]
  L --> K[links: requirements, deliverables, structures<br/>T04]
  L --> S[sprints: series, capacity, forecast<br/>T05]
  K --> BLD[snapshot builder + analysis<br/>T09]
  S --> BLD
  E[engine: unchanged] --> BLD
  BLD --> SVC[Starlette service + watchfiles + SSE<br/>T06]
  SVC -->|snapshot JSON + push| V[Vue 3 viewer<br/>T07, T11–T15]
  L --> C[planner check<br/>T10]
```

Python 3.11+, PyYAML, Starlette/uvicorn, watchfiles, ReqViewer (library). Front end: Vue 3, TypeScript, Vite, TanStack Virtual, our own canvas Gantt and SVG charts. Tests: pytest (+ Hypothesis), Vitest, Playwright. The built viewer ships inside the Python package; running needs Python only.

## 3. Contract (wave 0)

Two things are fixed before any parallel work starts, and change afterwards only through the coordinator:

1. **Plan-file format v0.1 and the loaded-plan model** (T01): YAML keys, units and defaults, the `LoadedPlan` / `Problem` Python types every Python workstream uses, and the fixture plans every test uses.
2. **Viewer snapshot contract** (T02): the JSON the service sends and the push messages, with Python and TypeScript types generated from one schema and example snapshots, so the viewer can be built against examples while the builder is written.

## 4. Workstreams and ownership

| Workstream | Owns |
|---|---|
| WS0 Contract | `docs/format/`<br/>`src/project_planner/planfiles/model.py`<br/>`src/project_planner/planfiles/schema/`<br/>`tests/fixtures/plans/`<br/>`tools/plan_to_yaml.py`<br/>`contract/`<br/>`src/project_planner/snapshot/types.py`<br/>`viewer/src/contract/` |
| WS1 Plan files | `src/project_planner/planfiles/ (except model.py and schema/)`<br/>`src/project_planner/links/`<br/>`src/project_planner/snapshot/build.py`<br/>`src/project_planner/analysis/` |
| WS2 Sprints | `src/project_planner/sprints/` |
| WS3 Service | `src/project_planner/service/ (except static/)`<br/>`src/project_planner/cli.py`<br/>`src/project_planner/__main__.py` |
| WS4 Viewer | `viewer/package.json`<br/>`viewer/vite.config.ts`<br/>`viewer/src/app/`<br/>`viewer/src/stores/`<br/>`viewer/src/components/shell/`<br/>`viewer/src/components/time/`<br/>`viewer/src/views/main/`<br/>`viewer/src/components/find/`<br/>`viewer/src/dialogs/`<br/>`viewer/src/states/`<br/>`viewer/src/views/loading/`<br/>`viewer/src/views/requirements/`<br/>`viewer/src/views/sprints/` |
| WS5 Cleanup | `src/project_planner/persistence/`<br/>`src/project_planner/services/`<br/>`src/project_planner/engine/csv_io.py`<br/>`src/project_planner/notebook.py`<br/>`src/project_planner/__init__.py`<br/>`tests/services/`<br/>`tests/csv/`<br/>`tests/notebook/`<br/>`tests/perf/ (old workspace timings)`<br/>`tools/generate_large_project.py (CSV output only)`<br/>`pyproject.toml` |
| WS6 Tests | `tests/perf/test_v2_perf.py`<br/>`docs/performance.md`<br/>`tests/acceptance_v2/`<br/>`e2e/` |
| Coordinator | `src/project_planner/service/static/`<br/>`build and packaging scripts`<br/>any (fix-ups, coordinated) |
| WS7 Docs | `README.md`<br/>`docs/format/guide.md`<br/>`AGENTS.md` |

`engine/` is owned by nobody: it must not change. If a task finds it must, it stops and reports to the coordinator.

## 5. Waves

```mermaid
flowchart LR
  subgraph W0[Wave 0: Contract]
    T01["T01 Plan-file format v0.1, loaded-plan mod"]
    T02["T02 Viewer snapshot contract"]
  end
  subgraph W1[Wave 1: Foundations (parallel)]
    T03["T03 Tolerant plan loader and checker"]
    T04["T04 Requirements, deliverables and structu"]
    T05["T05 Sprint layer: series, capacity, placem"]
    T06["T06 Live service: watch, recalculate, push"]
    T07["T07 Viewer shell and shared components"]
    T08["T08 Retire SQLite, CSV and the workspace A"]
  end
  subgraph W2[Wave 2: Features (parallel)]
    T09["T09 Snapshot builder and plan analysis"]
    T10["T10 Command line: planner check and planne"]
    T11["T11 Main view: WBS, Gantt, scrolling, zoom"]
    T12["T12 Columns, details, project info and sta"]
    T13["T13 Loading per person and team loading vi"]
    T14["T14 Requirements tree view"]
    T15["T15 Sprint board"]
  end
  subgraph W3[Wave 3: Integration and suites]
    T16["T16 Performance benchmarks"]
    T17["T17 Integration: service, builder and view"]
    T18["T18 Python acceptance suite (user-story pr"]
  end
  subgraph W4[Wave 4: End-to-end tests and docs]
    T19["T19 Browser user-story tests (Playwright)"]
    T20["T20 Format guide, README and agent instruc"]
  end
  subgraph W5[Wave 5: Owner review and release]
    T21["T21 Owner review and release"]
  end
  T01 --> T03
  T01 --> T04
  T01 --> T05
  T02 --> T06
  T02 --> T07
  T02 --> T09
  T03 --> T09
  T04 --> T09
  T05 --> T09
  T03 --> T10
  T06 --> T10
  T07 --> T11
  T07 --> T12
  T07 --> T13
  T07 --> T14
  T07 --> T15
  T09 --> T16
  T10 --> T16
  T06 --> T17
  T09 --> T17
  T10 --> T17
  T11 --> T17
  T12 --> T17
  T13 --> T17
  T14 --> T17
  T15 --> T17
  T09 --> T18
  T17 --> T19
  T17 --> T20
  T18 --> T21
  T19 --> T21
  T20 --> T21
  T16 --> T21
```

| Wave | Tasks | In parallel |
|---|---|---|
| 0 — Contract | T01, T02 | 2 |
| 1 — Foundations (parallel) | T03, T04, T05, T06, T07, T08 | 6 |
| 2 — Features (parallel) | T09, T10, T11, T12, T13, T14, T15 | 7 |
| 3 — Integration and suites | T16, T17, T18 | 3 |
| 4 — End-to-end tests and docs | T19, T20 | 2 |
| 5 — Owner review and release | T21 | 1 |

## 6. Tasks

| ID | Title | Workstream | Wave | Depends on | Model | Effort | Features | Test objectives |
|---|---|---|---|---|---|---|---|---|
| T01 ([#130](https://github.com/truffio/project-planner/issues/130)) | Plan-file format v0.1, loaded-plan model and fixtures | WS0 Contract | 0 | — | Opus 5.5 | high | #3, #5, #6, #8, #9, #10, #12, #13, #15, #17, #37, #38 | — |
| T02 ([#131](https://github.com/truffio/project-planner/issues/131)) | Viewer snapshot contract | WS0 Contract | 0 | — | Opus 5.5 | high | #16, #18, #21, #22, #23, #24, #25, #26, #27, #28, #31, #32, #33, #34, #35, #42, #43 | — |
| T03 ([#132](https://github.com/truffio/project-planner/issues/132)) | Tolerant plan loader and checker | WS1 Plan files | 1 | T01 | Opus 5.5 | high | #3, #4, #5, #8, #9, #10, #11, #15, #17 | #45, #46, #47, #49, #50, #51, #55, #59, #61, #64, #67, #73, #79 |
| T04 ([#133](https://github.com/truffio/project-planner/issues/133)) | Requirements, deliverables and structures | WS1 Plan files | 1 | T01 | Sonnet 5.5 | high | #6, #12, #13 | #56, #57, #58, #70, #71 |
| T05 ([#134](https://github.com/truffio/project-planner/issues/134)) | Sprint layer: series, capacity, placements and forecast | WS2 Sprints | 1 | T01 | Opus 5.5 | xhigh | #37, #38, #39, #40, #41 | #115, #116, #118, #119, #120, #121, #122, #123, #124, #125 |
| T06 ([#135](https://github.com/truffio/project-planner/issues/135)) | Live service: watch, recalculate, push | WS3 Service | 1 | T02 | Opus 5.5 | high | #16, #21, #25 | #75, #76, #86, #87, #94, #95 |
| T07 ([#136](https://github.com/truffio/project-planner/issues/136)) | Viewer shell and shared components | WS4 Viewer | 1 | T02 | Sonnet 5.5 | high | #21, #24, #26, #30, #34 | #96, #97 |
| T08 ([#137](https://github.com/truffio/project-planner/issues/137)) | Retire SQLite, CSV and the workspace API | WS5 Cleanup | 1 | — | Sonnet 5.5 | medium | — | — |
| T09 ([#138](https://github.com/truffio/project-planner/issues/138)) | Snapshot builder and plan analysis | WS1 Plan files | 2 | T02, T03, T04, T05 | Opus 5.5 | high | #11, #16, #18, #19, #34, #35, #42 | #60, #63, #65, #66, #68, #69, #72, #74, #77, #78, #80, #81, #82, #83, #84, #85, #112, #113 |
| T10 ([#139](https://github.com/truffio/project-planner/issues/139)) | Command line: planner check and planner view | WS3 Service | 2 | T03, T06 | Sonnet 5.5 | medium | #4, #21 | #49, #50 |
| T11 ([#140](https://github.com/truffio/project-planner/issues/140)) | Main view: WBS, Gantt, scrolling, zoom and find | WS4 Viewer | 2 | T07 | Opus 5.5 | high | #22, #23, #29, #30, #33, #42 | #89, #90, #91, #92, #101, #102, #103, #104, #108, #109, #117, #126 |
| T12 ([#141](https://github.com/truffio/project-planner/issues/141)) | Columns, details, project info and states | WS4 Viewer | 2 | T07 | Sonnet 5.5 | high | #21, #27, #31, #32, #34 | #52, #53, #54, #88, #98, #105, #106, #107, #110, #111 |
| T13 ([#142](https://github.com/truffio/project-planner/issues/142)) | Loading per person and team loading views | WS4 Viewer | 2 | T07 | Sonnet 5.5 | high | #18, #35 | #80, #81, #112, #113, #114 |
| T14 ([#143](https://github.com/truffio/project-planner/issues/143)) | Requirements tree view | WS4 Viewer | 2 | T07 | Sonnet 5.5 | medium | #28 | #99, #100 |
| T15 ([#144](https://github.com/truffio/project-planner/issues/144)) | Sprint board | WS4 Viewer | 2 | T07 | Sonnet 5.5 | high | #37, #40, #41, #43 | #116, #122, #124, #127, #128 |
| T16 ([#145](https://github.com/truffio/project-planner/issues/145)) | Performance benchmarks | WS6 Tests | 3 | T09, T10 | Sonnet 5.5 | medium | #8, #16 | #62, #75 |
| T17 ([#146](https://github.com/truffio/project-planner/issues/146)) | Integration: service, builder and viewer as one package | Coordinator | 3 | T06, T09, T10, T11, T12, T13, T14, T15 | Opus 5.5 | high | #16, #21, #25 | #75, #86, #94, #95 |
| T18 ([#147](https://github.com/truffio/project-planner/issues/147)) | Python acceptance suite (user-story procedures) | WS6 Tests | 3 | T09 | Sonnet 5.5 | high | #3, #4, #5, #6, #8, #9, #10, #11, #12, #13, #15, #17, #18, #19, #35, #37, #38, #39, #40, #41 | #45, #46, #47, #48, #51, #55, #56, #57, #58, #59, #60, #61, #63, #64, #65, #66, #67, #68, #70, #71, #72, #73, #74, #77, #78, #79, #81, #82, #83, #84, #85, #113, #115, #118, #119, #120, #121, #123, #124, #125 |
| T19 ([#148](https://github.com/truffio/project-planner/issues/148)) | Browser user-story tests (Playwright) | WS6 Tests | 4 | T17 | Sonnet 5.5 | high | #4, #5, #11, #16, #18, #21, #22, #23, #24, #25, #26, #27, #28, #29, #30, #31, #32, #33, #34, #35, #37, #40, #41, #42, #43 | #52, #53, #54, #69, #76, #80, #86, #87, #88, #89, #90, #91, #92, #93, #94, #95, #96, #97, #98, #99, #100, #101, #102, #103, #104, #105, #106, #107, #108, #109, #110, #111, #112, #114, #116, #117, #122, #126, #127, #128 |
| T20 ([#149](https://github.com/truffio/project-planner/issues/149)) | Format guide, README and agent instructions | WS7 Docs | 4 | T17 | Sonnet 5.5 | medium | #3, #4 | #44 |
| T21 ([#150](https://github.com/truffio/project-planner/issues/150)) | Owner review and release | Coordinator | 5 | T18, T19, T20, T16 | Opus 5.5 | high | — | #44, #48, #90, #109 |

Model and effort mix: Opus 5.5 high ×8, Opus 5.5 xhigh ×1, Sonnet 5.5 high ×7, Sonnet 5.5 medium ×5. Reasons are on each task issue.

## 7. Coordination rules (every task)

- Work on your own branch `task/Txx-short-name`, in your own worktree. Commit only there.
- Edit only your owned paths. Need a change elsewhere (or to the contract)? Stop and ask the coordinator.
- `engine/` does not change.
- Stop every process you start (servers, watchers, browsers) before finishing.
- Keep `pytest`, `ruff`, `mypy` (Python) and `vue-tsc`, `vitest` (viewer) green on your branch.
- Report deviations from the plan in your final message and on the task issue.
- Never mention any specific client project in the toolkit's code, fixtures or docs: examples use the renovation and generic software scenarios.

## 8. Test strategy

**Implementation tests** are listed per task (issue checklists): unit tests for pure logic, property tests for the loader and sprint forecast, contract tests on the schema and generated types, service tests on a real temporary Git repository, Vitest/component tests in the viewer, a packaging smoke test, and performance tests (marker `perf`).

**User-story tests**: all 85 test objectives have a procedure in [`test-procedures.md`](test-procedures.md).
- 48 use pytest (Python acceptance, CLI, service, perf), 44 use Playwright in the browser (some both).
- 81 are fully automated; 4 have a manual part, gathered in the manual checklist (agent-from-guide, readability, feel on the owner's PC).

## 9. Risks and open questions for the reviewer

1. **File layout** — one `plan.yaml` or a folder with includes (per-file caching favours includes for large plans). T01 proposes; you decide before wave 1.
2. **Bounds** — confirm 5 s (save → screen) and 0.5 s (WBS, find) on 10,000 tasks.
3. **Open rules** — #12 one tag per structure; #17 needs never count as capacity. Defaults above.
4. **ReqViewer dependency** — Git dependency on `truffio/ReqViewer` (simple, needs network to install) or a vendored copy (works offline, must be refreshed). Recommendation: Git dependency, pinned to a tag.
5. **Column choice** is remembered in the browser per folder, not in the project files (keeps D30: the viewer never writes).
6. **Cost report unit** is changed in the plan file, not from the viewer (read-only).
7. **Retiring the old Python API** (`open_workspace`, notebook helpers): confirm nothing else of yours imports it.
8. **Risk — custom Gantt performance** at 10,000 rows: canvas from the start, measured in T11 and T16.
9. **Risk — sprint forecast rules** (D33) may meet cases the spec doesn't settle; T05 records them on the task issue for you to decide.

## 10. How to run (once built)

```
pip install .                     # Python 3.11+, no Node needed
planner check path/to/plan        # agents: list every problem
planner view  path/to/plan        # owner: opens the viewer in the browser

pytest                            # unit, property, acceptance, service
pytest -m perf                    # performance
cd viewer && npm ci && npm test   # viewer unit/component tests
cd e2e && npm ci && npm run e2e   # browser user-story tests
```
