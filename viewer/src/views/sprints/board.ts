// Pure helpers for the sprint board: formatting and arranging what the snapshot already holds.
// Nothing here plans anything (contract README): load, room, state, totals and forecast all come from
// the snapshot; this file only decides what to show and how to word it.
import type { BacklogItem, Sprint, SprintLength, SprintSeries, Track } from '@/contract/snapshot'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

/** A decimal string as written for people: no trailing zeros ("24.0" -> "24", "26.50" -> "26.5"). */
export function fmtDays(value: string | null | undefined): string {
  if (value == null || value === '') return ''
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

interface Ymd {
  y: number
  m: number
  d: number
}

function ymd(iso: string): Ymd {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return { y: y ?? 0, m: (m ?? 1) - 1, d: d ?? 1 }
}

/** "22 Mar" (with the year when `year` is given). */
function dayMonth(p: Ymd, year: boolean): string {
  return `${p.d} ${MONTHS[p.m]}${year ? ` ${p.y}` : ''}`
}

/** "Fri 25 Jun 2027". */
export function fmtLongDate(iso: string): string {
  const p = ymd(iso)
  const weekday = WEEKDAYS[new Date(Date.UTC(p.y, p.m, p.d)).getUTCDay()]
  return `${weekday} ${dayMonth(p, true)}`
}

/**
 * "22 Mar–2 Apr", "5–16 Apr". The year is added only when it differs from `referenceYear` (the year the
 * series starts in), so a board spanning New Year stays unambiguous without cluttering the usual case.
 */
/** "3–14 May"; "no dates" when the series cannot be scheduled (start / finish null). */
export function fmtRange(start: string | null, finish: string | null, referenceYear: number | null): string {
  if (start === null || finish === null) return 'no dates'
  const a = ymd(start)
  const b = ymd(finish)
  const withYear = referenceYear !== null && (a.y !== referenceYear || b.y !== referenceYear)
  if (a.y === b.y && a.m === b.m && a.d === b.d) return dayMonth(a, withYear)
  if (a.y === b.y && a.m === b.m) return `${a.d}–${dayMonth(b, withYear)}`
  if (a.y === b.y) return `${dayMonth(a, false)}–${dayMonth(b, withYear)}`
  return `${dayMonth(a, true)}–${dayMonth(b, true)}`
}

export function startYear(series: SprintSeries): number | null {
  return series.start ? ymd(series.start).y : null
}

/** "2 weeks", "10 working days". */
export function lengthText(length: SprintLength): string {
  const n = fmtDays(length.value)
  if (length.unit === 'w') return `${n} ${n === '1' ? 'week' : 'weeks'}`
  return `${n} working ${n === '1' ? 'day' : 'days'}`
}

/** The letter(s) a track goes by on the board ("A"), taken from its sprint labels ("A1", "A2"). */
export function trackKey(track: Track, sprints: readonly Sprint[]): string {
  const first = sprints.find((s) => s.track === track.id)
  const fromLabel = first?.label.replace(/\d+$/, '')
  return fromLabel ? fromLabel : track.name
}

export interface LoadView {
  /** "22 / 24 pd  · room for 2 pd". */
  text: string
  /** 0..1, how much of the bar is filled. */
  fraction: number
  state: Sprint['state']
}

export function loadView(sprint: Sprint): LoadView {
  const load = fmtDays(sprint.load) || '0'
  if (sprint.capacity === null || sprint.state === 'no_capacity') {
    return { text: `${load} pd · no capacity`, fraction: 0, state: 'no_capacity' }
  }
  const capacity = fmtDays(sprint.capacity)
  const head = `${load} / ${capacity} pd`
  const cap = Number(sprint.capacity)
  const fraction = cap > 0 ? Math.min(1, Number(sprint.load) / cap) : 1
  switch (sprint.state) {
    case 'full':
      return { text: `${head}  · full`, fraction, state: 'full' }
    case 'over':
      return { text: `${head}  ⚠ over capacity`, fraction: 1, state: 'over' }
    default:
      return { text: `${head}  · room for ${fmtDays(sprint.room) || '0'} pd`, fraction, state: 'room' }
  }
}

export interface BacklogRow {
  item: BacklogItem
  hasChildren: boolean
  /** A leaf without an estimate: flagged, not counted. */
  unestimated: boolean
  /** Forecast sprint label ("A5") for an item placed by the forecast. */
  forecastSprint: string | null
  /** Pd shown on the right: the estimate of a leaf, the total of its estimated leaves for a parent. */
  days: string | null
}

/**
 * The backlog column of one series: the items that are not explicitly placed (forecast ones stay, marked),
 * with the epics and features above them, in backlog order. `collapsed` hides the children of the ids in it.
 */
export function backlogRows(
  all: readonly BacklogItem[],
  series: SprintSeries,
  onlySeries: boolean,
  collapsed: ReadonlySet<string> = new Set(),
): BacklogRow[] {
  const items = all.filter((i) => i.series === series.id || (onlySeries && i.series === null))
  const byId = new Map(items.map((i) => [i.id, i]))
  const hasChildren = new Set<string>()
  for (const i of items) if (i.parent !== null && byId.has(i.parent)) hasChildren.add(i.parent)

  // An item shows when it is an unplaced leaf, or has an unplaced descendant.
  const shows = new Set<string>()
  for (let k = items.length - 1; k >= 0; k--) {
    const i = items[k]!
    const leaf = !hasChildren.has(i.id)
    if ((leaf && i.placement !== 'explicit') || shows.has(i.id)) {
      shows.add(i.id)
      if (i.parent !== null) shows.add(i.parent)
    }
  }

  const sprintLabel = new Map(series.sprints.map((s) => [s.id, s.label]))
  const rows: BacklogRow[] = []
  let hiddenUnder: string | null = null // depth-first: the collapsed ancestor whose subtree we are skipping
  let hiddenDepth = 0
  for (const i of items) {
    if (hiddenUnder !== null) {
      if (i.depth > hiddenDepth) continue
      hiddenUnder = null
    }
    if (!shows.has(i.id)) continue
    const parent = hasChildren.has(i.id)
    rows.push({
      item: i,
      hasChildren: parent,
      unestimated: !parent && i.estimate_days === null,
      forecastSprint: i.placement === 'forecast' && i.sprint ? (sprintLabel.get(i.sprint) ?? i.sprint) : null,
      days: parent ? fmtDays(i.total_days) : i.estimate_days === null ? null : fmtDays(i.estimate_days),
    })
    if (parent && collapsed.has(i.id)) {
      hiddenUnder = i.id
      hiddenDepth = i.depth
    }
  }
  return rows
}

/** Sprints of one track in time order. */
export function sprintsOfTrack(series: SprintSeries, track: Track): Sprint[] {
  return series.sprints.filter((s) => s.track === track.id).sort((a, b) => a.index - b.index)
}

/** One-line text for the details strip: where the item stands. */
export function placementText(item: BacklogItem, series: SprintSeries | undefined): string {
  const label = item.sprint ? (series?.sprints.find((s) => s.id === item.sprint)?.label ?? item.sprint) : null
  if (item.placement === 'explicit') return `Placed in sprint ${label}`
  if (item.placement === 'forecast') return `Forecast for sprint ${label}`
  return 'Not placed in a sprint'
}
