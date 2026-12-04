import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { createTimeAxis, PRESET_PX } from '@/components/time/timeAxis'
import type { Snapshot } from '@/contract/snapshot'
import { buildModel, flattenRows } from '../model'
import { scaledSnapshot } from '../testing'
import { GEOMETRY, hitTest, layoutGantt, ROW_HEIGHT, routeDependency, WEEKEND_SHADING_MIN_PX, type GanttFrame } from './layout'

function frameFor(snap: Snapshot, px: number, patch: Partial<GanttFrame> = {}, collapsed: string[] = []): GanttFrame {
  const model = buildModel(snap)
  const visible = flattenRows(model.rows, model.hasChildren, new Set(collapsed))
  const axis = createTimeAxis(model.axisStart, model.axisEnd, px)
  return {
    model,
    visible,
    axis,
    firstRow: 0,
    lastRow: visible.count,
    left: 0,
    width: axis.width,
    showDependencies: true,
    nonWorking: snap.calendar.non_working,
    ...patch,
  }
}

const reno = example('renovation')
const byId = (items: ReturnType<typeof layoutGantt>, kind: string, id: string) => items.find((i) => i.kind === kind && i.id === id)

describe('bar geometry from dates and zoom', () => {
  it('draws a task bar from the start of its start day to the end of its finish day, level with its row', () => {
    const f = frameFor(reno, PRESET_PX.week) // 9 px per day, axis starts 2027-03-01
    const bar = byId(layoutGantt(f), 'bar', 'T-DESIGN')! // Mon 8 Mar .. Fri 19 Mar, row 3
    expect(bar.x).toBeCloseTo(7 * 9)
    expect(bar.w).toBeCloseTo(12 * 9)
    expect(bar.y).toBe(3 * ROW_HEIGHT + GEOMETRY.bar.top)
    expect(bar.h).toBe(GEOMETRY.bar.height)
  })

  it('scales with the zoom and keeps rows unchanged', () => {
    const week = byId(layoutGantt(frameFor(reno, PRESET_PX.week)), 'bar', 'T-DESIGN')!
    const day = byId(layoutGantt(frameFor(reno, PRESET_PX.day)), 'bar', 'T-DESIGN')!
    expect(day.x / week.x).toBeCloseTo(PRESET_PX.day / PRESET_PX.week)
    expect(day.w / week.w).toBeCloseTo(PRESET_PX.day / PRESET_PX.week)
    expect(day.y).toBe(week.y)
  })

  it('draws a span for each group, a diamond for each milestone, and the reason for rows without dates', () => {
    const items = layoutGantt(frameFor(reno, PRESET_PX.week))
    const g = byId(items, 'group', 'G-DESIGN')!
    expect(g.x).toBe(0)
    expect(g.w).toBeCloseTo(50 * 9) // 1 Mar .. 19 Apr inclusive
    expect(g.h).toBe(GEOMETRY.span.height)
    const m = byId(items, 'milestone', 'M-PERMIT-SUB')! // 19 Mar
    expect(m.x + m.w / 2).toBeCloseTo(18 * 9 + 4.5)
    expect(m.label).toBe('Building permit submitted')
    expect(m.labelSide).toBe('right')
    expect(byId(items, 'milestone', 'M-REOPEN')!.labelSide).toBe('left') // at the end of the axis
    const strip = byId(items, 'unscheduled', 'T-STRIP')!
    expect(strip.label).toBe('Not scheduled — sizing missing')
    expect(strip.incomplete).toBe(true)
    expect(byId(items, 'group', 'G-BUILD')!.incomplete).toBe(true)
    expect(byId(items, 'bar', 'T-FURNITURE')!.flagLabel).toBe('130%')
    // every scheduled task has exactly one bar
    const scheduled = reno.rows.filter((r) => r.kind === 'task' && r.results.start).map((r) => r.id)
    expect(items.filter((i) => i.kind === 'bar').map((i) => i.id)).toEqual(scheduled)
  })

  it('leaves out marks outside the visible time window', () => {
    const f = frameFor(reno, PRESET_PX.day, { left: 0, width: 300 }) // about 8 days
    const items = layoutGantt(f)
    expect(byId(items, 'bar', 'T-SURVEY')).toBeDefined()
    expect(byId(items, 'bar', 'T-CARPENTRY')).toBeUndefined()
  })

  it('only lays out the rows of the frame, and none hidden under a collapsed group', () => {
    const items = layoutGantt(frameFor(reno, PRESET_PX.week, {}, ['G-DESIGN']))
    expect(byId(items, 'bar', 'T-SURVEY')).toBeUndefined()
    expect(byId(items, 'group', 'G-BUILD')!.y).toBe(2 * ROW_HEIGHT + GEOMETRY.span.top)
    const windowed = layoutGantt({ ...frameFor(reno, PRESET_PX.week), firstRow: 2, lastRow: 4 })
    expect(windowed.filter((i) => i.row && i.kind !== 'dependency').map((i) => i.row)).toEqual(['T-SURVEY', 'T-DESIGN'])
  })
})

describe('non-working days', () => {
  it('shades weekends and holidays; weekends only when they are wide enough to read', () => {
    const week = layoutGantt(frameFor(reno, PRESET_PX.week)).filter((i) => i.kind === 'nonworking')
    expect(week.some((i) => i.nonWorking === 'holiday' && i.id === '2027-03-26')).toBe(true)
    expect(week.filter((i) => i.nonWorking === 'weekend').length).toBeGreaterThan(5)
    const coarse = layoutGantt(frameFor(reno, WEEKEND_SHADING_MIN_PX / 2)).filter((i) => i.kind === 'nonworking')
    expect(coarse.map((i) => i.nonWorking)).toEqual(['holiday'])
  })
})

describe('sprint-row layout', () => {
  const sprints = example('sprints')
  const items = layoutGantt(frameFor(sprints, PRESET_PX.week))
  const bars = items.filter((i) => i.kind === 'sprint')

  it('puts one bar per sprint on its track row, side by side', () => {
    const a = bars.filter((b) => b.row === 'TR-A')
    expect(a.map((b) => b.label)).toEqual(['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'])
    const pos = buildModel(sprints).indexById.get('TR-A')!
    for (const b of a) expect(b.y).toBe(pos * ROW_HEIGHT + GEOMETRY.sprint.top)
    for (let i = 1; i < a.length; i++) expect(a[i]!.x).toBeGreaterThanOrEqual(a[i - 1]!.x + a[i - 1]!.w)
    expect(bars.filter((b) => b.row === 'TR-B')).toHaveLength(4)
    // the track row draws no span of its own, the series does
    expect(items.some((i) => i.kind === 'bar' && i.id === 'TR-A')).toBe(false)
    expect(byId(items, 'series', 'S-DEV')).toBeDefined()
  })

  it('fills each bar with its load against capacity; over capacity is full and marked; forecasts are flagged', () => {
    const get = (label: string) => bars.find((b) => b.label === label)!
    expect(get('A1').fill).toBeCloseTo(22 / 24)
    expect(get('A2').fill).toBe(1)
    expect(get('A3').state).toBe('over')
    expect(get('A3').fill).toBe(1)
    expect(get('A1').forecast).toBe(false)
    expect(get('A5').forecast).toBe(true)
    expect(get('B4').forecast).toBe(true)
  })

  it('draws the dependency on the series like any other (Backlog agreed -> series start)', () => {
    const dep = items.find((i) => i.kind === 'dependency' && i.id === 'D-02')!
    const series = byId(items, 'series', 'S-DEV')!
    const p = dep.points!
    expect(p[p.length - 2]).toBeCloseTo(series.x)
  })
})

describe('dependency lines', () => {
  it('routes finish-to-start with a stub, down, then into the start', () => {
    const pts = routeDependency('FS', { x0: 0, x1: 50, kind: 'bar' }, 2, { x0: 80, x1: 120, kind: 'bar' }, 3)
    expect(pts).toEqual([50, 75, 56, 75, 56, 105, 80, 105])
  })

  it('goes round through the row boundary when the successor starts before the stub', () => {
    const pts = routeDependency('FS', { x0: 0, x1: 50, kind: 'bar' }, 2, { x0: 40, x1: 90, kind: 'bar' }, 3)
    expect(pts).toEqual([50, 75, 56, 75, 56, 90, 34, 90, 34, 105, 40, 105])
  })

  it('anchors SS, FF and SF at the right ends', () => {
    const p = { x0: 10, x1: 50, kind: 'bar' as const }
    const s = { x0: 100, x1: 140, kind: 'bar' as const }
    expect(routeDependency('SS', p, 0, s, 1).slice(0, 1)).toEqual([10])
    expect(routeDependency('FF', p, 0, s, 1).slice(-2, -1)).toEqual([140])
    const sf = routeDependency('SF', p, 0, s, 1)
    expect([sf[0], sf[sf.length - 2]]).toEqual([10, 140])
  })

  it('are left out when switched off, or when an end is inside a collapsed group', () => {
    expect(layoutGantt(frameFor(reno, 9, { showDependencies: false })).some((i) => i.kind === 'dependency')).toBe(false)
    const all = layoutGantt(frameFor(reno, 9)).filter((i) => i.kind === 'dependency')
    // every dependency whose two ends have dates (Strip-out and Electrical rewiring have none)
    const dated = new Set(reno.rows.filter((r) => r.results.start).map((r) => r.id))
    expect(all.map((i) => i.id).sort()).toEqual(reno.dependencies.filter((d) => dated.has(d.pred) && dated.has(d.succ)).map((d) => d.id).sort())
    const collapsed = layoutGantt(frameFor(reno, 9, {}, ['G-DESIGN'])).filter((i) => i.kind === 'dependency')
    expect(collapsed.length).toBeLessThan(all.length)
  })
})

describe('selection, pending, hit testing', () => {
  it('marks the selected row and dims everything while recalculating', () => {
    const items = layoutGantt(frameFor(reno, 9, { selectedId: 'T-SURVEY', pending: true }))
    expect(byId(items, 'selection', 'T-SURVEY')!.y).toBe(2 * ROW_HEIGHT)
    expect(byId(items, 'bar', 'T-SURVEY')!.pending).toBe(true)
  })

  it('finds the mark under a point', () => {
    const items = layoutGantt(frameFor(reno, 9))
    const bar = byId(items, 'bar', 'T-DESIGN')!
    expect(hitTest(items, bar.x + 2, bar.y + 2)?.id).toBe('T-DESIGN')
    expect(hitTest(items, bar.x + 2, bar.y - 6)).toBeNull()
  })
})

describe('10,000 rows', () => {
  it('lays out one screen (plus margins) of a 10k plan within a frame budget', () => {
    const snap = scaledSnapshot()
    const f = frameFor(snap, PRESET_PX.week)
    const width = 900
    const t = performance.now()
    let n = 0
    for (let first = 0; first < 5000; first += 500) {
      n += layoutGantt({ ...f, firstRow: first, lastRow: first + 60, left: 3000, width }).length
    }
    const per = (performance.now() - t) / 10
    // eslint-disable-next-line no-console
    console.info(`10k gantt layout: ${per.toFixed(2)} ms per screen (${n} items over 10 screens)`)
    expect(n).toBeGreaterThan(0)
    expect(per).toBeLessThan(50)
  })
})
