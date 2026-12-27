# Service ↔ viewer: HTTP endpoints and push events

Contract version **2.0** (same as `meta.schema_version` in the snapshot; the additions for talking to the plan, M01, are optional fields and one new event, so the version is unchanged). The payload types are in [`snapshot.schema.json`](snapshot.schema.json) (`Snapshot`, `ChangedEvent`, `RecalculatingEvent`, `ReadyEvent`, `BranchEvent`, `ErrorEvent`) and [`edit.schema.json`](edit.schema.json) (`EditRequest`, `EditAnswer`), generated into Python and TypeScript (see [README](README.md)).

The service serves the viewer page, one JSON snapshot and one event stream, and accepts changes on two routes: `POST /api/edit` from the viewer (D44, D52) and `/mcp` from the assistant (D66; its tools are in `contract/mcp-tools.md`). Both go through the same edit layer, one change at a time under one lock. The File menu adds `GET /api/workspace` and three `POST /api/project/*` routes that open or create a project (see [File menu](#file-menu-the-project-shown)). Any other method or route that is not listed gets `405`; nothing else writes to the plan folder.

## Endpoints

| Method and path | Response |
|---|---|
| `GET /` and static files | The built viewer (served by the service; not part of this contract, except the edit token below). |
| `GET /api/snapshot` | The current snapshot, `application/json`, body = `Snapshot`. |
| `GET /api/events` | Server-Sent Events stream, `text/event-stream`. |
| `POST /api/edit` | One change of the plan files, or a batch of them (requirements, register, calendar, people, and the operations of `ChangeOp`: WBS, sizing, dependencies, staffing, sprints, settings, confirming); body = `EditRequest`, answer = `EditAnswer`. |
| `/mcp` | The assistant's tools (MCP over streamable HTTP, `contract/mcp-tools.md`, M02/M09). Each change tool sends one `batch` to the same edit layer; the tool answers are built from `EditAnswer`. Only with the token of `.planner/service.json` and no browser `Origin`. |
| `GET /api/workspace` | The project open now and the recent ones (File menu). |
| `POST /api/project/open` | Show another plan folder. |
| `POST /api/project/new` | Create a plan folder and show it. |
| `POST /api/project/pick` | Show the system's folder dialog on this computer; answer the folder chosen. |

### `GET /api/snapshot`

- `200` with the latest complete snapshot. Headers: `ETag: "<meta.snapshot_id>"`, `Cache-Control: no-cache`. The service should gzip it when the client accepts it (a 10,000-task snapshot is about 6.5 MB raw, about 0.4 MB gzipped).
- `If-None-Match: "<snapshot_id>"` → `304` when nothing newer exists.
- While a new build runs, it keeps returning the **previous** snapshot (the viewer keeps showing it, D23). Its `meta.state` is whatever that build found; "recalculating" is signalled by the event stream, not by rewriting the old snapshot.
- Before the very first build has finished, it returns a placeholder: `meta.state = "recalculating"`, `project = null`, every list empty, `calendar.start = null`. The viewer shows the recalculating state and waits for `ready`.
- A folder without a plan gives a normal snapshot with `meta.state = "empty"` and `project = null`.
- No project open (the service was started without a folder, `planner view` outside a plan): `404` with `{"problem": {"code": "NO_PROJECT", …}}`. The viewer shows its start screen.

### `GET /api/events`

Standard Server-Sent Events, consumed with `EventSource`. Each message has an `event:` name, an `id:` (an integer that increases for the life of the service) and one `data:` line holding the JSON payload. The stream starts with `retry: 2000`. A comment line (`: ping`) is sent every 15 s to keep proxies and the browser from closing an idle connection.

| `event:` | `data:` type | Sent when |
|---|---|---|
| `changed` | `ChangedEvent` `{author, items, summary, files}` | The plan files were changed: once per write of the service (`/api/edit` or `/mcp`; a batch is one write), and once for a change seen in the files that the service did not write (author `file`). Sent before the `recalculating` of that change. See [Changes and their authors](#changes-and-their-authors). |
| `recalculating` | `RecalculatingEvent` `{reason, files}` | A change was seen (files saved, branch switched, or start-up) and a new snapshot is being built. `reason` is `files_changed`, `branch_changed` or `startup`; `files` lists changed paths relative to the folder (may be empty or truncated). |
| `ready` | `ReadyEvent` `{snapshot_id, state}` | A new snapshot is available at `GET /api/snapshot`. `state` is its `meta.state`. |
| `branch` | `BranchEvent` `{branch, previous}` | The checked-out branch changed (`null` = not a Git repository or detached HEAD). Always followed by `recalculating` (`reason: branch_changed`). |
| `error` | `ErrorEvent` `{message, detail}` | The build failed unexpectedly (a bug, not a bad plan entry: bad entries are listed in `problems`). The last snapshot stays valid and on screen. |
| `project` | `{folder, by}` (no `id:`) | Another project was opened (`POST /api/project/open` or `/new`, from any page, or the assistant's `plans` tool). `by` is who opened it: `owner-viewer` (File menu) or `assistant`. It is the last message of the stream; the viewer reloads the page and, when it was not opened from that window, says who opened it. Without a project, the stream sends only pings until this message. |

Example:

```
retry: 2000

id: 41
event: recalculating
data: {"reason":"files_changed","files":["wbs/20-construction.yaml"]}

id: 42
event: ready
data: {"snapshot_id":"20261203T143107-3f9a2c","state":"incomplete"}

: ping
```

### Order guarantees

- `branch` → `recalculating` → `ready` or `error`.
- `changed` → `recalculating` → `ready` or `error`, for every change of the files. A write of the service is announced once, with its author: the watcher does not announce it again as `file`.
- Every `recalculating` is followed by a `ready` or an `error`. If more changes arrive during a build, the service may send further `recalculating` messages (or none, folding them into the running build), and ends with a single `ready` for the newest snapshot. Bursts of saves (an agent writing ten files in a second) are debounced into one build.
- `ready.snapshot_id` always names a snapshot that `GET /api/snapshot` returns (or a newer one).

### On connect and reconnect

Right after connecting, the service sends the current status: `recalculating` if a build is running, otherwise `ready` with the current `snapshot_id`. `EventSource` reconnects by itself after a drop; the viewer then fetches the snapshot again (with `If-None-Match`), so nothing is missed.

### Changes and their authors

Every write is recorded with its author (D66, #262) and announced by one `changed` event, which also becomes the snapshot's `meta.last_change` (`by`, `summary`):

| `author` | Who | Route |
|---|---|---|
| `assistant` | The assistant, on its own reading of the brief or its own reasoning. | `/mcp` |
| `owner-chat` | The assistant doing exactly what the owner asked in the chat. M13 tells them apart from the origins of the call (a call whose values are all of origin `owner` is `owner-chat`). | `/mcp` |
| `owner-viewer` | The owner, in the viewer. | `POST /api/edit` |
| `file` | Another program (an editor, `git checkout`, an agent writing files). `items` is empty: the service does not compare files. | the watcher |

- **items** are the `EditOk.items` of the write: every item added, changed or deleted (`{kind, id, change}`), in the order of the operations. The viewer marks the rows of the items changed by `assistant` (and `owner-chat`) for 60 s (#262, M12); changes by `owner-viewer` raise no mark and no notice (TO #320).
- **summary** is plain words for the notice and the status bar: one phrase per kind of change, with its count, joined with ` · ` in the order they first occur, e.g. `2 tasks added under 1.2 Construction · 1 sizing changed`. The service builds it (M09), the /mcp tools return the same text (M13):

| Operations | Phrase |
|---|---|
| `add_item` | `n tasks` (groups, milestones) `added under <wbs> <parent name>`, or `added at the top level` |
| `set_item`, `move_item`, `delete_item` | `n items renamed` / `changed` / `moved` / `deleted` (the items named; those under them are not counted) |
| `set_sizing`, `clear_sizing` | `n sizing changed` / `cleared` |
| `add_dependency`, `set_dependency`, `remove_dependency` | `n dependencies added` / `changed` / `removed` |
| `set_assignment`, `remove_assignment`, `set_need`, `remove_need` | `n assignments changed` / `removed`, `n staffing needs changed` / `removed` |
| sprint operations | `n sprint series`, `tracks`, `backlog items` `added` / `changed` / `moved` / `removed`; `n placements changed` |
| `set_setting`, `set_calendar`, `set_calendar_days` | `settings changed`, `calendar changed` |
| `add_person`, `set_person`, `delete_person` | `n people added` / `changed` / `removed` |
| `confirm_values` | `n values confirmed` |
| register and requirements operations | `n requirements` (assumptions) `added` / `changed` / `deleted`; `register rearranged`; `n columns changed` |
| a change seen in the files | `<file> changed`, or `n files changed` |

  Counts of one are singular (`1 task added …`, `1 dependency removed`); `n` is a number.
- **files** lists the files written (relative to the folder).

### `POST /api/edit`

A route that writes (the other is `/mcp`). Request: `Content-Type: application/json`, body = one `EditRequest` (`{"token", "op", …}`; one type per operation in `edit.schema.json`, or `batch`). The `token` is required here; the operations of `/mcp` and those inside a batch carry none. Every write from this route has the author `owner-viewer`.

- **Who may write (the write guard).** The request must come from the viewer's own origin (the `Origin` header equals the address the service serves, e.g. `http://127.0.0.1:8765`) and carry the session token. The service makes a new random token at start-up and puts it in the served page as `<meta name="planner-edit-token" content="…">`; the viewer reads it from there. Anything else answers `403`.
- **One at a time.** The service applies edits in arrival order, one at a time, under the one lock it shares with `/mcp`. For each it re-reads the file, finds the row or record (row: at `index`, else the one row with the `fingerprint`; requirement: by `id`, with the `fingerprint` checked) and writes only the lines concerned, atomically (a temporary file, then a replace), clearing a read-only flag first (D51). It then sends `changed` and rebuilds the snapshot as for any other change (`recalculating`, `ready`). A batch writes all its files or none.
- **The calendar and the people** (`PlanEditOp`: `set_calendar`, `set_calendar_days`, `add_person`, `set_person`, `delete_person`; the Working calendar and Resources views) go through the same guard, queue and atomic write. The calendar is found by `project.calendar_fingerprint` (null when `plan.yaml` has no `calendar` block), a person by `id` with `people[].fingerprint`; a changed item is `409` with `item.kind` `calendar` or `person`. Values are checked as the loader checks them (`400 INVALID_VALUE`), clearing a setting removes its key so the default applies, and a person still named by a task or track is removed only with `confirmed: true` (else `400 NEEDS_CONFIRMATION` listing the tasks and tracks; until M04 lands, `400 NOT_ALLOWED`). The `200` answer carries the item's new `fingerprint` for the next edit of it.
- **The other plan changes** (`ChangeOp`: WBS items, sizing, dependencies, staffing, sprints, settings, `confirm_values`, `batch`) follow the same rules: items by ID with an optional `fingerprint` (a different one is `409`), values with an `origin` written as their provenance entry, deletions that others depend on refused with `400 NEEDS_CONFIRMATION` until sent with `confirmed: true` (D65). A batch's first refusal is the answer, with the `index` of its operation.
- **Answers** (body = `EditAnswer`):

| Status | Body | Meaning | What the viewer does |
|---|---|---|---|
| `200` | `EditOk` `{ok: true, created_id?, created?, items?, rows?, requirements?, fingerprint?, edit_seq?}` | The change is in the file. | Keeps its own display of the edit until a snapshot holds it (`meta.edit_seq` at least the answer's `edit_seq`), and takes the new fingerprints for the next edit. |
| `400` | `EditProblemAnswer` `{problem: {code, message, index?, dependents?}}` | The edit is refused (invalid request, ID locked, indent not allowed, old layout, unknown ID, a loop…), or needs the owner's confirmation (`NEEDS_CONFIRMATION` with `dependents`); nothing was written. | Shows the message and undoes its display of the edit. |
| `403` | `EditProblemAnswer` with code `FORBIDDEN` | The guard refused the request (wrong origin or token, e.g. a page from before a restart). | Asks the owner to reload the page. |
| `409` | `EditConflictAnswer` `{conflict: {item, yours, theirs}}` | Someone else changed the item since the snapshot the viewer used; nothing was written. | Shows a message naming the item with *yours* and *Copy* (D51); the next snapshot shows *theirs*. |
| `503` | `EditRetryAnswer` `{retry, file}` (and `Retry-After`) | The file was still locked by another program after the service's own retries (30 s, with backoff); nothing was written. | Resends the same request after `retry` seconds, again until it succeeds, showing *Saving…* and never a failure (D53). |

Edits are never queued by the service across a `503`: the viewer owns the retry, so its later edits wait behind the one being retried.

## File menu: the project shown

The service shows one project at a time, or none. Each `POST` below goes through the same guard as `POST /api/edit` (the viewer's own origin and the session token in the body, `{"token", …}`); a refusal is `400` with `{"problem": {"code", "message"}}`, the message written for the owner.

- **`GET /api/workspace`** → `{folder, recent: [{folder, name}], git, picker, suggested_parent, separator, mcp_command}`. `folder` is the open project (`null` on the start screen); `recent` lists up to ten plan folders opened before, newest first, kept in the user's settings folder (`recent.json`; `PLANNER_CONFIG_DIR` overrides where); `git` and `picker` say whether Git and the system folder dialog are available; `suggested_parent` is where a new project goes by default; `separator` is the path separator of the service's computer; `mcp_command` is the command that connects an assistant from any folder of that computer: `planner mcp`, or with the program's full path in quotes when the word `planner` would not be found (#402).
- **`POST /api/project/open`** `{token, folder}` → `200 {ok: true, folder}`. Refused: `NOT_A_FOLDER` (no such folder, or not a full path), `NO_PLAN` (no `plan.yaml`). On success the service builds a new snapshot for that folder, every open event stream gets `project` and ends, and the folder goes first in the recent list.
- **`POST /api/project/new`** `{token, folder, name, id, start, git}` → as `open`, after writing `plan.yaml` (`format`, the project's `id`, `name` and `start`), `AGENTS.md` (instructions for AI assistants) and `CLAUDE.md` (`@AGENTS.md`), and running `git init` when `git` is true. `folder` is the full path of the new folder; it may exist only if empty. An empty `id` is proposed from the name. Refused: `CANNOT_CREATE`, with the reason; nothing is written.
- **`POST /api/project/pick`** `{token, title, initial}` → `200 {folder}`: the folder chosen in the system's dialog, shown on the service's computer, or `null` (cancelled, or no dialog available). One dialog at a time.

## What the viewer does

1. On load: open `GET /api/events`, then `GET /api/snapshot`, and render.
2. On `changed`: remember the author and summary for the status bar's Last change; for `assistant` and `owner-chat`, mark the rows of `items` and show the summary as a notice (M12). Then wait for `ready` as below.
3. On `recalculating`: show *Recalculating…* in the status chip; keep the current results visible and usable.
4. On `ready`: `GET /api/snapshot`; replace the data; keep the view, selection (if the id still exists), expand state, scroll and zoom; set the status chip from `meta.state` and the counts.
5. On `branch`: show the toast "Now showing branch *B* (was *A*)"; the following `ready` brings the new plan.
6. On `error`: keep the current results; show that the last change could not be calculated, with `message`.

7. In the Requirements register, the Working calendar and Resources: sends each edit to `POST /api/edit` as above, one at a time.

8. File menu: Open project… and New project… use the routes above; on success, and on a `project` event, the page reloads.

The viewer never sends anything except these `GET`s, `POST /api/edit` and the File menu's `POST /api/project/*`.
