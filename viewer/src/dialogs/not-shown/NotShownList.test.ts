import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, nextBuild, startedContext } from '@/app/testing'
import { cleanupOverlays, mountOverlay } from '../shared/testkit'
import NotShownList from './NotShownList.vue'
import { describeProblem } from './problems'

cleanupOverlays()

async function setup() {
  const t = await startedContext(example('bad-entries'))
  const wrapper = mountOverlay(NotShownList, t.ctx)
  const open = async () => {
    t.ctx.commands.run('notShown.open')
    await flushPromises()
  }
  const entries = () =>
    wrapper.findAll('[data-testid="not-shown-entry"]').map((e) => ({
      text: e.text().replace(/\s+/g, ' '),
      fallback: e.attributes('data-fallback'),
    }))
  return { ...t, wrapper, open, entries }
}

describe('items not shown', () => {
  it('lists file, line, item, problem, expected and what was done instead', async () => {
    const { wrapper, open, entries } = await setup()
    await open()
    expect(wrapper.get('[data-testid="not-shown"] h2').text()).toBe('2 items are not shown')
    const [dep, cal] = entries()
    expect(dep!.text).toContain('wbs/20-construction.yaml:41')
    expect(dep!.text).toContain('T-CARPENTRY Carpentry and shelving')
    expect(dep!.text).toContain('depends_on: T-PAINT')
    expect(dep!.text).toContain('depends on "T-PAINT", which doesn\'t exist')
    expect(dep!.text).toContain('Expected: the ID of a task or milestone in this plan')
    expect(dep!.text).toContain('Left out dependency ignored')
    expect(dep!.fallback).toBe('left_out')
    expect(cal!.text).toContain('plan.yaml:9')
    expect(cal!.text).toContain('Calendar')
    expect(cal!.text).toContain('hours_per_day: 25')
    expect(cal!.text).toContain('hours per day must be at most 24')
    expect(cal!.text).toContain('Default used default of 8 h used until fixed')
    expect(cal!.fallback).toBe('default_used')
  })

  it('opens from the status chip command and does not cover the panes (non-modal)', async () => {
    const { wrapper, open } = await setup()
    await open()
    expect(wrapper.find('[data-testid="columns-backdrop"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="not-shown"]').attributes('role')).toBe('dialog')
    expect(wrapper.get('[data-testid="not-shown"]').attributes('aria-modal')).toBeUndefined()
  })

  it('updates by itself when a file is fixed, with no action in the viewer', async () => {
    const { ctx, service, open, entries, wrapper } = await setup()
    await open()
    expect(entries()).toHaveLength(2)
    service.serve(nextBuild(example('bad-entries'), 2, (s) => void (s.problems = s.problems.filter((p) => p.code !== 'DEP_UNKNOWN_ID'))))
    await ctx.snapshot.refresh()
    expect(entries()).toHaveLength(1)
    expect(wrapper.get('[data-testid="not-shown"] h2').text()).toBe('1 item is not shown')
    service.serve(nextBuild(example('bad-entries'), 3, (s) => void (s.problems = [])))
    await ctx.snapshot.refresh()
    expect(entries()).toHaveLength(0)
    expect(wrapper.get('[data-testid="not-shown-empty"]').text()).toContain('in use')
    // and a new problem appears live too
    service.serve(nextBuild(example('bad-entries'), 4))
    await ctx.snapshot.refresh()
    expect(entries()).toHaveLength(2)
  })

  it('closes on Esc, ✕ and a click outside', async () => {
    const { wrapper, open } = await setup()
    await open()
    await wrapper.get('[data-testid="not-shown-close"]').trigger('click')
    expect(wrapper.find('[data-testid="not-shown"]').exists()).toBe(false)
    await open()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-testid="not-shown"]').exists()).toBe(false)
    await open()
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[data-testid="not-shown"]').exists()).toBe(false)
  })
})

describe('describeProblem', () => {
  it('copes with an entry that belongs to no item and has no line', () => {
    const v = describeProblem({
      code: 'FILE_UNREADABLE',
      file: 'wbs/bad.yaml',
      line: null,
      item: null,
      item_name: null,
      field: null,
      value: null,
      message: 'the file could not be read',
      expected: null,
      fallback: 'left_out',
      fallback_text: 'file left out',
    })
    expect(v.where).toBe('wbs/bad.yaml')
    expect(v.item).toBeNull()
    expect(v.entry).toBeNull()
    expect(v.fallbackLabel).toBe('Left out')
  })
})
