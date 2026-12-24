import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AppContext } from '@/app/context'
import { MENUS } from '@/app/menus'
import { installShortcuts } from '@/app/shortcuts'
import { mountWithContext, startedContext } from '@/app/testing'
import { VIEWS, type ViewId } from '@/app/views'
import MenuBar from './MenuBar.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function setup() {
  const t = await startedContext()
  const wrapper = mountWithContext(MenuBar, t.ctx)
  mounted.push(wrapper)
  return { ...t, wrapper }
}

async function openView(wrapper: Awaited<ReturnType<typeof setup>>['wrapper']) {
  await wrapper.get('[data-testid="menu-view"]').trigger('click')
}

describe('menu bar', () => {
  it('has File, View, Project and Help', async () => {
    const { wrapper } = await setup()
    expect(wrapper.findAll('[role="menubar"] > .menu > button').map((b) => b.text())).toEqual(['File', 'View', 'Project', 'Help'])
  })

  it('lists every View entry of the wireframe, in order, with its shortcut', async () => {
    const { wrapper } = await setup()
    await openView(wrapper)
    const rows = wrapper.findAll('[data-testid="menu-view-list"] button').map((b) => [
      b.find('.label').text(),
      b.find('.shortcut').exists() ? b.find('.shortcut').text() : '',
    ])
    // The views have no shortcut (#364).
    expect(rows).toEqual([
      ['Statement of work (SOW)', ''],
      ['Industry standards', ''],
      ['Requirements', ''],
      ['WBS', ''],
      ['Gantt', ''],
      ['Sprint board', ''],
      ['Working calendar', ''],
      ['Resources', ''],
      ['Loading per person', ''],
      ['Team loading', ''],
      ['Columns…', ''],
      ['Zoom in (time)', 'Ctrl+='],
      ['Zoom out (time)', 'Ctrl+−'],
      ['Fit whole project', 'Ctrl+0'],
      ['Expand all groups', ''],
      ['Collapse all groups', ''],
      ['Show dependency lines', ''],
    ])
    expect(wrapper.findAll('[role="separator"]')).toHaveLength(8) // one more after the statement of work (#370)
    const separatorAbove = wrapper.findAll('[data-testid="menu-view-list"] > *').map((el) => (el.attributes('role') === 'separator' ? 'separator' : el.find('.label').text()))
    // The statement of work first (#359), then the industry standards (#363), each set apart (#370).
    expect(separatorAbove.slice(0, 15)).toEqual(['Statement of work (SOW)', 'separator', 'Industry standards', 'separator', 'Requirements', 'separator', 'WBS', 'Gantt', 'separator', 'Sprint board', 'separator', 'Working calendar', 'Resources', 'Loading per person', 'Team loading'])
  })

  it('marks the current view and dependency lines with a check', async () => {
    const { wrapper, ctx } = await setup()
    await openView(wrapper)
    const checked = () => wrapper.findAll('[data-checked="true"]').map((b) => b.attributes('data-testid'))
    expect(checked()).toEqual(['menu-item-view-wbs-gantt', 'menu-item-dependency-lines'])
    ctx.view.setView('sprint-board')
    await flushPromises()
    expect(checked()).toEqual(['menu-item-view-sprint-board', 'menu-item-dependency-lines'])
  })

  it.each(VIEWS.map((v) => [v.id, v.label] as [ViewId, string]))('switches to %s from the menu', async (id) => {
    const { wrapper, ctx } = await setup()
    ctx.view.setView(id === 'wbs-only' ? 'wbs-gantt' : 'wbs-only')
    await openView(wrapper)
    await wrapper.get(`[data-testid="menu-item-view-${id}"]`).trigger('click')
    // Industry standards opens its submenu (#363): Show switches the view.
    if (id === 'standards') await wrapper.get('[data-testid="menu-item-standards-show"]').trigger('click')
    expect(ctx.view.current.value).toBe(id)
    expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(false) // closed
  })

  it('runs the secondary commands (zoom, expand, collapse, dependency lines)', async () => {
    const { wrapper, ctx } = await setup()
    const seen: string[] = []
    for (const id of ['zoom.in', 'zoom.out', 'zoom.fit', 'tree.expandAll', 'tree.collapseAll', 'deps.toggle'] as const) {
      ctx.commands.on(id, () => void seen.push(id))
    }
    for (const item of ['zoom-in', 'zoom-out', 'zoom-fit', 'expand-all', 'collapse-all', 'dependency-lines']) {
      await openView(wrapper)
      await wrapper.get(`[data-testid="menu-item-${item}"]`).trigger('click')
    }
    expect(seen).toEqual(['zoom.in', 'zoom.out', 'zoom.fit', 'tree.expandAll', 'tree.collapseAll', 'deps.toggle'])
  })

  it('changes the shared state through the shell handlers', async () => {
    const { wrapper, ctx } = await setup()
    ctx.viewport.setVisibleWidth(1000)
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-zoom-in"]').trigger('click')
    expect(ctx.viewport.scale.value).toBe('day')
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-zoom-fit"]').trigger('click')
    expect(ctx.viewport.pxPerDay.value * 84).toBeCloseTo(1000)
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-collapse-all"]').trigger('click')
    expect(ctx.viewport.collapsed.value.size).toBeGreaterThan(0)
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-expand-all"]').trigger('click')
    expect(ctx.viewport.collapsed.value.size).toBe(0)
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-dependency-lines"]').trigger('click')
    expect(ctx.view.showDependencyLines.value).toBe(false)
  })

  it('calls a placeholder for Columns… until its dialog is registered', async () => {
    const { wrapper, ctx } = await setup()
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-columns"]').trigger('click')
    expect(ctx.toasts.toasts.map((t) => t.text)).toEqual(['Columns… is not available yet'])
    const opened = vi.fn()
    ctx.commands.on('columns.open', opened)
    await openView(wrapper)
    await wrapper.get('[data-testid="menu-item-columns"]').trigger('click')
    expect(opened).toHaveBeenCalledOnce()
    expect(ctx.toasts.toasts).toHaveLength(1)
  })

  it('opens Project info from the Project menu', async () => {
    const { wrapper, ctx } = await setup()
    const opened = vi.fn()
    ctx.commands.on('projectInfo.open', opened)
    await wrapper.get('[data-testid="menu-project"]').trigger('click')
    await wrapper.get('[data-testid="menu-item-project-info"]').trigger('click')
    expect(opened).toHaveBeenCalledOnce()
  })

  it('greys out entries that do nothing in the current view', async () => {
    const { wrapper, ctx } = await setup()
    const disabled = () =>
      wrapper
        .findAll('[data-testid="menu-view-list"] button')
        .filter((b) => b.attributes('disabled') !== undefined)
        .map((b) => b.attributes('data-testid')!.replace('menu-item-', ''))
    ctx.view.setView('wbs-only')
    await openView(wrapper)
    expect(disabled()).toEqual(['zoom-in', 'zoom-out', 'zoom-fit', 'dependency-lines'])
    ctx.view.setView('sprint-board')
    await flushPromises()
    expect(disabled()).toEqual(['columns', 'zoom-in', 'zoom-out', 'zoom-fit', 'expand-all', 'collapse-all', 'dependency-lines'])
  })

  it('closes with Escape and moves with the arrow keys', async () => {
    const { wrapper } = await setup()
    const title = wrapper.get('[data-testid="menu-view"]')
    await title.trigger('keydown', { key: 'ArrowDown' })
    await flushPromises()
    expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(true)
    expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-view-sow')
    await wrapper.get('[data-testid="menu-view-list"]').trigger('keydown', { key: 'ArrowDown' })
    expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-view-standards')
    await wrapper.get('[data-testid="menu-view-list"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(false)
  })

  it('closes when the pointer goes elsewhere', async () => {
    const { wrapper } = await setup()
    await openView(wrapper)
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(false)
  })

  describe('the Industry standards submenu (#363)', () => {
    const submenu = (wrapper: Awaited<ReturnType<typeof setup>>['wrapper']) => wrapper.find('[data-testid="submenu-view-standards-list"]')
    const labels = (wrapper: Awaited<ReturnType<typeof setup>>['wrapper']) => submenu(wrapper).findAll('.label').map((l) => l.text())

    it('opens on hover and on click, to the right of its entry, and runs its commands', async () => {
      const { wrapper, ctx } = await setup()
      const seen: string[] = []
      ctx.commands.on('standards.import', () => void seen.push('import'))
      ctx.commands.on('standards.save', () => void seen.push('save'))
      await openView(wrapper)
      const entry = wrapper.get('[data-testid="menu-item-view-standards"]')
      expect(entry.attributes('aria-haspopup')).toBe('menu')
      expect(entry.attributes('aria-expanded')).toBe('false')
      await entry.trigger('mouseenter')
      expect(labels(wrapper)).toEqual(['Show', 'Import standard…', 'Save standard…'])
      expect(entry.attributes('aria-expanded')).toBe('true')
      await wrapper.get('[data-testid="menu-item-view-requirements"]').trigger('mouseenter')
      expect(submenu(wrapper).exists()).toBe(false)
      await entry.trigger('click')
      expect(submenu(wrapper).exists()).toBe(true)
      expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(true) // the click opens, it does not run
      await wrapper.get('[data-testid="menu-item-standards-import"]').trigger('click')
      expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(false)
      await openView(wrapper)
      await wrapper.get('[data-testid="menu-item-view-standards"]').trigger('mouseenter')
      await wrapper.get('[data-testid="menu-item-standards-save"]').trigger('click')
      expect(seen).toEqual(['import', 'save'])
      expect(ctx.view.current.value).toBe('wbs-gantt')
    })

    it('opens with the right arrow and closes with the left arrow or Escape', async () => {
      const { wrapper } = await setup()
      await wrapper.get('[data-testid="menu-view"]').trigger('keydown', { key: 'ArrowDown' })
      await flushPromises()
      const list = wrapper.get('[data-testid="menu-view-list"]')
      await list.trigger('keydown', { key: 'ArrowDown' })
      expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-view-standards')
      await list.trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-standards-show')
      await submenu(wrapper).trigger('keydown', { key: 'ArrowDown' })
      expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-standards-import')
      await submenu(wrapper).trigger('keydown', { key: 'ArrowLeft' })
      expect(submenu(wrapper).exists()).toBe(false)
      expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(true)
      expect((document.activeElement as HTMLElement).dataset.testid).toBe('menu-item-view-standards')
      await list.trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      await submenu(wrapper).trigger('keydown', { key: 'Escape' })
      expect(submenu(wrapper).exists()).toBe(false)
      expect(wrapper.find('[data-testid="menu-view-list"]').exists()).toBe(true) // only the submenu closed
    })

    it('marks the entry when the standards are shown', async () => {
      const { wrapper, ctx } = await setup()
      ctx.view.setView('standards')
      await openView(wrapper)
      expect(wrapper.get('[data-testid="menu-item-view-standards"]').attributes('data-checked')).toBe('true')
    })
  })

  it('defines every view exactly once in the View menu', () => {
    const entries = MENUS.find((m) => m.id === 'view')!.entries.filter((e) => e.command === 'view.show')
    expect(entries.map((e) => (e.payload as { view: ViewId }).view)).toEqual(VIEWS.map((v) => v.id))
  })
})

describe('keyboard shortcuts', () => {
  function key(ctx: AppContext, init: KeyboardEventInit): KeyboardEvent {
    const off = installShortcuts(window, ctx)
    const event = new KeyboardEvent('keydown', { cancelable: true, bubbles: true, ...init })
    window.dispatchEvent(event)
    off()
    return event
  }

  it.each(['1', '2', '3', '4', '5', '6', '7', '8', '9'])('Ctrl+%s and Cmd+%s switch no view, and leave the browser alone (#364)', async (digit) => {
    const { ctx } = await startedContext()
    for (const init of [{ key: digit, ctrlKey: true }, { key: digit, metaKey: true }]) {
      expect(key(ctx, init).defaultPrevented).toBe(false)
    }
    expect(ctx.view.current.value).toBe('wbs-gantt')
  })

  it('works with Cmd on a Mac', async () => {
    const { ctx } = await startedContext()
    ctx.viewport.setVisibleWidth(840)
    key(ctx, { key: '=', metaKey: true })
    expect(ctx.viewport.scale.value).toBe('day')
  })

  it('ignores plain keys, Alt combinations and other Ctrl keys', async () => {
    const { ctx } = await startedContext()
    for (const init of [{ key: '2' }, { key: '2', ctrlKey: true, altKey: true }, { key: 'q', ctrlKey: true }, { key: 'j', ctrlKey: true }]) {
      expect(key(ctx, init).defaultPrevented).toBe(false)
    }
    expect(ctx.view.current.value).toBe('wbs-gantt')
  })

  it('zooms with Ctrl+=, Ctrl++, Ctrl+- and Ctrl+0', async () => {
    const { ctx } = await startedContext()
    ctx.viewport.setVisibleWidth(840)
    key(ctx, { key: '=', ctrlKey: true })
    expect(ctx.viewport.scale.value).toBe('day')
    key(ctx, { key: '-', ctrlKey: true })
    key(ctx, { key: '-', ctrlKey: true })
    expect(ctx.viewport.scale.value).toBe('month')
    key(ctx, { key: '+', ctrlKey: true, shiftKey: true })
    expect(ctx.viewport.scale.value).toBe('week')
    key(ctx, { key: '0', ctrlKey: true })
    expect(ctx.viewport.pxPerDay.value * 84).toBeCloseTo(840)
  })

  it('leaves the browser alone where the view has no time axis', async () => {
    const { ctx } = await startedContext()
    ctx.view.setView('wbs-only')
    const before = ctx.viewport.pxPerDay.value
    const event = key(ctx, { key: '=', ctrlKey: true })
    expect(event.defaultPrevented).toBe(false)
    expect(ctx.viewport.pxPerDay.value).toBe(before)
  })

  it('takes Ctrl+F only when a Find box is registered', async () => {
    const { ctx } = await startedContext()
    expect(key(ctx, { key: 'f', ctrlKey: true }).defaultPrevented).toBe(false)
    const focus = vi.fn()
    ctx.commands.on('find.focus', focus)
    expect(key(ctx, { key: 'f', ctrlKey: true }).defaultPrevented).toBe(true)
    expect(focus).toHaveBeenCalledOnce()
  })
})
