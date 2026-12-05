# Service ↔ viewer: HTTP endpoints and push events

Contract version **2.0** (same as `meta.schema_version` in the snapshot). The payload types are in [`snapshot.schema.json`](snapshot.schema.json) (`Snapshot`, `RecalculatingEvent`, `ReadyEvent`, `BranchEvent`, `ErrorEvent`) and [`edit.schema.json`](edit.schema.json) (`EditRequest`, `EditAnswer`), generated into Python and TypeScript (see [README](README.md)).

The service serves the viewer page, one JSON snapshot and one event stream, and accepts small edits on one route, `POST /api/edit` (D44, D52). Any other method or route that is not listed gets `405`; nothing else writes to the plan folder.

## Endpoints

| Method and path | Response |
|---|---|
| `GET /` and static files | The built viewer (served by the service; not part of this contract, except the edit token below). |
| `GET /api/snapshot` | The current snapshot, `application/json`, body = `Snapshot`. |
| `GET /api/events` | Server-Sent Events stream, `text/event-stream`. |
| `POST /api/edit` | One edit of `requirements.yaml` or `register.yaml`; body = `EditRequest`, answer = `EditAnswer`. |

### `GET /api/snapshot`

- `200` with the latest complete snapshot. Headers: `ETag: "<meta.snapshot_id>"`, `Cache-Control: no-cache`. The service should gzip it when the client accepts it (a 10,000-task snapshot is about 6.5 MB raw, about 0.4 MB gzipped).
- `If-None-Match: "<snapshot_id>"` → `304` when nothing newer exists.
- While a new build runs, it keeps returning the **previous** snapshot (the viewer keeps showing it, D23). Its `meta.state` is whatever that build found; "recalculating" is signalled by the event stream, not by rewriting the old snapshot.
- Before the very first build has finished, it returns a placeholder: `meta.state = "recalculating"`, `project = null`, every list empty, `calendar.start = null`. The viewer shows the recalculating state and waits for `ready`.
- A folder without a plan gives a normal snapshot with `meta.state = "empty"` and `project = null`.

### `GET /api/events`

Standard Server-Sent Events, consumed with `EventSource`. Each message has an `event:` name, an `id:` (an integer that increases for the life of the service) and one `data:` line holding the JSON payload. The stream starts with `retry: 2000`. A comment line (`: ping`) is sent every 15 s to keep proxies and the browser from closing an idle connection.

| `event:` | `data:` type | Sent when |
|---|---|---|
| `recalculating` | `RecalculatingEvent` `{reason, files}` | A change was seen (files saved, branch switched, or start-up) and a new snapshot is being built. `reason` is `files_changed`, `branch_changed` or `startup`; `files` lists changed paths relative to the folder (may be empty or truncated). This also plays the role of the `changed` event named in issue #131: there is no separate `changed` message. |
| `ready` | `ReadyEvent` `{snapshot_id, state}` | A new snapshot is available at `GET /api/snapshot`. `state` is its `meta.state`. |
| `branch` | `BranchEvent` `{branch, previous}` | The checked-out branch changed (`null` = not a Git repository or detached HEAD). Always followed by `recalculating` (`reason: branch_changed`). |
| `error` | `ErrorEvent` `{message, detail}` | The build failed unexpectedly (a bug, not a bad plan entry: bad entries are listed in `problems`). The last snapshot stays valid and on screen. |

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
- Every `recalculating` is followed by a `ready` or an `error`. If more changes arrive during a build, the service may send further `recalculating` messages (or none, folding them into the running build), and ends with a single `ready` for the newest snapshot. Bursts of saves (an agent writing ten files in a second) are debounced into one build.
- `ready.snapshot_id` always names a snapshot that `GET /api/snapshot` returns (or a newer one).

### On connect and reconnect

Right after connecting, the service sends the current status: `recalculating` if a build is running, otherwise `ready` with the current `snapshot_id`. `EventSource` reconnects by itself after a drop; the viewer then fetches the snapshot again (with `If-None-Match`), so nothing is missed.

### `POST /api/edit`

The only route that writes. Request: `Content-Type: application/json`, body = one `EditRequest` (`{"token", "op", …}`; one type per operation in `edit.schema.json`).

- **Who may write (the write guard).** The request must come from the viewer's own origin (the `Origin` header equals the address the service serves, e.g. `http://127.0.0.1:8765`) and carry the session token. The service makes a new random token at start-up and puts it in the served page as `<meta name="planner-edit-token" content="…">`; the viewer reads it from there. Anything else answers `403`.
- **One at a time.** The service applies edits in arrival order, one at a time. For each it re-reads the file, finds the row or record (row: at `index`, else the one row with the `fingerprint`; requirement: by `id`, with the `fingerprint` checked) and writes only the lines concerned, atomically (a temporary file, then a replace), clearing a read-only flag first (D51). The watcher then rebuilds the snapshot as for any other change (`recalculating`, `ready`).
- **Answers** (body = `EditAnswer`):

| Status | Body | Meaning | What the viewer does |
|---|---|---|---|
| `200` | `EditOk` `{ok: true, created_id?, rows?, requirements?}` | The change is in the file. | Keeps its own display of the edit, takes the new fingerprints for the next edit, and reconciles with the next snapshot. |
| `400` | `EditProblemAnswer` `{problem: {code, message}}` | The edit is refused (invalid request, ID locked, indent not allowed, old layout…); nothing was written. | Shows the message and undoes its display of the edit. |
| `403` | `EditProblemAnswer` with code `FORBIDDEN` | The guard refused the request (wrong origin or token, e.g. a page from before a restart). | Asks the owner to reload the page. |
| `409` | `EditConflictAnswer` `{conflict: {item, yours, theirs}}` | Someone else changed the item since the snapshot the viewer used; nothing was written. | Shows a message naming the item with *yours* and *Copy* (D51); the next snapshot shows *theirs*. |
| `503` | `EditRetryAnswer` `{retry, file}` (and `Retry-After`) | The file was still locked by another program after the service's own retries (30 s, with backoff); nothing was written. | Resends the same request after `retry` seconds, again until it succeeds, showing *Saving…* and never a failure (D53). |

Edits are never queued by the service across a `503`: the viewer owns the retry, so its later edits wait behind the one being retried.

## What the viewer does

1. On load: open `GET /api/events`, then `GET /api/snapshot`, and render.
2. On `recalculating`: show *Recalculating…* in the status chip; keep the current results visible and usable.
3. On `ready`: `GET /api/snapshot`; replace the data; keep the view, selection (if the id still exists), expand state, scroll and zoom; set the status chip from `meta.state` and the counts.
4. On `branch`: show the toast "Now showing branch *B* (was *A*)"; the following `ready` brings the new plan.
5. On `error`: keep the current results; show that the last change could not be calculated, with `message`.

6. In the Requirements register: sends each edit to `POST /api/edit` as above, one at a time.

The viewer never sends anything except these `GET`s and `POST /api/edit`.
