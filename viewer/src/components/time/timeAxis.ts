// Shared time-axis maths: date <-> x for the Day / Week / Month / Quarter scales, header labels and
// non-working shading. Pure functions, no DOM, no Vue: the Gantt (T11) and both loading views (T13)
// use the same code so their axes always agree.
//
// Conventions
// - A "day" is an integer count of days since 1970-01-01 (UTC arithmetic, so no time-zone or DST
//   surprises). Plan dates (YYYY-MM-DD) and plan-local datetimes (YYYY-MM-DDTHH:MM) are read as dates.
// - x is in CSS pixels from the left edge of the axis; day d starts at (d - startDay) * pxPerDay.
// - A task covers whole days: `spanX(start, finish)` runs from the start of the start day to the END
//   of the finish day. A milestone sits in the middle of its day (`milestoneX`).
// - Weeks start on Monday.
import type { NonWorkingSpan } from '@/contract/snapshot'

export type Scale = 'day' | 'week' | 'month' | 'quarter'

/** Scales from finest to coarsest. */
export const SCALES: readonly Scale[] = ['day', 'week', 'month', 'quarter']

export const SCALE_LABEL: Record<Scale, string> = {
  day: 'Day',
  week: 'Week',
  month: 'Month',
  quarter: 'Quarter',
}

/** Pixels per calendar day at which each scale is "exactly" that scale. */
export const PRESET_PX: Record<Scale, number> = {
  day: 36,
  week: 9,
  month: 2.4,
  quarter: 0.8,
}

export const MIN_PX_PER_DAY = 0.4
export const MAX_PX_PER_DAY = 72

export function clampPx(px: number): number {
  if (!Number.isFinite(px)) return PRESET_PX.week
  return Math.min(MAX_PX_PER_DAY, Math.max(MIN_PX_PER_DAY, px))
}

/** The scale a continuous zoom value belongs to (boundaries are geometric means of the presets). */
export function scaleForPx(px: number): Scale {
  const p = clampPx(px)
  if (p >= Math.sqrt(PRESET_PX.day * PRESET_PX.week)) return 'day'
  if (p >= Math.sqrt(PRESET_PX.week * PRESET_PX.month)) return 'week'
  if (p >= Math.sqrt(PRESET_PX.month * PRESET_PX.quarter)) return 'month'
  return 'quarter'
}

const EPS = 1e-6

/**
 * The zoom value one step in (direction +1: finer, more pixels per day) or out (-1: coarser). Steps
 * land on the presets; from an in-between value (after Fit or the slider) the next preset in that
 * direction is used. Stays put at the ends.
 */
export function stepPx(px: number, direction: 1 | -1): number {
  const p = clampPx(px)
  // The presets from finest to coarsest, with the limits as the last steps either way.
  const presets = [MAX_PX_PER_DAY, ...SCALES.map((s) => PRESET_PX[s]), MIN_PX_PER_DAY]
  if (direction === 1) {
    for (let i = presets.length - 1; i >= 0; i--) {
      const v = presets[i]!
      if (v > p * (1 + EPS)) return v
    }
    return p
  }
  for (const v of presets) {
    if (v < p * (1 - EPS)) return v
  }
  return p
}

// --- slider mapping (logarithmic, so every scale gets a similar share of the track) ---

const LN_MIN = Math.log(MIN_PX_PER_DAY)
const LN_MAX = Math.log(MAX_PX_PER_DAY)

/** 0 (coarsest) .. 1 (finest). */
export function pxToSlider(px: number): number {
  return (Math.log(clampPx(px)) - LN_MIN) / (LN_MAX - LN_MIN)
}

export function sliderToPx(t: number): number {
  const u = Math.min(1, Math.max(0, t))
  return clampPx(Math.exp(LN_MIN + u * (LN_MAX - LN_MIN)))
}

/** The zoom value that shows `dayCount` days across `widthPx` (minus padding). */
export function fitPx(dayCount: number, widthPx: number, paddingPx = 0): number {
  if (dayCount <= 0 || widthPx <= 0) return PRESET_PX.week
  return clampPx(Math.max(1, widthPx - paddingPx) / dayCount)
}

/** Multiply the zoom by `factor`, clamped. */
export function zoomPx(px: number, factor: number): number {
  return clampPx(px * factor)
}

/**
 * New scrollLeft after the zoom changed from oldPx to newPx so that the date under `anchorX` (pixels
 * from the left edge of the visible area) stays under it.
 */
export function anchoredScroll(scrollLeft: number, anchorX: number, oldPx: number, newPx: number): number {
  if (oldPx <= 0) return Math.max(0, scrollLeft)
  return Math.max(0, ((scrollLeft + anchorX) * newPx) / oldPx - anchorX)
}

/** Zoom factor for one wheel event (Ctrl + wheel, or a trackpad pinch which arrives the same way). */
export function wheelFactor(deltaY: number, deltaMode = 0): number {
  const pixels = deltaMode === 1 ? deltaY * 16 : deltaMode === 2 ? deltaY * 400 : deltaY
  const clamped = Math.max(-300, Math.min(300, pixels))
  return Math.exp(-clamped * 0.002)
}

// --- calendar helpers -------------------------------------------------------------------------

const MS_PER_DAY = 86_400_000

/** Day number of a plan date or datetime (only the YYYY-MM-DD part is read). */
export function toDay(iso: string): number {
  const y = Number(iso.slice(0, 4))
  const m = Number(iso.slice(5, 7))
  const d = Number(iso.slice(8, 10))
  return Math.round(Date.UTC(y, m - 1, d) / MS_PER_DAY)
}

export function fromDay(day: number): string {
  return new Date(day * MS_PER_DAY).toISOString().slice(0, 10)
}

export interface Ymd {
  y: number
  m: number // 1..12
  d: number
}

export function ymd(day: number): Ymd {
  const dt = new Date(day * MS_PER_DAY)
  return { y: dt.getUTCFullYear(), m: dt.getUTCMonth() + 1, d: dt.getUTCDate() }
}

/** 0 = Monday .. 6 = Sunday. */
export function weekday(day: number): number {
  return (((day + 3) % 7) + 7) % 7
}

const monthStart = (y: number, m: number): number => Math.round(Date.UTC(y, m - 1, 1) / MS_PER_DAY)

type Unit = 'day' | 'week' | 'month' | 'quarter' | 'year'

function unitStart(unit: Unit, day: number): number {
  const { y, m } = ymd(day)
  switch (unit) {
    case 'day':
      return day
    case 'week':
      return day - weekday(day)
    case 'month':
      return monthStart(y, m)
    case 'quarter':
      return monthStart(y, Math.floor((m - 1) / 3) * 3 + 1)
    case 'year':
      return monthStart(y, 1)
  }
}

function unitEnd(unit: Unit, start: number): number {
  const { y, m } = ymd(start)
  switch (unit) {
    case 'day':
      return start + 1
    case 'week':
      return start + 7
    case 'month':
      return m === 12 ? monthStart(y + 1, 1) : monthStart(y, m + 1)
    case 'quarter':
      return m >= 10 ? monthStart(y + 1, 1) : monthStart(y, m + 3)
    case 'year':
      return monthStart(y + 1, 1)
  }
}

const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAY_INITIAL = ['M', 'T', 'W', 'T', 'F', 'S', 'S']

/** Which header units make the top and bottom rows at each scale. */
const ROWS: Record<Scale, { top: Unit; bottom: Unit }> = {
  day: { top: 'month', bottom: 'day' },
  week: { top: 'month', bottom: 'week' },
  month: { top: 'year', bottom: 'month' },
  quarter: { top: 'year', bottom: 'quarter' },
}

/** Rough width of a header label in pixels (11-12 px system font). */
export function labelWidth(label: string): number {
  return label.length * 6.5 + 4
}

export interface HeaderCell {
  /** Text to draw; '' when it would not fit in the cell (never drawn clipped). */
  label: string
  /** Small second line (weekday initial at the Day scale). */
  sub?: string
  /** Full text for a tooltip. */
  title: string
  startDay: number
  /** Exclusive. */
  endDay: number
  x: number
  width: number
}

export interface Header {
  top: HeaderCell[]
  bottom: HeaderCell[]
}

export interface VisibleRange {
  firstDay: number
  /** Inclusive. */
  lastDay: number
}

export interface ShadeRect {
  x: number
  width: number
  kind: NonWorkingSpan['kind']
  name?: string
}

export interface TimeAxis {
  /** First day on the axis (inclusive). */
  startDay: number
  /** Last day on the axis (inclusive). */
  endDay: number
  dayCount: number
  pxPerDay: number
  scale: Scale
  /** Width of the whole axis in pixels. */
  width: number
  dayToX(day: number): number
  dateToX(iso: string): number
  /** The (fractional) day at x. */
  xToDay(x: number): number
  /** The date (YYYY-MM-DD) of the day containing x. */
  xToDate(x: number): string
  /** Bar for a task: from the start of `start` to the end of `finish`. */
  spanX(start: string, finish: string): { x: number; width: number }
  /** Centre of a day, for a milestone diamond. */
  milestoneX(date: string): number
  /** The days intersecting [scrollLeft, scrollLeft + viewportWidth]. */
  visibleRange(scrollLeft: number, viewportWidth: number): VisibleRange
  /** Two header rows. With a viewport, only the cells that intersect it. */
  header(scrollLeft?: number, viewportWidth?: number): Header
  /** Shaded rectangles for non-working spans (weekends, holidays, exceptions). */
  nonWorking(spans: readonly NonWorkingSpan[], scrollLeft?: number, viewportWidth?: number): ShadeRect[]
}

/**
 * An axis over [start, end] (inclusive dates) at `pxPerDay`. The Gantt and the loading views build
 * theirs from `snapshot.calendar.start` / `.end` (whole weeks around the plan).
 */
export function createTimeAxis(start: string, end: string, pxPerDay: number): TimeAxis {
  const startDay = toDay(start)
  const endDay = Math.max(startDay, toDay(end))
  const px = clampPx(pxPerDay)
  const dayCount = endDay - startDay + 1
  const scale = scaleForPx(px)

  const dayToX = (day: number): number => (day - startDay) * px
  const axis: TimeAxis = {
    startDay,
    endDay,
    dayCount,
    pxPerDay: px,
    scale,
    width: dayCount * px,
    dayToX,
    dateToX: (iso) => dayToX(toDay(iso)),
    xToDay: (x) => startDay + x / px,
    xToDate: (x) => fromDay(Math.floor(startDay + x / px)),
    spanX(s, f) {
      const x0 = dayToX(toDay(s))
      const x1 = dayToX(toDay(f) + 1)
      return { x: x0, width: Math.max(0, x1 - x0) }
    },
    milestoneX: (date) => dayToX(toDay(date)) + px / 2,
    visibleRange(scrollLeft, viewportWidth) {
      const first = Math.min(endDay, Math.max(startDay, Math.floor(startDay + scrollLeft / px)))
      const last = Math.min(endDay, Math.floor(startDay + (scrollLeft + viewportWidth) / px))
      return { firstDay: first, lastDay: Math.max(first, last) }
    },
    header(scrollLeft = 0, viewportWidth = Number.POSITIVE_INFINITY) {
      const range = axis.visibleRange(scrollLeft, Number.isFinite(viewportWidth) ? viewportWidth : axis.width)
      const rows = ROWS[scale]
      return {
        top: buildCells(axis, rows.top, scale, range, true),
        bottom: buildCells(axis, rows.bottom, scale, range, false),
      }
    },
    nonWorking(spans, scrollLeft = 0, viewportWidth = Number.POSITIVE_INFINITY) {
      const left = scrollLeft
      const right = scrollLeft + viewportWidth
      const out: ShadeRect[] = []
      for (const span of spans) {
        const s = Math.max(startDay, toDay(span.start))
        const e = Math.min(endDay, toDay(span.end))
        if (e < s) continue
        const x = dayToX(s)
        const width = (e - s + 1) * px
        if (x + width < left || x > right) continue
        const rect: ShadeRect = { x, width, kind: span.kind }
        if (span.name !== undefined) rect.name = span.name
        out.push(rect)
      }
      return out
    },
  }
  return axis
}

function cellText(unit: Unit, scale: Scale, start: number, axis: TimeAxis, clippedStart: number): { label: string; sub?: string; title: string } {
  const { y, m, d } = ymd(start)
  switch (unit) {
    case 'day': {
      const wd = weekday(start)
      return { label: String(d), sub: WEEKDAY_INITIAL[wd]!, title: fromDay(start) }
    }
    case 'week':
      return { label: String(d), title: `Week of ${fromDay(start)}` }
    case 'month': {
      if (scale === 'month') return { label: MONTH_SHORT[m - 1]!, title: `${MONTH_NAMES[m - 1]} ${y}` }
      // Month as the top row (Day / Week scales): the year on the first cell and each January.
      const withYear = clippedStart === axis.startDay || m === 1
      const name = MONTH_NAMES[m - 1]!
      return { label: withYear ? `${name} ${y}` : name, title: `${name} ${y}` }
    }
    case 'quarter': {
      const q = Math.floor((m - 1) / 3) + 1
      return { label: `Q${q}`, title: `Q${q} ${y}` }
    }
    case 'year':
      return { label: String(y), title: String(y) }
  }
}

function buildCells(axis: TimeAxis, unit: Unit, scale: Scale, range: VisibleRange, isTop: boolean): HeaderCell[] {
  const cells: HeaderCell[] = []
  let start = unitStart(unit, range.firstDay)
  const lastExclusive = axis.endDay + 1
  while (start <= range.lastDay) {
    const end = unitEnd(unit, start)
    const clippedStart = Math.max(start, axis.startDay)
    const clippedEnd = Math.min(end, lastExclusive)
    const x = axis.dayToX(clippedStart)
    const width = (clippedEnd - clippedStart) * axis.pxPerDay
    const text = cellText(unit, scale, start, axis, clippedStart)
    // A label that would not fit is left out rather than clipped or overlapped; the last cell of the
    // top row may spill into the empty space after the axis.
    const mayOverflow = isTop && clippedEnd === lastExclusive
    const fits = width >= labelWidth(text.label) || mayOverflow
    const cell: HeaderCell = {
      label: fits ? text.label : '',
      title: text.title,
      startDay: clippedStart,
      endDay: clippedEnd,
      x,
      width,
    }
    if (text.sub !== undefined && width >= 16) cell.sub = text.sub
    cells.push(cell)
    start = end
  }
  return cells
}
