# Dialogs, details panel and states (T12)

Overlays contributed through the registry (`<folder>/index.ts`, see `viewer/README.md`). Nothing here edits a plan file; the only thing written is the Columns choice, in the browser (`prefs`, per plan folder).

| Folder | Opens on | Notes |
|---|---|---|
| `columns/` | `columns.open` (View ▸ Columns…) | Modal. Apply, Cancel, Reset to default (resets at once). Choice stored under `prefs` key `columns`. |
| `details/` | `details.open` `{ id }` (double-click a row), `details.close` | Right-hand panel; ✕ or Esc closes. The command types are declared in `details/details.ts` (module augmentation of `CommandMap`). |
| `project-info/` | `projectInfo.open` (Project menu, project name) | Settings with `default` marks, plan format, folder, branch, results marked `incomplete`. |
| `not-shown/` | `notShown.open` (status chip) | One entry per snapshot `problems[]`; follows the snapshot live. |
| `shared/` | | `AnchoredPopover`, Esc stack (topmost overlay closes first), formatting, test kit. |
| `../states/empty/` | `meta.state === 'empty'` | "No plan found in this folder"; also answers `help.formatGuide`. |
| `../states/recalculating/` | `snapshot.pending` | Thin non-blocking line under the menu bar, in step with the status chip. |

## For the WBS table (T11): reading the columns

```ts
import { visibleColumns, COLUMNS, DEFAULT_COLUMNS, type ColumnDef, type ColumnId } from '@/dialogs/columns/columns'

const columns = visibleColumns(prefs)   // ComputedRef<ColumnDef[]>; per folder, follows the dialog; WBS number and Name always first
```

`ColumnDef` = `{ id, label, header, fixed, default, width, align, shows }`. `shows` says which snapshot fields the cell draws. Ids: `wbs name sizing source duration effort start finish people cost structure status taskId file`. Default set: `wbs name sizing duration start finish status`.
Stored value (`prefs.get('columns')`): `ColumnId[]`, the ticked columns in order; absent while the default is used. `normalizeColumns()` repairs anything stored.

## Opening the details panel

```ts
ctx.run('details.open', { id: row.id })   // on double-click; single click only selects
```
