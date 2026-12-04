# Architecture options — AI-first planning toolkit

Date: 2026-12-03 · Inputs: [`functional-spec.md`](functional-spec.md) v2.0 (with F-07), [`decisions.md`](decisions.md) D16–D38, [`ui/ui-proposal.md`](ui/ui-proposal.md), backlog #2–#43, [`test-objectives.md`](test-objectives.md), the existing code in `src/project_planner/`, and `truffio/ReqViewer`.

## 1. What we're building, and what decides the architecture

A local toolkit with four parts. **Planning files** in a Git folder, written by agents or by hand, are the only truth. The **existing Python engine** calculates the plan from them. A **read-only browser viewer** on the owner's PC follows the files live. A **checker** lets agents validate their own files. Requirements come from ReqViewer-format Markdown, and technical work is planned in sprints.

**Architecture drivers.** These are the requirements that actually shape the design; most of the spec doesn't.

| # | Driver | Where it comes from |
|---|---|---|
| D-a | **Reuse the Python engine unchanged** for calendar, scheduling, loading and cost. It has 634 tests, uses only the standard library, and schedules 10,000 tasks in 0.85 s. | D22, REQ-015 |
| D-b | **The files are the state; results follow edits and branch switches by themselves**, with no page reload and no Calculate button. The target is within 5 s of saving on 10,000 tasks. | D19, D23, #16, #25 |
| D-c | **Large plans in the browser:** 10,000-row WBS synced with a Gantt, expand/collapse/scroll within 0.5 s, sprint rows with many bars, loading charts. | #22, #29, #30, #33, #42 |
| D-d | **Never blocks:** a bad entry is left out or defaulted and the rest is calculated. Agents still get every problem, from a command they can run without the viewer. | D35, #4, #34 |
| D-e | **New calculation:** staffing needs, sprint series with parallel tracks, capacity, and the sprint forecast that moves dependent phases. | F-07, #17, #38–#41 |
| D-f | **Local, one user, read-only, offline.** No login, no hosting, nothing to pay for. Must be easy for one person plus AI agents to maintain. | D16, D18, D30 |
| D-g | **Later, not now:** iPad and remote viewing (perhaps a VPS), a team, leveling with before/after comparison, progress tracking, browser editing. | D18, D25, D26, §9 |

**Shared by all three options.** These are the same whichever option is chosen, so they aren't real choices:
- **The engine stays as it is** (`engine/`), with its tests. It is called as today: `schedule(project) → ScheduleResult`.
- **A new `planfiles` layer** reads the YAML plan files and turns them into the engine's `Project`. It is *tolerant*: unusable entries are dropped or defaulted and listed with file, item, field and line (D35). It reports format versions. It caches parsed files, so after an edit only the changed file is re-read.
- **A new sprint layer** expands each sprint series into what the engine already understands: each sprint becomes a fixed-duration task assigned to its track's team. It then forecasts the unplaced backlog into the following sprints (D33). The engine's maths isn't touched; this layer sits above it, so dependent phases move automatically.
- **Staffing needs** (#17) are a small addition to the model: carried through the plan and summed for team loading, never put in anyone's personal loading.
- **ReqViewer is used as a library** (its `graph.build()`) to read the requirements, so both tools read the same files.
- **A command line:** `planner check <folder>` (for agents; every problem in one pass, a non-zero exit code if there are errors) and `planner view <folder>` (starts the viewer).
- **YAML is read with PyYAML** (its fast C loader; it keeps line numbers for error messages). Markdown is read by ReqViewer.
- **SQLite and the CSV workspace** (`persistence/`, most of `services/`, `csv_io.py`) are retired. They stay in Git history; their tests go with them.

The options differ in **how the viewer is built and how it learns about changes**.

## 2. Assumptions and open questions

- **Assumed:** a Node.js toolchain is acceptable *for building* the front end. The old "no Node.js" rule belonged to the dropped Tkinter design (D20). Running the toolkit never needs Node. Option A avoids Node entirely if you'd rather not have it.
- **Assumed:** the owner runs Windows with a current Chrome or Edge, and Python 3.11+ is installed.
- **Assumed:** plans of up to about 10,000 tasks. 50,000 tasks schedule in about 7 s, so they work, but not at the 5 s target.
- **Open, not blocking:** the exact YAML layout (D28, decided as we go), whether a staffing need counts as capacity (#17), and whether one task can belong to several structures (#12).

---

## 3. Option A — Simple: standard-library server and a single hand-written page

**In one sentence:** a small Python web server using only the standard library serves one HTML page of plain JavaScript (no framework, no build step), in the same style as ReqViewer. The page checks every second whether anything changed.

```mermaid
flowchart LR
  F[(Plan folder<br/>YAML + Markdown + .git/HEAD)] -->|scan every 1 s| S[Python http.server<br/>planfiles + sprints + engine]
  R[ReqViewer library] --> S
  S -->|JSON| P[One HTML page<br/>plain JS, canvas Gantt]
  P -->|"changed? every 1 s"| S
  C[planner check] --> F
```

**Components**
- **Server:** Python `http.server` (standard library). It scans file modification times and `.git/HEAD` every second, recalculates when something changed, and serves JSON. *Why:* nothing to install beyond PyYAML; matches the project's no-dependency habit.
- **Page:** one `viewer.html` with plain JavaScript. The WBS is a hand-made "virtual" table (only the rows on screen are drawn, so 10,000 rows stay fast). The Gantt and the loading charts are drawn on an HTML canvas. *Why:* no Node, no build, nothing to update.
- **Change detection:** the page asks the server about once a second whether the plan has changed ("polling").

**How it handles the hard parts**
- *D-b live updates:* polling every second meets the 5 s target, but adds up to 1 s of delay. Fine on one PC.
- *D-c large plans:* doable, but the virtual table, synced scrolling, zoom, the Gantt with multi-bar sprint rows, two loading charts, the requirements tree and the sprint board are all hand-written. That's the most code of any option for the screens.
- *D-d never blocks, D-e sprints:* shared layers, same in all options.
- *D-f simple to run:* best. `pip install` and `planner view .`.

**Data:** only the plan files. Results are recalculated in memory and never stored. Backups are Git.
**Running it:** local, **$0 per month**. Nothing to watch.
**Building it:** about **3–4 weeks** of agent-assisted work to M1. Skills: Python, plain JavaScript, canvas drawing. *Biggest unknown:* how hard the hand-written screens become as views are added; there are 11 screens by M2.
**Risks and limits:** front-end code without a framework gets tangled as views, selection syncing and states multiply. Every interaction is hand-made. Accessibility and keyboard handling are on us.
**Path forward:** the server and the shared layers carry over to B unchanged; the page would be rewritten.

---

## 4. Option B — Balanced: a small Python web service and a Vue front end (chosen)

**In one sentence:** a small Python web service watches the folder and *pushes* updates to a Vue/TypeScript front end. The front end is built once and shipped inside the Python package, so running it is still a single command with no Node.

```mermaid
flowchart LR
  F[(Plan folder<br/>YAML + Markdown + .git)] -->|file events| W[watchfiles]
  W --> S[Starlette service<br/>planfiles + sprints + engine<br/>per-file cache]
  R[ReqViewer library] --> S
  S -->|JSON snapshot| P[Vue 3 + TypeScript viewer<br/>prebuilt, served by the service]
  S -->|"push: 'plan changed'"| P
  C[planner check] --> F
```

**Components**
- **Service:** **Starlette** on **uvicorn**, both small and mainstream Python web libraries. It serves the prebuilt page, a JSON snapshot of the computed plan, and a *Server-Sent Events* stream: a one-way channel the server uses to tell the page "the plan changed". *Why:* push instead of polling, little code, no heavy framework.
- **File watching:** **watchfiles**, which uses the operating system's change notifications, so it's immediate and cheap. It watches the plan files and `.git/HEAD` (branch switches). Bursts of saves are grouped (about 200 ms) so an agent writing ten files triggers one recalculation.
- **Recalculation:** runs in a background worker thread. The page shows *Recalculating…* until the new snapshot is ready (#16). On 10,000 tasks: about 0.3–1.5 s parsing (only the changed files) plus 0.85 s scheduling.
- **Front end:** **Vue 3 + TypeScript**, built with **Vite**. *Why:* mainstream and stable since 2020, templates read like ordinary HTML, AI agents write it reliably, and the build output is plain files. (React was the first proposal; the owner preferred not to use it, D39.)
  - The WBS uses **TanStack Virtual**, a widely used library that draws only the visible rows. It keeps 10,000 rows fast and lets the WBS and the Gantt share one vertical scroll.
  - The **Gantt is our own SVG/canvas component.** No off-the-shelf Gantt handles one row with many sprint bars, a shared row model with the WBS, and our zoom control. Most also carry commercial licences for the advanced parts.
  - **Loading charts are our own SVG** (bars and a 100% line), so they share the Gantt's time axis and zoom code.
  - The requirements tree and the sprint board are plain Vue components.
- **Packaging:** the built front end lives inside the Python package. `pip install`, then `planner view .` opens the browser. Node is needed only by whoever *changes* the front end.

**How it handles the hard parts**
- *D-b live updates:* the change is pushed as soon as the file is saved, typically 1–3 s end to end on 10,000 tasks. Branch switches are detected through `.git/HEAD`.
- *D-c large plans:* a proven virtual-list library plus one shared time-axis component used by the Gantt, both loading views and sprint rows. Selection is shared state in one place, so "select once, see everywhere" (#24) falls out naturally.
- *D-d / D-e:* shared layers. The "entries not used" list and the pending/incomplete states come in the snapshot.
- *D-f:* still local, offline, one command. Slightly more to maintain than A: JavaScript dependencies need occasional updates.
- *D-g later:* the same service can later run on a VPS behind a login. The page doesn't care where the service runs.

**Data:** only the plan files. Results are in memory. An optional cache of parsed files speeds up the first load of large plans. Backups are Git.
**Running it:** local, **$0 per month**. Maintenance: a dependency update a few times a year (`npm` and `pip`).
**Building it:** about **4–5 weeks** of agent-assisted work to M1. Skills: Python, TypeScript/Vue. *Biggest unknowns:* the custom Gantt's performance at 10,000 rows (use canvas if SVG is too slow) and the sprint forecast rules.
**Risks and limits:** two languages in one repository. A Node toolchain is needed to change the UI. Our own Gantt is a component we own and must test, but it's also what makes the sprint rows possible.
**Path forward to C:** keep the front end and the shared layers. Add Git-object reading, multiple branches, auth and a deployable server. Nothing is rewritten.

---

## 5. Option C — Ambitious: a Git-aware planning service, ready to host

**In one sentence:** Option B, but the service reads plans **straight from Git**, from any branch or commit, without checking them out. It is built from the start to run on a VPS for an iPad and a team later.

```mermaid
flowchart LR
  G[(Git repository<br/>any branch / commit)] -->|dulwich| S
  F[(Working folder)] -->|watchfiles| S[FastAPI service<br/>planfiles + sprints + engine<br/>result cache per commit]
  R[ReqViewer library] --> S
  S -->|WebSocket + REST| P[Vue 3 + TypeScript viewer]
  S -.later.-> A[Login, VPS, iPad]
  C[planner check] --> F
```

**Components (beyond B)**
- **FastAPI** instead of Starlette, for a typed, documented API ready for other clients such as an iPad app or scripts. **WebSockets** instead of one-way push, ready for collaboration later.
- **dulwich**, a pure-Python Git library, to read any branch or commit directly. This enables **"compare this agent's branch with main" side by side** (dates moved, sprints added). That's journey 1 (reviewing an agent's proposal) taken further, and the before/after view leveling will need (D25).
- **A result cache keyed by Git commit:** a plan already computed for a commit opens instantly.
- **Deployable:** a container image, configuration for running on a VPS, and an auth hook (off by default).

**How it handles the hard parts**
- Everything in B, plus *D-g:* iPad or remote viewing becomes "deploy and log in", and branch comparison is built in.
- *D-f:* heavier. More moving parts locally, and Git reading must match what Git itself does (submodules, line endings, unusual repos).

**Data:** plan files and Git objects, and a result cache on disk. Backups are Git.
**Running it:** locally **$0**. On a VPS later, roughly **$5–20 per month** (estimate).
**Building it:** about **7–10 weeks** to M1. *Biggest unknowns:* Git-reading edge cases, and comparison features nobody has specified yet.
**Risks and limits:** it builds for needs that are deferred (D18, D25, D26). Its extra pieces aren't covered by the current backlog or test objectives, so they would be untested scope.
**Path forward:** this is the top of the range.

---

## 6. Comparison

| | A — Simple | B — Balanced | C — Ambitious |
|---|---|---|---|
| Fit to agreed backlog (M1–M3) | Full, with effort | Full | Full + extras |
| Time to first usable version (M1) | 3–4 weeks | 4–5 weeks | 7–10 weeks |
| Running cost | $0 | $0 | $0 local; $5–20/month hosted |
| Maintenance effort | Low (no deps) → rises with views | Low–Medium | Medium–High |
| Live updates (D-b) | Polling, ≤1 s extra | Push, immediate | Push, immediate |
| Large plans and 11 screens (D-c) | Hard, all hand-made | Good | Good |
| Toolchain to run it | Python only | Python only | Python (+ container if hosted) |
| Toolchain to change the UI | None | Node | Node |
| Ready for iPad / remote / team (D-g) | Rewrite the page | Add hosting + login | Built in |
| Branch comparison, before/after | No | Later addition | Built in |
| Lock-in | None | Low (mainstream) | Low–Medium |
| Overall risk | Medium (UI complexity) | **Low** | Medium (scope) |

## 7. Recommendation: **Option B**

1. **The screens decide it.** Eleven agreed views, a 10,000-row WBS synced with a custom Gantt, multi-bar sprint rows, shared selection and live states are exactly what a component framework and a virtual-list library are for. In A all of it is hand-made and grows harder with every view. C adds nothing the backlog asks for.
2. **It stays as easy to run as A.** One `pip install`, one `planner view .`, offline, $0. Node is only for whoever changes the UI, and that's mostly agents.
3. **It keeps the doors open.** The same service can later be hosted for an iPad or a team (D18, D16), and C's Git reading and branch comparison can be added on top without a rewrite.

**What would change my mind**
- **No Node toolchain at all, even for building,** or a deliberately minimal M1 (WBS + Gantt only) → **A**. Its server and shared layers carry over if you move to B later.
- **iPad, remote access or a second person needed within about 6 months, or branch comparison wanted in M1** → **C**, or B with dulwich-based branch reading added early.
- **Plans regularly above about 30,000 tasks** → add incremental recalculation to the plan (an engine change) in whichever option.

## 8. First steps (Option B)

1. **Write the plan-file format v0.1** and its `planfiles` loader against the engine's `Project`: tolerant loading, file/item/field/line problems, and `planner check`. Prove it on the library example and on the 10,000-task generator, with output converted to YAML.
2. **Build the walking skeleton end to end:** a Starlette service with watchfiles and push, a Vue page showing the WBS and Gantt with shared scroll for a small plan, and `planner view .` packaging. Measure save → screen on 10,000 tasks.
3. **Retire SQLite and CSV:** remove `persistence/`, the workspace services and `csv_io.py` with their tests. Keep the engine and its tests green throughout.

## 9. Decision

**Option B, with Vue 3 instead of React** — decided 2026-12-03 by the owner (D39).

- *Why:* B's reasons above (the screens need a component framework; as easy to run as A; hosting and branch comparison can be added later). The owner prefers not to use React; Vue 3 is equally mainstream, and TanStack Virtual supports it.
- *Accepted risks:* two languages in one repository; Node is needed to change the UI (not to run it); the Gantt and loading charts are our own components, to be tested and kept fast at 10,000 rows.
- *Revisit if:* iPad, remote access or a second person is needed within about 6 months (move towards C), or plans regularly exceed about 30,000 tasks.
