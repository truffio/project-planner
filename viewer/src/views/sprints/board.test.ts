import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import type { Sprint } from '@/contract/snapshot'
import { backlogRows, fmtDays, fmtLongDate, fmtRange, lengthText, loadView, trackKey } from './board'

const snap = example('sprints')
const series = snap.sprints.series[0]!
const sprint = (label: string): Sprint => series.sprints.find((s) => s.label === label)!

describe('formatting', () => {
  it('drops trailing zeros of decimal strings', () => {
    expect(fmtDays('24.0')).toBe('24')
    expect(fmtDays('26.50')).toBe('26.5')
    expect(fmtDays('13')).toBe('13')
    expect(fmtDays('100')).toBe('100')
    expect(fmtDays(null)).toBe('')
  })
  it('words sprint lengths, dates and ranges', () => {
    expect(lengthText({ value: '2', unit: 'w' })).toBe('2 weeks')
    expect(lengthText({ value: '1', unit: 'w' })).toBe('1 week')
    expect(lengthText({ value: '10', unit: 'd' })).toBe('10 working days')
    expect(fmtLongDate('2027-06-25T17:00')).toBe('Fri 25 Jun 2027')
    expect(fmtRange('2027-03-22T09:00', '2027-04-02T17:00', 2027)).toBe('22 Mar–2 Apr')
    expect(fmtRange('2027-04-05T09:00', '2027-04-16T17:00', 2027)).toBe('5–16 Apr')
    expect(fmtRange('2027-12-27T09:00', '2028-01-07T17:00', 2027)).toBe('27 Dec 2027–7 Jan 2028')
    expect(fmtRange('2028-01-10T09:00', '2028-01-21T17:00', 2027)).toBe('10–21 Jan 2028')
  })
  it('names a track by the letters of its sprint labels', () => {
    expect(series.tracks.map((t) => trackKey(t, series.sprints))).toEqual(['A', 'B'])
  })
})

describe('load states (B11: 22, 24 and 26.5 pd against 24 pd)', () => {
  it('room for 2 pd', () => {
    const v = loadView(sprint('A1'))
    expect(v.state).toBe('room')
    expect(v.text).toContain('22 / 24 pd')
    expect(v.text).toContain('room for 2 pd')
    expect(v.fraction).toBeCloseTo(22 / 24)
  })
  it('full', () => {
    const v = loadView(sprint('A2'))
    expect(v.state).toBe('full')
    expect(v.text).toContain('24 / 24 pd')
    expect(v.text).toContain('full')
    expect(v.fraction).toBe(1)
  })
  it('over capacity', () => {
    const v = loadView(sprint('A3'))
    expect(v.state).toBe('over')
    expect(v.text).toContain('26.5 / 24 pd')
    expect(v.text).toContain('over capacity')
    expect(v.fraction).toBe(1)
  })
  it('no capacity', () => {
    const v = loadView({ ...sprint('A1'), capacity: null, room: null, state: 'no_capacity' })
    expect(v.state).toBe('no_capacity')
    expect(v.text).toContain('no capacity')
  })
})

describe('backlog rows', () => {
  const rows = backlogRows(snap.sprints.backlog, series, true)
  const ids = rows.map((r) => r.item.id)

  it('leaves out explicitly placed leaves, keeps forecast and unplaced ones', () => {
    expect(ids).not.toContain('F-11') // explicit in A1
    expect(ids).toContain('SF-311') // forecast
    expect(ids).toContain('SF-313') // no estimate
  })
  it('groups under their epic and feature, in backlog order', () => {
    const epic = ids.indexOf('E-03')
    expect(epic).toBeGreaterThanOrEqual(0)
    expect(ids.indexOf('F-31')).toBeGreaterThan(epic)
    expect(ids.indexOf('SF-311')).toBeGreaterThan(ids.indexOf('F-31'))
    expect(ids.indexOf('F-32')).toBeGreaterThan(ids.indexOf('SF-313'))
    expect(ids.indexOf('E-04')).toBeGreaterThan(ids.indexOf('F-32'))
  })
  it('flags an unestimated leaf and shows no figure for it', () => {
    const row = rows.find((r) => r.item.id === 'SF-313')!
    expect(row.unestimated).toBe(true)
    expect(row.days).toBeNull()
    expect(rows.filter((r) => r.unestimated)).toHaveLength(series.unestimated)
  })
  it('marks forecast items with their forecast sprint', () => {
    expect(rows.find((r) => r.item.id === 'SF-311')!.forecastSprint).toBe('A5')
    expect(rows.find((r) => r.item.id === 'SF-313')!.forecastSprint).toBeNull()
  })
  it('adds up to the unplaced total of the series (no calculation of its own)', () => {
    const leafSum = rows
      .filter((r) => !r.hasChildren && r.days !== null)
      .reduce((sum, r) => sum + Number(r.days), 0)
    expect(leafSum).toBe(Number(series.unplaced_days))
  })
  it('hides the children of a collapsed epic', () => {
    const collapsed = backlogRows(snap.sprints.backlog, series, true, new Set(['E-03']))
    const shown = collapsed.map((r) => r.item.id)
    expect(shown).toContain('E-03')
    expect(shown).not.toContain('F-31')
    expect(shown).not.toContain('SF-311')
    expect(shown).toContain('E-04')
  })
})
