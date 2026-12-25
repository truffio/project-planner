# MCP tool catalogue

The tools the planner service offers to AI assistants at `/mcp` (plan [§3.3](../docs/implementation-plan-assistant.md#33-mcp-tool-catalogue-m02-contractmcp-toolsmd-and-contractmcp-toolsjson), D55–D67). **[`mcp-tools.json`](mcp-tools.json) is the source of truth**: names, input schemas, descriptions, annotations, answers and examples. This page explains it and repeats every description word for word (a test checks that they are equal).

Written by M02 (wave 0). Like the rest of `contract/`, it is fixed for the parallel work: **changes go through the coordinator.** M13 (M5 tools) and M14 (M6 tools) implement it; their conformance tests compare `tools/list` with the JSON.

## Contents

1. [Transport](#1-transport) — how the tools are served (the M02 spike)
2. [Conventions](#2-conventions) — batches, labels, origins, confirmation, conflicts, answers
3. [Server instructions](#3-server-instructions)
4. [The tools](#4-the-tools) — summary, then each tool
5. [Mapping to the edit operations, and what M01 must align](#5-mapping-to-the-edit-operations-and-what-m01-must-align)
6. [Connecting Claude Code](#6-connecting-claude-code)

## 1. Transport

Settled by the M02 spike (`src/project_planner/mcp/transport.py`, tests in `tests/mcp/test_transport.py`), with the MCP Python SDK **`mcp` 2.3.0** (`mcp-types` 2.3.0, `httpx2` 2.18.1, `sse-starlette` 3.7.2), Starlette 1.10.0, uvicorn 0.56.0, anyio 4.16.0, Python 3.11, on Windows 11.

- **Served inside the service's Starlette app, on its event loop.** `create_mcp_endpoint(snapshot_source, token=...)` gives an `McpEndpoint`: the SDK's low-level `Server` (tools listed from fixed `Tool` entries, so the schemas are exactly the catalogue's), its `StreamableHTTPSessionManager`, and the ASGI app. M09 adds `endpoint.route()` to `create_app`'s routes **before** the catch-all static `Mount("/")`, and enters `endpoint.run()` in the app's lifespan (the SDK's anyio task group lives there for the app's whole life; it is single-use, so a new endpoint is built with each app). It is a `Route("/mcp", asgi_app)`, not a `Mount`: a mount would redirect `/mcp` to `/mcp/`. **No second port is needed.**
- **`WriteGuard` must let `/mcp` through.** Today it answers 405 to any `POST` outside its own paths. The endpoint checks its own access (next point); M09 decides whether that check stays in `transport.py` or moves into the guard.
- **Access.** A request with an `Origin` header (any web page) gets **403**; with a token, `Authorization: Bearer <token>` is required, else **403**. Not 401: on 401, MCP clients start an OAuth sign-in. The SDK's DNS-rebinding check stays on (Host must be `127.0.0.1:*`, `localhost:*` or `[::1]:*`, else 421).
- **Stateless, JSON answers (default, recommended).** Each MCP message is one `POST /mcp` answered with `application/json`; no `Mcp-Session-Id`, no long-lived `GET` stream (`GET` and `DELETE` answer 405). Both protocol eras of SDK 2.3 work: the `initialize` handshake (2025 versions, what today's assistants send) and the 2026-07-28 per-request envelope (the SDK client's default `mode="auto"`). Why: nothing stays open, so shutdown takes about 0.3 s with a client still connected and leaves no task; a restarted service is invisible to the bridge (no session to lose, so no 404 and no re-initialisation); and the idle stop of M09 can count requests instead of sessions. The tools need no server-to-client messages (no sampling, elicitation or progress).
- **Stateful (`stateless=False`) also works**, but: the SDK client then opens a standalone `GET` SSE stream, which keeps uvicorn's graceful shutdown waiting (3 s, the service's `graceful_timeout`) unless `sse-starlette`'s watcher sees uvicorn's `should_exit` (it finds the server only through the `SIGTERM` handler, i.e. when uvicorn runs in the main thread as in `planner view`); that watcher is a detached task, one per thread; and sessions die with the service, so a bridge would have to re-initialise after a restart.
- **Answers.** A tool answers a `CallToolResult` whose `structuredContent` is the answer object and whose only content block is the same object as compact JSON text; `isError` is true exactly when `ok` is false. `tools/list` declares no `outputSchema` (the SDK client would validate answers against it; the answer schemas in the JSON are for the conformance tests).
- **Snapshot.** `plan_overview` reads `PlanService.current.json()` in a worker thread. That parses the whole snapshot body on every call (about 6.5 MB for 10,000 rows): M09/M13 should keep the parsed snapshot (or the builder's dict) beside the bytes rather than parse per question.
- **stdio relay.** `tests/mcp/stdio_relay.py` (throwaway, retired in M16: `planner mcp` is the bridge now) relayed at the message level between the SDK's `stdio_server()` and `streamable_http_client()`: an SDK client started it as a stdio server, listed the tools and called `plan_overview`, in both protocol eras, and it exits by itself when stdin closes. Lessons for the real bridge (M10): `stdio_server()` waits for its stdout writer, which ends only when the relay closes its side (`await stdout_write.aclose()`); an HTTP failure arrives as an `Exception` item in the read stream, and the bridge must answer the pending request with a JSON-RPC error rather than drop it (the assistant would wait forever); build the `httpx2.AsyncClient` with the `Authorization` header and MCP timeouts yourself (`create_mcp_http_client` is private to the SDK).
- **Windows notes.** The SDK's stdio client starts the server in a Job Object and kills the tree on close; `Ctrl+Break` (`CTRL_BREAK_EVENT` to a process started with `CREATE_NEW_PROCESS_GROUP`) stops a uvicorn service cleanly (uvicorn handles `SIGBREAK`). **Never add `tests/mcp/__init__.py`:** the tests are not a package (`tests/` has no `__init__.py`), so it would make `tests/mcp` a top-level package named `mcp` that hides the SDK.

## 2. Conventions

**Kinds of tools.** *read* tools change nothing (annotation `readOnlyHint`). *change* tools write plan data: each takes `{"changes": [...]}`, a list of one to 500 changes, applied as **one batch**. `plans` is the one *session* tool: it switches or creates the open plan rather than changing plan data.

**One batch per call.** The changes are applied in order, on the plan as it stands after the previous change of the call; either all are saved, or none. A refused call names the first refused change by its `index` (from 0). This is the `batch` operation of plan §3.1.

**Ops.** A change is an object with `op` (the operation) and its fields. Op names are those of plan §3.1 and `contract/edit.schema.json` wherever they exist; field names differ only where the assistant reads them better ([§5](#5-mapping-to-the-edit-operations-and-what-m01-must-align)).

**Items are named by ID.** IDs come from `find`, `get_item`, `get_register` or `plan_overview`. The planner makes every new ID (D52 rule per kind) and returns it; IDs are permanent and a deleted ID is never given again.

**Labels.** An op that creates something (`add_item`, `add_requirement`, `add_row`, `add_column`, `add_person`, `add_series`, `add_track`, `add_backlog_item`) may carry `label` (`[A-Za-z0-9_-]{1,40}`), local to the call. Any later change of the same call may write `"@label"` wherever it takes the item's ID (a parent, a predecessor, a register row as `{"id": "@label"}`, a column). This is how a first WBS is one call. The answer's `created` lists `{index, label, id}`.

**Origin** (D59, D67). Every change that writes a value takes `origin`:

| Origin | When | Fields |
|---|---|---|
| `{"kind": "owner"}` | the owner said it in this conversation | `note` optional |
| `{"kind": "source", "ref": "brief.md §4", "quote": "..."}` | a document states it | `ref` required, `quote` when possible |
| `{"kind": "proposed", "note": "..."}` | the assistant worked it out | `note` (the reasoning) required |

The planner adds `by` and `date` and writes it as the `provenance` entry of the value (for `add_item`, the `item` key). `confirmed` is not accepted anywhere: only `confirm_values` turns proposed into confirmed. One origin per change: values with different origins go in separate changes. A missing `ref` or `note` is refused by the planner, not by the schema (the schema keeps `origin` one flat object, which every assistant handles). Ops that write no plan value take no origin: the register's layout (`arrange_register`), the calendar and the settings (the format keeps no provenance for them), removals and `confirm_values`.

**Two-step deletion** (D65). Every `delete_*` and `remove_*` op accepts `"confirmed": true`. Without it, a deletion that others depend on (a task with successors, a group with items, a person on tasks or tracks, a series with successors...) is answered `NEEDS_CONFIRMATION` with the dependents, and nothing is saved. The assistant tells the owner, asks, and repeats the same call with `confirmed: true` on that change only if the owner agrees.

**Conflicts** (D52, D65). Changes that target an existing item accept its `fingerprint` (from `get_item`, `get_register`, or the `fingerprints` of a previous answer). If the item changed since, nothing is saved and the answer is a conflict. Without a fingerprint the change applies to the item as it is now.

**Values are checked by the planner, not by the schema.** Schemas give the structure (ops, fields, types, enums). Units, ranges (percent > 0 and ≤ 100, D4), dates, unknown IDs, loops and the like are checked by the edit layer, which answers with a reason in plain words that the assistant passes on. So "5" without a unit reaches the planner and is refused with a reason naming the unit (TO #278), rather than being stopped by a client-side validator with a technical message.

**Units.** Sizes and lags: `h` or `d` (`"5d"`, `"40h"`, `"-1d"`), kept as written. Backlog estimates: `pd`/`d` or `h`. Sprint length: whole weeks (`"2w"`). Weeks are not accepted for durations (format reference §3).

**Answers.** Every answer is a JSON object with `ok`. Change tools:

| Answer | Shape | Meaning |
|---|---|---|
| ok | `{ok: true, summary, created?, changed?, fingerprints?}` | all saved; `summary` in plain words ("2 tasks added under Works · 1 size changed"), `created` `[{index, label?, id}]`, `changed` `[{id, kind, change: added\|changed\|deleted}]` |
| refused | `{ok: false, refused: {index?, code, reason, items?}}` | nothing saved; `reason` in plain words, naming the items and what to do |
| needs confirmation | `{ok: false, needs_confirmation: {index, item: {id, name}, reason, dependents: [{id, name, how}]}}` | nothing saved; ask the owner |
| conflict | `{ok: false, conflict: {index, item: {id, kind}, reason, yours?, theirs?}}` | nothing saved; the item changed meanwhile |
| busy | `{ok: false, busy: {retry, reason, file?}}` | nothing saved; a file is locked by another program (the 503 of `/api/edit`), send again after `retry` seconds |

Any tool may answer `{ok: false, refused: {code: "NO_PROJECT", reason}}` when no plan is open, and `{ok: false, refused: {code: "INTERNAL_ERROR", reason}}` when it fails on a bug in the planner (nothing saved; #345). Read tools answer `{ok: true, ...}` with the keys given per tool below (indicative; M06/M13 fix the details within them). The JSON has the schemas (`answers`) and one example of each answer.

**Who made the change.** The service records each write with its author (plan §2); the tools take no author field: M13 derives `assistant` or `owner-chat` from the origins of the call, as its task says.

## 3. Server instructions

Sent in the `initialize` result (`instructions`) and in `server/discover`; Claude Code and other assistants show them to the model. The tool descriptions repeat what each tool needs, for assistants that ignore server instructions.

```text
Project planner: the owner's project plan (WBS, sizes, dependencies, people, requirements, sprints, calendar, settings). Read it with plan_overview, find, get_item, get_register, results, explain_date and list_proposed; change it only with the change tools, never by editing the plan files. Rules for every change: (1) Say who each value comes from (origin): owner when the owner said it in this conversation; source when a document states it, with ref and quote; proposed when you worked it out, with your reasoning in note. (2) Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the planner shows it as a gap, which is correct. (3) Nothing becomes confirmed unless the owner accepts it in this conversation; then use confirm_values for exactly the values they accepted. (4) Before deleting or removing something others depend on, the planner answers NEEDS_CONFIRMATION with what depends on it and saves nothing: tell the owner, ask, and repeat with confirmed: true only if they agree. (5) A refused change saves nothing: pass the reason on to the owner in plain words. (6) Changes take effect at once and the owner sees them in the viewer; there is no undo: a change is reversed only by the opposite change. (7) "What if" questions are not available yet: say so, do not work out dates or costs yourself, and offer to make the change for real.
```

## 4. The tools

| Tool | Milestone | Kind | Does | Ops |
|---|---|---|---|---|
| [`plan_overview`](#plan_overview) | M5 | read | name, dates, counts, gaps, problems, proposed | — |
| [`find`](#find) | M5 | read | items by name, ID or kind | — |
| [`get_item`](#get_item) | M5 | read | one item: values with origins, dependencies, people, results, fingerprint | — |
| [`get_register`](#get_register) | M5 | read | the register: columns and rows in order, with fingerprints | — |
| [`results`](#results) | M5 | read | dates, effort, costs, loading and overloads, gaps; for the plan, a group, a task or a person | — |
| [`explain_date`](#explain_date) | M5 | read | the chain that drives an item's start or finish | — |
| [`list_proposed`](#list_proposed) | M5 | read | values still proposed | — |
| [`change_wbs`](#change_wbs) | M5 | change | add, rename, describe, move, delete WBS items | `add_item`, `set_item`, `move_item`, `delete_item` |
| [`set_sizing`](#set_sizing) | M5 | change | effort or duration, clear | `set_sizing`, `clear_sizing` |
| [`set_dependencies`](#set_dependencies) | M5 | change | add, change, remove dependencies | `add_dependency`, `set_dependency`, `remove_dependency` |
| [`set_staffing`](#set_staffing) | M5 | change | people on tasks and staffing needs | `set_assignment`, `remove_assignment`, `set_need`, `remove_need` |
| [`change_requirements`](#change_requirements) | M5 | change | add, change, delete requirements and assumptions | `add_requirement`, `set_field`, `delete_requirement` |
| [`arrange_register`](#arrange_register) | M5 | change | titles, notes, moves, indents, columns, tags, kinds | `add_row`, `set_row_text`, `delete_rows`, `move_rows`, `indent_rows`, `set_tag`, `change_kind`, `add_column`, `rename_column`, `move_column`, `remove_column` |
| [`confirm_values`](#confirm_values) | M5 | change | accept the proposed values the owner named | `{item, field}` each |
| [`change_people`](#change_people) | M6 | change | people and rates | `add_person`, `set_person`, `delete_person` |
| [`change_sprints`](#change_sprints) | M6 | change | series, tracks, backlog, placements | `add_series`, `set_series`, `remove_series`, `add_track`, `set_track`, `remove_track`, `add_backlog_item`, `set_backlog_item`, `move_backlog_item`, `delete_backlog_item`, `place_item`, `unplace_item` |
| [`change_calendar`](#change_calendar) | M6 | change | working week, hours, holidays, exceptions | `set_calendar`, `set_calendar_days` |
| [`change_settings`](#change_settings) | M6 | change | name, start, currency, cost report unit | `set_setting` |
| [`plans`](#plans) | M6 | session | list, open, create plans | `list`, `open`, `create` |

### `plan_overview`

**Plan overview** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Start here. Gives the plan open in the planner: its name, ID, folder and start; the calculated start and finish, and whether the finish is complete or still depends on missing values; the currency, cost report unit and calendar; counts of groups, tasks, milestones, people, requirements and assumptions; and the number of gaps (values still missing, such as tasks without a size), problems (entries the planner could not use) and values still proposed. Read-only. Use find and get_item for details and results for dates, costs and loading. If no plan is open, the answer says so: open or create one with plans, or in the viewer.
```

Input: none (`{}`).

Answer: `{ok: true, ...}` with `ok`; `project` (id, name, folder, start, finish, finish_complete, currency, cost_report_unit, calendar (hours_per_day, working_weekdays, workday_start, working_days_per_year, holidays, exceptions).); `state`; `counts` (groups, tasks, milestones, people, requirements, assumptions, sprint_series, backlog_items.); `gaps` (count, and the first ones as {id, name, missing}.); `problems` (count, and the first ones as {item, message}.); `proposed`.

Indicative shape; M06/M13 fix the details within these keys. Values come from the snapshot the viewer shows (decimals as strings, dates YYYY-MM-DD, datetimes plan-local).

Example arguments:

```json
{}
```

### `find`

**Find items** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Finds items of the open plan by name or ID: WBS groups, tasks and milestones, people, requirements and assumptions, sprint series, tracks and backlog items. text matches part of the name, statement or ID, ignoring case; kind and within (a group ID: only items below it) narrow the search; with neither text nor kind it lists everything (up to limit). Gives for each match its ID, kind, name and parent, at most limit matches (default 50) and whether there are more. Read-only. Use the IDs it gives in every other tool: items are always named by ID, never by name.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| text | string | Part of a name, statement or ID. |
| kind | list of `"group"` \| `"task"` \| `"milestone"` \| `"person"` \| `"requirement"` \| `"assumption"` \| `"sprint_series"` \| `"track"` \| `"backlog_item"` | Only items of these kinds. |
| within | string | A group ID: only items below it. |
| limit | integer | At most this many matches (default 50). |

Answer: `{ok: true, ...}` with `ok`; `items` ({id, kind, name, parent} in plan order.); `more`.

Example arguments:

```json
{
  "text": "plaster"
}
```

### `get_item`

**Get an item** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Gives one item of the open plan by ID, with everything the planner knows about it: its values (name, description, objective, size, rate, statement, fields...) each with its origin (owner, source with ref and quote, proposed with note, confirmed, or none), its dependencies both ways (type and lag), its people and staffing needs, its children, its calculated results (start, finish, effort, cost, loading, and what is missing when a result is incomplete) and its fingerprint. Works for groups, tasks, milestones, people, requirements, assumptions, sprint series, tracks and backlog items. Read-only. Pass the fingerprint back in a change of this item, so that a change made meanwhile by someone else is never overwritten.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| **id** | string | The item's ID, e.g. T-REWIRE, P-ANA, REQ-012. |

Answer: `{ok: true, ...}` with `ok`; `item` (id, kind, name, parent, fingerprint, file; values: {key: {value, origin}} where origin is {kind, by, date, ref, quote, note} or null; predecessors and successors: [{id, name, type, lag, origin}]; people: [{person, name, percent, origin}]; needs: [{role, count, percent, origin}]; children: [id]; results: {start, finish, effort, cost, complete, missing}. Requirements: statement, kind, level, requirement_type, fields, origin, register row.).

Example arguments:

```json
{
  "id": "T-REWIRE"
}
```

### `get_register`

**Get the requirements register** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Gives the requirements register as the owner arranged it: the tag columns (id and name), then the rows in display order, each with its index, kind (req, title or note), the requirement ID and statement or the text, indent, tags and fingerprint. Requirements not yet arranged come last, with no index. Read-only. Use it before arrange_register: rows are named by requirement ID, or by index and fingerprint for titles and notes. With register "sow" it gives the statement of work (the customer's items, kind sow), and with register "standards" the industry standards (kind standard), the same way.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| offset | integer | Skip this many rows (default 0). |
| limit | integer | At most this many rows (default 500). |

Answer: `{ok: true, ...}` with `ok`; `columns` ({id, name} in order.); `rows` ({index (null when not arranged), kind, id, statement, text, indent, tags, fingerprint}.); `more`.

Example arguments:

```json
{}
```

### `results`

**Calculated results** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Gives what the planner calculates, as the viewer shows it: start and finish, effort and cost, and for people their loading and overloads, plus the gaps. of: a group, task, milestone or person ID; leave it out for the whole plan. from and to (YYYY-MM-DD) limit loading and overloads to a period ("who is overloaded in April?"). Every result says whether it is complete: when values are missing (a task without a size, an effort task without people, a person without a rate) it is marked incomplete and the answer names the items and what they lack. Never present an incomplete result as final and never fill the gap yourself: tell the owner what is missing. The planner cannot work out a change without making it: there is no "what if"; say so if the owner asks. Read-only.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| of | string | A group, task, milestone or person ID; absent: the whole plan. |
| from | string | First day of the period for loading and overloads. |
| to | string | Last day of the period. |

Answer: `{ok: true, ...}` with `ok`; `of`; `complete`; `start`; `finish`; `effort_days`; `cost` (The known part when incomplete.); `currency`; `missing` ({id, name, missing: [what]}: why the result is incomplete.); `people` ({id, name, average, peak, overloads: [{from, to, percent, tasks}]} for the plan or a person.); `gaps` (Whole plan: every gap {id, name, missing}.).

Example arguments:

```json
{}
```

### `explain_date`

**Explain a date** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Explains why an item starts or finishes when it does: the chain of items that drives the date, from the plan start (or a fixed date) to the item, each link with its dependency type and lag and the dates it sets. id: a task, milestone, group or sprint series; leave it out for the plan's finish. which: start or finish (default finish). Use it to answer "why does it end on 14 March?" by naming the items of the chain; items not on the chain have slack and do not move the date. When the date is incomplete, the answer says what is missing. Read-only.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| id | string | A task, milestone, group or sprint series; absent: the plan's finish. |
| which | `"start"` \| `"finish"` | Default finish. |

Answer: `{ok: true, ...}` with `ok`; `item`; `which`; `date`; `chain` (From the first driver to the item: {id, name, start, finish, link: {type, lag} to the next, or the plan start / fixed date that sets the first}.); `missing`.

Example arguments:

```json
{}
```

### `list_proposed`

**List proposed values** · M5 · read · read-only

Description (sent in `tools/list`, word for word):

```text
Lists the values still proposed (worked out by an assistant and not yet accepted by the owner): for each, the item ID and name, the field, the value, who proposed it and the note with the reasoning; the same list as the viewer's "n proposed". within (a group ID) narrows it to the items below a group. Read-only. Show the owner what is proposed when they ask; if they accept some, use confirm_values for exactly those.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| within | string | A group ID: only values of items below it. |

Answer: `{ok: true, ...}` with `ok`; `proposed` ({item, name, field, value, by, date, note}: item and field are what confirm_values takes.).

Example arguments:

```json
{}
```

### `change_wbs`

**Change the WBS** · M5 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Builds and changes the WBS of the open plan: adds groups, tasks and milestones, renames them or changes their description and objective, moves them (with everything below them) and deletes them. A first WBS from a brief is one call with all its items, using labels for groups created in the same call. add_item: kind group, task or milestone, under parent (a group, or null for the top level), placed after the sibling place_after (null: first; absent: last); place_after is the position in the outline, not a dependency. set_item: name, description, objective (null removes a description or objective). move_item: to another parent or position. delete_item: a group goes with everything below it, and dependencies on deleted items are removed. Sizes, dependencies and people are set with set_sizing, set_dependencies and set_staffing. The origin of add_item is the origin of the item itself (source when the brief names it, proposed when you suggest it). All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_item` | **kind**: `"group"` \| `"task"` \| `"milestone"`; **name**: string; **parent**: string \| null; place_after: string \| null; description: string; objective: string; label: string; **origin**: {kind, ref, quote, note} | add_item {kind, parent, after: place_after, name, description, objective*} + origin; label* |
| `set_item` | **id**: string; name: string; description: string \| null; objective: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_item {id, name, description, objective*} + origin* |
| `move_item` | **id**: string; **parent**: string \| null; place_after: string \| null; fingerprint: string | move_item {id, parent, after: place_after} |
| `delete_item` | **id**: string; fingerprint: string; confirmed: boolean | delete_item {id, confirmed} |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_item",
      "kind": "group",
      "name": "Preparation",
      "parent": null,
      "label": "prep",
      "origin": {
        "kind": "source",
        "ref": "brief.md §2",
        "quote": "first prepare the site"
      }
    },
    {
      "op": "add_item",
      "kind": "task",
      "name": "Site survey",
      "parent": "@prep",
      "origin": {
        "kind": "source",
        "ref": "brief.md §3"
      }
    },
    {
      "op": "add_item",
      "kind": "milestone",
      "name": "Ready to build",
      "parent": "@prep",
      "origin": {
        "kind": "proposed",
        "note": "a milestone marks the end of preparation"
      }
    }
  ]
}
```

### `set_sizing`

**Set task sizes** · M5 · change · writes

Description (sent in `tools/list`, word for word):

```text
Sets or clears the size of tasks: a duration (the working time the task takes whoever works on it: waiting times, drying, fixed-length work) or an effort (person time; the length then follows from the people on the task). A task has one or the other: setting effort on a task with a duration replaces it, and the reverse. Always give a number with a unit, h or d (working days of the plan's hours per day): "5d", "40h", "2.5d"; the value is kept as written. A number without a unit, or another unit, is refused. Milestones and groups have no size. clear_sizing removes the size: the task becomes a gap (shown as missing; results incomplete). To correct a proposed size with the owner's figure, set it with origin owner: the proposal and its note are replaced. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `set_sizing` | **id**: string; **effort**: string; fingerprint: string; **origin**: {kind, ref, quote, note} | set_sizing {id, effort \| duration} + origin |
| `set_sizing` | **id**: string; **duration**: string; fingerprint: string; **origin**: {kind, ref, quote, note} | set_sizing {id, effort \| duration} + origin |
| `clear_sizing` | **id**: string; fingerprint: string | clear_sizing {id} |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "set_sizing",
      "id": "T-INSTALL",
      "effort": "40h",
      "origin": {
        "kind": "owner"
      }
    }
  ]
}
```

### `set_dependencies`

**Set dependencies** · M5 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Adds, changes and removes dependencies between tasks, milestones and sprint series: successor depends on predecessor. type: FS (default; successor starts when predecessor finishes), SS (starts when it starts), FF (finishes when it finishes), SF (finishes when it starts). lag: working time with a unit, positive to wait ("2d"), negative to overlap ("-1d"); none by default. One dependency per pair: to change one, use set_dependency. Groups cannot be predecessors or successors; a dependency on an unknown item, on itself, or closing a loop is refused with the items named. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_dependency` | **predecessor**: string; **successor**: string; type: `"FS"` \| `"SS"` \| `"FF"` \| `"SF"`; lag: string; **origin**: {kind, ref, quote, note} | add_dependency {from: predecessor, to: successor, type, lag} + origin |
| `set_dependency` | **predecessor**: string; **successor**: string; type: `"FS"` \| `"SS"` \| `"FF"` \| `"SF"`; lag: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_dependency {from: predecessor, to: successor, type, lag} + origin* |
| `remove_dependency` | **predecessor**: string; **successor**: string; fingerprint: string; confirmed: boolean | remove_dependency {from: predecessor, to: successor} + confirmed* |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_dependency",
      "predecessor": "T-DEMO",
      "successor": "T-REWIRE",
      "origin": {
        "kind": "source",
        "ref": "brief.md §2"
      }
    },
    {
      "op": "add_dependency",
      "predecessor": "T-REWIRE",
      "successor": "T-PLASTER",
      "type": "SS",
      "lag": "2d",
      "origin": {
        "kind": "owner"
      }
    }
  ]
}
```

### `set_staffing`

**Set people and staffing needs on tasks** · M5 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Puts named people on tasks and records staffing needs. set_assignment puts a person (by ID; a new person is added first with change_people or in the viewer) on a task at percent of their time (more than 0, at most 100 unless the plan allows more), or changes the percent if they are already on it; remove_assignment takes them off. set_need records that a task needs count people of a role not yet named (e.g. 2 Electricians), or changes it; remove_need removes it. A need is not a person: it never counts in anyone's loading and gives no capacity, so an effort task with only needs stays unscheduled (a gap). Put people on tasks only when the owner or a document says so; when you suggest who should do a task, use origin proposed. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `set_assignment` | **task**: string; **person**: string; **percent**: number; fingerprint: string; **origin**: {kind, ref, quote, note} | set_assignment {task, person, percent} + origin |
| `remove_assignment` | **task**: string; **person**: string; fingerprint: string; confirmed: boolean | remove_assignment {task, person} + confirmed* |
| `set_need` | **task**: string; **role**: string; count: integer; percent: number; fingerprint: string; **origin**: {kind, ref, quote, note} | set_need {task, role, count, percent*} + origin |
| `remove_need` | **task**: string; **role**: string; fingerprint: string; confirmed: boolean | remove_need {task, role} + confirmed* |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "set_assignment",
      "task": "T-DESIGN",
      "person": "P-ANA",
      "percent": 50,
      "origin": {
        "kind": "owner"
      }
    },
    {
      "op": "set_need",
      "task": "T-INSTALL",
      "role": "Electrician",
      "count": 2,
      "origin": {
        "kind": "source",
        "ref": "brief.md §5",
        "quote": "two electricians for the installation"
      }
    }
  ]
}
```

### `change_requirements`

**Change requirements and assumptions** · M5 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Writes, changes and deletes requirements and assumptions, the records of the requirements register, the items of the customer's statement of work (kind sow) and the requirements of industry standards (kind standard). add_requirement: kind requirement (default), assumption, sow or standard, the statement (several lines are kept as lines), optional level (e.g. L1), requirement_type and other fields (status, rationale...), and where its row goes in the register (place_after a row, at indent; default: the end). The ID is made by the planner from the record above (REQ-012 gives REQ-013). A sow item gets a SOW- ID (a standard record an STD- ID, in the industry standards the same way) and its row goes in the statement of work: its place_after names a row of that outline (get_register with register "sow"); a call adds either sow items or requirements and assumptions, not both. set_field changes one field (statement, level, requirement_type, kind, status, rationale or any other; null removes it; the ID cannot change; kind only between requirement and assumption: a record cannot move to another register, so to put a requirement in the statement of work add a sow item with its statement and, if the owner agrees, delete the requirement). delete_requirement deletes the record and its row; its ID is never given again. Requirements are not linked to tasks or to each other. From a document: each requirement the document states is origin source with ref and quote; one you formulate yourself, or an assumption you make, is proposed with your reasoning. The origin covers the whole record; set_field with an origin replaces it, without one keeps it. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_requirement` | kind: `"requirement"` \| `"assumption"`; **statement**: string; level: string; requirement_type: string; fields: object; place_after: {id} \| {row, fingerprint} \| null; indent: integer; label: string; **origin**: {kind, ref, quote, note} | add_requirement {kind, after: place_after (RowRef), indent, statement} + level*, requirement_type*, fields*, origin*, label* |
| `set_field` | **id**: string; **field**: string; **value**: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_field {id, fingerprint, field, value} + origin* |
| `delete_requirement` | **id**: string; fingerprint: string; confirmed: boolean | delete_requirement {id, fingerprint} + confirmed* |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_requirement",
      "statement": "Each room shall have at least four double sockets.",
      "level": "L1",
      "requirement_type": "Functional",
      "place_after": {
        "id": "REQ-011"
      },
      "indent": 1,
      "origin": {
        "kind": "source",
        "ref": "rfp.md §3.2",
        "quote": "at least four double sockets in every room"
      }
    },
    {
      "op": "add_requirement",
      "kind": "assumption",
      "statement": "The load-bearing walls need no reinforcement.",
      "fields": {
        "status": "Open"
      },
      "origin": {
        "kind": "proposed",
        "note": "the survey found no cracks"
      }
    }
  ]
}
```

### `arrange_register`

**Arrange the requirements register** · M5 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Arranges the requirements register as the viewer does: titles and notes, order, indents, tag columns and tags. With register "sow" it arranges the statement of work (the customer's items, kind sow), and with register "standards" the industry standards (kind standard), the same way, each with its own rows and columns. Rows are named {"id": "REQ-012"} for a requirement (arranged or not), {"row": 7, "fingerprint": "..."} for a title or note (index and fingerprint from get_register; the index is read after the earlier changes of the call, and the fingerprint finds a row that moved), or {"id": "@label"} for a row added earlier in the same call. Indent is layout only: it links nothing. add_row: a title or note after place_after, at an indent at most one deeper than the row above. set_row_text. delete_rows: titles and notes only (the rows under them move up a level; requirements are deleted with change_requirements). move_rows: to directly below place_after (null: the top). indent_rows: delta 1 or -1. A title moved or indented takes the rows nested under it along. set_tag: a free-text value in a column (null clears it); tag many rows in one call with one set_tag per row. add_column, rename_column, move_column, remove_column (also removes its tags on every row). change_kind: a row becomes another kind in place (title, note, requirement or assumption; sow in the statement of work, standard in the industry standards), keeping its place, indent and tags, with no confirmation: a title or note becoming a record gets a new ID and its text as the statement; a record becoming a title or note is deleted, its statement kept as the text and its ID retired; requirement <-> assumption keeps the ID, fields and origin. The register's layout carries no origin, but a title or note becoming a record needs one: {"kind": "owner"} when the owner asked for it in this conversation, {"kind": "source", "ref": "...", "quote": "..."} when a document states it, {"kind": "proposed", "note": "..."} when you decided it, with your reasoning. Never invent a value: what no one gave stays a gap. Nothing you write is confirmed: only confirm_values does that. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_row` | **kind**: `"title"` \| `"note"`; **text**: string; place_after: {id} \| {row, fingerprint} \| null; indent: integer; label: string | add_row {kind, after: place_after, indent, text} + label* |
| `set_row_text` | **row**: {id} \| {row, fingerprint}; **text**: string | set_row_text {row, text} |
| `delete_rows` | **rows**: list of {id} \| {row, fingerprint}; confirmed: boolean | delete_rows {rows} + confirmed* |
| `move_rows` | **rows**: list of {id} \| {row, fingerprint}; **place_after**: {id} \| {row, fingerprint} \| null | move_rows {rows, after: place_after} |
| `indent_rows` | **rows**: list of {id} \| {row, fingerprint}; **delta**: `1` \| `-1` | indent_rows {rows, delta} |
| `set_tag` | **row**: {id} \| {row, fingerprint}; **column**: string; **value**: string \| null | set_tag {row, column, value} |
| `change_kind` | **row**: {id} \| {row, fingerprint}; **kind**: `"title"` \| `"note"` \| `"requirement"` \| `"assumption"` \| `"sow"` \| `"standard"`; fingerprint: string; origin: origin (required when a title or note becomes a record); label: string | change_kind {row, kind, fingerprint, origin} + label |
| `add_column` | **name**: string; at: integer; label: string | add_column {name, at} + label* |
| `rename_column` | **id**: string; **name**: string | rename_column {id, name} |
| `move_column` | **id**: string; **to**: integer | move_column {id, to} |
| `remove_column` | **id**: string; confirmed: boolean | remove_column {id} + confirmed* |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_row",
      "kind": "title",
      "text": "Safety",
      "place_after": null,
      "label": "safety"
    },
    {
      "op": "move_rows",
      "rows": [
        {
          "id": "REQ-004"
        },
        {
          "id": "REQ-007"
        }
      ],
      "place_after": {
        "id": "@safety"
      }
    },
    {
      "op": "indent_rows",
      "rows": [
        {
          "id": "REQ-004"
        },
        {
          "id": "REQ-007"
        }
      ],
      "delta": 1
    },
    {
      "op": "add_row",
      "kind": "note",
      "text": "Check with the inspector.",
      "place_after": {
        "id": "REQ-007"
      },
      "indent": 1
    }
  ]
}
```

### `confirm_values`

**Confirm proposed values** · M5 · change · writes

Description (sent in `tools/list`, word for word):

```text
Records that the owner accepts proposed values: each becomes confirmed and keeps its value (the proposer's note is kept). Use it only when the owner has said in this conversation that they accept these values ("OK, keep those", "the phase 2 estimates are fine"), and name exactly the values they accepted, as list_proposed gives them (item and field): never more, never on your own judgement, never because a document calls figures confirmed. If the owner gives a different value instead, set it with the matching change tool and origin owner rather than confirming. A value that is not proposed is refused. All values of one call are confirmed together, or none; a refusal gives the index and the reason.
```

Changes: **item**: string; **field**: string. Edit operation: confirm_values {values: [{item, field}]}: the tool's changes are the op's values.

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "item": "T-PLASTER",
      "field": "duration"
    },
    {
      "item": "T-PAINT",
      "field": "effort"
    }
  ]
}
```

### `change_people`

**Change people and rates** · M6 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Adds people, changes their name, role, rate and description, and removes them. hourly_rate is the cost per working hour in the plan's currency, a number as text ("65"); 0 means free; null removes the rate, which makes costs incomplete (correct when the rate is unknown). The ID is made from the name (Marie gives P-MARIE). set_person changes one field; when it sets a value it takes an origin (a name or role the owner gives is owner). delete_person: a person still on tasks or sprint tracks is refused with NEEDS_CONFIRMATION naming them; once the owner agrees, the person is removed from those tasks and tracks too. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_person` | **name**: string; role: string; hourly_rate: string; description: string; label: string; **origin**: {kind, ref, quote, note} | add_person {name, role, hourly_rate, description} + origin*, label* |
| `set_person` | **id**: string; **field**: `"name"` \| `"role"` \| `"hourly_rate"` \| `"description"`; **value**: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_person {id, fingerprint, field, value} + origin* |
| `delete_person` | **id**: string; fingerprint: string; confirmed: boolean | delete_person {id, fingerprint} + confirmed* (two-step instead of NOT_ALLOWED) |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_person",
      "name": "Marie",
      "role": "Electrician",
      "hourly_rate": "65",
      "origin": {
        "kind": "owner"
      }
    }
  ]
}
```

### `change_sprints`

**Change sprints and the backlog** · M6 · change · may delete (`destructiveHint`)

Description (sent in `tools/list`, word for word):

```text
Plans technical work in sprints: sprint series (fixed-length sprints, sprint_length in whole weeks such as "2w", on parallel tracks), tracks (teams: members with a percent), the backlog (epics, features and sub-features; estimates in person-days "16pd" or hours "84h", on the smallest items only) and explicit placements of backlog items in sprints. Sprint IDs are the track ID and the sprint number (A1, A2...). A series starts at start, or after its predecessors (add them with set_dependencies, successor the series ID), or at the plan start. Placed items stay where they are placed, even beyond a sprint's capacity (the sprint is then shown over capacity); the other estimated items are forecast in backlog order. Removing a series, a track or a backlog item that others depend on asks first. All changes of one call are applied together, in order: either all are saved, or none. A refused call saves nothing and gives the index (from 0) of the refused change and the reason in plain words: tell the owner the reason, then fix or leave out that change and send the call again. Changes are saved at once and the owner sees them in the viewer; there is no undo. Name items by ID (from find or get_item). To use an item created earlier in the same call, give its change a label and write "@label" in place of its ID; the answer lists the IDs created. IDs are made by the planner and are permanent: renaming or moving keeps them, and a deleted ID is never given again. fingerprint (optional) is the one get_item gave: if the item was changed since by someone else, nothing is saved and the answer says so; read it again and check with the owner before repeating. Every change that writes a value takes an origin saying who it comes from: {"kind": "owner"} for what the owner told you in this conversation ("design takes 5 days"); {"kind": "source", "ref": "brief.md §4", "quote": "..."} for what a document states (ref: file and section; quote the words when you can); {"kind": "proposed", "note": "..."} for what you worked out yourself, with your reasoning. One origin per change: values with different origins go in separate changes. Never call a value source if the document does not state it, nor owner if the owner did not say it. Never invent a value: if no one gave it and you have no sound basis to propose it, leave it out; the plan then shows a gap, which is correct. Nothing you write is ever confirmed: only confirm_values does that, when the owner accepts proposals. Deleting or removing something others depend on is refused the first time with NEEDS_CONFIRMATION, the list of what depends on it, and nothing saved. Tell the owner what depends on it and ask. Only if the owner agrees, send the same call again with "confirmed": true on that change. Never set confirmed without asking the owner first in this conversation.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `add_series` | **name**: string; **sprint_length**: string; parent: string \| null; place_after: string \| null; start: string; focus_factor: number; description: string; label: string; **origin**: {kind, ref, quote, note} | add_series (M01 fixes the fields; the tool's are given here) |
| `set_series` | **id**: string; **field**: `"name"` \| `"description"` \| `"sprint_length"` \| `"start"` \| `"focus_factor"`; **value**: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_series (M01 fixes the fields; the tool's are given here) |
| `remove_series` | **id**: string; fingerprint: string; confirmed: boolean | remove_series (M01 fixes the fields; the tool's are given here) |
| `add_track` | **series**: string; **name**: string; members: list of {person, percent}; label: string; **origin**: {kind, ref, quote, note} | add_track (M01 fixes the fields; the tool's are given here) |
| `set_track` | **id**: string; name: string; members: list of {person, percent}; fingerprint: string; origin: {kind, ref, quote, note} | set_track (M01 fixes the fields; the tool's are given here) |
| `remove_track` | **id**: string; fingerprint: string; confirmed: boolean | remove_track (M01 fixes the fields; the tool's are given here) |
| `add_backlog_item` | **name**: string; parent: string \| null; place_after: string \| null; estimate: string; track: string; description: string; label: string; **origin**: {kind, ref, quote, note} | add_backlog_item (M01 fixes the fields; the tool's are given here) |
| `set_backlog_item` | **id**: string; **field**: `"name"` \| `"description"` \| `"estimate"` \| `"track"`; **value**: string \| null; fingerprint: string; origin: {kind, ref, quote, note} | set_backlog_item (M01 fixes the fields; the tool's are given here) |
| `move_backlog_item` | **id**: string; **parent**: string \| null; place_after: string \| null; fingerprint: string | move_backlog_item (M01 fixes the fields; the tool's are given here) |
| `delete_backlog_item` | **id**: string; fingerprint: string; confirmed: boolean | delete_backlog_item (M01 fixes the fields; the tool's are given here) |
| `place_item` | **item**: string; **sprint**: string | place_item (M01 fixes the fields; the tool's are given here) |
| `unplace_item` | **item**: string | unplace_item (M01 fixes the fields; the tool's are given here) |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "add_series",
      "name": "Development sprints",
      "sprint_length": "2w",
      "parent": "G-DEV",
      "label": "dev",
      "origin": {
        "kind": "owner"
      }
    },
    {
      "op": "add_track",
      "series": "@dev",
      "name": "Portal team",
      "members": [
        {
          "person": "P-ANA"
        },
        {
          "person": "P-BEN",
          "percent": 50
        }
      ],
      "origin": {
        "kind": "owner"
      }
    }
  ]
}
```

### `change_calendar`

**Change the working calendar** · M6 · change · writes

Description (sent in `tools/list`, word for word):

```text
Changes the plan's working calendar, one for everyone. set_calendar: hours_per_day (more than 0, at most 24, whole minutes, e.g. "7.5"), working_days_per_year (1 to 366), working_weekdays ("Mon-Fri", "Sun-Thu", "Mon, Wed, Fri"), workday_start ("08:30"); null resets a setting to its default. set_calendar_days replaces the whole list of holidays ({date, name}) or exceptions ({date, kind: working or nonworking, name}): to add one, send the current list (from plan_overview) with it; an empty list removes them all. Checked as in the viewer's Working calendar view: the workday must end before midnight, dates must be valid and unique, and an exception cannot fall on a holiday. The calendar carries no origin. All changes of one call are applied together, or none; a refusal gives the index of the refused change and the reason in plain words, to pass on to the owner. Changes are saved at once; there is no undo.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `set_calendar` | **key**: `"hours_per_day"` \| `"working_days_per_year"` \| `"working_weekdays"` \| `"workday_start"`; **value**: string \| null | set_calendar {key, value, fingerprint} |
| `set_calendar_days` | **key**: `"holidays"` \| `"exceptions"`; **days**: list of {date, name, kind} | set_calendar_days {key, days, fingerprint} |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "set_calendar",
      "key": "working_weekdays",
      "value": "Sun-Thu"
    },
    {
      "op": "set_calendar",
      "key": "hours_per_day",
      "value": null
    }
  ]
}
```

### `change_settings`

**Change plan settings** · M6 · change · writes

Description (sent in `tools/list`, word for word):

```text
Changes the plan's settings: name; start (YYYY-MM-DD; a non-working day means work starts on the next working day); currency (three capital letters, e.g. USD; amounts are not converted); cost_report_unit (person_hours, person_days or person_years; it changes only how work and rates are reported). null resets currency and cost_report_unit to their defaults (USD, person_days); name and start cannot be removed. Settings carry no origin. All changes of one call are applied together, or none; a refusal gives the index of the refused change and the reason in plain words, to pass on to the owner. Changes are saved at once; there is no undo.
```

Changes (required fields in bold; every change also has `op`):

| op | Fields | Edit operation (plan §3.1) |
|---|---|---|
| `set_setting` | **key**: `"name"` \| `"start"` \| `"currency"` \| `"cost_report_unit"`; **value**: string \| null | set_setting {key, value} |

Answer: the change answer ([§2](#2-conventions)).

Example arguments:

```json
{
  "changes": [
    {
      "op": "set_setting",
      "key": "start",
      "value": "2027-04-05"
    },
    {
      "op": "set_setting",
      "key": "currency",
      "value": null
    }
  ]
}
```

### `plans`

**List, open and create plans** · M6 · session · writes

Description (sent in `tools/list`, word for word):

```text
Lists, opens and creates plans. list: the recent plans with their names and folders. open: makes the plan in folder (a full path) the open plan; the viewer follows. create: makes a new plan in folder (a full path to a new or empty folder) with name and start (YYYY-MM-DD), as the viewer's File › New project does, and opens it. Every other tool works on the open plan: tell the owner which plan you are working on when you switch.
```

Input:

| Field | Type | Meaning |
|---|---|---|
| **action** | `"list"` \| `"open"` \| `"create"` |  |
| folder | string | open, create: the plan's folder, a full path. |
| name | string | create: the project's name. |
| start | string | create: the start date. |

Service operations: `list`: the service's recent projects (GET /api/workspace); `open`: the service's project switch (POST /api/project/open); `create`: the service's new project (POST /api/project/new).

Answer: `{ok: true, ...}` with `ok`; `plans` (list: {name, folder}, most recent first.); `folder` (open, create: the plan now open.); `name`.

Example arguments:

```json
{
  "action": "list"
}
```


## 5. Mapping to the edit operations, and what M01 must align

Each change op maps to one operation of plan §3.1 (M01, `contract/edit.schema.json`); M13 builds one `batch {ops: [...]}` per call. The `operations` of each tool in the JSON give the exact mapping; a `*` marks what the edit layer must add or confirm. To align with M01 (raised by M02; the coordinator decides):

1. **Labels in a batch.** A batch op may carry `label`, and a later op of the same batch may name the created item as `"@label"` in any ID field (parents, predecessors and successors, tasks, rows, columns, series). The batch answer gives `created: [{index, label, id}]`. Without this a first WBS cannot be one call (TO #272): the IDs of new groups are made by the planner.
2. **Dependency fields.** Plan §3.1 writes `add_dependency {from, to}`; the contract's generator needs Python identifiers (the snapshot already uses `pred`/`succ`). The tools say `predecessor` and `successor`; M13 maps them to whatever M01 chooses.
3. **Position.** The tools say `place_after` where the operations say `after` (WBS items, backlog items, register rows): in plan files `after` means predecessors, and an assistant that knows the format would read it as a dependency.
4. **Register rows.** The tools name a requirement's row by `{"id": ...}` whether it is arranged or not, and titles and notes by `{"row": index, "fingerprint"?}`. The edit API's `RowAt` needs `{index, fingerprint}` for an arranged row and `UnarrangedRow` `{id}` only for an unarranged one: M13 resolves `{id}` to the row's `RowAt` from the register as it is, or M01 lets `UnarrangedRow` name an arranged requirement too. A moved or indented title takes its nested rows along, as the viewer sends them (the viewer adds them to the request): M13 does the same expansion, so the result is byte-identical to the viewer's (TO #287).
5. **Fingerprints optional.** The existing `set_field`, `delete_requirement`, `set_person`, `delete_person`, `set_calendar*` require a fingerprint; in the tools it is optional (plan §3.1: "optional fingerprint"). M13 fills in the current one when the assistant gives none.
6. **New fields.** `add_item.objective` and `set_item.objective` (a key of the format); `set_need.percent` (format key, default 100); `add_requirement` taking `level`, `requirement_type`, `fields` and `origin` at once (else M13 emits `add_requirement` then `set_field` ops on `@label`); `origin` on `add_person`, `set_person` (rate), `set_field` (the record's single provenance), `add_series`, `add_track`, `set_track`, `add_backlog_item`, `set_backlog_item`; `confirmed` on every `delete_*`/`remove_*` op including `remove_dependency`, `remove_assignment`, `remove_need`, `delete_rows`, `remove_column`, `delete_requirement` (accepted even where nothing can depend on the item).
7. **Two-step deletion replaces refusals.** `delete_person` of a person on tasks is today 400 `NOT_ALLOWED`; with D65 it becomes `NEEDS_CONFIRMATION`, and with `confirmed: true` the person is also taken off those tasks and tracks (TO #306). `delete_item` of a group deletes its descendants, and every deletion removes the dependencies on the deleted items.
8. **Sprint ops.** Plan §3.1 names them only. The tools fix their fields: `set_series` and `set_backlog_item` take `field`/`value` like `set_person`; `set_track` takes `name` and/or `members`; `place_item` takes `{item, sprint}` with the sprint ID (`A3`), from which series and track follow (plan §3.1 lists `{item, series, track, sprint}`).
9. **`confirm_values`.** The tool's `changes` are the operation's `values` (`[{item, field}]`), with `field` as the snapshot's `proposed` list names it (M01/M08 fix that naming, including entries of `after`, `people` and `needs`, and a requirement's record). A value that is not proposed is refused (`NOT_PROPOSED`).
10. **Answer codes.** The refusal codes in the answer schema are an indicative list (the existing `EditProblemCode` plus `NOT_FOUND`, `DEPENDENCY_LOOP`, `NOT_PROPOSED`, `NO_PROJECT`, `UNKNOWN_TOOL`); M01 fixes the list. Each refusal also carries the plain-words `reason`, which is what the assistant passes on.
11. **Weeks.** TO #275 sets a duration of `3w`; format 0.2 refuses weeks for durations (reference §3). Either the procedure uses `15d` or the format accepts `w`; the tools follow the format.
12. **New read tool `get_register`.** Not in plan §3.3: register rows are addressed by position, so the assistant needs the register's order, indents, tags and fingerprints (TO #287–#289). M13 implements it with the other read tools.

## 6. Connecting Claude Code

M02 did **not** run `claude mcp add` or change any Claude Code setting on this machine (deviation from issue #324, by instruction): the coordinator connects Claude Code in M16. Before M09 and M10 are merged, the spike can be connected as follows (Windows, PowerShell, from the root of a checkout of `task/M02-mcp-tools` or a branch that contains it; `$py` is the virtual environment's Python):

```powershell
$py   = "C:\Users\User\Documents\Dev\project-planner\.venv\Scripts\python.exe"
$repo = (Get-Location).Path
# 1. A copy of a plan, and the spike server on a fixed port with a fixed token (leave it running).
Copy-Item -Recurse tests\fixtures\plans\renovation $env:TEMP\planner-spike
$env:PYTHONPATH = "$repo\src"
& $py tests\mcp\spike_server.py $env:TEMP\planner-spike --port 8799 --token spike-token
#    prints: MCP http://127.0.0.1:8799/mcp spike-token

# 2. In another terminal: Claude Code directly over HTTP (the stdio relay of the spike is
#    retired; `planner mcp` is the bridge):
claude mcp add --transport http planner-spike http://127.0.0.1:8799/mcp --header "Authorization: Bearer spike-token"

# 3. Start `claude` in any folder, check `/mcp` lists planner-spike as connected with 1 tool,
#    and ask: "Use the planner: give me the plan overview." It calls plan_overview and
#    should answer: House renovation (RENO), 1 March to 28 April 2027, 10 tasks, 2 milestones.

# 4. Clean up: remove the server from Claude Code, then stop the spike server
claude mcp remove planner-spike
#    with Ctrl+C in its terminal (it stops cleanly; check nothing listens: Test-NetConnection 127.0.0.1 -Port 8799)
```

Notes: `claude mcp add` writes to the local scope (`~/.claude.json`, this project only) by default. The stdio form needs no `cmd /c` wrapper because the command is `python.exe` itself, not a `.cmd` shim. Once M09 and M10 are in, the line becomes `claude mcp add planner -- planner mcp` (plan §10), run in the plan folder; the token is then read by the bridge from `.planner/service.json` and never typed.
