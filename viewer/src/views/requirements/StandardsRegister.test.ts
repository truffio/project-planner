// The industry standards (#363): the register view on the requirements of standards (std_register),
// registered as the 'standards' view, adding them with + Element and sending its row operations
// with register: "standards".
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { registry } from '@/app/registry'
import type { Snapshot } from '@/contract/snapshot'
import StandardsRegister from './StandardsRegister.vue'
import { resetArrangeState } from './arrange/controller'
import { withStandard } from './standardsFixture'

afterEach(() => {
  document.body.innerHTML = ''
  resetArrangeState()
})

async function mountStandards(snap: Snapshot = withStandard()) {
  const sent: Array<Record<string, unknown>> = []
  const fetchImpl = (async (_url: string, init: RequestInit) => {
    sent.push(JSON.parse(String(init.body)) as Record<string, unknown>)
    return new Response(JSON.stringify({ ok: true }), { status: 200 })
  }) as unknown as typeof fetch
  const env = await startedContext(snap, { edits: { token: () => 'tok', fetchImpl } })
  const wrapper = mountWithContext(StandardsRegister, env.ctx, { viewId: 'standards' })
  await flushPromises()
  return { ...env, wrapper, sent }
}

describe('the industry standards view', () => {
  it('is registered as the standards view', () => {
    expect(registry.view('standards')).toBe(StandardsRegister)
  })

  it('shows the standards outline, not the requirements register', async () => {
    const m = await mountStandards()
    const keys = m.wrapper.findAll('[data-testid=register-row]').map((r) => r.attributes('data-key'))
    expect(keys).toEqual(['r0', 'STD-001', 'STD-002'])
    expect(m.wrapper.text()).toContain('Every coach holds a first-aid certificate.')
    expect(m.wrapper.text()).toContain('2 requirements · 1 title · 0 notes')
    expect(m.wrapper.text()).not.toContain('assumption')
  })

  it('is empty by default, and says how to import a standard', async () => {
    const m = await mountStandards(example('renovation'))
    expect(m.wrapper.findAll('[data-testid=register-row]')).toHaveLength(0)
    expect(m.wrapper.get('[data-testid=register-empty]').text()).toContain('Import standard…')
  })

  it('offers requirements of a standard, titles and notes in + Element', async () => {
    const m = await mountStandards()
    const options = m.wrapper.findAll('[data-testid=register-add-type] option').map((o) => o.attributes('value'))
    expect(options).toEqual(['standard', 'title', 'note'])
  })

  it('sends its row operations to the standards outline', async () => {
    const m = await mountStandards()
    void m.ctx.stdEdits.submit({ op: 'set_tag', row: { id: 'STD-002' }, column: 'standard', value: 'Other' })
    await flushPromises()
    expect(m.sent.at(-1)).toMatchObject({ op: 'set_tag', register: 'standards' })
  })
})
