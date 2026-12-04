# Viewer

Read-only local web viewer for the planner: Vue 3, TypeScript (strict), Vite. It shows the JSON snapshot served by the Python service (`GET /api/snapshot`) and follows `GET /api/events` (Server-Sent Events). It never writes (D30). Contract: [`../contract/`](../contract/README.md); screens: [`../docs/ui/`](../docs/ui/ui-proposal.md).

This folder holds the shell (T07): header, menu bar, status bar, stores, commands, the shared time axis and zoom control, and the registry the screens plug into. The screens themselves come from T11-T15.

## Scripts

| Command | What it does |
|---|---|
| `npm ci` | Install (Node 20.19+). |
| `npm run dev:mock` | Mock service **and** Vite dev server in one process: `http://localhost:5173`, controls at `http://127.0.0.1:5180/mock`. No Python needed. |
| `npm run dev` | Vite only; `/api` is proxied to `VITE_API_TARGET` (default the mock port). Use it with the real service: `VITE_API_TARGET=http://127.0.0.1:8765 npm run dev`. |
| `npm run mock` | The mock service alone (`node mock/server.mjs`). |
| `npm test` | Vitest: stores, time axis, shell components, mock server. |
| `npm run typecheck` | `vue-tsc --noEmit`. |
| `npm run build` | Typecheck, then build into `../src/project_planner/service/static/` (relative asset paths). The built files are **not** committed. |

### Mock service

`node mock/server.mjs [--port 5180] [--example renovation] [--delay 1200] [--tick 0] [--startup-delay 0]`, or the environment variables `MOCK_PORT`, `MOCK_EXAMPLE`, `MOCK_DELAY`, `MOCK_TICK`, `MOCK_STARTUP_DELAY`. It serves `contract/examples/<example>.json` (`renovation`, `sprints`, `bad-entries`, `empty`, `large-1k`) with an ETag, and sends `recalculating` / `ready` / `branch` / `error` events:

- on demand, from `/mock` (links) or `GET /mock/recalc[?delay=ms]`, `/mock/example/<name>`, `/mock/branch?name=<b>`, `/mock/error[?message=]` (add `&json` to get JSON instead of a redirect);
- on a timer with `--tick <ms>`;
- `--startup-delay <ms>` serves the "before the first build" placeholder first.
- `GET /api/snapshot?example=<name>` returns one other example for that request only (handy with curl).

## Packaging

The wheel carries the built viewer as package data (`service/static/**/*`), so an installed `planner view` needs Python only. Build the viewer before the wheel:

```
python tools/build_viewer.py            # npm ci if needed, npm run build
python tools/build_viewer.py --wheel    # ... then python -m build --wheel into dist/ (pip install build)
```

A wheel built without this step serves a placeholder page (the API still works). `tests/packaging/test_wheel.py` (marker `slow`, needs the network) builds the wheel, installs it into a fresh virtual environment and fetches the page and a real snapshot with no Node on the PATH.

## Structure

```
src/main.ts                  creates the context, mounts the app
src/app/                     shell wiring
  App.vue                    header, menu bar, view, status bar, toasts, overlays
  context.ts                 all stores + command bus + wiring; useAppContext()
  commands.ts                the command bus and the list of commands
  menus.ts, shortcuts.ts     the menu table (View / Project / Help) and keyboard shortcuts
  views.ts                   the fixed catalogue of the seven views and what each offers
  registry.ts                where feature folders plug in (see below)
  theme.css                  greyscale CSS variables (--pp-*) every screen should use
  testing.ts                 test helpers only
src/stores/                  snapshot, selection, view, viewport, prefs, toasts, api (plain Vue refs, no Pinia)
src/components/shell/        HeaderBar, MenuBar, StatusChip, StatusBar, ToastHost, placeholders, status.ts
src/components/time/         timeAxis.ts (date <-> x, headers, shading), ZoomControl, TimeFooter, TimeScaleHeader, useCtrlWheelZoom
src/contract/snapshot.ts     generated types: never edit
mock/                        mock service (server.mjs, dev.mjs) and its tests
```

## View registry: how screens plug in

`src/app/registry.ts` globs these files and merges their default exports, so **a new screen never edits a shell file**:

```
src/views/main/index.ts         T11  wbs-gantt, wbs-only, gantt-only
src/components/find/index.ts    T11  the Find box (menubar)
src/dialogs/<name>/index.ts     T12  Project info, Columns dialog, items-not-shown list, details panel (overlays)
src/states/<name>/index.ts      T12  empty-folder state (and any overlay)
src/views/loading/index.ts      T13  loading-person, team-loading
src/views/requirements/index.ts T14  requirements
src/views/sprints/index.ts      T15  sprint-board
```

```ts
// src/views/main/index.ts
import { defineContribution } from '@/app/registry'
import MainView from './MainView.vue'
export default defineContribution({
  views: { 'wbs-gantt': MainView, 'wbs-only': MainView, 'gantt-only': MainView },
})
```

A contribution (all keys optional):

| Key | Meaning |
|---|---|
| `views` | Component per view id. Mounted with the prop `viewId` and given the whole area between menu bar and status bar. Until registered, the id shows a placeholder, so every View menu entry works. A later contribution (sorted by path) wins. |
| `overlays` | Mounted once at the app root, always, no props. Dialogs, popovers, the details panel. They open on a command: `useAppContext().commands.on('columns.open', () => ...)`. |
| `menubar` | Placed at the right end of the menu bar (the Find box). |
| `states.empty` | Replaces the built-in "No plan found in this folder" body. |

Inside a component use `const { snapshot, selection, view, viewport, prefs, toasts, commands, run } = useAppContext()`.

### Commands

The shell sends commands (menus, shortcuts, header, status chip); anybody can listen. `run()` tells the caller whether a handler took it; if none did, a brief "... is not available yet" notice appears, so a placeholder is visible rather than silent.

| Command | Handled by | Payload |
|---|---|---|
| `view.show`, `zoom.in/out/fit`, `tree.expandAll/collapseAll`, `deps.toggle` | the shell (changes the stores below); other code may listen too | `{ view }` for `view.show` |
| `columns.open` | T12 | none |
| `projectInfo.open` | T12 | `{ anchor?: HTMLElement }` (the name button) |
| `notShown.open` | T12 | `{ anchor?: HTMLElement }` (the status chip) |
| `find.focus` | T11 (Ctrl+F is only taken when someone listens) | none |
| `help.formatGuide` | T12 | none |

### Stores a view uses

- `snapshot.snapshot` (shallow ref of the whole `Snapshot`), `.rows`, `.rowsById`, `.pending` (a recalculation is under way: keep showing the data), `.hasPlan`, `.branch`. Never mutate it.
- `selection.selectedId`, `selection.select(id)`, `selection.reveal(id)` (selects, expands the groups above the row), `selection.revealRequest` (watch it, then scroll to the row; `seq` changes with every request). The selection is dropped when a new snapshot no longer has the row.
- `view.current`, `view.showDependencyLines`.
- `viewport`: `pxPerDay`, `scale`, `scrollLeft`, `scrollTop`, `collapsed` / `isCollapsed(id)` / `toggle(id)`. A view **restores** its scroll from here when it mounts and **writes** it back when the owner scrolls (`setScroll(left, top)`), and reports the width of its time area with `setVisibleWidth(px)` (needed for Fit). Nothing here is reset by a snapshot update or a branch switch.
- `prefs.get(key, fallback)` / `prefs.set(key, value)` / `prefs.ref(key, fallback)`: per plan folder, in `localStorage`, never in the plan files. Keys in use: `view`, `dependencyLines`, `columns` (T12).

### Time views (Gantt, loading per person, team loading)

```vue
<TimeScaleHeader :axis="axis" :scroll-left="viewport.scrollLeft.value" :viewport-width="width" />
... the drawing ...
<TimeFooter><!-- the horizontal scrollbar --></TimeFooter>   <!-- zoom control sits at its right end -->
```

`createTimeAxis(calendar.start, calendar.end, viewport.pxPerDay.value)` gives `dateToX`, `spanX(start, finish)` (to the end of the finish day), `milestoneX`, `xToDate`, `header()` and `nonWorking(snapshot.calendar.non_working)`. Call `useCtrlWheelZoom(areaRef)` once for Ctrl + wheel. Zoom is shared by all time views, so they stay aligned when switching. Using `TimeFooter` is what keeps the control identical, in the lower-right corner, and out of the way of the scale labels (it sits in the strip next to the scrollbar, below the drawing, never over the header).

## Conventions

- `data-testid` on everything the browser tests need: `menu-<id>`, `menu-<id>-list`, `menu-item-<entry id>` (`data-checked`), `status-chip` (`data-state`: connecting, unreachable, recalculating, error, empty, not-shown, incomplete, ready), `project-name`, `branch-chip`, `folder`, `statusbar`, `toast`, `zoom-control`, `zoom-out`, `zoom-in`, `zoom-slider`, `zoom-scale`, `zoom-fit`, `time-scale`, `time-scale-label`, `time-footer`, `app-body` (`data-view`). Give your own screens ids in the same style.
- Greyscale, structure first (as the wireframes): use the `--pp-*` variables from `theme.css`.
- The viewer only does layout, zoom bucketing and formatting; never planning calculations (contract README).
- A shared 10,000-row snapshot is held in a shallow ref: do not wrap it in `reactive()` or copy it.
- Strict TypeScript, `vue-tsc --noEmit` and `npm test` must stay green. Tests sit next to the code (`*.test.ts`).
- Keyboard: `Ctrl`/`Cmd` + `1`..`7` views, `=` / `-` / `0` zoom, `F` find. The browser keeps its own `Ctrl+=` etc. in views without a time axis.
