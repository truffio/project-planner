// The statement of work's edit client (#359): it reads sow_register as the register and sends
// register: "sow" on the row and column operations.
import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { example, startedContext } from '@/app/testing'
import type { Register, Snapshot } from '@/contract/snapshot'
import { sowView, toSow } from './sowEdits'

const reg = (id: string): Register => ({
  columns: [{ id: 'c', name: 'C' }],
  rows: [{ index: 0, kind: 'req', id, indent: 0, tags: {}, fingerprint: 'f', arranged: true }],
  counts: { requirements: 1, assumptions: 0, titles: 0, notes: 0 },
})

describe('the SOW edit client', () => {
  it('sees the statement of work as the register', () => {
    const snap = { register: reg('REQ-001'), sow_register: reg('SOW-001') } as unknown as Snapshot
    expect(sowView(snap).register.rows[0]!.id).toBe('SOW-001')
  })

  it('sees an empty register when the snapshot has no statement of work', () => {
    const snap = { register: reg('REQ-001') } as unknown as Snapshot
    expect(sowView(snap).register.rows).toEqual([])
    expect(sowView(snap).register.columns).toEqual([])
  })

  it.each(['add_row', 'set_row_text', 'delete_rows', 'move_rows', 'indent_rows', 'set_tag', 'add_column', 'rename_column', 'move_column', 'remove_column'])(
    'sends %s to the SOW outline',
    (op) => {
      expect(JSON.parse(toSow(JSON.stringify({ op, token: 't' })))).toEqual({ op, token: 't', register: 'sow' })
    },
  )

  it.each(['add_requirement', 'set_field', 'delete_requirement'])('leaves %s as it is (the record kind decides)', (op) => {
    const body = JSON.stringify({ op, kind: 'sow' })
    expect(toSow(body)).toBe(body)
  })

  it('sends requests through the app SOW client with register: "sow", and the main client without', async () => {
    const sent: Array<Record<string, unknown>> = []
    const fetchImpl = (async (_url: string, init: RequestInit) => {
      sent.push(JSON.parse(String(init.body)) as Record<string, unknown>)
      return new Response(JSON.stringify({ ok: true, created_id: 'clause' }), { status: 200 })
    }) as unknown as typeof fetch
    const { ctx } = await startedContext(example('renovation'), { edits: { fetchImpl, token: () => 'tok' } })
    expect(ctx.sowEdits.view.value?.register.rows).toEqual(ctx.snapshot.snapshot.value?.sow_register?.rows ?? [])
    void ctx.sowEdits.submit({ op: 'add_column', name: 'Clause' })
    await flushPromises()
    void ctx.edits.submit({ op: 'add_column', name: 'Owner' })
    await flushPromises()
    expect(sent.map((r) => [r.name, r.register])).toEqual([
      ['Clause', 'sow'],
      ['Owner', undefined],
    ])
  })
})
