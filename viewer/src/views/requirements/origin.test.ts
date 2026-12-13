import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { CONFIRMED, OWNER, PROPOSED, SOURCE } from '@/components/provenance/testkit'
import { registry } from '@/app/registry'
import type { Snapshot } from '@/contract/snapshot'
import RequirementsView from './RequirementsView.vue'

afterEach(() => {
  document.body.innerHTML = ''
})

/** One requirement or assumption of each origin kind, and one with none. */
function plan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const rec = (id: string) => snap.requirements.records.find((r) => r.id === id)!
  rec('L0-LIB-001').provenance = OWNER
  rec('L1-LIB-010').provenance = SOURCE
  rec('ASM-001').provenance = PROPOSED
  rec('L1-ELC-020').provenance = CONFIRMED
  delete rec('L1-LIB-011').provenance
  return snap
}

const statement = (wrapper: { get(s: string): { get(s: string): { attributes(n: string): string | undefined } } }, id: string) =>
  wrapper.get(`[data-testid=register-row][data-id="${id}"]`).get('[data-testid=register-statement]')

describe('register: origin of a statement', () => {
  it('marks a requirement or assumption with the origin of its record (read-only register)', async () => {
    const t = await startedContext(plan())
    const wrapper = mountWithContext(RequirementsView, t.ctx, { viewId: 'requirements' })
    await flushPromises()
    expect(statement(wrapper, 'L0-LIB-001').attributes('data-origin')).toBe('owner')
    expect(statement(wrapper, 'L1-LIB-010').attributes('data-origin')).toBe('source')
    expect(statement(wrapper, 'ASM-001').attributes('data-origin')).toBe('proposed')
    expect(statement(wrapper, 'L1-ELC-020').attributes('data-origin')).toBe('confirmed')
    expect(statement(wrapper, 'L1-LIB-011').attributes('data-origin')).toBeUndefined()
    expect(statement(wrapper, 'ASM-001').attributes('title')).toContain('Proposed by the assistant')
    wrapper.unmount()
  })

  it('marks it in the editable register too (statement cell), without losing the edit hint', async () => {
    const t = await startedContext(plan(), { edits: { token: () => 'tok' } })
    const Editable = registry.view('requirements')!
    const wrapper = mountWithContext(Editable, t.ctx, { viewId: 'requirements' })
    await flushPromises()
    const el = statement(wrapper, 'ASM-001')
    expect(el.attributes('data-origin')).toBe('proposed')
    expect(el.attributes('title')).toBe('Double-click to edit')
    expect(statement(wrapper, 'L0-LIB-001').attributes('data-origin')).toBe('owner')
    wrapper.unmount()
  })
})

describe('register: following the shared selection', () => {
  it('selects the row of a requirement revealed elsewhere (the proposed list), on mount and later', async () => {
    const t = await startedContext(plan())
    t.ctx.selection.reveal('ASM-001')
    const wrapper = mountWithContext(RequirementsView, t.ctx, { viewId: 'requirements' })
    await flushPromises()
    const selected = () => wrapper.findAll('[data-testid=register-row].selected').map((r) => r.attributes('data-key'))
    expect(selected()).toEqual(['ASM-001'])
    t.ctx.selection.reveal('L1-ELC-021')
    await flushPromises()
    expect(selected()).toEqual(['L1-ELC-021'])
    // a task is not a register row: the register keeps its selection
    t.ctx.selection.reveal('T-REWIRE')
    await flushPromises()
    expect(selected()).toEqual(['L1-ELC-021'])
    wrapper.unmount()
  })
})
