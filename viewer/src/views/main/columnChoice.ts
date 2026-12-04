// Which WBS columns are shown: the owner's choice from the Columns dialog (T12, prefs key `columns`).
//
// ADAPTER: this mirrors `@/dialogs/columns/columns` (T12: ColumnId, DEFAULT_COLUMNS, FIXED_COLUMNS,
// normalizeColumns, COLUMNS_PREF_KEY) with the same ids and rules, because that file is not on this
// branch. At merge, replace the block below by
//   export { DEFAULT_COLUMNS, FIXED_COLUMNS, COLUMNS_PREF_KEY, normalizeColumns, type ColumnId } from '@/dialogs/columns/columns'
// Everything else in the main view imports from here.
import type { PrefsStore } from '@/stores/prefs'

// --- mirror of @/dialogs/columns/columns ------------------------------------------------------------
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

const ALL_IDS: readonly ColumnId[] = ['wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'start', 'finish', 'people', 'cost', 'structure', 'status', 'taskId', 'file']
export const COLUMNS_PREF_KEY = 'columns'
export const FIXED_COLUMNS: readonly ColumnId[] = ['wbs', 'name']
export const DEFAULT_COLUMNS: readonly ColumnId[] = ['wbs', 'name', 'sizing', 'duration', 'start', 'finish', 'status']

export function normalizeColumns(stored: unknown): ColumnId[] {
  if (!Array.isArray(stored)) return [...DEFAULT_COLUMNS]
  const seen = new Set<string>(FIXED_COLUMNS)
  const optional: ColumnId[] = []
  for (const id of stored) {
    if (typeof id === 'string' && (ALL_IDS as readonly string[]).includes(id) && !seen.has(id)) {
      seen.add(id)
      optional.push(id as ColumnId)
    }
  }
  return [...FIXED_COLUMNS, ...optional]
}
// --- end of mirror ----------------------------------------------------------------------------------

/**
 * WBS only without a stored choice (wbs-only-pc.svg): the full width is used for more columns. As soon
 * as the owner applies a choice in the Columns dialog, that choice is used in both layouts.
 */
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

/** The column ids to show in a layout (reactive when called inside a computed). */
export function chosenColumnIds(prefs: Pick<PrefsStore, 'get'>, wbsOnly: boolean): ColumnId[] {
  const stored = prefs.get<unknown>(COLUMNS_PREF_KEY, undefined)
  if (stored === undefined && wbsOnly) return [...DEFAULT_COLUMNS_WBS_ONLY]
  return normalizeColumns(stored)
}
