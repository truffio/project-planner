// The WBS columns: ids, labels, the default set, and how the choice is stored.
//
// Shared with the WBS table (T11): it reads the visible columns with `visibleColumns(prefs)` (reactive,
// per plan folder) and draws them in that order. The Columns dialog (ColumnsDialog.vue) writes them.
//
//   import { visibleColumns } from '@/dialogs/columns/columns'
//   const columns = visibleColumns(prefs)          // ComputedRef<ColumnDef[]>, WBS number and Name always first
//
// Storage: `prefs.get('columns')` is a `ColumnId[]`: the ticked columns in display order. Nothing is
// stored while the folder keeps the default set. The value is never written to the plan files (D30).
//
// The default set (one rule for the table and the dialog): while nothing is stored, each layout shows
// its own default: WBS + Gantt the standard set (DEFAULT_COLUMNS), WBS only the wider set of
// wbs-only-pc.svg (DEFAULT_COLUMNS_WBS_ONLY), since it has the whole width. Once the owner applies a
// choice in the Columns dialog, that choice is used in both layouts. The dialog opens on the current
// layout's columns, and "Reset to default" returns to the current layout's default (nothing stored).
import { computed, type ComputedRef } from 'vue'
import type { PrefsStore } from '@/stores/prefs'

export type ColumnId =
  | 'wbs'
  | 'name'
  | 'sizing'
  | 'source'
  | 'duration'
  | 'effort'
  | 'start'
  | 'finish'
  | 'people'
  | 'cost'
  | 'structure'
  | 'status'
  | 'taskId'
  | 'file'

export interface ColumnDef {
  id: ColumnId
  /** Text in the Columns dialog (wireframe columns-dialog-pc.svg). */
  label: string
  /** Short text for the table header. */
  header: string
  /** WBS number and Name: always shown, always first, cannot be unticked or moved. */
  fixed: boolean
  /** Ticked in the default set. */
  default: boolean
  /** Suggested width in px for the table (a hint; the table may adapt). */
  width: number
  align: 'left' | 'right'
  /** What the cell shows, in terms of the snapshot (a pointer for the table, not code). */
  shows: string
}

/** Every column, in the canonical order (the order of the dialog's list when nothing was reordered). */
export const COLUMNS: readonly ColumnDef[] = [
  { id: 'wbs', label: 'WBS number', header: 'WBS', fixed: true, default: true, width: 64, align: 'left', shows: 'row.wbs' },
  { id: 'name', label: 'Name', header: 'Name', fixed: true, default: true, width: 220, align: 'left', shows: 'row.name (with the tree indent and expander)' },
  {
    id: 'sizing',
    label: 'Sizing (as entered)',
    header: 'Sizing',
    fixed: false,
    default: true,
    width: 110,
    align: 'left',
    shows: 'row.inputs.sizing: "5 d", "80 h effort"; "—" when missing',
  },
  {
    id: 'source',
    label: 'Source (from brief / proposed / confirmed)',
    header: 'Source',
    fixed: false,
    default: false,
    width: 90,
    align: 'left',
    shows: 'row.inputs.sizing.provenance.kind: source -> "from brief", proposed, confirmed',
  },
  { id: 'duration', label: 'Duration (d)', header: 'Dur (d)', fixed: false, default: true, width: 70, align: 'right', shows: 'row.results.duration_days' },
  { id: 'effort', label: 'Effort (person-days)', header: 'Effort (pd)', fixed: false, default: false, width: 90, align: 'right', shows: 'row.results.effort_days' },
  { id: 'start', label: 'Start', header: 'Start', fixed: false, default: true, width: 90, align: 'left', shows: 'row.results.start' },
  { id: 'finish', label: 'Finish', header: 'Finish', fixed: false, default: true, width: 90, align: 'left', shows: 'row.results.finish' },
  {
    id: 'people',
    label: 'People / staffing',
    header: 'People',
    fixed: false,
    default: false,
    width: 170,
    align: 'left',
    shows: 'row.results.people / row.inputs.assignments (names, %) and row.inputs.needs ("Electrician ×1 (need)")',
  },
  { id: 'cost', label: 'Cost', header: 'Cost', fixed: false, default: false, width: 110, align: 'right', shows: 'row.results.cost ("*" when not cost_complete)' },
  {
    id: 'structure',
    label: 'Structure (technical / contractual …)',
    header: 'Structure',
    fixed: false,
    default: false,
    width: 150,
    align: 'left',
    shows: 'row.structures (one tag per structure)',
  },
  { id: 'status', label: 'Status (gaps, overloads)', header: 'Status', fixed: false, default: true, width: 90, align: 'left', shows: 'row.flags (label, ⚠ for gap and warning)' },
  { id: 'taskId', label: 'Task ID', header: 'ID', fixed: false, default: false, width: 110, align: 'left', shows: 'row.id' },
  { id: 'file', label: 'File', header: 'File', fixed: false, default: false, width: 170, align: 'left', shows: 'row.file' },
]

export const COLUMN_IDS: readonly ColumnId[] = COLUMNS.map((c) => c.id)

const BY_ID = new Map<string, ColumnDef>(COLUMNS.map((c) => [c.id, c]))

export function columnDef(id: ColumnId): ColumnDef {
  return BY_ID.get(id)!
}

/** The standard set: WBS, Name, Sizing, Duration, Start, Finish, Status. */
export const DEFAULT_COLUMNS: readonly ColumnId[] = COLUMNS.filter((c) => c.default).map((c) => c.id)

/** The default of the WBS only layout (wbs-only-pc.svg): every column but Structure and Task ID. */
export const DEFAULT_COLUMNS_WBS_ONLY: readonly ColumnId[] = [
  'wbs',
  'name',
  'sizing',
  'source',
  'duration',
  'effort',
  'start',
  'finish',
  'people',
  'cost',
  'status',
  'file',
]

/** The default set of a layout (see the rule at the top of this file). */
export function defaultColumns(wbsOnly: boolean): readonly ColumnId[] {
  return wbsOnly ? DEFAULT_COLUMNS_WBS_ONLY : DEFAULT_COLUMNS
}

/** The key under which the choice is stored in the prefs store (per folder). */
export const COLUMNS_PREF_KEY = 'columns'

/** The columns that cannot be unticked or moved, in order. */
export const FIXED_COLUMNS: readonly ColumnId[] = COLUMNS.filter((c) => c.fixed).map((c) => c.id)

/**
 * Make any stored value into a usable list: unknown and repeated ids dropped, WBS number and Name
 * put first. A missing or unusable value gives the default set.
 */
export function normalizeColumns(stored: unknown): ColumnId[] {
  if (!Array.isArray(stored)) return [...DEFAULT_COLUMNS]
  const seen = new Set<string>(FIXED_COLUMNS)
  const optional: ColumnId[] = []
  for (const id of stored) {
    if (typeof id === 'string' && BY_ID.has(id) && !seen.has(id)) {
      seen.add(id)
      optional.push(id as ColumnId)
    }
  }
  return [...FIXED_COLUMNS, ...optional]
}

/** True when the list is the layout's default set in the default order. */
export function isDefaultColumns(ids: readonly ColumnId[], wbsOnly = false): boolean {
  const def = defaultColumns(wbsOnly)
  return ids.length === def.length && ids.every((id, i) => id === def[i])
}

/** The column ids shown in a layout: the stored choice, or the layout's default. Reactive in a computed. */
export function chosenColumnIds(prefs: Pick<PrefsStore, 'get'>, wbsOnly = false): ColumnId[] {
  const stored = prefs.get<unknown>(COLUMNS_PREF_KEY, undefined)
  return stored === undefined ? [...defaultColumns(wbsOnly)] : normalizeColumns(stored)
}

/** The visible columns of the current plan folder, in order. Reactive: follows the Columns dialog. */
export function visibleColumns(prefs: PrefsStore, wbsOnly = false): ComputedRef<ColumnDef[]> {
  return computed(() => chosenColumnIds(prefs, wbsOnly).map(columnDef))
}

/** One line of the dialog's list: a column and whether it is ticked. */
export interface ColumnChoice {
  id: ColumnId
  checked: boolean
}

/**
 * The dialog's full list for a stored choice: the ticked columns in their order, each unticked column
 * placed right after the column that precedes it in the canonical order (so the default choice reads
 * exactly like the wireframe).
 */
export function choicesFor(visible: readonly ColumnId[]): ColumnChoice[] {
  const list: ColumnChoice[] = visible.map((id) => ({ id, checked: true }))
  let previous: ColumnId | null = null
  for (const id of COLUMN_IDS) {
    if (!visible.includes(id)) {
      const at: number = previous === null ? 0 : list.findIndex((c) => c.id === previous) + 1
      list.splice(at, 0, { id, checked: false })
    }
    previous = id
  }
  return list
}

/** The stored choice (ticked ids in order) for a dialog list. */
export function visibleOf(choices: readonly ColumnChoice[]): ColumnId[] {
  return normalizeColumns(choices.filter((c) => c.checked).map((c) => c.id))
}

/**
 * Move a column one place up (-1) or down (+1) in the dialog list. WBS number and Name stay on top
 * and nothing can be moved above them. Returns a new list (the same one when nothing can move).
 */
export function moveChoice(choices: readonly ColumnChoice[], id: ColumnId, delta: -1 | 1): ColumnChoice[] {
  const from = choices.findIndex((c) => c.id === id)
  return moveChoiceTo(choices, id, from + delta)
}

/** Move a column to a position in the list (clamped below the fixed columns). */
export function moveChoiceTo(choices: readonly ColumnChoice[], id: ColumnId, to: number): ColumnChoice[] {
  const from = choices.findIndex((c) => c.id === id)
  const first = FIXED_COLUMNS.length
  if (from < first) return choices as ColumnChoice[]
  const target = Math.max(first, Math.min(choices.length - 1, to))
  if (target === from) return choices as ColumnChoice[]
  const next = [...choices]
  const [item] = next.splice(from, 1)
  next.splice(target, 0, item!)
  return next
}
