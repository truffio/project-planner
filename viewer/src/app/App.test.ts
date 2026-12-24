import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import App from './App.vue'
import { createRegistry } from './registry'
import { example, mountWithContext, nextBuild, startedContext } from './testing'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

const FakeView = defineComponent({
  props: { viewId: { type: String, required: true } },
  setup: (props) => () => h('div', { 'data-testid': 'fake-view' }, props.viewId),
})

async function app(snapshot = example('renovation'), registry = createRegistry([])) {
  const t = await startedContext(snapshot)
  const wrapper = mountWithContext(App, t.ctx, { registry })
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper }
}

describe('App shell', () => {
  it('shows header, menu bar, a placeholder for a view nobody registered, and the status bar', async () => {
    const { wrapper } = await app()
    for (const id of ['header', 'menubar', 'statusbar']) expect(wrapper.find(`[data-testid="${id}"]`).exists()).toBe(true)
    expect(wrapper.get('[data-testid="view-placeholder"]').attributes('data-view')).toBe('wbs-gantt')
  })

  it('mounts the registered component for the current view with its id', async () => {
    const { wrapper, ctx } = await app(example('renovation'), createRegistry([{ views: { 'wbs-gantt': FakeView, 'wbs-only': FakeView } }]))
    expect(wrapper.get('[data-testid="fake-view"]').text()).toBe('wbs-gantt')
    ctx.view.setView('wbs-only')
    await flushPromises()
    expect(wrapper.get('[data-testid="fake-view"]').text()).toBe('wbs-only')
    ctx.view.setView('team-loading')
    await flushPromises()
    expect(wrapper.find('[data-testid="fake-view"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="view-placeholder"]').exists()).toBe(true)
  })

  it('does not remount the view when the snapshot updates', async () => {
    let mounts = 0
    const Counting = defineComponent({
      setup() {
        mounts++
        return () => h('div', 'x')
      },
    })
    const { wrapper, service } = await app(example('renovation'), createRegistry([{ views: { 'wbs-gantt': Counting } }]))
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(mounts).toBe(1)
    expect(wrapper.exists()).toBe(true)
  })

  it('mounts overlays and menu bar contributions', async () => {
    const Overlay = defineComponent({ setup: () => () => h('div', { 'data-testid': 'overlay' }) })
    const Find = defineComponent({ setup: () => () => h('div', { 'data-testid': 'find-box' }) })
    const { wrapper } = await app(example('renovation'), createRegistry([{ overlays: [Overlay], menubar: [Find] }]))
    expect(wrapper.find('[data-testid="overlay"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="menubar"] [data-testid="find-box"]').exists()).toBe(true)
  })

  it('shows the empty-folder state, with a link to the format guide', async () => {
    const { wrapper, ctx } = await app(example('empty'))
    expect(wrapper.get('[data-testid="body-state"]').text()).toContain('No plan found in this folder')
    await wrapper.get('[data-testid="open-format-guide"]').trigger('click')
    expect(ctx.toasts.toasts[0]!.text).toContain('not available yet')
    const guide = vi.fn()
    ctx.commands.on('help.formatGuide', guide)
    await wrapper.get('[data-testid="open-format-guide"]').trigger('click')
    expect(guide).toHaveBeenCalledOnce()
  })

  it('lets T12 replace the empty-folder state', async () => {
    const Empty = defineComponent({ setup: () => () => h('div', { 'data-testid': 'my-empty' }) })
    const { wrapper } = await app(example('empty'), createRegistry([{ states: { empty: Empty } }]))
    expect(wrapper.find('[data-testid="my-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="body-state"]').exists()).toBe(false)
  })

  it('shows recalculating before the first results exist', async () => {
    const placeholder = example('empty')
    placeholder.meta.state = 'recalculating'
    const { wrapper } = await app(placeholder)
    expect(wrapper.get('[data-testid="body-state"]').attributes('data-state')).toBe('building')
  })

  it('shows connecting, then unreachable, with no snapshot', async () => {
    const { createAppContext } = await import('./context')
    const { createFakeService, manualScheduler, memoryStorage } = await import('./testing')
    const service = createFakeService(example('renovation'))
    service.failNext(5)
    const ctx = createAppContext({ api: service.api, storage: memoryStorage(), schedule: manualScheduler().schedule })
    const wrapper = mountWithContext(App, ctx, { registry: createRegistry([]) })
    mounted.push(wrapper)
    expect(wrapper.get('[data-testid="body-state"]').attributes('data-state')).toBe('connecting')
    ctx.start()
    await flushPromises()
    expect(wrapper.get('[data-testid="body-state"]').attributes('data-state')).toBe('unreachable')
    ctx.stop()
  })

  it('shows the branch notice as a toast', async () => {
    const { wrapper, service } = await app()
    service.emit('branch', { branch: 'main', previous: 'agent/estimates-v2' })
    await flushPromises()
    expect(wrapper.get('[data-testid="toast"]').text()).toContain('Now showing branch main (was agent/estimates-v2)')
  })

  it('handles keyboard shortcuts while mounted, and stops after unmount', async () => {
    const { wrapper, ctx } = await app()
    ctx.viewport.setVisibleWidth(840)
    const before = ctx.viewport.scale.value
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '=', ctrlKey: true }))
    const zoomed = ctx.viewport.scale.value
    expect(zoomed).not.toBe(before)
    wrapper.unmount()
    mounted.pop()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '-', ctrlKey: true }))
    expect(ctx.viewport.scale.value).toBe(zoomed)
  })
})
