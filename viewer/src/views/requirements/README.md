# Requirements register (S8)

`RequirementsView.vue` draws the register: rows in the order of `register.rows` with their `indent`, titles (bold, collapsible, `(n)` when closed), notes (✎), requirements and assumptions (ID, assumption marker), the tag columns from `register.columns`, and a status bar with the counts. It is **read-only**. Everything that edits (R09 arranging, R10 fields, tags, columns) plugs in through the extension points below and sends its edits with the edit client; nothing in this folder's base files writes.

**Statement of work (#359).** The same view, mounted as the `sow` view (`SowRegister.vue`, first in the View menu), shows the customer's SOW items (`kind: sow`) from the snapshot's `sow_register`. It gets the SOW edit client (`ctx.sowEdits`, `stores/sowEdits.ts`) as `useAppContext().edits` through `app/EditsScope.vue`. That client reads `sow_register` as the register and adds `register: "sow"` to every row and column operation, so the view and its editing parts work unchanged. `RegisterView.outline` says which outline is shown: + Element then offers *SOW item*, *Title* and *Note*. The details panel uses the SOW client for a SOW item.

Old layout: when `requirements.layout` is `legacy` the register is shown read-only with a notice that `planner migrate` converts the plan, and no slot is rendered.

## Files

| File | What |
|---|---|
| `RequirementsView.vue` | The view: grid, selection, collapsing, keyboard, slots, conflict notices, status bar. |
| `model.ts` | Pure: `buildLines(register, requirements, collapsed)` gives `RegisterLine`s (`all`, `visible`, `byKey`), counts, `rangeKeys`. |
| `selection.ts` | `createRegisterSelection()`: the selected row keys (multi-select). |
| `context.ts` | `RegisterView` (what slots receive), `useRegisterView()`. |
| `columnWidths.ts` | Resizable columns (#356): drag (or arrow keys on) a header's right edge, double-click it for the default. Text starts at a quarter of the window. Widths are kept per folder and per register in the preferences (`registerWidths`, `sowRegisterWidths`). |
| `SowRegister.vue` | The statement of work: this view on `sow_register`, with the SOW edit client. |
| `../../stores/edits.ts` | The edit client (`ctx.edits`). |
| `../../dialogs/details/fieldEditor.ts` | Where field editors plug into the details panel. |

## Row identity

`RegisterLine.key` identifies a row for the selection: the **requirement ID** for requirements and assumptions, `r<index>` for titles and notes (position in `register.yaml`). A title or note gets a new key when it moves; take keys from the next snapshot (`lines`) after an edit. To address a row in an edit use `line.row`: `{index, fingerprint}` when `line.row.arranged`, else `{id}` (an `UnarrangedRow`, `contract/edit.ts`).

## Extension points

`RegisterView` (slot prop `view`, or `useRegisterView()` anywhere below the view):

- `selection`: `selected` (Set of keys), `focused`, `anchor`, `count`, `single`, `has/select/toggle/extend/clear/set`, `ordered(lines)` (selected lines in display order), `reconcile(exists)`. The view handles clicks (Ctrl/Cmd toggles, Shift extends) and Up/Down/Home/End; R09 adds Tab, Alt+Up/Down and dragging, and uses `selection.set(keys)` to move the selection after an edit.
- `edits`: the edit client, see below.
- `register`, `requirements`: the data **as shown** (snapshot plus edits not yet reflected). `columns`, `lines`, `layout`.
- `editable`: the page has an edit token and the layout is not `legacy`. **Slots are only rendered when `editable` is true**, so a component in a slot never has to check.
- `toggleCollapse(collapseKey)`, `isCollapsed(collapseKey)`.

Slots of `RequirementsView` (all optional; each replaces the read-only default only when `editable`):

| Slot | Props | Default |
|---|---|---|
| `toolbar` | `view` | none: the toolbar (`+ Element`, Outdent/Indent, move, Delete, "n selected") does not exist read-only |
| `handle` | `line`, `view` | empty gutter: the drag handle ⋮⋮ |
| `row-text` | `line`, `view` | the text of a title or note (in-place edit, R09) |
| `statement` | `line`, `view` | the statement of a requirement or assumption (in-place edit, R10) |
| `tag` | `line`, `column`, `value`, `view` | the tag value (cell edit, R10) |
| `column-header` | `column`, `view` | the column name (header menu: rename, move, remove; R10) |
| `header-end` | `view` | an empty last column header: the **+** that adds a column (R10) |
| `status` | `view` | extra items at the end of the status bar ("Saved 14:32", last change) |

A slot component receives focus and key handling itself: the view's keyboard handler ignores events from `input`, `textarea`, `select` and `contenteditable` elements, and click on a row still selects it (call `event.stopPropagation()` in a cell editor if that is not wanted).

### Details panel (R10 fields)

`dialogs/details/DetailsPanel.vue` shows a requirement or assumption when `details.open` is run with its ID; a double-click on a requirement or assumption runs it. A single click only selects; while the panel is open (`ctx.detailsId` is not null) it follows the selection: exactly one requirement or assumption selected shows it, anything else runs `details.close` (#358). The panel shows ID (locked), Level, Requirement type, Statement, Source, Status, Rationale, the other fields and the tags, all as text. To make them editable call `registerRequirementPanelParts({ fieldEditor, tagEditor, footer })` from `dialogs/details/fieldEditor.ts`: `fieldEditor` is drawn in place of the text of every field except the ID with props `{id, field, label, value, fingerprint, multiline}` (`field` is the `set_field` name: `level`, `requirement_type`, `statement`, `provenance.ref`, `status`, ...); `tagEditor` is drawn in place of the text of every tag with props `{id, column, label, value}` (`column` is the column id for `set_tag`; #357); `footer` is drawn below the fields with `{id, fingerprint, kind, statement}` (for *Delete requirement…*). Without them the panel says it is read-only. While the panel is open it sets `--pp-details-width` on `<html>`; the register leaves that room on the right.

## Edit client (`ctx.edits`, `stores/edits.ts`)

```ts
const result = await edits.submit(
  { op: 'set_tag', row: { index, fingerprint }, column: 'origin', value: 'RFT' },   // an EditRequest without the token
  { optimistic: (draft) => { draft.register.rows[i].tags.origin = 'RFT' } },         // optional
)
// result.status: 'ok' | 'rejected' (400) | 'forbidden' (403) | 'conflict' (409) | 'failed' | 'cancelled'
```

- The token comes from `<meta name="planner-edit-token">`; `edits.canEdit()` says whether the page has one.
- **Order:** one request at a time, in the order of `submit`; the next goes out after the answer.
- **Optimistic display:** `edits.view` (`{register, requirements}`) is the snapshot's data with the `optimistic` callbacks of the edits not yet reflected applied to copies. The view reads `edits.view`; so should every slot component. After a 200 the display stays until a snapshot shows the edit: the rows and records the answer names with their new fingerprints, or what the optional `reflected(data, answer)` of `submit` checks (a move: the order). A snapshot built before the edit was written can arrive after the answer and must not undo it on screen. A callback must give the same result when applied to data that already has the edit (a snapshot can arrive before the answer): set values, put rows in place. A callback that throws is skipped.
- **Row references** are taken from the snapshot shown; before sending, the client carries them through the owner's edits that snapshot does not hold yet (moves, adds, deletes, new fingerprints).
- **400/403:** the display is undone and the message shown as a toast. **409:** undone, `edits.conflicts` gets `{id, op, item, yours, theirs}` (`edits.onConflict(fn)`; the view lists them with *Copy*; `edits.dismissConflict(id)`).
- **503 (file locked):** the same request is resent after `retry` seconds, a little longer each time (×1.5, at most 30 s), until it succeeds. `edits.saving` stays true and `edits.lockedFile` names the file: the view shows *Saving…*; it is never a failure (D53). Later edits wait behind it.
- **Fingerprints:** a 200 answer's `rows` and `requirements` fingerprints are used for a later request that still carries the fingerprint the answer replaced, for the same row index or requirement ID, until a snapshot shows the item. Edits that shift indexes (add, delete, move) forget the remembered row fingerprints. For a row created by `add_row`/`add_requirement`, take its index and fingerprint from `result.answer.rows`.
- `edits.pending`, `edits.saving`, `edits.lastSavedAt`, `edits.stop()`.

## Known limitations

- No virtualisation: a register of a few hundred rows is fine; thousands will need it.
- A build that was already running when an edit was written can show the old value briefly before the next snapshot.
- The wireframes' toolbar, drag handles, column "+" and "Saved hh:mm / Last change" are left to R09/R10 (they exist only as slots).
