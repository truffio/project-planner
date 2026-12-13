# Architecture options — talking to the plan (F-09)

Date: 2026-12-12 · Branch `docs/talk-to-the-plan` · Epic [#259](https://github.com/truffio/project-planner/issues/259) (features #242–#258, UI features #261–#263), decisions D55–D65, agreed screens S10–S12 ([`ui/ui-proposal.md`](ui/ui-proposal.md)), test objectives #264–#321.

The toolkit's architecture is decided (D39, [`architecture-options.md`](architecture-options.md); D52, [`architecture-options-register.md`](architecture-options-register.md)): a local Python service (Starlette, uvicorn, watchfiles) builds a snapshot of the plan folder and pushes it to a Vue viewer; a pure **edit layer** turns *(file texts, one edit request)* into *(new texts, answer)* and is used by the viewer (`POST /api/edit`) and by `planner edit`. This document decides only what F-09 adds: **how an AI assistant reaches the planner (an MCP server), which process does the writing, and how the edit layer grows to cover all plan data.**

*MCP (Model Context Protocol)* is the open standard by which AI assistants (Claude Code, Claude Desktop, other chat apps and agents) call tools offered by a program. A tool is a named action with a described set of inputs; the assistant decides when to call it. An MCP server can be reached in two ways: **stdio** (the assistant starts the program and talks to it through its input and output; local only) or **HTTP** (the assistant connects to an address; local or remote).

## 1. What decides the architecture

| # | Driver | Where it comes from |
|---|---|---|
| T-a | **Any assistant that speaks MCP, now local, later in the cloud.** For now the owner starts the assistant in the plan folder; later any chat app, with the files hosted. | D55, #242, #253 |
| T-b | **All plan data can be changed, exactly and safely.** Tasks, sizing, dependencies, assignments, staffing needs, requirements, register, people, sprints, backlog, calendar, settings. Each change touches only its lines, is checked before saving, and is refused whole with a reason when invalid. Today the edit layer covers only the register, calendar and people. | D56, D65, #244–#249, #252, #254–#257 |
| T-c | **The owner and the assistant work at the same time, and the viewer knows who did what.** Live refresh, no silent overwrite in either direction, and the viewer marks *the assistant's* changes (not the owner's) and names the author. | D61, #242, #252, #262, TO #266, #301, #318–#320 |
| T-d | **Answers come from the planner's calculation**, including *what drives a date* and the list of proposed values. | D57, #243, #250, #261 |
| T-e | **Provenance and safety rules live in the planner, not in the assistant's memory.** Origin of every value; confirmed only when the owner says so; deletions with dependents only after the owner agrees. | D59, D65, #250, #252 |
| T-f | **Assistants handle a small set of clear tools better than a long list,** and building a first WBS means many changes at once. | #244, TO #272 |
| T-g | **Later, not now:** files in the cloud and invited users (D55, D58); undo, history, "what if" and version control (D60, D63). | Spec §9 |

Speed: a plan of 10,000 tasks must still show a change within 5 s (D41, TO #265).

### Shared by all three options

The largest part of the work is the same whichever option is chosen:

1. **Edit layer for all plan data.** New pure operations, in the style of D52 (exact line rewrites, fingerprints, `NOT_ALLOWED` / `INVALID_VALUE` / conflict answers, nothing written on refusal): WBS items (add, rename, describe, move with children, delete, permanent IDs and `retired_ids`), sizing (effort/duration, units kept), dependencies (four types, lag/lead, cycle and self checks), assignments and staffing needs, requirements fields already exist, sprint series and tracks, backlog items and placements, plan settings. Each value written by an operation carries its **origin** (`owner`, `source` with reference, `proposed` with reasoning; D59).
2. **Batches.** An operation list applied as one change: all valid, or nothing written. A first WBS from a brief is one call, not forty (T-f).
3. **Two-step deletion.** A delete of something others depend on is answered with the dependents and a `NEEDS_CONFIRMATION` refusal; the assistant asks the owner and repeats the call with `confirmed: true` (D65, #252).
4. **Questions.** A read layer over the snapshot: overview, find items, item details, dates, costs, loading, gaps and problems, proposed values, and a new engine function **driving chain** (the predecessors whose finish, plus lag, sets each start) for "why this date" (#243).
5. **Tools.** About fifteen MCP tools grouped by subject, each taking a list of changes: `plan_overview`, `find`, `get_item`, `results`, `explain_date`, `list_proposed` (read); `change_wbs`, `set_sizing`, `set_dependencies`, `set_staffing`, `change_requirements`, `arrange_register`, `change_people`, `change_sprints`, `change_calendar`, `change_settings`, `confirm_values`, `plans` (list, open, create). Tool descriptions carry the rules (origins, ask before deleting), so the assistant needs no format guide (REQ-056).
6. **Technology:** the official MCP Python SDK (`mcp` package), which offers both stdio and HTTP; Python 3.11 as today.

**Limit shared by all options:** the planner cannot hear the conversation. When the assistant says a value is the owner's, or that the owner said "keep those", the planner trusts it. Tool descriptions make the rule explicit and the viewer makes proposed values visible (italics, the "n proposed" list), but a careless assistant could mislabel a value. No option removes this.

## 2. Assumptions and open questions

- One user, one machine, local files for now (D58, D60). The assistant runs on the same machine.
- The viewer is not always open when the owner talks to the assistant; the assistant must still work.
- Claude Code is the reference assistant (TO #264, #303); others work if they speak MCP over stdio or HTTP.
- Hosting in the cloud is not planned for this milestone; options are judged on how far they move toward it, not on doing it.
- Open: whether the owner wants to talk to the assistant about a plan while a different plan is open in the viewer. Assumed **no**: one plan at a time, and opening another plan in the chat moves the viewer too (#258).

## 3. Option A — Simple: a stdio server beside the viewer

**In one sentence:** `planner mcp` is a separate small program the assistant starts in the plan folder; it calls the edit layer and the snapshot builder directly and writes the files itself, and the viewer sees the changes by watching the folder.

```mermaid
flowchart LR
  AI[AI assistant] -- stdio --> M[planner mcp]
  M -- edit layer / snapshot --> F[(plan files)]
  M -- appends --> J[(.planner/changes.jsonl)]
  V[planner view service] -- watches --> F
  V -- watches --> J
  V -- push --> B[Viewer in browser]
  B -- POST /api/edit --> V
```

**Components**
- `planner mcp` (Python, `mcp` SDK, stdio): the tools of §1.5; reads the folder, builds the snapshot in its own process for questions, writes atomically under the same file lock as `planner edit` (D53).
- **Change journal** `.planner/changes.jsonl`: one line per change (time, author `assistant`, items, summary). It is not plan data (D23 holds) and is ignored by Git. The viewer service watches it to mark rows and show the notice (#262).
- The viewer service is unchanged except for reading the journal.

**How it handles the hard parts**
- T-a: works with any assistant that can start a local program (Claude Code, Claude Desktop). Cloud: not addressed; stdio cannot be reached remotely.
- T-b, T-e: shared edit layer, same checks as the viewer.
- T-c: two writers (the MCP process and the viewer service), protected by fingerprints and the file lock, as agents and the viewer already are today. Authorship comes from the journal; the viewer learns of a change in two steps (file event, then journal event) and must match them, which is fiddly (a change in the journal whose file event has not arrived yet, or the reverse).
- T-d: each question rebuilds the snapshot in the MCP process: about 1–3 s on a 10,000-task plan, more if several questions come in a row (it can cache until a file changes).

**Data:** the plan files, plus the journal (disposable). Backups: as today (the owner's copies; no Git, D60).

**Running it:** local, no cost. One more entry in the assistant's settings: `planner mcp` started in the plan folder.

**Building it:** about 3–4 weeks of work for one developer with agents, of which 2–3 are the shared edit-layer work. Unknown: how well the viewer can pair file events with journal entries.

**Risks and limits:** two processes compute the same snapshot and can briefly disagree; the journal is a second source of "what happened" that can drift from the files; switching plans from the chat (#258) needs the viewer to follow a choice made in another process (through another file). Nothing here moves toward the cloud.

**Path forward:** the tools and the edit layer move unchanged into Option B; only the process that hosts them and the journal change.

## 4. Option B — Balanced: the MCP server inside the planner service (recommended)

**In one sentence:** the running planner service (the one behind the viewer) also offers the MCP tools over local HTTP; a tiny `planner mcp` stdio bridge starts the service if needed and connects assistants that only speak stdio, so every change, from the viewer or the assistant, goes through one process.

```mermaid
flowchart LR
  AI1[Assistant speaking stdio] -- stdio --> BR[planner mcp bridge]
  BR -- HTTP + token --> S
  AI2[Assistant speaking HTTP] -- HTTP + token --> S
  subgraph S[planner service, 127.0.0.1]
    MCP[/mcp tools/] --> E[edit layer]
    API[/api/edit/] --> E
    E --> SN[snapshot in memory]
    SN --> EV[event stream]
  end
  E -- atomic writes --> F[(plan files)]
  S -- watches --> F
  EV -- push: change, author, items --> B[Viewer in browser]
  B --> API
```

**Components**
- **MCP endpoint in the service** (`mcp` SDK, HTTP transport mounted in the Starlette app at `/mcp`): the tools of §1.5, calling the same edit layer as `/api/edit`, under the same per-folder lock.
- **`planner mcp` bridge** (stdio): finds the service for the folder (a small `.planner/service.json` with port and token, written by the service at start), starts `planner view --no-browser` in the background if none runs, and relays messages. This is the line the Work with AI page shows (S12).
- **Access control:** the endpoint accepts only local connections that present the token from `service.json` and refuses browser pages (origin check), as R-e did for `/api/edit` (D52).
- **Change events:** after each write, the service pushes one event to the viewer: author (`assistant`, `you (viewer)`), items, summary. The viewer marks rows and shows the notice from it (#262); no journal is needed.

**How it handles the hard parts**
- T-a: stdio assistants through the bridge, HTTP assistants directly. Cloud later: the same HTTP endpoint, hosted, with proper sign-in (OAuth, which MCP specifies for remote servers) replacing the token.
- T-b, T-e: shared edit layer.
- T-c: one writer process for both the viewer and the assistant; conflicts are decided in one place, in both directions (TO #301); authorship is known at the moment of the write, so marks and notices are exact. Hand edits of the files are still picked up by watching.
- T-d: questions read the snapshot already in memory and kept current, so answers are immediate and always match the viewer (TO #268).
- #258: opening or creating a plan from the chat uses the service's existing project switching; every viewer tab follows, as with File › Open.

**Data:** the plan files only, plus `.planner/service.json` (port and token, rewritten at each start, ignored by Git).

**Running it:** local, no cost. The service may now run without a browser tab, started by the bridge; it stops when the last assistant and viewer have gone (idle timeout), so nothing is left running.

**Building it:** about 4–5 weeks for one developer with agents: the same 2–3 weeks of edit layer, plus the endpoint, bridge, events and access control. Unknowns: the SDK's HTTP transport inside the existing Starlette app and its event loop; making the background start reliable on Windows.

**Risks and limits:** the assistant now depends on the service process (mitigated by the bridge starting it); a bug in the service affects both the viewer and the assistant; one more local network endpoint to protect.

**Path forward:** Option C adds a journal of operations and remote hosting to this same service; nothing here is thrown away.

## 5. Option C — Ambitious: a hosted plan service with an operation journal

**In one sentence:** Option B's service, built from the start to run in the cloud for several users, recording every operation in a journal that gives undo, history and "what if".

```mermaid
flowchart LR
  AI[Any chat app] -- HTTPS + OAuth --> S
  V[Viewer] -- HTTPS + sign-in --> S
  subgraph S[Plan service, hosted]
    MCP[/mcp/] --> OP[operations]
    API[/api/] --> OP
    OP --> E[edit layer]
    OP --> J[(operation journal)]
    E --> SN[snapshots per plan]
  end
  E --> F[(plan files per user, in storage)]
```

**Components:** B's service plus: **sign-in** (OAuth 2.1 for MCP clients and the viewer); **workspaces** per user, plan files in object storage or a Git-backed store; an **operation journal** (each batch with author, time, before and after texts) giving undo (D63), history and later version control (D60); **"what if"**: apply a batch in memory, build a snapshot, answer, discard (D63); a container image and a host (a small VPS or a platform service).

**How it handles the hard parts:** everything B does, plus remote chat apps (T-a later), and several people on one plan with the journal ordering their changes (D58 later). The edit layer and tools are B's.

**Data:** plan files per user in storage, the journal per plan (append-only; it holds old texts, so it grows), backups of both, and user accounts.

**Running it:** hosting, storage and backups: roughly $15–60 a month for a few users (estimate); someone must watch it, patch it and handle sign-in problems.

**Building it:** about 10–14 weeks for one developer with agents. Skills: hosting, security, sign-in.

**Risks and limits:** builds what D58, D60 and D63 explicitly put off; a hosted service holding clients' plans brings privacy and security duties now; much more to maintain for one user on one PC.

**Path forward:** this is the top of the range.

*Note:* "what if" does not need C. Because the edit layer is pure, any option can apply a change in memory and answer from the resulting snapshot without writing; it is a small feature to add to B when D63 is revisited.

## 6. Comparison

| | A · stdio beside the viewer | B · inside the service | C · hosted, with journal |
|---|---|---|---|
| Fit to M5–M6 features | Medium (#262 and #258 awkward) | High | High |
| Time to first usable version | ~3–4 weeks | ~4–5 weeks | ~10–14 weeks |
| Running cost | None | None | ~$15–60/month (estimate) |
| Maintenance | Low | Low–Medium | High |
| Concurrency and "who changed it" | Two writers + journal | One writer, exact | One writer, exact |
| Answers match the viewer | Usually (separate snapshot) | Always (same snapshot) | Always |
| Any assistant now (stdio) | Yes | Yes (bridge) | Yes (remote) |
| Toward the cloud | No | Same endpoint, add sign-in | Done |
| Undo / history / "what if" later | Hard | Add to the service | Built in |
| Lock-in | None | None | Hosting choice |
| Overall risk | Low–Medium | Low | High |

## 7. Recommendation: **Option B**

1. **One writer.** The features that set F-09 apart from `planner edit` are about the owner and the assistant working at once: exact marks of *the assistant's* changes (#262), refusals in both directions (#252), answers that match the viewer (#243). A single process that does every write gets these right by construction; A would approximate them with a journal and two snapshots.
2. **It is the road to the cloud without paying for it now.** The HTTP endpoint is what a hosted planner will offer; moving later means adding sign-in and storage, not rebuilding.
3. **The extra cost over A is small** (about a week) next to the edit-layer work that every option needs.

**What would change my mind**
- If you want the assistant working on the WBS within days and accept approximate change marks for a while: start with **A** and move to B before #262; the tools and edit layer carry over unchanged.
- If people other than you need to use it from their own chat apps within the next few months, or undo becomes essential: go to **C**, or B plus its journal.
- If the bridge's background start proves unreliable on Windows, A's separate process becomes the safer local route.

## 8. First steps (Option B)

1. **Spike the MCP endpoint:** mount the SDK's HTTP transport in the Starlette app with one read tool (`plan_overview`) and the stdio bridge; connect Claude Code on Windows. Settles the main unknown in a day or two.
2. **Write the operation contract** for tasks, sizing, dependencies, staffing and batches in `contract/edit.schema.json` (with origins and `NEEDS_CONFIRMATION`), and review it before building, as for D52.
3. **Build the WBS edit operations first** (D64's first block), then the tools over them, then the change events for #262.

## 9. Decision

**Option B**, chosen by the owner on 2026-12-12 (D66).

- **Why:** one process writes every change, so the assistant's changes are marked exactly (#262), conflicts are refused in both directions (#252) and answers match the viewer (#243); its HTTP endpoint is the road to the cloud; it costs about a week more than A.
- **Accepted risks:** the assistant depends on the service process (the bridge starts it); one more local endpoint to protect (token and origin check); the planner trusts the assistant's word on who a value comes from (shared by all options).
- **First steps:** §8.
