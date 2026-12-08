# Architecture options — requirements register (M4)

Date: 2026-12-05 · Branch `feat/requirements-register` · Epic [#158](https://github.com/truffio/project-planner/issues/158) (features #159–#173), decisions D44–D51, agreed screen S8 ([`ui/ui-proposal.md`](ui/ui-proposal.md)), test objectives #174–#207.

The toolkit's architecture is decided (D39, [`architecture-options.md`](architecture-options.md)): a local Python service (Starlette, uvicorn, watchfiles) builds a snapshot of the plan folder and pushes changes to a Vue viewer. This document only decides what the register adds to it: **how requirements and the register are stored, and how the viewer writes to the files**. Until now the viewer never wrote anything.

## 1. What decides the architecture

| # | Driver | Where it comes from |
|---|---|---|
| R-a | **An edit is a small, exact change.** One edit changes only the file and the lines it concerns; the rest of the file keeps its content, order, comments and spacing, so `git diff` reads like a hand edit. | D44, #165, TO #191 |
| R-b | **The owner and agents edit the same folder at the same time.** Neither change is lost. If both changed the same requirement, the agent's change stays and the owner's text is shown so it can be copied. | D44, D51, TO #192, #193 |
| R-c | **Saving always works.** A read-only flag on a plan file doesn't stop an edit. | D51, TO #194 |
| R-d | **The files stay easy for agents to write by hand.** Agents keep writing requirements and the register directly, with no tool, and `planner check` validates them. | REQ-001, REQ-003, AGENTS.md |
| R-e | **The local server now accepts writes, so it must refuse anyone else's.** Any web page open in the browser can send requests to `127.0.0.1`. Only the viewer the owner opened may edit the plan. | New with D44 |
| R-f | **New layout of requirements:** one file, the level as a field, no `Parent(s)`, a plainly named requirement type, new IDs formed automatically and never reused. Older plans still open and are reported. | D46, D49, D50, #164, #166–#168 |
| R-g | **Later, not now:** undo in the viewer (D47), edits in other views (D44), choosing IDs (#173), tag filtering, a traceability file (D49). | D44, D45, D47, D49 |

Speed is not a driver. A register of 1,000 rows is tiny next to the 10,000-task targets (D41) the service already meets.

### Shared by all three options

These are the same whichever option is chosen:

- **File names, following D40's conventions.** All requirements go in **one file at the folder root** (`requirements.md` or `requirements.yaml`, depending on the option). The arrangement goes in **`register.yaml`**, as D45 requires. Old `requirements/L*.md` files are still read, and `planner check` reports that they should be merged (D35).
- **The register file is YAML, one row per line**, so moving, indenting or tagging a row changes one line:

  ```yaml
  columns:
    - {id: origin, name: Origin}
    - {id: category, name: Category}
  rows:
    - {title: Commercial, tags: {origin: RFT}}
    - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}
    - {note: "Clarify the retention percentage with the city before bidding.", indent: 1}
  retired_ids: [PRJ-010]
  ```

  Columns have a stable `id`, so renaming one changes a single line. `retired_ids` keeps deleted IDs so they are never handed out again. A requirement missing from `rows` shows at the bottom; a row whose ID is gone is left out and reported (#175, #176).
- **New IDs** take the prefix of the nearest requirement above and the next number after the highest one ever used with that prefix, counting the retired ones (`TEC-033`). With no requirement above, the prefix is `REQ`.
- **ReqViewer is no longer used.** Its format is built on level files and `Parent(s)`, both now gone, so a small reader of our own replaces it (dependency removed from `pyproject.toml`).
- **One door for writes.** `ReadOnlyMiddleware` gives way to a guard. Writes are accepted only by `POST /api/edit`, only from the viewer's own origin (the `Origin` header must match), and only with a per-session token that the server puts in the page it serves. The server stays bound to `127.0.0.1`. Everything else is still refused (405 or 403).
- **One writer at a time, on fresh data.** The service applies edits one by one. For each edit it re-reads the file, checks that the item still looks as the viewer last saw it, writes a temporary file and swaps it in (`os.replace`), clearing the read-only flag first (D51). It keeps the file's encoding and line endings.
  - If another program holds the file locked, it retries for a few seconds. If the lock lasts longer, it tells the owner and keeps the edit for another try. This is the only case D51 cannot cover: the operating system refuses the write.
- **Same refresh path as any other change.** The watcher sees the written file and rebuilds the snapshot as today (D23). The viewer shows an edit as soon as the owner makes it, then takes the new snapshot.
- **Concurrency by fingerprint (R-b).** Every row and requirement in the snapshot carries a short hash of its text in the file, and each edit sends the hash it was based on. Different item: the edit is applied to the file as it is now, so the agent's change is kept. Same item, changed meanwhile: `409 Conflict`, and the viewer shows the owner's text with *Copy* (#193).

The options differ in **the format of the requirement records** and **how edits are built and checked**.

## 2. Assumptions and open questions

- **Assumed:** one owner, usually with one viewer tab open. A second tab is treated like an agent (fingerprints protect both).
- **Assumed:** up to about 1,000 requirements and 1,500 register rows per plan.
- **Assumed:** requirements are written and reviewed in this toolkit (by the owner and agents), not sent to customers as the requirements file itself. If they are, Markdown's readability counts more (see the recommendation).
- **Open, settled in the plan:** the exact key names (`requirement_type` and `Requirement type` for D46), and the wording of check messages.

---

## 3. Option A — Simple: Markdown records, patched in place

**In one sentence:** requirements stay in today's Markdown `req` blocks, merged into one `requirements.md` with a `Level:` field, and the service patches the block of the edited requirement and rewrites `register.yaml`.

```mermaid
flowchart LR
  V[Viewer] -- POST /api/edit + token --> G[Write guard]
  G --> E[Edit endpoints: text patches]
  E -- replace one req block --> RM[(requirements.md)]
  E -- rewrite one-row-per-line --> RY[(register.yaml)]
  A[Agents] -- edit by hand --> RM & RY
  RM & RY -- watcher --> S[Snapshot build] -- events --> V
```

**Components**
- **`requirements.md` reader** (new, about 150 lines): finds the ```` ```req ```` and ```` ```asm ```` blocks and their `Field: value` lines, the same syntax agents use today, without levels or parents.
- **Edit endpoints:** about eight operations: add row, delete row, move rows, indent or outdent rows, set a tag, add, rename, move or remove a column, set a requirement field, delete a requirement. A requirement edit replaces the lines of that one fenced block. A register edit rewrites `register.yaml` in its canonical one-row-per-line form.
- **Viewer:** the S8 screen (Vue), with edits shown at once and sent in order.

**The hard parts**
- **R-a:** A requirement edit touches one block only. Rewriting `register.yaml` keeps the diff to the changed lines as long as the file is in canonical form. If an agent wrote it in another style, the first viewer edit reformats it once.
- **R-b, R-c, R-e:** handled as described under "Shared by all three options".
- **R-d:** Agents keep the syntax they know. Statements must stay on one line, which is ReqViewer's rule.
- **R-f:** handled by the reader and by the ID rule. Existing plans need their `L*.md` files merged by hand or by an agent, which is a simple copy.

**Data:** two text files in Git, nothing else. Git is the backup.
**Running it:** local, $0. Nothing to watch.
**Building it:** the smallest of the three, roughly 8–10 agent tasks. Skills: Python and Vue, both already in the project. Biggest unknown: how often agents write blocks the patcher doesn't expect.
**Risks and limits**
- **Two formats and two readers:** YAML for the plan, Markdown for requirements. Line-precise problems, provenance and validation have to be done twice, and requirements keep their own provenance fields (`Source`, `Proposed by`, `Confirmed by`) instead of the plan's `provenance` record.
- **One-line statements.** Long requirements read badly.
- **Edits scattered in endpoints.** The edit logic lives inside the web endpoints, so it is harder to test on its own and to reuse in other views later.

**Path forward:** to move to B, convert `requirements.md` to YAML with a one-off script. The register, the guard and the concurrency stay.

---

## 4. Option B — Balanced: YAML records and one edit layer for the viewer and agents (recommended)

**In one sentence:** requirements move to a `requirements.yaml` read by the same loader as the rest of the plan, and every change goes through a tested **edit layer**, shared by the viewer's endpoint and a `planner` command, that rewrites only the record or row it concerns.

```mermaid
flowchart LR
  V[Viewer] -- POST /api/edit + token --> G[Write guard]
  CLI["planner edit / planner migrate"] --> L
  G --> L[Edit layer: operations on file text]
  L -- re-render one record --> RQ[(requirements.yaml)]
  L -- one row per line --> RY[(register.yaml)]
  A[Agents] -- edit by hand --> RQ & RY
  RQ & RY -- watcher --> P[planfiles loader + check] --> S[Snapshot] -- events --> V
```

**Components**
- **`requirements.yaml`**, a list of records in the plan's own style, with the plan's `provenance` record:

  ```yaml
  requirements:
    - id: PRJ-004
      level: L0
      requirement_type: Constraint
      statement: >-
        Phase A shall be complete within six weeks of contract award.
      status: Approved
      provenance: {kind: source, ref: "RFT-2026-114 §4.2"}
  ```

  It is read by the existing `planfiles` loader. Every problem then comes with its file, item, field and line, exactly as for tasks, and `planner check` covers it.
- **Edit layer** (`project_planner/edits/`, new): pure functions from *(file text, operation)* to *new file text*. They re-render only the changed record or row in canonical form and leave every other byte as it was.
  - It is unit- and property-tested: untouched records stay byte-identical, an edit followed by a load gives the expected plan, and IDs are never reused.
  - The service endpoint and the CLI both call it.
- **`planner edit <folder> <operation>`**: optional for agents. It lets them make structural changes (move, indent, tag, delete a requirement and retire its ID) the same safe way the viewer does. Agents may still edit by hand.
- **`planner migrate <folder>`**: converts `requirements/L*.md` (and ReqViewer fields) into `requirements.yaml`. It maps `Type` to `requirement_type`, sets `level` from the file, and turns `Source`, `Proposed by` and `Confirmed by` into `provenance`. It drops `Parent(s)` and task `requirements:` and lists them. It creates `register.yaml` in the current order.
- **Viewer:** as in A.

**The hard parts**
- **R-a:** The edit layer is the one place that decides what changes in a file, and its tests prove the "only these lines" rule (TO #191).
- **R-b, R-c, R-e:** handled as described under "Shared by all three options", inside the edit layer and the guard.
- **R-d:** One format for the whole plan. Agents already write YAML with `provenance` records (AGENTS.md), and requirements become one more section the format guide teaches. Long statements use block text.
- **R-f:** `planner migrate` converts old plans in one command, and an unconverted plan still opens and is reported (#198, #200).

**Data:** two YAML files in Git. Git is the backup.
**Running it:** local, $0. Nothing to watch.
**Building it:** roughly 12–15 agent tasks, about 1.5 times A. Skills: Python and Vue. Biggest unknowns: keeping comments and spacing when one record is re-rendered (the existing parser already knows each record's lines, so the edit replaces exactly those), and migrating the fixtures and examples.
**Risks and limits**
- **A format change:** plans written by hand in the old format must be migrated. Old plans still open while they wait (D35).
- **Requirements aren't Markdown any more.** Pasting a requirement into an email or a document means copying its statement, not a formatted block.

**Path forward:** C builds on B. The edit layer is where an undo journal and merging plug in, and other views can call the same layer.

---

## 5. Option C — Ambitious: an edit journal with undo and merging

**In one sentence:** option B, plus a journal of every viewer edit with its inverse, giving undo and redo, and a three-way merge so that edits by the owner and an agent to the same requirement can both be kept.

```mermaid
flowchart LR
  V[Viewer] -- POST /api/edit --> G[Guard] --> J[Journal: op + inverse] --> L[Edit layer]
  L --> F[(requirements.yaml · register.yaml)]
  V -- Undo / Redo --> J
  L -- same item changed? --> M[3-way merge per record] --> F
  F -- watcher --> S[Snapshot] --> V
```

**Components:** everything in B, plus:
- **Journal** (in `.planner/`, ignored by Git): each operation and its inverse, so the viewer has Undo and Redo, and a history ("edited in the viewer at 14:32") is possible.
- **Merge per record:** when an agent changed the same requirement, the service merges field by field: the agent changed the status, the owner the statement, so both are kept. It refuses only when both changed the same field.
- **A general edit API** written for every view, so editing in the WBS or elsewhere (D44) reuses it.

**The hard parts**
- **R-b:** handled better than A and B, with fewer conflicts shown to the owner.
- **R-g:** undo (D47) arrives now instead of later.
- **The rest:** handled as in B.

**Data:** as in B, plus a local journal that is not part of the plan. Undo can only reach edits made in this viewer session; changes made outside it can't be undone from the viewer.
**Running it:** local, $0. The journal needs pruning.
**Building it:** roughly 20+ agent tasks, about 2.5 times A. Biggest unknowns: undo after an agent has changed the same file, and how merges should behave.
**Risks and limits:** a second source of history beside Git, which must never be mistaken for the plan (REQ-028). Undo was deliberately deferred (D47), so most of the extra work is for something not asked for yet.
**Path forward:** this is the top of the range. It can later be opened to other views.

---

## 6. Comparison

| | A · Markdown, patched | B · YAML + edit layer | C · Journal, undo, merge |
|---|---|---|---|
| Fit to M4 features (#159–#172) | Full | Full | Full, plus undo |
| Time to a first usable version | Shortest | Medium (≈1.5× A) | Longest (≈2.5× A) |
| Running cost | $0 | $0 | $0 |
| Maintenance effort | Medium (two formats, two readers) | Low (one format, one loader) | Medium-high (journal, merge) |
| Small, exact diffs (R-a) | Good | Best, and proven by tests | Best |
| Owner and agents at once (R-b) | Conflict shown on same item | Conflict shown on same item | Merged per field |
| Agent-friendliness (R-d) | Familiar syntax, one-line statements | Same YAML as the rest, `planner edit` | As B |
| Checks and provenance | Separate rules for requirements | Same as every other item | As B |
| Ready for later (undo, other views) | Low | Good (edit layer) | Already there |
| Migration of old plans | Merge files by hand | `planner migrate` | `planner migrate` |
| Lock-in | None | None | Journal format |
| Overall risk | Low | Low | Medium |

## 7. Recommendation: **Option B**

1. **One format, one loader, one set of checks.** Requirements become ordinary plan items: line-precise problems, the same `provenance` records that AGENTS.md already asks agents to write, and `planner check` covering them. A would keep a second format alive, and its own rules, for no gain now that ReqViewer compatibility is gone (D50).
2. **The edit layer is the right seam.** It is where "only the lines it concerns" is proven by tests, the same operations serve the viewer and agents, and the undo of D47 and edits in other views (D44) plug in later without rework.
3. **Migration is needed anyway.** D49 and D50 change every existing requirement file, so a `planner migrate` command costs little extra, and moving to YAML at the same time avoids a second migration later.

**What would change my mind**
- **Markdown matters:** if requirements must stay readable or editable as Markdown outside the toolkit (sent to a customer, edited in a Markdown tool, read on GitHub as a document), take **A's format with B's edit layer**. That mix holds together; the cost is two readers.
- **Undo is needed in M4:** if a wrong edit without undo turns out to be painful in daily use, add **C's journal** on top of B, not instead of it.
- **Agents conflict often:** if agents and the owner regularly edit the same requirements at the same moment, C's per-field merge is worth its cost.

## 8. First steps (Option B)

1. **Fix the contract (wave 0).**
   - Write the format for `requirements.yaml` and `register.yaml` in `docs/format/reference.md` and the guide, with the D46 and D50 field names and without `Parent(s)` or task `requirements:`.
   - Add the register (columns, rows, fingerprints) to the snapshot contract (`contract/snapshot.schema.json`), and the `POST /api/edit` operations and their answers.
   - Convert one example plan.
2. **Reading and migration.** The loader reads `requirements.yaml` and `register.yaml`, with the old `L*.md` files as a reported fallback. Then `planner migrate`, the check messages, and removal of the ReqViewer dependency and all coverage code (D48).
3. **The edit layer and the guard, then the viewer.**
   - Edit operations with property tests.
   - The write guard (origin and token) and `POST /api/edit`, with atomic writes, the read-only flag cleared and fingerprints checked.
   - Then S8 in the viewer on top of them.

## 9. Decision

**Option B chosen** by the owner, 2026-12-05 (D52).

- **Chosen:** requirements in `requirements.yaml`, read by the plan loader. The arrangement and tag columns are in `register.yaml`, one row per line, with `retired_ids`. One edit layer (`project_planner/edits/`) is shared by `POST /api/edit` and `planner edit`. `planner migrate` converts old plans. ReqViewer is no longer used.
- **Key reasons:**
  - one format, one loader and one set of checks and provenance for the whole plan;
  - the edit layer is where small exact diffs are proven, and where undo and other views can be added later;
  - D49 and D50 require a migration anyway.
- **Accepted risks:**
  - plans in the old format must be migrated (they still open and are reported until then);
  - requirements are no longer Markdown;
  - a file locked by another program can delay a save, which is retried and then reported;
  - no undo until later (D47).
