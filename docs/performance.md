# Performance benchmarks

Two parts: the file-based toolkit (loader, sprints, links, engine, snapshot builder, live service; T16, first) and the older engine-only benchmarks (T42, second).

# File-based toolkit (T16)

Targets (decisions D41 and D8, spec 7.1): on 10k tasks, load + schedule < 2 s (test objective 62) and a saved edit on screen within 5 s (test objective 75; measured here as save -> gzipped snapshot fetched and parsed).

## Method

- Reproduce: `python -m pytest -m perf tests/perf/test_v2_perf.py -s` (excluded from the default run; about 2.5 min). Plan folders come from `tools/plan_to_yaml.py` (`generate(n, seed=0)` written with `write_plan`): 1k = 1,110 nodes / 40 people, 10k = 11,100 nodes / 400 people / 101 files, 50k = about 55k nodes / 2,000 people.
- Best of 3 for 1k and 10k, one run for 50k. "Cold" = the loader's parse cache cleared first; "cached" / "warm" = files unchanged since the previous call. Schedule = `engine.schedule.schedule(plan.project)`. `build_snapshot` includes loading, links, sprints, schedule, loading series and rows. Snapshot size = compact JSON (raw) and gzip level 6.
- save -> ready: the real service (`create_app(folder, build_snapshot=build_snapshot)`, uvicorn on a free port, SSE client from `tests/service/conftest.py`) on the 10k plan; one `wbs` file gets a duration edit (7d <-> 8d) and the clock runs from the write until the `ready` event, then until `GET /api/snapshot` (gzip) is downloaded and parsed with `json.loads`. Includes the watcher's 200 ms quiet period. Best of 3 (to `ready`: 3.19, 3.10, 3.13 s).
- Machine: Windows 11, 12 logical CPUs, CPython 3.11. Numbers vary with machine and load.

## Results (seconds unless noted)

| Operation | 1,000 | 10,000 | 50,000 |
|---|---:|---:|---:|
| `load_folder` cold | 0.092 | 0.965 | 8.32 |
| `load_folder` cached | 0.045 | 0.461 | 2.93 |
| engine `schedule` | 0.051 | 0.704 | 4.73 |
| load (cold) + schedule | 0.129 | 1.771 | 10.13 |
| `build_snapshot` cold | 0.226 | 3.03 | 23.04 |
| `build_snapshot` warm | 0.192 | 2.43 | 18.24 |
| snapshot JSON raw (MB) | 1.47 | 20.5 | 199.9 |
| snapshot JSON gzip (MB) | 0.15 | 1.77 | 9.60 |
| save -> `ready` | - | 3.10 | - |
| save -> snapshot fetched and parsed | - | 3.27 | - |

## Against the targets

| Target (10k tasks) | Measured | Met |
|---|---:|---|
| load + schedule < 2 s (objective 62) | 1.77 s | yes, 11% headroom |
| save -> snapshot fetched < 5 s (objective 75) | 3.27 s | yes |

Both are asserted. The first is close: schedule alone is 0.70 s and a cold load 0.97 s, so a slower machine can cross 2 s. Scaling 10k -> 50k is 5.7x (load) to 7.6x (build) for 5x the size; 50k is recorded only and far outside the targets (load + schedule 10 s; a save would take about 20 s).

## Where the time goes (10k, cProfile of a warm `build_snapshot`, 4.9 s under the profiler)

- `_context` 1.5 s: `plan_sprints` 1.42 s, of which the engine schedule is 1.29 s (profiler-inflated; 0.7 s unprofiled). Result assembly inside the schedule is 0.83 s.
- Loading series 1.56 s (`_loading`): `_series_text` 0.72 s (802 calls, daily series rendered as text), `person_daily` 0.41 s, `spread` 0.38 s. 143k `Decimal` conversions (`analysis.numbers.dec`) cost 0.5 s overall.
- Rows 0.65 s (`row_dicts`).
- File load 1.28 s under profile even when warm: the parse cache keeps parsed files, but the plan itself is rebuilt (`_Build.run`, 1.26 s) on every call, so "cached" only saves the YAML parse (0.97 s -> 0.46 s).
- Service path (3.1 s to `ready`): about 2.4 s warm build, 0.2 s watcher quiet period, the rest serialising and gzipping the 20.5 MB snapshot. The fetch itself moves 1.77 MB and, with `json.loads` of 20 MB, adds about 0.17 s.

## Snapshot size (10k, raw 20.5 MB)

| Part | MB |
|---|---:|
| `loading` (daily series, 400 people x 2,912 days) | 11.4 |
| `rows` | 7.8 |
| `dependencies` | 1.1 |
| `people`, `calendar`, other | 0.2 |

## Recommendations

1. Load + schedule has little headroom (1.77 of 2.0 s). Cheapest wins: make `_Build.run` incremental (reuse the previous plan for unchanged files) and trim the engine's `_assemble` (0.83 s of 1.29 s profiled is result assembly, fingerprints and cost views the snapshot may not need).
2. Shrink the snapshot: the daily loading series is 56% of the raw size. Send weekly or run-length-encoded loading (series are mostly flat or zero), or serve it lazily from a separate endpoint so first paint does not need it. Gzip already brings the transfer to 1.77 MB, so this mainly saves build time (1.56 s) and the 20 MB JSON parse in the browser.
3. `_series_text` (0.72 s) can be vectorised or recomputed only for people whose assignments changed.
4. For sub-second saves, cache snapshot parts per changed file; only needed if 10k plans must update faster than about 3 s.
5. 50k is not usable interactively (23 s build, 200 MB raw); it would need 1 to 4 plus paginated `rows`.

# Engine-only benchmarks (T42)

Targets from the functional specification section 4.1: scheduling 10k tasks in under 2 s, leveling 10k tasks in under 30 s. Everything else below is recorded for information.

## Method

- Reproduce: `python -m pytest -q -m perf tests/perf -s` (excluded from the default run). Total time of the perf run: about 110 s.
- Projects come from `tools/generate_large_project.py` (`generate(n_tasks, seed=0)`, seed 0): phases -> work packages -> leaves (depth 3, about 10 leaves per package, 10 packages per phase), about 5% milestones, duration or effort sizing in h and d, about 1 resource per 25 tasks, 1-3 assignments per task at 25-100%, about 1.3 dependencies per leaf (mostly FS inside packages, cross-package links of all four types with signed lags), six holidays. The 10k project has 11,100 nodes, about 12.2k dependencies and about 18.9k assignments. `python tools/generate_large_project.py 10000 out.csv` writes it as CSV.
- Timings are wall-clock `time.perf_counter`, best of 3 for 1k and 10k, a single run for 50k. `wbs_rows`/`gantt_rows` are warm (caches primed, best of 5). `import_csv`, `save_as`, `load`, `export_csv` run on a workspace backed by a file database in a pytest `tmp_path`; `import_csv` reads a CSV file path; `save_as` and `load` include the stored schedule result (a schedule is computed before saving); `set_sizing` is one edit on the loaded workspace. `schedule` and `level` call `engine.schedule.schedule` / `level` directly (level uses the dependency-only result as base).
- Machine: Windows-10-10.0.26200-SP0, AMD64 Family 25 Model 97 (AMD, 12 logical CPUs), CPython 3.11.11. Numbers vary by machine and load.

## Results (seconds)

| Operation | 1,000 | 10,000 | 50,000 |
|---|---:|---:|---:|
| generate (not product code) | 0.0154 | 0.1789 | 1.2015 |
| `schedule` | 0.0573 | 0.8510 | 7.2649 |
| `level` | 0.0701 | 1.0942 | 9.2904 |
| `import_csv` | 0.1840 | 2.0778 | 16.6160 |
| `save_as` | 0.0219 | 0.2426 | 1.6404 |
| `load` | 0.0769 | 0.9988 | 6.2525 |
| `export_csv` | 0.1507 | 1.5658 | 10.9362 |
| `wbs_rows(limit=50)` warm | < 0.0001 | 0.0002 | 0.0001 |
| `gantt_rows(limit=50)` warm | < 0.0001 | 0.0001 | 0.0001 |
| `set_sizing` (one edit) | 0.0032 | 0.0434 | 0.8046 |

## Against the targets

| Target (10k tasks) | Measured | Met |
|---|---:|---|
| schedule < 2 s | 0.85 s | yes |
| level < 30 s | 1.09 s | yes |

The test asserts both. Scaling from 10k to 50k is roughly linear to slightly super-linear (schedule 8.5x, level 8.5x, import 8x, load 6x, set_sizing 18x for 5x the size).

## Hotspots (cProfile, 10k, profiler overhead inflates absolute times)

Not optimized; reported for the orchestrator.

**`schedule` (1.38 s under profile).** `_assemble` (result assembly) takes about 63% (0.88 s); the forward pass itself is small. Within it: `ScheduleResult.__init__` 0.51 s, fingerprints (`schedule_fp`/`cost_fp`, `_schedule_payload`) about 0.16-0.2 s, `_cost_views` 0.19 s (`compute_costs` 0.15 s), `compute_sizing` 0.18 s (`size_node` x10k), `validate` 0.19 s (`network.cycles`/`strongly_connected_components` run 3 times, 0.11 s), `compute_loading` 0.09 s, `topological_order` 0.09 s. About 110k `sorted` calls cost 0.19 s in total.

**`level`.** 2.5 s under profile, but `leveling.level` itself is only 0.43 s; the rest (about 1.3 s) is again `_assemble` of the leveled result plus fingerprints (0.35 s), so leveling is dominated by result assembly, not the algorithm.

**`import_csv` (6.4 s under profile).** `csv_io.parse` is 5.4 s: `_phase1` 4.5 s, of which `_tokenize` (pure-Python tokenizer) 1.9 s, `_check_columns` 0.7 s (43k calls), `_trim` 2.0M calls 0.46 s; `_phase2` 0.9 s. Then `reload` 0.62 s (`load_project` 0.58 s), `save_project` 0.42 s (sqlite `executemany` 0.36 s), `validate` 0.36 s. The wide 45-column header means about 2M cells per 10k tasks.

**`export_csv`.** 4.1 s under profile, nearly all in `_line`/`_quote`: 1.96M `_quote` calls each doing a per-character `any(...)` over the cell (9.8M generator steps). A fast-path check (e.g. a regex or `str.translate` test) would remove most of it.

**`set_sizing`.** 0.22 s at 10k under profile, all in `Workspace._replace` -> `dataclasses.replace(Project)` -> `Project.__post_init__` (re-sorting and re-indexing all collections, `_sorted_unique`, key dictionary). Every single edit pays an O(n) project rebuild, hence 0.8 s at 50k.

## Surprises

- The engine passes are cheap; fixed costs around them (result assembly, fingerprints, repeated validation/SCC passes, CSV tokenizing/quoting, O(n) project rebuild per edit) dominate.
- Per-edit cost is O(n): about 43 ms at 10k and 0.8 s at 50k, which may matter for interactive editing of very large projects.
- Windowed reads are effectively free once warm (about 0.1 ms).
- All sizes are far inside the 10k targets; 50k remains under about 17 s for every operation.
