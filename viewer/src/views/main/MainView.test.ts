import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import type { CommandId } from '@/app/commands'
import { example, mountWithContext, startedContext } from '@/app/testing'
import type { Snapshot } from '@/contract/snapshot'
import type { GanttItem } from './gantt/layout'
import MainView from './MainView.vue'
import { large1k, stubLayout } from './testing'

let restore: () => void
const mounted: VueWrapper[] = []
beforeEach(() => {
  restore = stubLayout({ width: 1200, height: 600, hbar: 800 })
})
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
  restore()
})

async function view(snapshot: Snapshot = example('renovation'), viewId = 'wbs-gantt') {
  const t = await startedContext(snapshot)
  const wrapper = mountWithContext(MainView, t.ctx, { viewId })
  mounted.push(wrapper)
  await flushPromises()
  await nextTick()
  return { ...t, wrapper }
}

const hook = () => window.__planner!.gantt!
const scroller = (w: VueWrapper) => w.get('[data-testid="main-scroller"]').element as HTMLElement
const rowEls = (w: VueWrapper) => w.findAll('[data-testid="wbs-row"]')
const rowTop = (w: VueWrapper, id: string): number => {
  const el = w.get(`[data-testid="wbs-row"][data-row-id="${id}"]`).element as HTMLElement
  return Number(/translateY\(([-\d.]+)px\)/.exec(el.style.transform)![1])
}
/** Content y of the middle of a row's mark in the Gantt. */
const markMid = (items: GanttItem[], id: string): number => {
  const it = items.find((i) => i.row === id && ['bar', 'group', 'series', 'milestone', 'unscheduled'].includes(i.kind))!
  return it.y + it.h / 2
}

async function scrollTo(w: VueWrapper, top: number) {
  const el = scroller(w)
  el.scrollTop = top
  el.dispatchEvent(new Event('scroll'))
  await flushPromises()
  await nextTick()
}

describe('Gantt (WBS beside the Gantt)', () => {
  it('shows the WBS rows with the default columns and draws the Gantt beside them', async () => {
    const { wrapper } = await view()
    expect(wrapper.findAll('[data-testid="wbs-column"]').map((c) => c.attributes('data-column'))).toEqual([
      'wbs',
      'name',
      'sizing',
      'duration',
      'start',
      'finish',
      'status',
    ])
    expect(rowEls(wrapper)).toHaveLength(14)
    expect(wrapper.find('[data-testid="gantt-canvas"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-footer"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-scale"]').exists()).toBe(true)
  })

  it('reports the time area width and fits the project on first load', async () => {
    const { ctx } = await view()
    expect(ctx.viewport.visibleWidth.value).toBe(1200 - 696) // scroller minus the WBS columns
    const days = 84 // calendar 2027-03-01 .. 2027-05-23
    expect(ctx.viewport.pxPerDay.value).toBeCloseTo(504 / days)
  })

  it('keeps every bar level with its WBS row, also after collapsing and expanding a group', async () => {
    const { wrapper, ctx } = await view()
    const check = () => {
      const items = hook().allItems()
      // (T-STRIP has no sizing: it draws nothing, #347)
      for (const id of ['G-ALL', 'T-SURVEY', 'G-FITOUT', 'M-REOPEN']) {
        if (!wrapper.find(`[data-row-id="${id}"]`).exists()) continue
        expect(Math.abs(markMid(items, id) - (rowTop(wrapper, id) + 15))).toBeLessThanOrEqual(0.5)
      }
    }
    check()
    await wrapper.get('[data-row-id="G-DESIGN"] [data-testid="wbs-toggle"]').trigger('click')
    expect(ctx.viewport.isCollapsed('G-DESIGN')).toBe(true)
    expect(wrapper.find('[data-row-id="T-SURVEY"]').exists()).toBe(false)
    expect(rowTop(wrapper, 'G-BUILD')).toBe(2 * 30)
    expect(hook().allItems().some((i) => i.row === 'T-SURVEY')).toBe(false)
    check()
    await wrapper.get('[data-row-id="G-DESIGN"] [data-testid="wbs-toggle"]').trigger('click')
    expect(rowTop(wrapper, 'G-BUILD')).toBe(6 * 30)
    check()
  })

  it('scrolls both panes with one vertical scroll (1,000 rows, virtualised)', async () => {
    const { wrapper } = await view(large1k())
    expect(rowEls(wrapper).length).toBeLessThan(60) // only what is on screen
    await scrollTo(wrapper, 300 * 30)
    const ids = rowEls(wrapper).map((r) => r.attributes('data-row-id')!)
    const snap = large1k()
    expect(ids).toContain(snap.rows[300]!.id)
    expect(rowTop(wrapper, snap.rows[300]!.id)).toBe(300 * 30)
    const state = hook().state()
    expect(state.firstRow).toBe(300)
    // the Gantt draws the same rows, at the same content positions
    const drawn = hook().allItems()
    expect(markMid(drawn, snap.rows[300]!.id)).toBe(300 * 30 + 15)
    const canvas = wrapper.get('[data-testid="gantt-canvas"]').element as HTMLElement
    const top = parseFloat(canvas.style.top)
    expect(top).toBeLessThanOrEqual(300 * 30)
    expect(top + parseFloat(canvas.style.height)).toBeGreaterThanOrEqual(300 * 30 + 600)
  })

  it('scrolls the Gantt sideways on its own: the WBS columns stay put, the vertical position too', async () => {
    const { wrapper, ctx } = await view()
    ctx.viewport.setPxPerDay(36) // Day scale: the axis is wider than the window
    ctx.viewport.setScroll(0, 0)
    await nextTick()
    await scrollTo(wrapper, 30)
    const header = wrapper.get('.wbs-head-inner').element as HTMLElement
    const gantt = wrapper.get('[data-testid="gantt"]')
    const leftBefore = (wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement).style.left
    // wheel sideways over the Gantt
    gantt.element.dispatchEvent(new WheelEvent('wheel', { deltaX: 400, deltaY: 0, bubbles: true, cancelable: true }))
    await nextTick()
    expect(ctx.viewport.scrollLeft.value).toBe(400)
    expect(gantt.attributes('data-scroll-left')).toBe('400')
    expect(header.style.transform).toBe('translateX(0px)')
    expect((wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement).style.left).toBe(leftBefore)
    expect(scroller(wrapper).scrollTop).toBe(30)
    expect(ctx.viewport.scrollTop.value).toBe(30)
    // Shift + wheel too; never past the end of the axis
    gantt.element.dispatchEvent(new WheelEvent('wheel', { deltaY: 1e6, shiftKey: true, bubbles: true, cancelable: true }))
    await nextTick()
    const axisWidth = 84 * 36
    expect(ctx.viewport.scrollLeft.value).toBe(axisWidth - 504)
    // marks move left with the scroll, rows do not
    const bar = hook().items().find((i) => i.id === 'M-REOPEN')
    expect(bar).toBeDefined()
  })

  it('follows the dependency-lines switch', async () => {
    const { ctx, wrapper } = await view()
    const deps = () => hook().items().filter((i) => i.kind === 'dependency').length
    expect(deps()).toBeGreaterThan(0)
    const paints = Number(wrapper.get('[data-testid="gantt-canvas"]').attributes('data-paints'))
    ctx.commands.run('deps.toggle')
    await nextTick()
    expect(deps()).toBe(0)
    expect(hook().state().showDependencyLines).toBe(false)
    expect(Number(wrapper.get('[data-testid="gantt-canvas"]').attributes('data-paints'))).toBeGreaterThan(paints)
    ctx.commands.run('deps.toggle')
    await nextTick()
    expect(deps()).toBeGreaterThan(0)
  })

  it('syncs the selection both ways and highlights the row in both panes', async () => {
    const { wrapper, ctx } = await view()
    await wrapper.get('[data-row-id="T-DESIGN"]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-DESIGN')
    expect(wrapper.get('[data-row-id="T-DESIGN"]').classes()).toContain('selected')
    expect(hook().items().find((i) => i.kind === 'selection')?.id).toBe('T-DESIGN')
    ctx.selection.select('G-BUILD')
    await nextTick()
    expect(wrapper.get('[data-row-id="G-BUILD"]').classes()).toContain('selected')
    expect(wrapper.get('[data-row-id="T-DESIGN"]').classes()).not.toContain('selected')
    // a click in the Gantt selects the row under the pointer (jsdom: the canvas is at 0, 0)
    const canvas = wrapper.get('[data-testid="gantt-canvas"]')
    const top = parseFloat((canvas.element as HTMLElement).style.top)
    await canvas.trigger('click', { clientX: 10, clientY: 4 * 30 + 15 - top })
    expect(ctx.selection.selectedId.value).toBe('M-PERMIT-SUB')
  })

  it('opens the details on double-click (details.open with the row id), in either pane', async () => {
    const { wrapper, ctx } = await view()
    const spy = vi.fn()
    ctx.commands.on('details.open' as CommandId, spy as never)
    await wrapper.get('[data-row-id="T-SURVEY"]').trigger('dblclick')
    expect(spy).toHaveBeenLastCalledWith({ id: 'T-SURVEY' })
    expect(ctx.selection.selectedId.value).toBe('T-SURVEY')
    const canvas = wrapper.get('[data-testid="gantt-canvas"]')
    await canvas.trigger('dblclick', { clientX: 10, clientY: 3 * 30 + 15 })
    expect(spy).toHaveBeenLastCalledWith({ id: 'T-DESIGN' })
  })

  it('reveals a row: expands its groups and scrolls it into sight', async () => {
    const snap = large1k()
    const { wrapper, ctx } = await view(snap)
    ctx.commands.run('tree.collapseAll')
    await nextTick()
    expect(rowEls(wrapper)).toHaveLength(1)
    const target = snap.rows[snap.rows.length - 150]!
    ctx.selection.reveal(target.id)
    await flushPromises()
    await nextTick()
    expect(ctx.selection.selectedId.value).toBe(target.id)
    const top = rowTop(wrapper, target.id)
    const el = scroller(wrapper)
    expect(top).toBeGreaterThanOrEqual(el.scrollTop)
    expect(top + 30).toBeLessThanOrEqual(el.scrollTop + 600)
  })

  it('keeps scroll and expand state when the snapshot updates', async () => {
    const { wrapper, ctx, service } = await view(large1k())
    await scrollTo(wrapper, 900)
    ctx.viewport.toggle('G-01')
    const next = large1k()
    next.meta.snapshot_id = 'next'
    service.serve(next)
    service.emit('ready', { snapshot_id: 'next', state: next.meta.state })
    await flushPromises()
    expect(scroller(wrapper).scrollTop).toBe(900)
    expect(ctx.viewport.isCollapsed('G-01')).toBe(true)
  })

  it('dims the Gantt and says so while recalculating', async () => {
    const { wrapper, service } = await view()
    expect(wrapper.find('[data-testid="gantt-pending"]').exists()).toBe(false)
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    await nextTick()
    expect(wrapper.get('[data-testid="gantt-pending"]').text()).toContain('Recalculating')
    expect(hook().state().pending).toBe(true)
    expect(hook().items().filter((i) => i.kind === 'bar').every((i) => i.pending)).toBe(true)
  })
})

describe('test hook', () => {
  it('publishes the drawn items in client coordinates and removes itself on unmount', async () => {
    const { wrapper } = await view(example('sprints'))
    const items = hook().items()
    const kinds = new Set(items.map((i) => i.kind))
    for (const k of ['group', 'series', 'bar', 'milestone', 'sprint', 'dependency', 'nonworking']) expect(kinds).toContain(k)
    for (const it of items) for (const key of ['kind', 'id', 'x', 'y', 'w', 'h']) expect(it).toHaveProperty(key)
    const a3 = items.find((i) => i.kind === 'sprint' && i.label === 'A3')!
    expect(a3).toMatchObject({ row: 'TR-A', state: 'over' })
    expect(hook().state()).toMatchObject({ view: 'wbs-gantt', rowCount: 15, showDependencyLines: true, pending: false })
    expect(hook().allItems().filter((i) => i.kind === 'sprint')).toHaveLength(11)
    wrapper.unmount()
    mounted.splice(0)
    expect(window.__planner?.gantt).toBeUndefined()
  })

  it('never shows backlog items as WBS rows', async () => {
    const snap = example('sprints')
    const { wrapper } = await view(snap)
    const shown = new Set(rowEls(wrapper).map((r) => r.attributes('data-row-id')))
    expect(shown.size).toBe(snap.rows.length)
    for (const item of snap.sprints.backlog) expect(shown.has(item.id)).toBe(false)
    expect(wrapper.get('[data-row-id="TR-A"]').text()).toContain('Track A — Team A (3 people)')
  })
})

describe('layouts', () => {
  it('WBS only: no Gantt, no zoom footer, the wider column set', async () => {
    const { wrapper } = await view(example('renovation'), 'wbs-only')
    expect(wrapper.find('[data-testid="gantt"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="time-footer"]').exists()).toBe(false)
    const cols = wrapper.findAll('[data-testid="wbs-column"]').map((c) => c.attributes('data-column'))
    expect(cols).toEqual(['wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'start', 'finish', 'people', 'cost', 'status'])
    expect(wrapper.get('[data-row-id="G-ALL"] [data-column="cost"]').text()).toBe('$37,072.00*')
  })

  it('Gantt: dragging the divider resizes the WBS; the width is kept, double-click resets it', async () => {
    const { wrapper, ctx } = await view()
    const pane = () => wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement
    const splitter = wrapper.get('[data-testid="wbs-splitter"]')
    const auto = parseInt(pane().style.width)
    expect(splitter.attributes('aria-valuenow')).toBe(String(auto))

    await splitter.trigger('pointerdown', { button: 0, clientX: 500 })
    await splitter.trigger('pointermove', { clientX: 400 })
    expect(parseInt(pane().style.width)).toBe(auto - 100)
    expect(ctx.viewport.visibleWidth.value).toBe(1200 - (auto - 100))
    await splitter.trigger('pointerup')
    expect(ctx.prefs.get('wbsSplit', null)).toBe(auto - 100)

    // Wider than the columns: Name takes the extra width. Never wider than the window minus 160 px.
    await splitter.trigger('pointerdown', { button: 0, clientX: 0 })
    await splitter.trigger('pointermove', { clientX: 5000 })
    await splitter.trigger('pointerup')
    expect(parseInt(pane().style.width)).toBe(1200 - 160)

    // Shut: no WBS width; the names are written next to the marks instead.
    await splitter.trigger('keydown', { key: 'Home' })
    expect(parseInt(pane().style.width)).toBe(0)
    expect(ctx.viewport.visibleWidth.value).toBe(1200)
    expect(hook().items().find((i) => i.kind === 'bar' && i.id === 'T-SURVEY')?.label).toBe('Site survey')
    await splitter.trigger('keydown', { key: 'ArrowRight' })
    expect(parseInt(pane().style.width)).toBe(16)

    await splitter.trigger('dblclick')
    expect(ctx.prefs.get('wbsSplit', null)).toBeNull()
    expect(parseInt(pane().style.width)).toBe(auto)
  })

  it('WBS only: dragging a header border resizes that column; the width is kept, double-click resets it', async () => {
    const { wrapper, ctx } = await view(example('renovation'), 'wbs-only')
    const head = (id: string) => wrapper.get(`[data-testid="wbs-column"][data-column="${id}"]`).element as HTMLElement
    const cell = (id: string) => wrapper.get(`[data-row-id="T-SURVEY"] [data-column="${id}"]`).element as HTMLElement
    const pane = () => wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement
    const handle = wrapper.get('[data-testid="wbs-column"][data-column="name"] [data-testid="wbs-column-resize"]')
    const name = parseInt(head('name').style.width)
    const total = parseInt(pane().style.width)

    await handle.trigger('pointerdown', { button: 0, clientX: 300 })
    await handle.trigger('pointermove', { clientX: 420 })
    await handle.trigger('pointerup')
    expect(parseInt(head('name').style.width)).toBe(name + 120)
    expect(parseInt(cell('name').style.width)).toBe(name + 120)
    expect(parseInt(pane().style.width)).toBe(total + 120)
    expect(ctx.prefs.get('columnWidths', {})).toEqual({ name: name + 120 })

    await handle.trigger('dblclick')
    expect(ctx.prefs.get('columnWidths', {})).toEqual({})
    expect(parseInt(head('name').style.width)).toBe(name)

    // Never narrower than 40 px; Name takes the width given up, so the columns still fill the window.
    const sizing = wrapper.get('[data-testid="wbs-column"][data-column="sizing"] [data-testid="wbs-column-resize"]')
    await sizing.trigger('pointerdown', { button: 0, clientX: 300 })
    await sizing.trigger('pointermove', { clientX: -2000 })
    await sizing.trigger('pointerup')
    expect(parseInt(head('sizing').style.width)).toBe(40)
    expect(parseInt(pane().style.width)).toBe(total)
  })

  it('WBS only: the columns fill the window, Name takes the spare width', async () => {
    const { wrapper } = await view(example('renovation'), 'wbs-only')
    const widths = wrapper.findAll('[data-testid="wbs-column"]').map((c) => parseInt((c.element as HTMLElement).style.width))
    expect(widths.reduce((a, b) => a + b, 0)).toBe(1200)
    expect(parseInt((wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement).style.width)).toBe(1200)
  })

  it('Gantt: widening a column with a placed divider moves the divider with it', async () => {
    const { wrapper, ctx } = await view()
    const pane = () => wrapper.get('[data-testid="wbs-pane"]').element as HTMLElement
    const splitter = wrapper.get('[data-testid="wbs-splitter"]')
    await splitter.trigger('keydown', { key: 'ArrowLeft' })
    const split = parseInt(pane().style.width)
    const handle = wrapper.get('[data-testid="wbs-column"][data-column="start"] [data-testid="wbs-column-resize"]')
    await handle.trigger('pointerdown', { button: 0, clientX: 300 })
    await handle.trigger('pointermove', { clientX: 350 })
    await handle.trigger('pointerup')
    expect(parseInt(pane().style.width)).toBe(split + 50)
    expect(ctx.prefs.get('wbsSplit', null)).toBe(split + 50)
  })

  it('WBS only: no divider', async () => {
    const { wrapper } = await view(example('renovation'), 'wbs-only')
    expect(wrapper.find('[data-testid="wbs-splitter"]').exists()).toBe(false)
  })

  it('follows the stored column choice', async () => {
    const { wrapper, ctx } = await view()
    ctx.prefs.set('columns', ['wbs', 'name', 'taskId', 'cost'])
    await nextTick()
    expect(wrapper.findAll('[data-testid="wbs-column"]').map((c) => c.attributes('data-column'))).toEqual(['wbs', 'name', 'taskId', 'cost'])
  })
})
