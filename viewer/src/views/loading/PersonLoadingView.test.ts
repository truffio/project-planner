import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { PRESET_PX, toDay } from '@/components/time/timeAxis'
import type { Snapshot } from '@/contract/snapshot'
import PersonLoadingView from './PersonLoadingView.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

const AXIS_START = toDay('2027-03-01')

async function open(snapshot: Snapshot = example('renovation'), px: number = PRESET_PX.day) {
  const t = await startedContext(snapshot)
  t.ctx.viewport.setPxPerDay(px)
  t.ctx.viewport.setScroll(1e6, 0) // the end of the plan, where the overload is (clamped by the view)
  const wrapper = mountWithContext(PersonLoadingView, t.ctx, { viewId: 'loading-person' })
  mounted.push(wrapper)
  await flushPromises()
  const bars = () => wrapper.findAll('[data-testid="load-bar"]')
  const bar = (iso: string) => wrapper.find(`[data-testid="load-bar"][data-start="${toDay(iso)}"]`)
  return { ...t, wrapper, bars, bar }
}

describe('loading per person: people and roles', () => {
  it('lists people and roles with their peak, flags the overloaded one, and lists needs in italics apart', async () => {
    const { wrapper } = await open()
    const rows = wrapper.findAll('[data-testid="person-list"] button')
    expect(rows.map((r) => r.find('.name').text())).toEqual(['Ana Ruiz · Architect', 'Jo Okafor · Librarian', 'Carpenter × 2 (role)'])
    const okafor = wrapper.get('[data-testid="person-P-OKAFOR"]')
    expect(okafor.attributes('data-overloaded')).toBe('true')
    expect(okafor.get('[data-testid="person-peak"]').text()).toBe('130% ⚠')
    expect(wrapper.get('[data-testid="person-P-RUIZ"]').get('[data-testid="person-peak"]').text()).toBe('100%')
    const needs = wrapper.findAll('[data-testid="need-row"]')
    expect(needs.map((n) => n.text())).toEqual(['Electrician × 1 (need, unnamed)—', 'IT technician × 1 (need, unnamed)—'])
    expect(wrapper.text()).toContain("never added to anyone's loading")
  })

  it('opens on the overloaded person and switches person on a click', async () => {
    const { wrapper } = await open()
    expect(wrapper.get('[data-testid="person-title"]').text()).toBe('Jo Okafor · Librarian')
    await wrapper.get('[data-testid="person-P-RUIZ"]').trigger('click')
    expect(wrapper.get('[data-testid="person-title"]').text()).toBe('Ana Ruiz · Architect')
    expect(wrapper.find('[data-testid="overload"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="no-overload"]').text()).toContain('stays at or below 100%')
  })
})

describe('loading per person: the chart', () => {
  it('shows an overload at its true value, flagged, against a visible 100% line', async () => {
    const { wrapper, bar } = await open()
    expect(wrapper.find('[data-testid="line-100"]').exists()).toBe(true)
    const wed = bar('2027-05-12')
    expect(wed.attributes('data-average')).toBe('130')
    expect(wed.attributes('data-overloaded')).toBe('true')
    expect(wed.text()).toContain('130%')
    expect(wed.text()).toContain('⚠')
    expect(bar('2027-05-13').attributes('data-overloaded')).toBe('true')
    // The days around it are plain: 80% is not flagged.
    const mon = bar('2027-05-10')
    expect(mon.attributes('data-average')).toBe('80')
    expect(mon.attributes('data-overloaded')).toBe('false')
    expect(mon.text()).not.toContain('⚠')
  })

  it('shades non-working days and draws no capacity on them', async () => {
    const { wrapper, bar } = await open()
    expect(wrapper.findAll('[data-testid="non-working"]').length).toBeGreaterThan(0)
    expect(wrapper.findAll('[data-testid="non-working"]').some((r) => r.attributes('data-kind') === 'weekend')).toBe(true)
    expect(bar('2027-05-15').exists()).toBe(false) // a Saturday
    expect(bar('2027-05-16').exists()).toBe(false) // a Sunday
    expect(bar('2027-05-14').exists()).toBe(true)
  })

  it('draws a bar per period following the zoom', async () => {
    const t = await open()
    const dayCount = t.bars().length
    t.ctx.viewport.setPxPerDay(PRESET_PX.week)
    await flushPromises()
    expect(t.wrapper.get('[data-testid="loading-person"]').attributes('data-scale')).toBe('week')
    const weekBars = t.bars()
    expect(weekBars.length).toBeLessThan(dayCount)
    expect(weekBars.length).toBeLessThanOrEqual(12)
    t.ctx.viewport.setPxPerDay(PRESET_PX.month)
    await flushPromises()
    expect(t.bars().length).toBeLessThanOrEqual(3)
    // The overload is still visible at the coarse level: the peak is not averaged away.
    expect(t.wrapper.findAll('[data-testid="load-bar"][data-overloaded="true"]')).toHaveLength(1)
    expect(t.wrapper.get('[data-testid="load-bar"][data-overloaded="true"]').attributes('data-peak')).toBe('130')
  })

  it('has the shared footer: scrollbar and zoom control', async () => {
    const { wrapper } = await open()
    expect(wrapper.find('[data-testid="time-footer"] [data-testid="zoom-control"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-scale"]').exists()).toBe(true)
  })

  it('reports the width of the time area for Fit', async () => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(733)
    const { ctx } = await open()
    expect(ctx.viewport.visibleWidth.value).toBe(733)
  })
})

describe('loading per person: overload detail', () => {
  it('lists the contributing tasks with their percentages and dates', async () => {
    const { wrapper } = await open()
    const overloads = wrapper.findAll('[data-testid="overload"]')
    expect(overloads).toHaveLength(1)
    expect(overloads[0]!.get('[data-testid="overload-heading"]').text()).toBe('Overload: 130% on Wed 12 – Thu 13 May')
    const rows = overloads[0]!.findAll('tr.task')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('1.3.1 Furniture installation')
    expect(rows[0]!.get('[data-testid="task-percent"]').text()).toBe('80%')
    expect(rows[0]!.get('[data-testid="task-dates"]').text()).toBe('Mon 10 – Thu 13 May')
    expect(rows[1]!.text()).toContain('1.3.2 Catalogue system setup')
    expect(rows[1]!.get('[data-testid="task-percent"]').text()).toBe('50%')
    expect(rows[1]!.get('[data-testid="task-dates"]').text()).toBe('Wed 12 – Wed 19 May')
  })

  it('selects the clicked task everywhere (shared selection, revealed)', async () => {
    const { wrapper, ctx } = await open()
    await wrapper.get('[data-testid="overload-task-T-CATALOGUE"]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-CATALOGUE')
    expect(ctx.selection.revealRequest.value?.id).toBe('T-CATALOGUE')
    expect(wrapper.get('[data-testid="overload-task-T-CATALOGUE"]').classes()).toContain('selected')
    expect(wrapper.get('[data-testid="overload-task-T-FURNITURE"]').classes()).not.toContain('selected')
  })

  it('follows a selection made elsewhere', async () => {
    const { wrapper, ctx } = await open()
    ctx.selection.select('T-FURNITURE')
    await flushPromises()
    expect(wrapper.get('[data-testid="overload-task-T-FURNITURE"]').attributes('aria-pressed')).toBe('true')
  })

  it('opens the overload when its bar is clicked', async () => {
    const { wrapper, bar } = await open()
    await bar('2027-05-13').trigger('click')
    expect(wrapper.get('[data-testid="overload"]').classes()).toContain('active')
  })
})

/** The renovation plan with Jo Okafor at 130% on Mon 8 Mar and 50% on the four days after it. */
function weekSummaryPlan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const jo = snap.loading.people.find((p) => p.person === 'P-OKAFOR')!
  const i = toDay('2027-03-08') - AXIS_START
  ;['130', '50', '50', '50', '50'].forEach((v, k) => (jo.avg[i + k] = v))
  return snap
}

describe('loading per person: period summaries', () => {
  it('keeps average, peak and assigned work as three separate figures (week with one 130% day and four 50% days)', async () => {
    const { wrapper, bar } = await open(weekSummaryPlan(), PRESET_PX.week)
    const week = bar('2027-03-08')
    expect(week.attributes('data-overloaded')).toBe('true')
    expect(Number(week.attributes('data-average'))).toBeCloseTo(66)
    expect(week.attributes('data-peak')).toBe('130')
    expect(Number(week.attributes('data-assigned'))).toBeCloseTo(3.3)
    await week.trigger('click')
    expect(wrapper.get('[data-testid="summary-title"]').text()).toBe('Week of 8 Mar 2027')
    expect(wrapper.get('[data-testid="summary-average"]').text()).toBe('66%')
    expect(wrapper.get('[data-testid="summary-peak"]').text()).toBe('130%')
    expect(wrapper.get('[data-testid="summary-assigned"]').text()).toBe('3.3')
    // Clicking again goes back to the period shown.
    await week.trigger('click')
    expect(wrapper.get('[data-testid="summary-title"]').text()).toBe('Summary of the period shown')
  })

  it('summarizes the whole period shown when no bar is picked', async () => {
    const { wrapper } = await open(weekSummaryPlan(), PRESET_PX.quarter)
    // At the coarsest zoom the whole plan is on screen.
    expect(wrapper.get('[data-testid="summary-peak"]').text()).toBe('130%')
    expect(wrapper.get('[data-testid="summary-average"]').text()).toMatch(/^\d+%$/)
    expect(Number(wrapper.get('[data-testid="summary-assigned"]').text())).toBeGreaterThan(0)
  })

  it('shows a role in person-days of all its head count', async () => {
    const { wrapper } = await open(example('renovation'), PRESET_PX.quarter)
    await wrapper.get('[data-testid="person-P-CARP"]').trigger('click')
    const carp = example('renovation').loading.people.find((p) => p.person === 'P-CARP')!
    const sum = carp.avg.reduce((a, v) => a + Number(v ?? 0), 0)
    expect(Number(wrapper.get('[data-testid="summary-assigned"]').text())).toBeCloseTo((sum / 100) * 2, 1)
  })
})

describe('loading per person: empty plan', () => {
  it('says so when nobody is assigned', async () => {
    const snap = structuredClone(example('renovation'))
    snap.loading.people = []
    const { wrapper } = await open(snap)
    expect(wrapper.find('[data-testid="loading-empty"]').exists()).toBe(true)
  })
})
