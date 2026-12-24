// TO #193: an agent changes an item while the owner is editing it. The owner's save must carry the
// fingerprint the item had when the owner started, so the service answers 409 instead of
// overwriting the agent's change. (Found in the R13 hands-on check: the saves used the newest
// fingerprint from the snapshot and silently replaced the agent's text.)
import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import type { Snapshot } from '@/contract/snapshot'
import { cleanupRegister, mountRegister, press, type, type Mounted } from './testkit'

cleanupRegister()

/** Deliver the next snapshot, as the service does after an agent wrote a file. */
async function agentChanges(m: Mounted, change: (s: Snapshot) => void): Promise<void> {
  const next = structuredClone(m.ctx.snapshot.snapshot.value!)
  next.meta.snapshot_id = `${next.meta.snapshot_id}-agent`
  change(next)
  m.service.serve(next)
  m.service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
  await flushPromises()
}

const recordOf = (m: Mounted, id: string) => m.ctx.snapshot.snapshot.value!.requirements.records.find((r) => r.id === id)!

function changeRecord(id: string, statement: string) {
  return (s: Snapshot) => {
    const r = s.requirements.records.find((x) => x.id === id)!
    r.statement = statement
    r.fingerprint = 'agent0000000'
  }
}

describe('saving after an agent changed the same item (TO #193)', () => {
  it('the statement edited in the row is saved against the fingerprint from when editing started', async () => {
    const m = await mountRegister()
    const before = recordOf(m, 'L1-LIB-010').fingerprint
    await m.row('L1-LIB-010').get('[data-testid=register-statement]').trigger('dblclick')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=statement-input]').element as HTMLTextAreaElement
    await type(input, 'Owner text.')
    await agentChanges(m, changeRecord('L1-LIB-010', 'Agent text.'))
    await press(input, 'Enter')
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({ op: 'set_field', id: 'L1-LIB-010', fingerprint: before })
    expect(before).not.toBe('agent0000000')
  })

  it('a field in the details panel is saved against the fingerprint from when the owner focused it', async () => {
    const m = await mountRegister()
    const before = recordOf(m, 'L1-LIB-010').fingerprint
    await m.row('L1-LIB-010').trigger('dblclick')
    await flushPromises()
    const field = m.panel.get(`[data-testid="field-editor-statement"]`).element as HTMLTextAreaElement
    field.dispatchEvent(new Event('focus'))
    await type(field, 'Owner text.')
    await agentChanges(m, changeRecord('L1-LIB-010', 'Agent text.'))
    field.dispatchEvent(new Event('blur'))
    await flushPromises()
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({ op: 'set_field', id: 'L1-LIB-010', field: 'statement', fingerprint: before })
  })

  it('a field not being edited follows the agent, and a later save uses the new fingerprint', async () => {
    const m = await mountRegister()
    await m.row('L1-LIB-010').trigger('dblclick')
    await flushPromises()
    await agentChanges(m, changeRecord('L1-LIB-010', 'Agent text.'))
    const field = m.panel.get(`[data-testid="field-editor-statement"]`).element as HTMLTextAreaElement
    expect(field.value).toBe('Agent text.')
    field.dispatchEvent(new Event('focus'))
    await type(field, 'Owner text after reading the agent.')
    field.dispatchEvent(new Event('blur'))
    await flushPromises()
    expect(m.sent[0]).toMatchObject({ op: 'set_field', fingerprint: 'agent0000000' })
  })

  it('a tag is saved against the row fingerprint from when editing started', async () => {
    const m = await mountRegister()
    const row = m.ctx.snapshot.snapshot.value!.register.rows.find((r) => r.id === 'L1-LIB-010')!
    const before = row.fingerprint
    const cell = m.row('L1-LIB-010').findAll('[data-testid=tag-cell]')[0]!
    await cell.trigger('click')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=tag-input]').element as HTMLInputElement
    await type(input, 'Owner tag')
    await agentChanges(m, (s) => {
      const r = s.register.rows.find((x) => x.id === 'L1-LIB-010')!
      r.fingerprint = 'agentrow0000'
    })
    await press(input, 'Enter')
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', row: { index: row.index, fingerprint: before } })
  })

  it("the owner's own save does not make a field already being edited conflict once the snapshot arrives (R14)", async () => {
    // Found by R14: the panel took the record's fingerprint on focus, before the snapshot showed the
    // owner's own row save; that save's new fingerprint was forgotten when the snapshot arrived, so
    // leaving the field answered 409 "changed by someone else".
    const m = await mountRegister({
      answer: (_sent, n) => (n === 0 ? { body: { ok: true, requirements: [{ id: 'L1-LIB-010', fingerprint: 'own000000001' }] } } : {}),
    })
    const before = recordOf(m, 'L1-LIB-010').fingerprint
    await m.row('L1-LIB-010').trigger('dblclick')
    await flushPromises()
    await m.row('L1-LIB-010').get('[data-testid=register-statement]').trigger('dblclick')
    await flushPromises()
    const cell = m.row('L1-LIB-010').get('[data-testid=statement-input]').element as HTMLTextAreaElement
    await type(cell, 'Owner text in the row.')
    await press(cell, 'Enter')
    await flushPromises()
    expect(m.sent[0]).toMatchObject({ op: 'set_field', id: 'L1-LIB-010', fingerprint: before })

    const field = m.panel.get(`[data-testid="field-editor-statement"]`).element as HTMLTextAreaElement
    field.dispatchEvent(new Event('focus'))
    await type(field, 'Owner text in the panel.')
    await agentChanges(m, (s) => {
      const r = s.requirements.records.find((x) => x.id === 'L1-LIB-010')!
      r.statement = 'Owner text in the row.'
      r.fingerprint = 'own000000001'
    })
    field.dispatchEvent(new Event('blur'))
    await flushPromises()
    expect(m.sent).toHaveLength(2)
    expect(m.sent[1]).toMatchObject({ op: 'set_field', id: 'L1-LIB-010', fingerprint: 'own000000001' })
  })
})
