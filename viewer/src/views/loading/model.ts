// Pure maths of the two loading views: period buckets that follow the zoom, period summaries of a
// person's daily loading (average, peak and assigned work stay three separate figures), the team
// curve in FTE or % of team, and peak detection. No Vue, no DOM.
//
// The snapshot carries daily series only (contract README): a value per calendar date from
// calendar.start to calendar.end, null on a non-working date. Everything coarser is derived here, so
// the Day / Week / Month / Quarter buckets always match what the shared zoom shows.
import { toDay, weekday, ymd, type Scale } from '@/components/time/timeAxis'

/** A daily series as numbers (null = no capacity that day). */
export type Series = ReadonlyArray<number | null>

export function toNumbers(series: ReadonlyArray<string | null> | undefined): Array<number | null> {
  return (series ?? []).map((v) => (v === null || v === undefined ? null : Number(v)))
}

// --- buckets ---------------------------------------------------------------------------------

export interface Bucket {
  /** First day of the bucket on the axis (clipped to the axis). */
  startDay: number
  /** Last day of the bucket on the axis, inclusive (clipped). */
  endDay: number
  /** The bucket as a calendar unit starts here (not clipped); labels are built from it. */
  unitStartDay: number
}

const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const monthStart = (y: number, m: number): number => Math.round(Date.UTC(y, m - 1, 1) / 86_400_000)

function unitStart(scale: Scale, day: number): number {
  const { y, m } = ymd(day)
  switch (scale) {
    case 'day':
      return day
    case 'week':
      return day - weekday(day)
    case 'month':
      return monthStart(y, m)
    case 'quarter':
      return monthStart(y, Math.floor((m - 1) / 3) * 3 + 1)
  }
}

function unitEnd(scale: Scale, start: number): number {
  const { y, m } = ymd(start)
  switch (scale) {
    case 'day':
      return start + 1
    case 'week':
      return start + 7
    case 'month':
      return m === 12 ? monthStart(y + 1, 1) : monthStart(y, m + 1)
    case 'quarter':
      return m >= 10 ? monthStart(y + 1, 1) : monthStart(y, m + 3)
  }
}

/** The buckets of the whole axis at a scale: a day, a Monday-based week, a month or a quarter each. */
export function makeBuckets(axisStartDay: number, axisEndDay: number, scale: Scale): Bucket[] {
  const out: Bucket[] = []
  let start = unitStart(scale, axisStartDay)
  while (start <= axisEndDay) {
    const end = unitEnd(scale, start)
    out.push({ startDay: Math.max(start, axisStartDay), endDay: Math.min(end - 1, axisEndDay), unitStartDay: start })
    start = end
  }
  return out
}

/** Buckets that intersect [firstDay, lastDay] (for drawing only what is on screen). */
export function visibleBuckets<T extends Bucket>(buckets: readonly T[], firstDay: number, lastDay: number): T[] {
  return buckets.filter((b) => b.endDay >= firstDay && b.startDay <= lastDay)
}

/** "12 May 2027" style date. */
export function formatDate(day: number): string {
  const { y, m, d } = ymd(day)
  return `${d} ${MONTH_SHORT[m - 1]} ${y}`
}

/** "Wed 12 May" (weekday, day, month), as in the wireframes' date lists. */
export function formatWeekdayDate(day: number, withMonth = true): string {
  const { m, d } = ymd(day)
  return `${WEEKDAY_SHORT[weekday(day)]} ${d}${withMonth ? ` ${MONTH_SHORT[m - 1]}` : ''}`
}

/** "Mon 10 – Thu 13 May", "Fri 28 May – Tue 1 Jun" or, across years, with the years. */
export function formatDateRange(startIso: string, finishIso: string): string {
  const s = toDay(startIso)
  const f = toDay(finishIso)
  const a = ymd(s)
  const b = ymd(f)
  if (s === f) return formatWeekdayDate(s)
  if (a.y !== b.y) return `${formatWeekdayDate(s)} ${a.y} – ${formatWeekdayDate(f)} ${b.y}`
  if (a.m === b.m) return `${formatWeekdayDate(s, false)} – ${formatWeekdayDate(f)}`
  return `${formatWeekdayDate(s)} – ${formatWeekdayDate(f)}`
}

/** A name for a bucket: "Wed 12 May 2027", "Week of 10 May 2027", "May 2027", "Q2 2027". */
export function bucketLabel(bucket: Bucket, scale: Scale): string {
  const { y, m } = ymd(bucket.unitStartDay)
  switch (scale) {
    case 'day':
      return `${formatWeekdayDate(bucket.unitStartDay)} ${y}`
    case 'week':
      return `Week of ${formatDate(bucket.unitStartDay)}`
    case 'month':
      return `${MONTH_SHORT[m - 1]} ${y}`
    case 'quarter':
      return `Q${Math.floor((m - 1) / 3) + 1} ${y}`
  }
}

// --- loading per person ----------------------------------------------------------------------

export interface PeriodSummary {
  /** Mean loading over the working days of the period, in % of the person (or role); null without working days. */
  average: number | null
  /** Highest loading of any working day (or instant) in the period; null without working days. */
  peak: number | null
  /** Assigned work in person-days: sum of the daily loading / 100 (times the head count of a role). */
  assigned: number
  workingDays: number
}

/**
 * Summary of days [fromDay, toDay] (inclusive, absolute day numbers) of a person's daily series.
 * `avg` and `peak` start on `axisStartDay`; a missing `peak` series means peak = avg.
 */
export function summarizePeriod(
  avg: Series,
  peak: Series | undefined,
  count: number,
  axisStartDay: number,
  from: number,
  to: number,
): PeriodSummary {
  let sum = 0
  let days = 0
  let top: number | null = null
  const i0 = Math.max(0, from - axisStartDay)
  const i1 = Math.min(avg.length - 1, to - axisStartDay)
  for (let i = i0; i <= i1; i++) {
    const a = avg[i]
    if (a === null || a === undefined) continue
    days++
    sum += a
    const p = peak?.[i] ?? a
    if (top === null || p > top) top = p
    if (top !== null && a > top) top = a
  }
  return {
    average: days === 0 ? null : sum / days,
    peak: top,
    assigned: (sum / 100) * count,
    workingDays: days,
  }
}

export interface PersonBucket extends Bucket, PeriodSummary {
  overloaded: boolean
}

export function personBuckets(
  avg: Series,
  peak: Series | undefined,
  count: number,
  axisStartDay: number,
  axisEndDay: number,
  scale: Scale,
): PersonBucket[] {
  return makeBuckets(axisStartDay, axisEndDay, scale).map((b) => {
    const s = summarizePeriod(avg, peak, count, axisStartDay, b.startDay, b.endDay)
    return { ...b, ...s, overloaded: s.peak !== null && s.peak > 100 }
  })
}

/** Highest value of a person's series over the whole axis (stable chart scale while scrolling). */
export function seriesMax(avg: Series, peak?: Series): number {
  let m = 0
  for (let i = 0; i < avg.length; i++) m = Math.max(m, avg[i] ?? 0, peak?.[i] ?? 0)
  return m
}

/** Upper end of the loading chart: at least 150% so the 100% line has room, in steps of 50. */
export function loadingChartMax(maxPercent: number): number {
  return Math.max(150, Math.ceil((maxPercent * 1.1) / 50) * 50)
}

/** Percent figure for display: whole percent. */
export function formatPercent(value: number | null): string {
  return value === null ? '—' : `${Math.round(value)}%`
}

/** Person-days with up to two decimals, trailing zeros dropped: 9.4, 3.3, 12. */
export function formatPersonDays(value: number): string {
  return String(Math.round(value * 100) / 100)
}

// --- team loading ----------------------------------------------------------------------------

export type Measure = 'fte' | 'percent'

export interface TeamBucket extends Bucket {
  /** Mean FTE of named people over the working days of the bucket; null when there are none. */
  named: number | null
  /** Mean FTE of unnamed needs over the same days. */
  needs: number | null
  workingDays: number
}

function meanOver(series: Series, axisStartDay: number, from: number, to: number): { mean: number | null; days: number } {
  let sum = 0
  let days = 0
  const i0 = Math.max(0, from - axisStartDay)
  const i1 = Math.min(series.length - 1, to - axisStartDay)
  for (let i = i0; i <= i1; i++) {
    const v = series[i]
    if (v === null || v === undefined) continue
    sum += v
    days++
  }
  return { mean: days === 0 ? null : sum / days, days }
}

/** The team's FTE per bucket: mean over the working days of the bucket, named people and needs apart. */
export function teamBuckets(
  named: Series,
  needs: Series,
  axisStartDay: number,
  axisEndDay: number,
  scale: Scale,
): TeamBucket[] {
  return makeBuckets(axisStartDay, axisEndDay, scale).map((b) => {
    const n = meanOver(named, axisStartDay, b.startDay, b.endDay)
    const d = meanOver(needs, axisStartDay, b.startDay, b.endDay)
    return { ...b, named: n.mean, needs: d.mean, workingDays: Math.max(n.days, d.days) }
  })
}

/** FTE as % of the named team: FTE / team size x 100. Null when the team has no named head count. */
export function toPercentOfTeam(fte: number, teamSize: number): number | null {
  return teamSize > 0 ? (fte / teamSize) * 100 : null
}

export interface TeamBar {
  bucket: TeamBucket
  /** Value of the named part in the chosen measure (0 when excluded or absent). */
  named: number
  /** Value of the needs part in the chosen measure (0 when excluded or absent). */
  needs: number
  total: number
  /** Nothing to draw: no working day, or nothing included. */
  empty: boolean
}

export interface TeamOptions {
  measure: Measure
  teamSize: number
  includeNamed: boolean
  includeNeeds: boolean
}

export function teamBars(buckets: readonly TeamBucket[], options: TeamOptions): TeamBar[] {
  const convert = (fte: number): number => (options.measure === 'percent' ? (toPercentOfTeam(fte, options.teamSize) ?? 0) : fte)
  return buckets.map((bucket) => {
    const named = options.includeNamed && bucket.named !== null ? convert(bucket.named) : 0
    const needs = options.includeNeeds && bucket.needs !== null ? convert(bucket.needs) : 0
    return { bucket, named, needs, total: named + needs, empty: bucket.workingDays === 0 }
  })
}

/** The bar with the highest total (the first one on a tie); null when nothing is drawn. */
export function findPeak(bars: readonly TeamBar[]): TeamBar | null {
  let best: TeamBar | null = null
  for (const bar of bars) {
    if (bar.empty || bar.total <= 0) continue
    if (best === null || bar.total > best.total) best = bar
  }
  return best
}

/** A round upper limit and tick step for an axis that has to hold `max`. */
export function niceScale(max: number): { top: number; step: number } {
  if (!(max > 0)) return { top: 1, step: 1 }
  const rough = max / 6
  const pow = 10 ** Math.floor(Math.log10(rough))
  const f = rough / pow
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow
  return { top: Math.ceil(max / step - 1e-9) * step, step }
}

/** FTE with one decimal, dropping ".0": 27, 4.5. */
export function formatFte(value: number): string {
  return String(Math.round(value * 10) / 10)
}

export function formatMeasure(value: number, measure: Measure): string {
  return measure === 'percent' ? `${Math.round(value)}%` : `${formatFte(value)} FTE`
}

/** Short bucket name for the peak label: "Oct 2027", "week of 10 May 2027", "12 May 2027", "Q4 2027". */
export function peakPeriodLabel(bucket: Bucket, scale: Scale): string {
  const { y, m } = ymd(bucket.unitStartDay)
  switch (scale) {
    case 'day':
      return formatDate(bucket.unitStartDay)
    case 'week':
      return `week of ${formatDate(bucket.unitStartDay)}`
    case 'month':
      return `${MONTH_SHORT[m - 1]} ${y}`
    case 'quarter':
      return `Q${Math.floor((m - 1) / 3) + 1} ${y}`
  }
}
