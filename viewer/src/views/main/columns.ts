// How each WBS column is drawn: header, width (as the wireframes) and the cell of a row. Which columns
// are shown, and in what order, is the owner's choice from the Columns dialog (@/dialogs/columns/columns:
// ids, default sets per layout, storage).
import type { Provenance, Row } from '@/contract/snapshot'
import { chosenColumnIds, type ColumnId } from '@/dialogs/columns/columns'
import { DASH, formatDate, formatDays, formatMoney, formatPercent, shortName } from './format'
import type { PlanModel } from './model'
import { shownFlags } from './flags'

export interface Cell {
  text: string
  /** Extra classes: 'strong' (bold), 'muted', 'flag' (⚠ gap or warning). */
  className?: string
  /** Tooltip (full text of a flag, ...). */
  title?: string
  /** Where the value came from; the view marks the cell (data-origin) and proposed values show in italics (S10). */
  provenance?: Provenance
  /** A cell of several values, each with its own origin (the People column); `text` is the same, joined. */
  segments?: readonly CellSegment[]
}

export interface CellSegment {
  text: string
  provenance?: Provenance
}

export interface ColumnDef {
  id: ColumnId
  /** Header text. */
  label: string
  /** Name in the Columns dialog. */
  longLabel: string
  width: number
  cell(row: Row, model: PlanModel): Cell
}

const EMPTY: Cell = { text: '' }
const isRollup = (row: Row): boolean => row.kind === 'group' || row.kind === 'sprint_series'
const isLeaf = (row: Row): boolean => row.kind === 'task' || row.kind === 'milestone'

function sizing(row: Row): Cell {
  const s = row.inputs?.sizing
  if (s) return withOrigin({ text: `${s.qty.value} ${s.qty.unit}${s.mode === 'effort' ? ' effort' : ''}` }, s.provenance)
  return row.kind === 'task' ? { text: DASH } : EMPTY
}

/** `cell` with the origin of its value (left out when none was recorded). */
function withOrigin(cell: Cell, provenance: Provenance | undefined): Cell {
  return provenance ? { ...cell, provenance } : cell
}

const SOURCE_TEXT = {
  source: 'from brief',
  proposed: 'proposed',
  confirmed: 'confirmed',
  owner: 'yours',
} as const

function source(row: Row): Cell {
  const p = row.inputs?.sizing?.provenance
  if (!p) return EMPTY
  const cell: Cell = { text: SOURCE_TEXT[p.kind], className: p.kind === 'proposed' ? 'strong' : 'muted', provenance: p }
  const by = [p.ref, p.by].filter(Boolean).join(' · ')
  if (by) cell.title = by
  return cell
}

function duration(row: Row, model: PlanModel): Cell {
  if (row.kind === 'track') {
    const n = model.sprintCount.get(row.id)
    return n === undefined ? EMPTY : { text: `${n} ${n === 1 ? 'sprint' : 'sprints'}` }
  }
  if (row.kind === 'milestone') return { text: row.results.start ? '0' : DASH }
  // The figure is the entered duration when the task is sized by duration: it has that value's origin.
  const s = row.inputs?.sizing
  return withOrigin({ text: formatDays(row.results.duration_days) }, s?.mode === 'duration' ? s.provenance : undefined)
}

function effort(row: Row): Cell {
  if (row.kind === 'milestone') return EMPTY
  const s = row.inputs?.sizing
  return withOrigin({ text: formatDays(row.results.effort_days) }, s?.mode === 'effort' ? s.provenance : undefined)
}

function date(row: Row, model: PlanModel, which: 'start' | 'finish'): Cell {
  return { text: formatDate(row.results[which], model.baseYear) }
}

function people(row: Row, model: PlanModel): Cell {
  if (row.kind !== 'task') return EMPTY
  const parts: CellSegment[] = []
  const add = (text: string, provenance: Provenance | undefined): void => void parts.push(provenance ? { text, provenance } : { text })
  for (const a of row.inputs?.assignments ?? []) {
    const p = model.peopleById.get(a.person)
    if (!p) add(`${a.person} ${formatPercent(a.percent)}`, a.provenance)
    else if (p.count > 1) add(`${p.name} ×${p.count}`, a.provenance)
    else add(`${shortName(p.name)} ${formatPercent(a.percent)}`, a.provenance)
  }
  for (const need of row.inputs?.needs ?? []) add(`${need.role} ×${Number(need.count)}${need.percent ? ` ${Number(need.percent)}%` : ''} (need)`, need.provenance)
  if (parts.length === 0) return row.inputs?.sizing?.mode === 'duration' ? { text: `${DASH} (waiting)`, className: 'muted' } : EMPTY
  return { text: parts.map((x) => x.text).join(', '), segments: parts }
}

function cost(row: Row, model: PlanModel): Cell {
  if (row.kind === 'milestone' || row.kind === 'track') return EMPTY
  const r = row.results
  const text = formatMoney(r.cost, model.currency, r.cost_complete || r.cost === null)
  const cell: Cell = { text }
  if (isRollup(row)) cell.className = 'strong'
  if (!r.cost_complete && r.cost !== null) cell.title = 'Incomplete: tasks without people or rates are not counted'
  return cell
}

function structure(row: Row): Cell {
  const s = row.structures
  return s ? { text: Object.values(s).join(', ') } : EMPTY
}

/** The flags of a row as the Status column shows them: ⚠ for gaps and warnings, plain for information. */
export function statusCell(row: Row): Cell {
  const flags = shownFlags(row) // nothing for input not entered yet (#348)
  if (flags.length === 0) return EMPTY
  const warn = flags.filter((f) => f.severity !== 'info')
  const info = flags.filter((f) => f.severity === 'info')
  const parts = [...warn.map((f) => `⚠ ${f.label}`), ...info.map((f) => f.label)]
  return { text: parts.join(' '), className: warn.length > 0 ? 'flag' : 'muted', title: flags.map((f) => f.text).join('\n') }
}

/** The name, with the origin of the item's name (or of the item as a whole, when an author added it). */
function name(row: Row, model: PlanModel): Cell {
  return withOrigin({ text: row.name + (model.nameSuffix.get(row.id) ?? '') }, row.provenance?.name ?? row.provenance?.item)
}

export const COLUMNS: readonly ColumnDef[] = [
  { id: 'wbs', label: 'WBS', longLabel: 'WBS number', width: 64, cell: (r) => ({ text: r.wbs, className: 'muted' }) },
  { id: 'name', label: 'Name', longLabel: 'Name', width: 206, cell: name },
  { id: 'sizing', label: 'Sizing', longLabel: 'Sizing (as entered)', width: 104, cell: sizing },
  { id: 'source', label: 'Source', longLabel: 'Source (from brief / proposed / confirmed)', width: 92, cell: source },
  { id: 'duration', label: 'Dur (d)', longLabel: 'Duration (d)', width: 66, cell: duration },
  { id: 'effort', label: 'Effort (pd)', longLabel: 'Effort (person-days)', width: 80, cell: effort },
  { id: 'start', label: 'Start', longLabel: 'Start', width: 88, cell: (r, m) => date(r, m, 'start') },
  { id: 'finish', label: 'Finish', longLabel: 'Finish', width: 88, cell: (r, m) => date(r, m, 'finish') },
  { id: 'people', label: 'People', longLabel: 'People / staffing', width: 174, cell: people },
  { id: 'cost', label: 'Cost', longLabel: 'Cost', width: 120, cell: cost },
  { id: 'structure', label: 'Structure', longLabel: 'Structure (technical / contractual ...)', width: 150, cell: structure },
  { id: 'status', label: 'Status', longLabel: 'Status (gaps, overloads)', width: 80, cell: statusCell },
  { id: 'taskId', label: 'ID', longLabel: 'Task ID', width: 120, cell: (r) => ({ text: r.id, className: 'muted' }) },
  { id: 'file', label: 'File', longLabel: 'File', width: 200, cell: (r) => (isLeaf(r) || r.kind === 'track' ? { text: r.file, className: 'muted' } : EMPTY) },
]

export const COLUMN_BY_ID: ReadonlyMap<string, ColumnDef> = new Map(COLUMNS.map((c) => [c.id, c]))

export type { ColumnId }

/** The column definitions to show in a layout, from the stored choice (or the layout's default). */
export function resolveColumns(prefs: Parameters<typeof chosenColumnIds>[0], wbsOnly: boolean): ColumnDef[] {
  return chosenColumnIds(prefs, wbsOnly).map((id) => COLUMN_BY_ID.get(id)!)
}
