import { describe, expect, it } from 'vitest'
import { toDay } from '@/components/time/timeAxis'
import {
  findPeak,
  formatDateRange,
  loadingChartMax,
  makeBuckets,
  niceScale,
  personBuckets,
  summarizePeriod,
  teamBars,
  teamBuckets,
  toNumbers,
  toPercentOfTeam,
  type TeamOptions,
} from './model'

// The renovation example's axis: Mon 1 Mar 2027 .. Sun 23 May 2027 (84 days).
const START = toDay('2027-03-01')
const END = toDay('2027-05-23')

const WEEK = (v: number): Array<number | null> => [v, v, v, v, v, null, null]

describe('buckets follow the zoom level', () => {
  it('makes a bucket per day, Monday-based week, month and quarter, clipped to the axis', () => {
    expect(makeBuckets(START, END, 'day')).toHaveLength(84)
    const week = makeBuckets(START, END, 'week')
    expect(week).toHaveLength(12)
    expect(week[0]).toMatchObject({ startDay: START, endDay: START + 6 })
    const month = makeBuckets(START, END, 'month')
    expect(month.map((b) => [b.startDay, b.endDay])).toEqual([
      [toDay('2027-03-01'), toDay('2027-03-31')],
      [toDay('2027-04-01'), toDay('2027-04-30')],
      [toDay('2027-05-01'), toDay('2027-05-23')],
    ])
    const quarter = makeBuckets(START, END, 'quarter')
    expect(quarter.map((b) => [b.startDay, b.endDay])).toEqual([
      [toDay('2027-03-01'), toDay('2027-03-31')],
      [toDay('2027-04-01'), toDay('2027-05-23')],
    ])
  })

  it('starts a week bucket on the Monday before an axis that starts mid-week, without leaving the axis', () => {
    const b = makeBuckets(toDay('2027-03-03'), toDay('2027-03-20'), 'week')
    expect(b[0]).toMatchObject({ startDay: toDay('2027-03-03'), endDay: toDay('2027-03-07'), unitStartDay: toDay('2027-03-01') })
    expect(b.at(-1)!.endDay).toBe(toDay('2027-03-20'))
  })

  it('covers every day exactly once at every level', () => {
    for (const scale of ['day', 'week', 'month', 'quarter'] as const) {
      const b = makeBuckets(START, END, scale)
      expect(b[0]!.startDay).toBe(START)
      expect(b.at(-1)!.endDay).toBe(END)
      b.slice(1).forEach((x, i) => expect(x.startDay).toBe(b[i]!.endDay + 1))
    }
  })
})

describe('period summaries keep average, peak and assigned work apart', () => {
  // One 130% day and four 50% days (test objective 81).
  const week = [130, 50, 50, 50, 50, null, null]

  it('computes 66% average, 130% peak and 3.3 person-days for the week', () => {
    const s = summarizePeriod(week, undefined, 1, START, START, START + 6)
    expect(s.average).toBeCloseTo(66)
    expect(s.peak).toBe(130)
    expect(s.assigned).toBeCloseTo(3.3)
    expect(s.workingDays).toBe(5)
  })

  it('does not count non-working days as capacity or as zero loading', () => {
    const s = summarizePeriod([50, null, null, 50], undefined, 1, START, START, START + 3)
    expect(s.average).toBe(50)
    expect(s.workingDays).toBe(2)
  })

  it('takes the peak from the peak series when there is one (sub-day work), never from the average', () => {
    const s = summarizePeriod([50, 50], [50, 120], 1, START, START, START + 1)
    expect(s.average).toBe(50)
    expect(s.peak).toBe(120)
  })

  it('scales assigned work by the head count of a role but not the percentage', () => {
    const s = summarizePeriod(week, undefined, 2, START, START, START + 6)
    expect(s.average).toBeCloseTo(66)
    expect(s.assigned).toBeCloseTo(6.6)
  })

  it('has no average or peak for a period without working days', () => {
    const s = summarizePeriod([null, null], undefined, 1, START, START, START + 1)
    expect(s).toMatchObject({ average: null, peak: null, assigned: 0, workingDays: 0 })
  })

  it('aggregates per zoom level and flags a bucket whose peak is above 100%', () => {
    // Weeks: 130/50x4, then 80 x5, then 0 x5.
    const avg = [...week, ...WEEK(80), ...WEEK(0)]
    const day = personBuckets(avg, undefined, 1, START, START + avg.length - 1, 'day')
    expect(day[0]).toMatchObject({ average: 130, peak: 130, overloaded: true })
    expect(day[5]).toMatchObject({ average: null, peak: null, assigned: 0 })

    const wk = personBuckets(avg, undefined, 1, START, START + avg.length - 1, 'week')
    expect(wk).toHaveLength(3)
    expect(wk[0]!.average).toBeCloseTo(66)
    expect(wk[0]).toMatchObject({ peak: 130, overloaded: true })
    expect(wk[0]!.assigned).toBeCloseTo(3.3)
    expect(wk[1]).toMatchObject({ average: 80, peak: 80, overloaded: false })
    expect(wk[1]!.assigned).toBeCloseTo(4)

    // One bucket over the whole series: the 130% day is not averaged away.
    const all = personBuckets(avg, undefined, 1, START, START + 20, 'quarter')
    expect(all).toHaveLength(1)
    expect(all[0]!.peak).toBe(130)
    expect(all[0]!.average).toBeCloseTo((330 + 400 + 0) / 15)
    expect(all[0]!.assigned).toBeCloseTo(7.3)
  })

  it('leaves room above the tallest value in the chart scale', () => {
    expect(loadingChartMax(100)).toBe(150)
    expect(loadingChartMax(130)).toBe(150)
    expect(loadingChartMax(160)).toBe(200)
    expect(loadingChartMax(300)).toBe(350)
  })
})

describe('team loading', () => {
  const opts = (patch: Partial<TeamOptions> = {}): TeamOptions => ({
    measure: 'fte',
    teamSize: 4,
    includeNamed: true,
    includeNeeds: true,
    ...patch,
  })

  it('converts FTE to a percentage of the team', () => {
    expect(toPercentOfTeam(1, 4)).toBe(25)
    expect(toPercentOfTeam(3, 4)).toBe(75)
    expect(toPercentOfTeam(5, 4)).toBe(125)
    expect(toPercentOfTeam(1, 0)).toBeNull()
  })

  it('takes the mean over the working days of each bucket, per part', () => {
    // Week 1: named 2, needs 0; week 2: named 1, needs 1; week 3: nothing.
    const named = [...WEEK(2), ...WEEK(1), ...WEEK(0)]
    const needs = [...WEEK(0), ...WEEK(1), ...WEEK(0)]
    const end = START + named.length - 1
    const wk = teamBuckets(named, needs, START, end, 'week')
    expect(wk.map((b) => [b.named, b.needs])).toEqual([
      [2, 0],
      [1, 1],
      [0, 0],
    ])
    // A month bucket over the first two weeks: (5 x 2 + 5 x 1) / 10 working days.
    const month = teamBuckets(named.slice(0, 14), needs.slice(0, 14), START, START + 13, 'month')
    expect(month).toHaveLength(1)
    expect(month[0]).toMatchObject({ named: 1.5, needs: 0.5 })
    // Day level: weekends have no value.
    const day = teamBuckets(named, needs, START, end, 'day')
    expect(day[5]).toMatchObject({ named: null, needs: null, workingDays: 0 })
  })

  it('keeps the needs part separate and removes exactly that part when excluded', () => {
    const named = [...WEEK(2), ...WEEK(1)]
    const needs = [...WEEK(0), ...WEEK(1.5)]
    const buckets = teamBuckets(named, needs, START, START + 13, 'week')
    const withNeeds = teamBars(buckets, opts())
    const without = teamBars(buckets, opts({ includeNeeds: false }))
    expect(withNeeds.map((b) => [b.named, b.needs, b.total])).toEqual([
      [2, 0, 2],
      [1, 1.5, 2.5],
    ])
    expect(without.map((b) => [b.named, b.needs, b.total])).toEqual([
      [2, 0, 2],
      [1, 0, 1],
    ])
    expect(withNeeds[1]!.total - without[1]!.total).toBe(withNeeds[1]!.needs)
  })

  it('rescales the same bars to % of team', () => {
    const buckets = teamBuckets(WEEK(2), WEEK(1), START, START + 6, 'week')
    const [bar] = teamBars(buckets, opts({ measure: 'percent' }))
    expect(bar).toMatchObject({ named: 50, needs: 25, total: 75 })
  })

  it('finds the peak bar, the first on a tie, and none when nothing is drawn', () => {
    const named = [...WEEK(1), ...WEEK(3), ...WEEK(3), ...WEEK(2)]
    const buckets = teamBuckets(named, named.map(() => null), START, START + 27, 'week')
    const peak = findPeak(teamBars(buckets, opts()))
    expect(peak?.total).toBe(3)
    expect(peak?.bucket.startDay).toBe(START + 7)
    expect(findPeak(teamBars(buckets, opts({ includeNamed: false })))).toBeNull()
  })

  it('moves the peak to another period when needs are excluded', () => {
    const named = [...WEEK(3), ...WEEK(1)]
    const needs = [...WEEK(0), ...WEEK(4)]
    const buckets = teamBuckets(named, needs, START, START + 13, 'week')
    expect(findPeak(teamBars(buckets, opts()))?.bucket.startDay).toBe(START + 7)
    expect(findPeak(teamBars(buckets, opts({ includeNeeds: false })))?.bucket.startDay).toBe(START)
  })

  it('picks a round axis for the bars', () => {
    expect(niceScale(27)).toEqual({ top: 30, step: 5 })
    expect(niceScale(5)).toEqual({ top: 5, step: 1 })
    expect(niceScale(2.5)).toEqual({ top: 2.5, step: 0.5 })
    expect(niceScale(0).top).toBeGreaterThan(0)
  })
})

describe('formatting', () => {
  it('reads decimal strings', () => {
    expect(toNumbers(['1', null, '0.5'])).toEqual([1, null, 0.5])
  })

  it('writes date ranges as the wireframes do', () => {
    expect(formatDateRange('2027-05-12T09:00', '2027-05-13T17:00')).toBe('Wed 12 – Thu 13 May')
    expect(formatDateRange('2027-05-31T09:00', '2027-06-02T17:00')).toBe('Mon 31 May – Wed 2 Jun')
    expect(formatDateRange('2027-05-12T09:00', '2027-05-12T17:00')).toBe('Wed 12 May')
  })
})
