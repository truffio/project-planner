// The edit clients of the statement of work (#359) and of the industry standards (#363): each
// reads its outline as the register and sends its `register` on the row and column operations.
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { example, startedContext } from '@/app/testing'
import type { Register, Snapshot } from '@/contract/snapshot'
import { outlineView, toOutline } from './outlineEdits'

const reg = (id: string): Register => ({
  columns: [{ id: 'c', name: 'C' }],
  rows: [{ index: 0, kind: 'req', id, indent: 0, tags: {}, fingerprint: 'f', arranged: true }],
  counts: { requirements: 1, assumptions: 0, titles: 0, notes: 0 },
})

describe('the outline edit clients', () => {
  it('see their outline as the register', () => {
    const snap = { register: reg('REQ-001'), sow_register: reg('SOW-001'), std_register: reg('STD-001') } as unknown as Snapshot
    expect(outlineView(snap, 'sow').register.rows[0]!.id).toBe('SOW-001')
    expect(outlineView(snap, 'standards').register.rows[0]!.id).toBe('STD-001')
  })

  it.each(['sow', 'standards'] as const)('see an empty register when the snapshot has no %s outline', (outline) => {
    const snap = { register: reg('REQ-001') } as unknown as Snapshot
    expect(outlineView(snap, outline).register.rows).toEqual([])
    expect(outlineView(snap, outline).register.columns).toEqual([])
  })

  it.each(['add_row', 'set_row_text', 'delete_rows', 'move_rows', 'indent_rows', 'set_tag', 'add_column', 'rename_column', 'move_column', 'remove_column'])(
    'send %s to their outline',
    (op) => {
      expect(JSON.parse(toOutline(JSON.stringify({ op, token: 't' }), 'sow'))).toEqual({ op, token: 't', register: 'sow' })
      expect(JSON.parse(toOutline(JSON.stringify({ op }), 'standards'))).toEqual({ op, register: 'standards' })
    },
  )

  it.each(['add_requirement', 'set_field', 'delete_requirement'])('leave %s as it is (the record kind decides)', (op) => {
    const body = JSON.stringify({ op, kind: 'standard' })
    expect(toOutline(body, 'standards')).toBe(body)
  })

  it('send requests through the app clients with their register, and the main client without', async () => {
    const sent: Array<Record<string, unknown>> = []
    const fetchImpl = (async (_url: string, init: RequestInit) => {
      sent.push(JSON.parse(String(init.body)) as Record<string, unknown>)
      return new Response(JSON.stringify({ ok: true, created_id: 'clause' }), { status: 200 })
    }) as unknown as typeof fetch
    const { ctx } = await startedContext(example('renovation'), { edits: { fetchImpl, token: () => 'tok' } })
    expect(ctx.sowEdits.view.value?.register.rows).toEqual(ctx.snapshot.snapshot.value?.sow_register?.rows ?? [])
    expect(ctx.stdEdits.view.value?.register.rows).toEqual(ctx.snapshot.snapshot.value?.std_register?.rows ?? [])
    void ctx.sowEdits.submit({ op: 'add_column', name: 'Clause' })
    await flushPromises()
    void ctx.stdEdits.submit({ op: 'add_column', name: 'Standard' })
    await flushPromises()
    void ctx.edits.submit({ op: 'add_column', name: 'Owner' })
    await flushPromises()
    expect(sent.map((r) => [r.name, r.register])).toEqual([
      ['Clause', 'sow'],
      ['Standard', 'standards'],
      ['Owner', undefined],
    ])
  })
})
