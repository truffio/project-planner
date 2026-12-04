import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { PRESET_PX, toDay } from '@/components/time/timeAxis'
import type { Snapshot } from '@/contract/snapshot'
import TeamLoadingView from './TeamLoadingView.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

const AXIS_START = toDay('2027-03-01')
const WEEK = (v: number): Array<string | null> => [String(v), String(v), String(v), String(v), String(v), null, null]

/**
 * The renovation axis (Mon 1 Mar .. Sun 23 May 2027, 12 weeks) with a team of 4 and:
 * week 1: named 2; week 2: named 1.5 and a need of 1 (the peak, 2.5 FTE); week 3: named 1; then nothing.
 */
function teamPlan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const zero = WEEK(0)
  const named = [...WEEK(2), ...WEEK(1.5), ...WEEK(1)]
  const needs = [...WEEK(0), ...WEEK(1), ...WEEK(0)]
  for (let w = 3; w < 12; w++) {
    named.push(...zero)
    needs.push(...zero)
  }
  snap.team = { team_size: '4', named, needs }
  return snap
}

async function open(snapshot: Snapshot = teamPlan(), px: number = PRESET_PX.week) {
  const t = await startedContext(snapshot)
  t.ctx.viewport.setPxPerDay(px)
  const wrapper = mountWithContext(TeamLoadingView, t.ctx, { viewId: 'team-loading' })
  mounted.push(wrapper)
  await flushPromises()
  const bars = () => wrapper.findAll('[data-testid="team-bar"]')
  const bar = (iso: string) => wrapper.find(`[data-testid="team-bar"][data-start="${toDay(iso)}"]`)
  return { ...t, wrapper, bars, bar }
}

describe('team loading: bars per period', () => {
  it('draws a bar per period with the named part and the needs part apart', async () => {
    const { bar } = await open()
    const w1 = bar('2027-03-01')
    expect(w1.attributes('data-named')).toBe('2')
    expect(w1.attributes('data-needs')).toBe('0')
    expect(w1.find('[data-testid="part-needs"]').exists()).toBe(false)
    const w2 = bar('2027-03-08')
    expect(w2.attributes('data-named')).toBe('1.5')
    expect(w2.attributes('data-needs')).toBe('1')
    expect(w2.attributes('data-total')).toBe('2.5')
    expect(w2.find('[data-testid="part-named"]').exists()).toBe(true)
    expect(w2.find('[data-testid="part-needs"]').exists()).toBe(true)
  })

  it('labels the peak period and value, and draws no line over the bars', async () => {
    const { wrapper } = await open()
    expect(wrapper.get('[data-testid="team-peak"]').text()).toBe('peak 2.5 FTE (week of 8 Mar 2027)')
    expect(wrapper.get('[data-testid="peak-label"]').text()).toBe('peak 2.5 FTE (week of 8 Mar 2027)')
    expect(wrapper.get('[data-testid="team-bar"][data-peak="true"]').attributes('data-start')).toBe(String(toDay('2027-03-08')))
    // Only gridlines, no curve or capacity line: the chart has no path/polyline.
    expect(wrapper.find('[data-testid="team-chart"] polyline').exists()).toBe(false)
    expect(wrapper.find('[data-testid="team-chart"] path').exists()).toBe(false)
  })

  it('shows two people at 50% as one FTE (the series is in FTE already) on the axis in FTE', async () => {
    const { wrapper } = await open()
    expect(wrapper.get('[data-testid="team-loading"]').attributes('data-measure')).toBe('fte')
    expect(wrapper.text()).toContain('people (FTE)')
  })
})

describe('team loading: FTE or % of team', () => {
  it('rescales the same bars to % of team and back', async () => {
    const { wrapper, bar } = await open()
    await wrapper.get('[data-testid="measure-percent"]').trigger('click')
    expect(wrapper.get('[data-testid="team-loading"]').attributes('data-measure')).toBe('percent')
    expect(bar('2027-03-01').attributes('data-total')).toBe('50') // 2 of 4
    expect(bar('2027-03-08').attributes('data-total')).toBe('62.5') // 2.5 of 4
    expect(bar('2027-03-08').attributes('data-needs')).toBe('25')
    expect(wrapper.get('[data-testid="team-peak"]').text()).toBe('peak 63% (week of 8 Mar 2027)')
    expect(wrapper.get('[data-testid="measure-percent"]').attributes('aria-pressed')).toBe('true')
    await wrapper.get('[data-testid="measure-fte"]').trigger('click')
    expect(bar('2027-03-08').attributes('data-total')).toBe('2.5')
    expect(wrapper.get('[data-testid="team-peak"]').text()).toBe('peak 2.5 FTE (week of 8 Mar 2027)')
  })

  it('remembers the choice for the plan folder', async () => {
    const t = await open()
    await t.wrapper.get('[data-testid="measure-percent"]').trigger('click')
    expect(t.ctx.prefs.get('teamMeasure', 'fte')).toBe('percent')
  })

  it('cannot take a percentage of an empty team', async () => {
    const snap = teamPlan()
    snap.team!.team_size = '0'
    const { wrapper } = await open(snap)
    expect(wrapper.get('[data-testid="measure-percent"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="team-loading"]').attributes('data-measure')).toBe('fte')
  })
})

describe('team loading: unnamed needs', () => {
  it('excludes exactly the needs part, and the peak follows', async () => {
    const { wrapper, bar } = await open()
    expect(wrapper.get('[data-testid="include-needs"]').element).toHaveProperty('checked', true)
    await wrapper.get('[data-testid="include-needs"]').setValue(false)
    const w2 = bar('2027-03-08')
    expect(w2.attributes('data-needs')).toBe('0')
    expect(w2.attributes('data-total')).toBe('1.5') // was 2.5: minus exactly the need of 1
    expect(w2.find('[data-testid="part-needs"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-testid="part-needs"]')).toHaveLength(0)
    // Without the needs the peak is week 1 (2 FTE).
    expect(wrapper.get('[data-testid="team-peak"]').text()).toBe('peak 2 FTE (week of 1 Mar 2027)')
    await wrapper.get('[data-testid="include-needs"]').setValue(true)
    expect(bar('2027-03-08').attributes('data-total')).toBe('2.5')
    expect(wrapper.findAll('[data-testid="part-needs"]')).toHaveLength(1)
  })

  it('can leave named people out too, and says what to do when nothing is included', async () => {
    const { wrapper } = await open()
    await wrapper.get('[data-testid="include-named"]').setValue(false)
    expect(wrapper.findAll('[data-testid="part-named"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-testid="part-needs"]')).toHaveLength(1)
    await wrapper.get('[data-testid="include-needs"]').setValue(false)
    expect(wrapper.findAll('[data-testid="team-bar"]')).toHaveLength(0)
    expect(wrapper.find('[data-testid="nothing-included"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="team-peak"]').text()).toBe('')
  })

  it('counts a sprint team as FTE during its sprints (sprints example)', async () => {
    const { bars, wrapper } = await open(example('sprints'), PRESET_PX.month)
    expect(bars().length).toBeGreaterThan(0)
    const peak = wrapper.get('[data-testid="team-peak"]')
    expect(peak.text()).toMatch(/^peak 5 FTE \(Apr 2027\)$/)
  })
})

describe('team loading: zoom and scroll', () => {
  it('follows the zoom: a month per bar, then a week per bar', async () => {
    const t = await open(teamPlan(), PRESET_PX.month)
    expect(t.wrapper.get('[data-testid="team-loading"]').attributes('data-scale')).toBe('month')
    const monthBars = t.bars()
    expect(monthBars.length).toBeLessThanOrEqual(3)
    // March is one bar: the mean over its working days (null days, weekends and the holiday, are left out).
    const mar = t.bar('2027-03-01')
    const named = teamPlan().team!.named.slice(0, 31)
    const worked = named.filter((v) => v !== null)
    expect(Number(mar.attributes('data-named'))).toBeCloseTo(worked.reduce((a, v) => a + Number(v), 0) / worked.length)

    t.ctx.viewport.setPxPerDay(PRESET_PX.week)
    await flushPromises()
    expect(t.wrapper.get('[data-testid="team-loading"]').attributes('data-scale')).toBe('week')
    const starts = t.bars().map((b) => Number(b.attributes('data-start')))
    expect(starts.length).toBeGreaterThan(0)
    starts.slice(1).forEach((s, i) => expect((s - starts[i]!) % 7).toBe(0)) // each bar is a Monday-based week
    expect(starts[0]).toBe(AXIS_START)
  })

  it('scrolls through the project: other periods come into view', async () => {
    const t = await open(example('sprints'), PRESET_PX.day)
    const first = t.bars().map((b) => Number(b.attributes('data-start')))
    expect(first.length).toBeGreaterThan(0)
    expect(Math.min(...first)).toBe(AXIS_START)
    t.ctx.viewport.setScroll(60 * PRESET_PX.day, 0)
    await flushPromises()
    const later = t.bars().map((b) => Number(b.attributes('data-start')))
    expect(later.length).toBeGreaterThan(0)
    expect(Math.min(...later)).toBeGreaterThanOrEqual(AXIS_START + 59)
    expect(Math.max(...later)).toBeGreaterThan(Math.max(...first))
    t.ctx.viewport.setScroll(0, 0)
    await flushPromises()
    expect(Math.min(...t.bars().map((b) => Number(b.attributes('data-start'))))).toBe(AXIS_START)
  })

  it('uses the shared footer and scale header', async () => {
    const { wrapper } = await open()
    expect(wrapper.find('[data-testid="time-footer"] [data-testid="zoom-control"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-scale"]').exists()).toBe(true)
  })
})
