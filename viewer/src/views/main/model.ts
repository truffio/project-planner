// The plan as the main view needs it: lookup tables built once per snapshot, and the flattening of the
// WBS rows under the current expand/collapse state. Pure functions, no Vue, so they can be timed on a
// 10,000-row snapshot.
//
// Rows arrive flattened in display order (depth-first, siblings in plan order) with `parent` and
// `depth` (contract README), so a row has children exactly when the next row is deeper, and hiding the
// rows below a collapsed group is one linear pass.
import type { Bar, Dependency, Person, Row, Snapshot } from '@/contract/snapshot'
import { toDay, ymd } from '@/components/time/timeAxis'

export interface PlanModel {
  rows: readonly Row[]
  /** 1 when rows[i] has children (is a group, sprint series, ...). */
  hasChildren: Uint8Array
  indexById: ReadonlyMap<string, number>
  /** Sprint bars of each track row, in time order. */
  barsByRow: ReadonlyMap<string, readonly Bar[]>
  dependencies: readonly Dependency[]
  peopleById: ReadonlyMap<string, Person>
  /** Shown after the name: " · 2 wk · 2 tracks" for a sprint series, " (3 people)" for a track. */
  nameSuffix: ReadonlyMap<string, string>
  /** Number of sprints of a track row (Dur column). */
  sprintCount: ReadonlyMap<string, number>
  currency: string
  /** Year the plan starts in: dates in other years show their year. */
  baseYear: number | undefined
  /** Day axis of the Gantt (calendar.start .. calendar.end), with fallbacks for a plan without dates. */
  axisStart: string
  axisEnd: string
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

const cache = new WeakMap<Snapshot, PlanModel>()

/** Build (or reuse) the model of a snapshot. The snapshot is never modified. */
export function planModel(snap: Snapshot): PlanModel {
  let model = cache.get(snap)
  if (!model) {
    model = buildModel(snap)
    cache.set(snap, model)
  }
  return model
}

export function buildModel(snap: Snapshot): PlanModel {
  const rows = snap.rows
  const n = rows.length
  const hasChildren = new Uint8Array(n)
  const indexById = new Map<string, number>()
  for (let i = 0; i < n; i++) {
    const row = rows[i]!
    indexById.set(row.id, i)
    if (i + 1 < n && rows[i + 1]!.depth > row.depth) hasChildren[i] = 1
  }

  const barsByRow = new Map<string, Bar[]>()
  for (const bar of snap.bars) {
    let list = barsByRow.get(bar.row)
    if (!list) barsByRow.set(bar.row, (list = []))
    list.push(bar)
  }

  const nameSuffix = new Map<string, string>()
  const sprintCount = new Map<string, number>()
  for (const series of snap.sprints?.series ?? []) {
    const len = series.sprint_length
    const unit = len.unit === 'w' ? 'wk' : 'd'
    nameSuffix.set(series.id, ` · ${len.value} ${unit} · ${plural(series.tracks.length, 'track', 'tracks')}`)
    for (const track of series.tracks) {
      const people = track.team.length
      nameSuffix.set(track.id, people === 0 ? ' (no people)' : ` (${plural(people, 'person', 'people')})`)
      sprintCount.set(track.id, track.sprints_needed)
    }
  }
  for (const [row, bars] of barsByRow) if (!sprintCount.has(row)) sprintCount.set(row, bars.length)

  const peopleById = new Map<string, Person>()
  for (const p of snap.people) peopleById.set(p.id, p)

  const today = new Date().toISOString().slice(0, 10)
  const axisStart = snap.calendar.start ?? snap.totals.start?.slice(0, 10) ?? today
  const axisEnd = snap.calendar.end ?? snap.totals.finish?.slice(0, 10) ?? axisStart
  const startIso = snap.totals.start ?? snap.calendar.start
  const baseYear = startIso ? ymd(toDay(startIso)).y : undefined

  return {
    rows,
    hasChildren,
    indexById,
    barsByRow,
    dependencies: snap.dependencies,
    peopleById,
    nameSuffix,
    sprintCount,
    currency: snap.project?.settings.currency.value ?? 'USD',
    baseYear,
    axisStart,
    axisEnd,
  }
}

/** The rows on screen under the expand state. */
export interface VisibleRows {
  /** Model row index of each visible position. */
  order: Int32Array
  /** Visible position of each model row index, -1 when hidden under a collapsed group. */
  positionOf: Int32Array
  count: number
}

/** Hide the descendants of every collapsed row. One pass over the rows. */
export function flattenRows(rows: readonly Row[], hasChildren: Uint8Array, collapsed: ReadonlySet<string>): VisibleRows {
  const n = rows.length
  const order = new Int32Array(n)
  const positionOf = new Int32Array(n).fill(-1)
  let count = 0
  let hideBelow = Number.POSITIVE_INFINITY // rows deeper than this are inside a collapsed group
  for (let i = 0; i < n; i++) {
    const row = rows[i]!
    if (row.depth > hideBelow) continue
    hideBelow = Number.POSITIVE_INFINITY
    positionOf[i] = count
    order[count++] = i
    if (hasChildren[i] && collapsed.size > 0 && collapsed.has(row.id)) hideBelow = row.depth
  }
  return { order: order.subarray(0, count), positionOf, count }
}

/** Model index of the parent of rows[i], or -1. */
export function parentIndex(model: PlanModel, i: number): number {
  const parent = model.rows[i]?.parent
  return parent == null ? -1 : (model.indexById.get(parent) ?? -1)
}
