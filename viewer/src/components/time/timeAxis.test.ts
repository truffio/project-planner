import { describe, expect, it } from 'vitest'
import {
  anchoredScroll,
  clampPx,
  createTimeAxis,
  fitPx,
  fromDay,
  labelWidth,
  MAX_PX_PER_DAY,
  MIN_PX_PER_DAY,
  PRESET_PX,
  pxToSlider,
  SCALES,
  scaleForPx,
  sliderToPx,
  stepPx,
  toDay,
  weekday,
  wheelFactor,
} from './timeAxis'

describe('calendar helpers', () => {
  it('round-trips dates and reads datetimes as dates', () => {
    for (const d of ['2027-03-01', '2028-02-29', '2027-12-31', '1970-01-01']) expect(fromDay(toDay(d))).toBe(d)
    expect(toDay('2027-03-05T17:00')).toBe(toDay('2027-03-05'))
    expect(toDay('2027-03-02') - toDay('2027-03-01')).toBe(1)
  })
  it('knows weekdays (Monday = 0)', () => {
    expect(weekday(toDay('2027-03-01'))).toBe(0) // Mon 1 Mar 2027
    expect(weekday(toDay('2027-03-06'))).toBe(5)
    expect(weekday(toDay('1970-01-01'))).toBe(3) // Thursday
  })
})

describe('scales and zoom steps', () => {
  it('maps every preset to its own scale', () => {
    for (const s of SCALES) expect(scaleForPx(PRESET_PX[s])).toBe(s)
  })
  it('switches scale between the presets', () => {
    expect(scaleForPx(40)).toBe('day')
    expect(scaleForPx(5)).toBe('week')
    expect(scaleForPx(2)).toBe('month')
    expect(scaleForPx(0.5)).toBe('quarter')
    expect(scaleForPx(MIN_PX_PER_DAY)).toBe('quarter')
    expect(scaleForPx(1e9)).toBe('day')
  })
  it('steps finer and coarser through the presets', () => {
    expect(stepPx(PRESET_PX.week, 1)).toBe(PRESET_PX.day)
    expect(stepPx(PRESET_PX.week, -1)).toBe(PRESET_PX.month)
    expect(stepPx(PRESET_PX.month, -1)).toBe(PRESET_PX.quarter)
    expect(stepPx(PRESET_PX.day, -1)).toBe(PRESET_PX.week)
  })
  it('steps from an in-between value to the next preset in that direction', () => {
    expect(stepPx(5, 1)).toBe(PRESET_PX.week)
    expect(stepPx(5, -1)).toBe(PRESET_PX.month)
    expect(stepPx(1.2, -1)).toBe(PRESET_PX.quarter)
    expect(stepPx(1.2, 1)).toBe(PRESET_PX.month)
  })
  it('stays put at the ends', () => {
    expect(stepPx(MAX_PX_PER_DAY, 1)).toBe(MAX_PX_PER_DAY)
    expect(stepPx(MIN_PX_PER_DAY, -1)).toBe(MIN_PX_PER_DAY)
    expect(stepPx(PRESET_PX.day, 1)).toBe(MAX_PX_PER_DAY)
    expect(stepPx(PRESET_PX.quarter, -1)).toBe(MIN_PX_PER_DAY)
  })
  it('clamps garbage', () => {
    expect(clampPx(0)).toBe(MIN_PX_PER_DAY)
    expect(clampPx(1e6)).toBe(MAX_PX_PER_DAY)
    expect(clampPx(Number.NaN)).toBe(PRESET_PX.week)
  })
})

describe('slider mapping', () => {
  it('is monotonic and round-trips', () => {
    let last = -1
    for (const px of [0.4, 0.8, 2.4, 9, 36, 72]) {
      const t = pxToSlider(px)
      expect(t).toBeGreaterThan(last)
      last = t
      expect(sliderToPx(t)).toBeCloseTo(px, 6)
    }
    expect(pxToSlider(MIN_PX_PER_DAY)).toBeCloseTo(0)
    expect(pxToSlider(MAX_PX_PER_DAY)).toBeCloseTo(1)
  })
  it('walks through all four scales from coarse to fine', () => {
    const seen: string[] = []
    for (let i = 0; i <= 100; i++) {
      const s = scaleForPx(sliderToPx(i / 100))
      if (seen[seen.length - 1] !== s) seen.push(s)
    }
    expect(seen).toEqual(['quarter', 'month', 'week', 'day'])
  })
})

describe('fit and anchoring', () => {
  it('fits the whole range across the width', () => {
    const px = fitPx(84, 840)
    expect(px).toBeCloseTo(10)
    expect(84 * px).toBeCloseTo(840)
  })
  it('never goes beyond the limits and survives empty input', () => {
    expect(fitPx(100000, 500)).toBe(MIN_PX_PER_DAY)
    expect(fitPx(1, 5000)).toBe(MAX_PX_PER_DAY)
    expect(fitPx(0, 500)).toBe(PRESET_PX.week)
  })
  it('keeps the date under the anchor in place', () => {
    const axisBefore = createTimeAxis('2027-03-01', '2027-08-29', 9)
    const scroll = 120
    const anchor = 300
    const dayUnder = axisBefore.xToDay(scroll + anchor)
    const newScroll = anchoredScroll(scroll, anchor, 9, 36)
    const axisAfter = createTimeAxis('2027-03-01', '2027-08-29', 36)
    expect(axisAfter.xToDay(newScroll + anchor)).toBeCloseTo(dayUnder, 6)
  })
  it('never scrolls to a negative position', () => {
    expect(anchoredScroll(0, 0, 9, 0.4)).toBe(0)
    expect(anchoredScroll(10, 500, 36, 0.4)).toBe(0)
  })
  it('turns wheel movement into a symmetric factor', () => {
    expect(wheelFactor(-100)).toBeGreaterThan(1)
    expect(wheelFactor(100)).toBeLessThan(1)
    expect(wheelFactor(-100) * wheelFactor(100)).toBeCloseTo(1, 10)
    expect(wheelFactor(0)).toBe(1)
  })
})

describe('TimeAxis date <-> x', () => {
  const start = '2027-03-01'
  const end = '2027-05-23'
  for (const scale of SCALES) {
    it(`converts at the ${scale} scale`, () => {
      const px = PRESET_PX[scale]
      const axis = createTimeAxis(start, end, px)
      expect(axis.scale).toBe(scale)
      expect(axis.dayCount).toBe(84)
      expect(axis.width).toBeCloseTo(84 * px)
      expect(axis.dateToX(start)).toBe(0)
      expect(axis.dateToX('2027-03-08')).toBeCloseTo(7 * px)
      for (const d of ['2027-03-01', '2027-03-19', '2027-04-30', '2027-05-23']) {
        expect(axis.xToDate(axis.dateToX(d) + px / 2)).toBe(d)
        expect(axis.xToDate(axis.dateToX(d))).toBe(d)
      }
    })
  }
  it('draws a task from the start of its first day to the end of its last day', () => {
    const axis = createTimeAxis(start, end, 10)
    expect(axis.spanX('2027-03-01', '2027-03-05T17:00')).toEqual({ x: 0, width: 50 })
    expect(axis.spanX('2027-03-08', '2027-03-08')).toEqual({ x: 70, width: 10 })
  })
  it('puts a milestone in the middle of its day', () => {
    const axis = createTimeAxis(start, end, 10)
    expect(axis.milestoneX('2027-03-19')).toBe(18 * 10 + 5)
  })
  it('reports the visible days', () => {
    const axis = createTimeAxis(start, end, 10)
    expect(axis.visibleRange(0, 100)).toEqual({ firstDay: toDay(start), lastDay: toDay(start) + 10 })
    expect(axis.visibleRange(1e6, 100).firstDay).toBe(axis.endDay)
  })
})

describe('header labels', () => {
  it('names months and Mondays at the Week scale, like the wireframe', () => {
    const axis = createTimeAxis('2027-03-01', '2027-05-23', PRESET_PX.week)
    const { top, bottom } = axis.header()
    expect(top.map((c) => c.label)).toEqual(['March 2027', 'April', 'May'])
    expect(bottom.slice(0, 5).map((c) => c.label)).toEqual(['1', '8', '15', '22', '29'])
    expect(bottom).toHaveLength(12)
  })
  it('names days with weekday initials at the Day scale', () => {
    const axis = createTimeAxis('2027-03-01', '2027-03-14', PRESET_PX.day)
    const { bottom } = axis.header()
    expect(bottom).toHaveLength(14)
    expect(bottom[0]).toMatchObject({ label: '1', sub: 'M' })
    expect(bottom[5]).toMatchObject({ label: '6', sub: 'S' })
  })
  it('names years over months at the Month scale and quarters at the Quarter scale', () => {
    const month = createTimeAxis('2027-03-01', '2028-02-29', PRESET_PX.month).header()
    expect(month.top.map((c) => c.label)).toEqual(['2027', '2028'])
    expect(month.bottom.map((c) => c.label)[0]).toBe('Mar')
    expect(month.bottom).toHaveLength(12)
    const quarter = createTimeAxis('2027-01-01', '2028-06-30', PRESET_PX.quarter).header()
    expect(quarter.bottom.map((c) => c.label)).toEqual(['Q1', 'Q2', 'Q3', 'Q4', 'Q1', 'Q2'])
  })
  it('sizes month cells by their real length (leap February)', () => {
    const axis = createTimeAxis('2028-01-01', '2028-03-31', PRESET_PX.month)
    const widths = axis.header().bottom.map((c) => c.width / PRESET_PX.month)
    expect(widths[0]).toBeCloseTo(31)
    expect(widths[1]).toBeCloseTo(29)
    expect(widths[2]).toBeCloseTo(31)
  })
  it('only returns the cells of the visible window', () => {
    const axis = createTimeAxis('2027-01-04', '2027-12-26', 36)
    const all = axis.header()
    const part = axis.header(3000, 500)
    expect(part.bottom.length).toBeLessThan(all.bottom.length)
    expect(part.bottom[0]!.x).toBeLessThanOrEqual(3000)
  })
  it('keeps every date label fully visible at every zoom level', () => {
    for (let px = MIN_PX_PER_DAY; px <= MAX_PX_PER_DAY; px *= 1.07) {
      const axis = createTimeAxis('2027-03-01', '2028-08-27', px)
      const { top, bottom } = axis.header()
      for (const row of [top, bottom]) {
        let right = -Infinity
        for (const cell of row) {
          expect(cell.x).toBeGreaterThanOrEqual(right - 1e-6) // cells do not overlap
          right = cell.x + cell.width
          if (cell.label && cell !== row[row.length - 1]) expect(cell.width + 1e-6).toBeGreaterThanOrEqual(labelWidth(cell.label))
        }
      }
      // the lower row (the dates) is labelled everywhere except possibly the clipped end cells
      expect(bottom.slice(1, -1).every((c) => c.label !== '')).toBe(true)
    }
  })
})

describe('non-working shading', () => {
  const spans = [
    { start: '2027-03-06', end: '2027-03-07', kind: 'weekend' as const },
    { start: '2027-03-26', end: '2027-03-26', kind: 'holiday' as const, name: 'Good Friday' },
    { start: '2027-05-22', end: '2027-05-30', kind: 'weekend' as const },
    { start: '2026-01-01', end: '2026-01-02', kind: 'holiday' as const },
  ]
  it('makes a rectangle per span, clipped to the axis', () => {
    const axis = createTimeAxis('2027-03-01', '2027-05-23', 10)
    const rects = axis.nonWorking(spans)
    expect(rects).toHaveLength(3)
    expect(rects[0]).toEqual({ x: 50, width: 20, kind: 'weekend' })
    expect(rects[1]).toEqual({ x: 250, width: 10, kind: 'holiday', name: 'Good Friday' })
    expect(rects[2]!.x + rects[2]!.width).toBeCloseTo(axis.width)
  })
  it('skips what is outside the visible window', () => {
    const axis = createTimeAxis('2027-03-01', '2027-05-23', 10)
    expect(axis.nonWorking(spans, 200, 100).map((r) => r.kind)).toEqual(['holiday'])
  })
})
