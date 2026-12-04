// The overlays together, on the real shell: the header and the menus open them, nothing blocks the view.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import App from '@/app/App.vue'
import { createRegistry } from '@/app/registry'
import { example, mountWithContext, startedContext } from '@/app/testing'
import columns from './columns'
import details from './details'
import notShown from './not-shown'
import projectInfo from './project-info'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function app(name: 'renovation' | 'bad-entries' = 'renovation') {
  const t = await startedContext(example(name))
  const wrapper = mountWithContext(App, t.ctx, { registry: createRegistry([columns, details, notShown, projectInfo]) })
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper }
}

describe('overlays on the shell', () => {
  it('Project info opens from the project name and from the Project menu', async () => {
    const { wrapper } = await app()
    await wrapper.get('[data-testid="project-name"]').trigger('click')
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(true)
    await wrapper.get('[data-testid="project-info-close"]').trigger('click')
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(false)
    await wrapper.get('[data-testid="menu-project"]').trigger('click')
    await wrapper.get('[data-testid="menu-item-project-info"]').trigger('click')
    expect(wrapper.find('[data-testid="project-info"]').exists()).toBe(true)
  })

  it('the status chip opens the not-shown list ("2 items not shown")', async () => {
    const { wrapper } = await app('bad-entries')
    const chip = wrapper.get('[data-testid="status-chip"]')
    expect(chip.attributes('data-state')).toBe('not-shown')
    expect(chip.text()).toContain('2 items not shown')
    await chip.trigger('click')
    expect(wrapper.findAll('[data-testid="not-shown-entry"]')).toHaveLength(2)
    // nothing covers the view: no backdrop, the body is still there
    expect(wrapper.find('[data-testid="columns-backdrop"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="app-body"]').attributes('data-body')).toBe('view')
    await chip.trigger('click') // the chip toggles it
    expect(wrapper.find('[data-testid="not-shown"]').exists()).toBe(false)
  })

  it('View ▸ Columns… opens the dialog', async () => {
    const { wrapper } = await app()
    await wrapper.get('[data-testid="menu-view"]').trigger('click')
    await wrapper.get('[data-testid="menu-item-columns"]').trigger('click')
    expect(wrapper.find('[data-testid="columns-dialog"]').exists()).toBe(true)
  })

  it('Esc closes the most recent overlay first', async () => {
    const { wrapper, ctx } = await app()
    ctx.commands.run('details.open', { id: 'T-SURVEY' })
    await flushPromises()
    ctx.commands.run('columns.open')
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="columns-dialog"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(true)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
  })
})
