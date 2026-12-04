import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '@/app/App.vue'
import { createRegistry } from '@/app/registry'
import { example, mountWithContext, nextBuild, startedContext } from '@/app/testing'
import empty from './empty'
import { FORMAT_GUIDE_URL } from './empty/guide'
import recalculating from './recalculating'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

async function app(name: 'empty' | 'renovation' = 'empty') {
  const t = await startedContext(example(name))
  const wrapper = mountWithContext(App, t.ctx, { registry: createRegistry([empty, recalculating]) })
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper }
}

describe('empty folder', () => {
  it('says "No plan found in this folder", explains what to do and links to the format guide', async () => {
    const { wrapper } = await app()
    const state = wrapper.get('[data-testid="empty-folder"]')
    expect(state.get('h2').text()).toBe('No plan found in this folder')
    expect(state.text()).toContain('Ask an agent to create a plan')
    expect(state.text()).toContain('The viewer keeps watching: the plan appears as soon as files are added.')
    const link = wrapper.get('[data-testid="open-format-guide"]')
    expect(link.attributes('href')).toBe(FORMAT_GUIDE_URL)
    expect(FORMAT_GUIDE_URL).toMatch(/docs\/format\/guide\.md$/)
    expect(wrapper.get('[data-testid="status-chip"]').attributes('data-state')).toBe('empty')
  })

  it('switches to the plan by itself when files appear', async () => {
    const { wrapper, service } = await app()
    expect(wrapper.find('[data-testid="empty-folder"]').exists()).toBe(true)
    const plan = nextBuild(example('renovation'), 1)
    service.serve(plan)
    service.emit('recalculating', { reason: 'files_changed', files: ['plan.yaml'] })
    service.emit('ready', { snapshot_id: plan.meta.snapshot_id, state: plan.meta.state })
    await flushPromises()
    expect(wrapper.find('[data-testid="empty-folder"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="app-body"]').attributes('data-body')).toBe('view')
    expect(wrapper.get('[data-testid="project-name"]').text()).toContain('Library renovation')
  })

  it('opens the guide from Help ▸ Plan format guide… too', async () => {
    const { ctx } = await app('renovation')
    const open = vi.spyOn(window, 'open').mockImplementation(() => null)
    expect(ctx.run('help.formatGuide')).toBe(true)
    expect(open).toHaveBeenCalledWith(FORMAT_GUIDE_URL, '_blank', 'noopener,noreferrer')
  })
})

describe('recalculating', () => {
  it('shows a thin non-blocking line while a build is under way, and the previous results stay', async () => {
    const { wrapper, service, ctx } = await app('renovation')
    expect(wrapper.find('[data-testid="recalculating-bar"]').exists()).toBe(false)
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    await flushPromises()
    expect(wrapper.find('[data-testid="recalculating-bar"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="status-chip"]').attributes('data-state')).toBe('recalculating')
    expect(wrapper.get('[data-testid="app-body"]').attributes('data-body')).toBe('view') // results still shown
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(wrapper.find('[data-testid="recalculating-bar"]').exists()).toBe(false)
    expect(ctx.snapshot.pending.value).toBe(false)
  })

  it('shows it during the first build too, next to the shell message', async () => {
    const placeholder = example('renovation')
    placeholder.project = null
    placeholder.meta.state = 'recalculating'
    placeholder.rows = []
    const t = await startedContext(placeholder)
    const wrapper = mountWithContext(App, t.ctx, { registry: createRegistry([empty, recalculating]) })
    mounted.push(wrapper)
    await flushPromises()
    expect(wrapper.get('[data-testid="app-body"]').attributes('data-body')).toBe('building')
    expect(wrapper.find('[data-testid="recalculating-bar"]').exists()).toBe(true)
  })
})
