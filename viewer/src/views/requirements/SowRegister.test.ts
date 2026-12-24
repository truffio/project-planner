// The statement of work (#359): the register view on the SOW items (sow_register), registered as the
// 'sow' view, adding SOW items with + Element and sending its row operations with register: "sow".
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { registry } from '@/app/registry'
import type { Register, Requirement, Snapshot } from '@/contract/snapshot'
import SowRegister from './SowRegister.vue'
import { resetArrangeState } from './arrange/controller'

afterEach(() => {
  document.body.innerHTML = ''
  resetArrangeState()
})

const record = (id: string, statement: string): Requirement => ({
  id,
  kind: 'sow',
  level: null,
  requirement_type: null,
  statement,
  fields: {},
  file: 'requirements.yaml',
  line: 1,
  fingerprint: `fp-${id}`,
})

/** The renovation example with a statement of work: a title and two SOW items. */
function withSow(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const sow: Register = {
    columns: [{ id: 'clause', name: 'Clause' }],
    rows: [
      { index: 0, kind: 'title', text: 'Customer', indent: 0, tags: {}, fingerprint: 't0', arranged: true },
      { index: 1, kind: 'req', id: 'SOW-001', indent: 1, tags: { clause: '4.2' }, fingerprint: 'r1', arranged: true },
      { index: 2, kind: 'req', id: 'SOW-002', indent: 1, tags: {}, fingerprint: 'r2', arranged: true },
    ],
    counts: { requirements: 2, assumptions: 0, titles: 1, notes: 0 },
  }
  snap.sow_register = sow
  snap.requirements.records.push(record('SOW-001', 'The staff plan the season.'), record('SOW-002', 'Teams meet the regulation.'))
  return snap
}

async function mountSow(snap: Snapshot = withSow()) {
  const sent: Array<Record<string, unknown>> = []
  const fetchImpl = (async (_url: string, init: RequestInit) => {
    sent.push(JSON.parse(String(init.body)) as Record<string, unknown>)
    return new Response(JSON.stringify({ ok: true }), { status: 200 })
  }) as unknown as typeof fetch
  const env = await startedContext(snap, { edits: { token: () => 'tok', fetchImpl } })
  const wrapper = mountWithContext(SowRegister, env.ctx, { viewId: 'sow' })
  await flushPromises()
  return { ...env, wrapper, sent }
}

describe('the statement of work view', () => {
  it('is registered as the sow view', () => {
    expect(registry.view('sow')).toBe(SowRegister)
  })

  it('shows the SOW outline, not the requirements register', async () => {
    const m = await mountSow()
    const keys = m.wrapper.findAll('[data-testid=register-row]').map((r) => r.attributes('data-key'))
    expect(keys).toEqual(['r0', 'SOW-001', 'SOW-002'])
    expect(m.wrapper.text()).toContain('The staff plan the season.')
    expect(m.wrapper.text()).toContain('Clause')
    expect(m.wrapper.text()).toContain('2 SOW items · 1 title · 0 notes')
  })

  it('shows an empty statement of work when the snapshot has none', async () => {
    const m = await mountSow(example('renovation'))
    expect(m.wrapper.findAll('[data-testid=register-row]')).toHaveLength(0)
    expect(m.wrapper.get('[data-testid=register-empty]').text()).toBe('No statement-of-work items yet.')
  })

  it('offers SOW items, titles and notes in + Element', async () => {
    const m = await mountSow()
    const options = m.wrapper.findAll('[data-testid=register-add-type] option').map((o) => o.attributes('value'))
    expect(options).toEqual(['sow', 'title', 'note'])
  })

  it('sends its row operations to the SOW outline', async () => {
    const m = await mountSow()
    void m.ctx.sowEdits.submit({ op: 'set_tag', row: { id: 'SOW-002' }, column: 'clause', value: '5.1' })
    await flushPromises()
    expect(m.sent.at(-1)).toMatchObject({ op: 'set_tag', register: 'sow' })
  })

  it('offers title, note and SOW item in the row menu, and a change goes to the SOW outline (#344)', async () => {
    const m = await mountSow()
    await m.wrapper.get('[data-testid=register-row][data-key="r0"]').trigger('contextmenu', { clientX: 40, clientY: 40 })
    await flushPromises()
    const kinds = [...document.body.querySelectorAll<HTMLButtonElement>('[data-testid=register-menu-kind]')]
    expect(kinds.map((b) => [b.dataset.kind, b.disabled])).toEqual([
      ['title', true],
      ['note', false],
      ['sow', false],
    ])
    kinds[2]!.click()
    await flushPromises()
    expect(m.sent.at(-1)).toMatchObject({ op: 'change_kind', row: { index: 0, fingerprint: 't0' }, kind: 'sow', register: 'sow' })
  })
})
