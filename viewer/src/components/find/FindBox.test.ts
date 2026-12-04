import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { handleShortcut } from '@/app/shortcuts'
import FindBox from './FindBox.vue'

const mounted: VueWrapper[] = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function box() {
  const t = await startedContext(example('renovation'))
  const wrapper = mountWithContext(FindBox, t.ctx)
  mounted.push(wrapper)
  await flushPromises()
  return { ...t, wrapper }
}

async function type(w: VueWrapper, text: string) {
  const input = w.get('[data-testid="find-input"]')
  ;(input.element as HTMLInputElement).value = text
  await input.trigger('input')
  await nextTick()
}

describe('Find box', () => {
  it('lists matches by name and by ID', async () => {
    const { wrapper } = await box()
    await type(wrapper, 'rewir')
    expect(wrapper.findAll('[data-testid="find-result"]').map((r) => r.attributes('data-row-id'))).toEqual(['T-REWIRE'])
    expect(wrapper.get('[data-testid="find-result"]').text()).toContain('Electrical rewiring')
    await type(wrapper, 'T-REWIRE')
    expect(wrapper.findAll('[data-testid="find-result"]').map((r) => r.attributes('data-row-id'))).toEqual(['T-REWIRE'])
  })

  it('says when nothing matches', async () => {
    const { wrapper } = await box()
    await type(wrapper, 'zzz')
    expect(wrapper.get('[data-testid="find-empty"]').text()).toBe('No match')
    expect(wrapper.findAll('[data-testid="find-result"]')).toHaveLength(0)
  })

  it('choosing a match selects it and reveals it (its collapsed groups expand)', async () => {
    const { wrapper, ctx } = await box()
    ctx.viewport.collapseAll()
    await type(wrapper, 'rewir')
    await wrapper.get('[data-testid="find-result"]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-REWIRE')
    expect(ctx.selection.revealRequest.value?.id).toBe('T-REWIRE')
    expect(ctx.viewport.isCollapsed('G-BUILD')).toBe(false)
    expect(ctx.viewport.isCollapsed('G-ALL')).toBe(false)
    expect(ctx.viewport.isCollapsed('G-DESIGN')).toBe(true)
    expect(wrapper.find('[data-testid="find-results"]').exists()).toBe(false)
  })

  it('works from the keyboard: arrows move, Enter chooses, Escape closes', async () => {
    const { wrapper, ctx } = await box()
    await type(wrapper, 'permit')
    const input = wrapper.get('[data-testid="find-input"]')
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(wrapper.findAll('[data-testid="find-result"]')[1]!.classes()).toContain('active')
    await input.trigger('keydown', { key: 'Enter' })
    expect(ctx.selection.selectedId.value).toBe('G-DESIGN')
    await type(wrapper, 'per')
    await input.trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-testid="find-results"]').exists()).toBe(false)
  })

  it('takes Ctrl+F (find.focus)', async () => {
    const { wrapper, ctx } = await box()
    expect(ctx.commands.has('find.focus')).toBe(true)
    const taken = handleShortcut({ key: 'f', ctrlKey: true, metaKey: false, shiftKey: false, altKey: false }, ctx)
    expect(taken).toBe(true)
    expect(document.activeElement).toBe(wrapper.get('[data-testid="find-input"]').element)
    wrapper.unmount()
    mounted.splice(0)
    expect(ctx.commands.has('find.focus')).toBe(false)
  })
})
