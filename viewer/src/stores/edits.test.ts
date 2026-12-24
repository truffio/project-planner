// The edit client against a mocked POST /api/edit: queue order, optimistic display, rollback on 400,
// conflict event on 409, resending with "Saving…" on 503, fingerprints from 200 answers.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import type { EditRequest } from '@/contract/edit'
import type { Snapshot } from '@/contract/snapshot'
import { example, nextBuild, startedContext } from '@/app/testing'
import { MAX_MISSES, reflectedIn, retryDelayMs, readEditToken, rowTransform, type EditDraft, type EditSpec } from './edits'

afterEach(() => {
  document.head.innerHTML = ''
})

interface Reply {
  status: number
  body?: unknown
  headers?: Record<string, string>
}

/** A fake fetch: answers come from `reply(request, n)`, or are held until `release()` when `hold` is set. */
function fakeFetch(reply: (request: EditRequest, n: number) => Reply | Error) {
  const calls: EditRequest[] = []
  const waiting: Array<() => void> = []
  let hold = false
  const impl = (async (_url: string, init: RequestInit) => {
    const request = JSON.parse(String(init.body)) as EditRequest
    calls.push(request)
    if (hold) await new Promise<void>((resolve) => waiting.push(resolve))
    const r = reply(request, calls.length)
    if (r instanceof Error) throw r
    return new Response(JSON.stringify(r.body ?? { ok: true }), { status: r.status, headers: r.headers })
  }) as unknown as typeof fetch
  return {
    impl,
    calls,
    holdAnswers: () => void (hold = true),
    /** Let the oldest held request be answered. */
    release: () => waiting.shift()?.(),
  }
}

async function setup(reply: (request: EditRequest, n: number) => Reply | Error = () => ({ status: 200 }), token: string | null = 'tok') {
  const fetcher = fakeFetch(reply)
  const t = await startedContext(example('renovation'), { edits: { fetchImpl: fetcher.impl, token: () => token } })
  return { ...t, fetcher, edits: t.ctx.edits }
}

const rows = (s: Awaited<ReturnType<typeof setup>>) => s.ctx.snapshot.snapshot.value!.register.rows
const tagSpec = (index: number, fingerprint: string, value: string | null): EditSpec => ({
  op: 'set_tag',
  row: { index, fingerprint },
  column: 'origin',
  value,
})

describe('queue', () => {
  it('sends edits one at a time, in the order submitted, each only after the previous answer', async () => {
    const s = await setup((_r, n) => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: `fp${n}` }] } }))
    s.fetcher.holdAnswers()
    const results = [
      s.edits.submit(tagSpec(6, 'a', 'one')),
      s.edits.submit(tagSpec(7, 'b', 'two')),
      s.edits.submit({ op: 'add_column', name: 'Owner' }),
    ]
    await flushPromises()
    expect(s.fetcher.calls).toHaveLength(1)
    expect(s.edits.saving.value).toBe(true)
    expect(s.edits.pending.value).toBe(3)
    s.fetcher.release()
    await flushPromises()
    expect(s.fetcher.calls).toHaveLength(2)
    s.fetcher.release()
    await flushPromises()
    s.fetcher.release()
    await flushPromises()
    expect(s.fetcher.calls.map((c) => c.op)).toEqual(['set_tag', 'set_tag', 'add_column'])
    expect((await Promise.all(results)).map((r) => r.status)).toEqual(['ok', 'ok', 'ok'])
    expect(s.edits.saving.value).toBe(false)
    expect(s.edits.lastSavedAt.value).not.toBeNull()
  })

  it('sends the token read from the page, to the relative api/edit url', async () => {
    document.head.innerHTML = '<meta name="planner-edit-token" content="from-page">'
    expect(readEditToken()).toBe('from-page')
    const urls: string[] = []
    const impl = (async (url: string, init: RequestInit) => {
      urls.push(url)
      expect(init.method).toBe('POST')
      return new Response(JSON.stringify({ ok: true }), { status: 200 })
    }) as unknown as typeof fetch
    const t = await startedContext(example('renovation'), { edits: { fetchImpl: impl } })
    expect(t.ctx.edits.canEdit()).toBe(true)
    await t.ctx.edits.submit({ op: 'add_column', name: 'Owner' })
    expect(urls).toEqual(['api/edit'])
  })

  it('without a token nothing is sent and the result is forbidden', async () => {
    const s = await setup(() => ({ status: 200 }), null)
    expect(s.edits.canEdit()).toBe(false)
    const r = await s.edits.submit({ op: 'add_column', name: 'Owner' })
    expect(r.status).toBe('forbidden')
    expect(s.fetcher.calls).toHaveLength(0)
  })

  it('reports a network failure as failed, undoes the display and goes on with the next edit', async () => {
    const s = await setup((_r, n) => (n === 1 ? new Error('offline') : { status: 200 }))
    const first = s.edits.submit(tagSpec(6, 'a', 'x'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'x') })
    const second = s.edits.submit(tagSpec(7, 'b', 'y'))
    expect(await first).toEqual({ status: 'failed', message: 'offline' })
    expect((await second).status).toBe('ok')
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe(rows(s)[6]!.tags.origin)
  })
})

describe('optimistic display and reconciling', () => {
  it('shows the edit at once, keeps it after 200 and replaces it with the next snapshot', async () => {
    const s = await setup()
    s.fetcher.holdAnswers()
    const before = rows(s)[6]!.tags.origin
    expect(before).toBeUndefined()
    const done = s.edits.submit(tagSpec(6, 'a', 'RFT'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'RFT') })
    await flushPromises()
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('RFT')
    expect(rows(s)[6]!.tags.origin).toBeUndefined() // the snapshot itself is untouched
    s.fetcher.release()
    await done
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('RFT') // 200: still shown
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void (snap.register.rows[6]!.tags.origin = 'RFT')))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register).toBe(s.ctx.snapshot.snapshot.value!.register) // reconciled: nothing on top
  })

  it('drops the edit at once when a snapshot that arrived during the request already holds it', async () => {
    // the answer names the row written, with its new fingerprint: the snapshot shows it
    const s = await setup(() => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: 'tagged' }] } }))
    s.fetcher.holdAnswers()
    const done = s.edits.submit(tagSpec(6, 'a', 'RFT'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'RFT') })
    await flushPromises()
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void Object.assign(snap.register.rows[6]!, { fingerprint: 'tagged', tags: { origin: 'RFT' } })))
    await s.ctx.snapshot.refresh()
    s.fetcher.release()
    await done
    expect(s.edits.view.value!.register).toBe(s.ctx.snapshot.snapshot.value!.register)
  })

  // A build that was running when the edit was written arrives after the answer, without the edit
  // (TO #183, TO #203 under load): the display must not go back to the old data.
  const tagged = () => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: 'tagged' }] } })
  const showsTag = (snap: Snapshot) => void Object.assign(snap.register.rows[6]!, { fingerprint: 'tagged', tags: { origin: 'RFT' } })
  const tagRFT = { optimistic: (d: EditDraft) => void (d.register.rows[6]!.tags.origin = 'RFT') }

  it('keeps the edit when a snapshot that was built before it was written arrives after the answer', async () => {
    const s = await setup(tagged)
    await s.edits.submit(tagSpec(6, 'a', 'RFT'), tagRFT)
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void (snap.register.rows[7]!.tags.origin = 'other change')))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('RFT')
    expect(s.edits.view.value!.register.rows[7]!.tags.origin).toBe('other change')
    s.service.serve(nextBuild(example('renovation'), 3, showsTag))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register).toBe(s.ctx.snapshot.snapshot.value!.register)
  })

  it('keeps the edit when a snapshot without it arrives while the request is out', async () => {
    const s = await setup(tagged)
    s.fetcher.holdAnswers()
    const done = s.edits.submit(tagSpec(6, 'a', 'RFT'), tagRFT)
    await flushPromises()
    s.service.serve(nextBuild(example('renovation'), 2))
    await s.ctx.snapshot.refresh()
    s.fetcher.release()
    await done
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('RFT')
  })

  it('a snapshot that shows a later edit holds every earlier one: their displays go too', async () => {
    const s = await setup((request) => ({ status: 200, body: { ok: true, rows: [{ index: request.op === 'set_tag' && 'index' in request.row ? request.row.index : 0, fingerprint: 'w' }] } }))
    await s.edits.submit(tagSpec(6, 'a', 'one'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'one') })
    await s.edits.submit(tagSpec(7, 'b', 'two'), { optimistic: (d) => void (d.register.rows[7]!.tags.origin = 'two') })
    // row 7 shows the second edit; row 6 does not show the first (it was written again since)
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void Object.assign(snap.register.rows[7]!, { fingerprint: 'w', tags: { origin: 'two' } })))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register).toBe(s.ctx.snapshot.snapshot.value!.register)
  })

  it(`gives up on an edit after ${MAX_MISSES} snapshots that do not show it (somebody else changed the row)`, async () => {
    const s = await setup(tagged)
    await s.edits.submit(tagSpec(6, 'a', 'RFT'), tagRFT)
    for (let build = 2; build < 2 + MAX_MISSES; build++) {
      expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('RFT')
      s.service.serve(nextBuild(example('renovation'), build, (snap) => void (snap.register.rows[6]!.tags.origin = 'theirs')))
      await s.ctx.snapshot.refresh()
    }
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('theirs')
  })

  it('uses the witness given with the edit when the answer names nothing written', async () => {
    const s = await setup()
    const shown = (d: EditDraft) => d.register.rows[0]!.id === 'L1-LIB-010'
    await s.edits.submit(
      { op: 'move_rows', rows: [{ index: 2, fingerprint: 'x' }], after: null },
      { optimistic: (d) => void d.register.rows.unshift(...d.register.rows.splice(2, 1)), reflected: shown },
    )
    s.service.serve(nextBuild(example('renovation'), 2))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register.rows[0]!.id).toBe('L1-LIB-010') // not shown yet: still on screen
    s.service.serve(nextBuild(example('renovation'), 3, (snap) => void snap.register.rows.unshift(...snap.register.rows.splice(2, 1))))
    await s.ctx.snapshot.refresh()
    expect(s.edits.view.value!.register).toBe(s.ctx.snapshot.snapshot.value!.register)
  })

  it('applies queued edits in order on top of the snapshot', async () => {
    const s = await setup()
    s.fetcher.holdAnswers()
    void s.edits.submit(tagSpec(6, 'a', 'one'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'one') })
    void s.edits.submit(tagSpec(6, 'a', 'two'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'two') })
    await flushPromises()
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('two')
  })

  it('rolls back on 400 and shows the message', async () => {
    const s = await setup(() => ({ status: 400, body: { problem: { code: 'INDENT_NOT_ALLOWED', message: 'Too deep.' } } }))
    const done = s.edits.submit({ op: 'indent_rows', rows: [{ index: 3, fingerprint: 'x' }], delta: 1 }, { optimistic: (d) => void (d.register.rows[3]!.indent += 1) })
    expect(s.edits.view.value!.register.rows[3]!.indent).toBe(rows(s)[3]!.indent + 1)
    const r = await done
    expect(r).toEqual({ status: 'rejected', problem: { code: 'INDENT_NOT_ALLOWED', message: 'Too deep.' } })
    expect(s.edits.view.value!.register.rows[3]!.indent).toBe(rows(s)[3]!.indent)
    expect(s.ctx.toasts.toasts.map((t) => t.text)).toContain('Too deep.')
  })

  it('403 asks for a reload and undoes the edit', async () => {
    const s = await setup(() => ({ status: 403, body: { problem: { code: 'FORBIDDEN', message: 'Reload the page.' } } }))
    const r = await s.edits.submit(tagSpec(6, 'a', 'x'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'x') })
    expect(r.status).toBe('forbidden')
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBeUndefined()
  })
})

describe('conflict (409)', () => {
  it('raises a conflict event with item, yours and theirs, and undoes the edit', async () => {
    const conflict = { item: { kind: 'requirement', id: 'L1-LIB-010' }, yours: 'My text', theirs: 'Their text' }
    const s = await setup(() => ({ status: 409, body: { conflict } }))
    const seen: unknown[] = []
    s.edits.onConflict((e) => seen.push(e))
    const r = await s.edits.submit(
      { op: 'set_field', id: 'L1-LIB-010', fingerprint: 'f', field: 'statement', value: 'My text' },
      { optimistic: (d) => void (d.requirements.records[1]!.statement = 'My text') },
    )
    expect(r).toEqual({ status: 'conflict', conflict })
    expect(seen).toMatchObject([{ op: 'set_field', item: conflict.item, yours: 'My text', theirs: 'Their text' }])
    expect(s.edits.conflicts.value).toHaveLength(1)
    expect(s.edits.view.value!.requirements.records[1]!.statement).toBe(s.ctx.snapshot.snapshot.value!.requirements.records[1]!.statement)
    s.edits.dismissConflict(s.edits.conflicts.value[0]!.id)
    expect(s.edits.conflicts.value).toHaveLength(0)
  })
})

describe('file locked (503)', () => {
  it('keeps resending the same request with Saving… until it succeeds, and holds later edits behind it', async () => {
    const s = await setup((_r, n) => (n <= 2 ? { status: 503, body: { retry: 2, file: 'register.yaml' }, headers: { 'Retry-After': '2' } } : { status: 200 }))
    const first = s.edits.submit(tagSpec(6, 'a', 'x'), { optimistic: (d) => void (d.register.rows[6]!.tags.origin = 'x') })
    const second = s.edits.submit({ op: 'add_column', name: 'Owner' })
    await flushPromises()
    expect(s.fetcher.calls).toHaveLength(1)
    expect(s.edits.saving.value).toBe(true)
    expect(s.edits.waitingForLock.value).toBe(true)
    expect(s.edits.lockedFile.value).toBe('register.yaml')
    expect(s.edits.view.value!.register.rows[6]!.tags.origin).toBe('x') // still shown, not a failure
    expect(s.ctx.toasts.toasts).toHaveLength(0)

    const sleeps = () => s.scheduler.queue.filter((q) => !q.cancelled && q.ms !== 5000)
    expect(sleeps().map((q) => q.ms)).toEqual([2000]) // the service's retry seconds
    s.scheduler.runAll()
    await flushPromises()
    expect(s.fetcher.calls).toHaveLength(2)
    expect(s.edits.saving.value).toBe(true)
    const next = s.scheduler.queue.filter((q) => !q.cancelled && q.ms !== 5000)
    expect(next[0]!.ms).toBeGreaterThan(2000) // backs off
    s.scheduler.runAll()
    await flushPromises()
    expect(s.fetcher.calls.map((c) => c.op)).toEqual(['set_tag', 'set_tag', 'set_tag', 'add_column'])
    expect(JSON.stringify(s.fetcher.calls[0]) === JSON.stringify(s.fetcher.calls[2])).toBe(true) // the same request
    expect((await first).status).toBe('ok')
    expect((await second).status).toBe('ok')
    expect(s.edits.saving.value).toBe(false)
    expect(s.edits.lockedFile.value).toBeNull()
  })

  it('stop() ends the waiting', async () => {
    const s = await setup(() => ({ status: 503, body: { retry: 1, file: 'requirements.yaml' } }))
    const done = s.edits.submit(tagSpec(6, 'a', 'x'))
    await flushPromises()
    s.edits.stop()
    expect((await done).status).toBe('cancelled')
    expect(s.edits.saving.value).toBe(false)
  })

  it('backs off by a factor with a ceiling', () => {
    expect(retryDelayMs(2, 0)).toBe(2000)
    expect(retryDelayMs(2, 1)).toBe(3000)
    expect(retryDelayMs(2, 20)).toBe(30_000)
  })
})

describe('reflectedIn: does a snapshot show an edit answered 200?', () => {
  const data = (patch: (s: Snapshot) => void = () => {}): EditDraft => {
    const s = structuredClone(example('renovation'))
    patch(s)
    return { register: s.register, requirements: s.requirements }
  }
  const row6 = example('renovation').register.rows[6]!
  const rec = example('renovation').requirements.records[0]!

  it('rows and records written: there with their new fingerprints', () => {
    const answer = { ok: true as const, rows: [{ index: 6, fingerprint: 'new' }] }
    expect(reflectedIn(tagSpec(6, row6.fingerprint!, 'x'), answer, data())).toBe(false)
    expect(reflectedIn(tagSpec(6, row6.fingerprint!, 'x'), answer, data((s) => void (s.register.rows[6]!.fingerprint = 'new')))).toBe(true)
    const field: EditSpec = { op: 'set_field', id: rec.id, fingerprint: rec.fingerprint, field: 'status', value: 'x' }
    const written = { ok: true as const, requirements: [{ id: rec.id, fingerprint: 'r2' }] }
    expect(reflectedIn(field, written, data())).toBe(false)
    expect(reflectedIn(field, written, data((s) => void (s.requirements.records[0]!.fingerprint = 'r2')))).toBe(true)
  })

  it('columns, deleted records and deleted rows: as the operation says', () => {
    const ok = { ok: true as const }
    const addCol = (s: Snapshot) => void s.register.columns.push({ id: 'owner', name: 'Owner' })
    expect(reflectedIn({ op: 'add_column', name: 'Owner' }, { ok: true, created_id: 'owner' }, data())).toBe(false)
    expect(reflectedIn({ op: 'add_column', name: 'Owner' }, { ok: true, created_id: 'owner' }, data(addCol))).toBe(true)
    const first = example('renovation').register.columns[0]!
    expect(reflectedIn({ op: 'rename_column', id: first.id, name: 'Renamed' }, ok, data())).toBe(false)
    expect(reflectedIn({ op: 'rename_column', id: first.id, name: 'Renamed' }, ok, data((s) => void (s.register.columns[0]!.name = 'Renamed')))).toBe(true)
    expect(reflectedIn({ op: 'move_column', id: first.id, to: 1 }, ok, data())).toBe(false)
    expect(reflectedIn({ op: 'move_column', id: first.id, to: 1 }, ok, data((s) => void s.register.columns.reverse()))).toBe(true)
    expect(reflectedIn({ op: 'remove_column', id: first.id }, ok, data())).toBe(false)
    expect(reflectedIn({ op: 'remove_column', id: first.id }, ok, data((s) => void s.register.columns.shift()))).toBe(true)
    expect(reflectedIn({ op: 'delete_requirement', id: rec.id, fingerprint: rec.fingerprint }, ok, data())).toBe(false)
    expect(reflectedIn({ op: 'delete_requirement', id: rec.id, fingerprint: rec.fingerprint }, ok, data((s) => void s.requirements.records.shift()))).toBe(true)
    const del: EditSpec = { op: 'delete_rows', rows: [{ index: 6, fingerprint: row6.fingerprint! }] }
    expect(reflectedIn(del, ok, data())).toBe(false)
    expect(reflectedIn(del, ok, data((s) => void s.register.rows.splice(6, 1)))).toBe(true)
  })

  it('null when nothing can tell (a move whose answer names no row)', () => {
    expect(reflectedIn({ op: 'move_rows', rows: [{ index: 6, fingerprint: 'x' }], after: null }, { ok: true }, data())).toBeNull()
  })
})

describe('fingerprints from 200 answers', () => {
  it('a later request on the same row carries the fingerprint the answer returned', async () => {
    const s = await setup((request) => ({
      status: 200,
      body: { ok: true, rows: [{ index: 6, fingerprint: request.op === 'set_tag' && request.value === 'one' ? 'B' : 'C' }] },
    }))
    s.fetcher.holdAnswers()
    // both are built from the snapshot, where the row's fingerprint is A
    const a = s.edits.submit(tagSpec(6, 'A', 'one'))
    const b = s.edits.submit(tagSpec(6, 'A', 'two'))
    const c = s.edits.submit(tagSpec(6, 'A', 'three'))
    for (let i = 0; i < 3; i++) {
      await flushPromises()
      s.fetcher.release()
    }
    await Promise.all([a, b, c])
    const sent = s.fetcher.calls.map((r) => (r.op === 'set_tag' && 'fingerprint' in r.row ? r.row.fingerprint : null))
    expect(sent).toEqual(['A', 'B', 'C'])
  })

  it('applies to move, indent and add (row references) and to requirements by id', async () => {
    const s = await setup((request) => {
      if (request.op === 'set_field') return { status: 200, body: { ok: true, requirements: [{ id: 'L1-LIB-010', fingerprint: 'R2' }] } }
      return { status: 200, body: { ok: true, rows: [{ index: 3, fingerprint: 'W2' }] } }
    })
    await s.edits.submit({ op: 'set_row_text', row: { index: 3, fingerprint: 'W1' }, text: 'new' })
    await s.edits.submit({ op: 'indent_rows', rows: [{ index: 2, fingerprint: 'X' }, { index: 3, fingerprint: 'W1' }], delta: 1 })
    await s.edits.submit({ op: 'add_row', kind: 'note', after: { index: 3, fingerprint: 'W1' }, indent: 1, text: 'n' })
    await s.edits.submit({ op: 'move_rows', rows: [{ index: 3, fingerprint: 'W1' }], after: { index: 3, fingerprint: 'W1' } })
    const [, indent, add, move] = s.fetcher.calls
    expect(indent).toMatchObject({ rows: [{ index: 2, fingerprint: 'X' }, { index: 3, fingerprint: 'W2' }] })
    expect(add).toMatchObject({ after: { index: 3, fingerprint: 'W2' } })
    // an add shifts the indexes below it: nothing is remembered for them afterwards
    expect(move).toMatchObject({ rows: [{ index: 3, fingerprint: 'W1' }], after: { index: 3, fingerprint: 'W1' } })

    await s.edits.submit({ op: 'set_field', id: 'L1-LIB-010', fingerprint: 'R1', field: 'status', value: 'Draft' })
    await s.edits.submit({ op: 'set_field', id: 'L1-LIB-010', fingerprint: 'R1', field: 'level', value: 'L2' })
    await s.edits.submit({ op: 'delete_requirement', id: 'L1-LIB-010', fingerprint: 'R1' })
    const reqs = s.fetcher.calls.slice(4).map((r) => ('fingerprint' in r ? r.fingerprint : null))
    expect(reqs).toEqual(['R1', 'R2', 'R2'])
  })

  it('a record changed kind twice before the snapshot shows the first change sends its new fingerprint (#344)', async () => {
    const answers = ['R2', 'R3']
    const s = await setup((_req, n) => ({ status: 200, body: { ok: true, requirements: [{ id: 'L1-LIB-010', fingerprint: answers[n - 1] ?? 'X' }] } }))
    await s.edits.submit({ op: 'change_kind', row: { id: 'L1-LIB-010' }, kind: 'assumption', fingerprint: 'R1' })
    await s.edits.submit({ op: 'change_kind', row: { id: 'L1-LIB-010' }, kind: 'requirement', fingerprint: 'R1' })
    await s.edits.submit({ op: 'set_field', id: 'L1-LIB-010', fingerprint: 'R1', field: 'status', value: 'Draft' })
    const sent = s.fetcher.calls.map((r) => ('fingerprint' in r ? r.fingerprint : null))
    expect(sent).toEqual(['R1', 'R2', 'R3'])
  })

  it('does not rewrite a fingerprint that is not the one the answer replaced', async () => {
    const s = await setup(() => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: 'B' }] } }))
    await s.edits.submit(tagSpec(6, 'A', 'one'))
    await s.edits.submit(tagSpec(6, 'Z', 'two')) // from a newer snapshot: left alone
    expect(s.fetcher.calls.map((r) => (r.op === 'set_tag' && 'fingerprint' in r.row ? r.row.fingerprint : null))).toEqual(['A', 'Z'])
  })

  it("keeps the owner's own update after a snapshot; a change by somebody else still conflicts", async () => {
    // An editor that started before the owner's own save still holds `original`: that save is the
    // owner's, so the request carries B. Somebody else then changed the row to THIRD: B is not what the
    // file holds, so the service answers 409 and nothing is overwritten.
    const s = await setup(() => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: 'B' }] } }))
    const original = rows(s)[6]!.fingerprint!
    await s.edits.submit(tagSpec(6, original, 'one'))
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void (snap.register.rows[6]!.fingerprint = 'THIRD')))
    await s.ctx.snapshot.refresh()
    await s.edits.submit(tagSpec(6, original, 'two'))
    expect(s.fetcher.calls[1]).toMatchObject({ row: { fingerprint: 'B' } })
    expect(s.fetcher.calls[1]).not.toMatchObject({ row: { fingerprint: 'THIRD' } })
  })

  it('follows a chain of own saves even when the content comes back to an earlier fingerprint', async () => {
    // indent (A -> B), outdent (B -> A), indent again (A -> B): the server holds B; an editor holding A or B sends B
    const answers = ['B', 'A', 'B']
    const s = await setup((_req, n) => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: answers[n - 1] ?? 'B' }] } })) // n counts from 1
    await s.edits.submit(tagSpec(6, 'A', 'one'))
    await s.edits.submit(tagSpec(6, 'B', 'two'))
    await s.edits.submit(tagSpec(6, 'A', 'three'))
    await s.edits.submit(tagSpec(6, 'A', 'four'))
    await s.edits.submit(tagSpec(6, 'B', 'five'))
    const sent = s.fetcher.calls.map((r) => (r.op === 'set_tag' && 'fingerprint' in r.row ? r.row.fingerprint : null))
    expect(sent.slice(3)).toEqual(['B', 'B'])
  })

  it("does not carry an old fingerprint across somebody else's change between two own saves", async () => {
    // own save A -> B; an agent changes B -> C; own save from C -> D. An editor still holding A must not
    // be sent as D (that would overwrite the agent's change without a conflict): it keeps A and gets 409.
    const answers = ['B', 'D', 'E']
    const s = await setup((_req, n) => ({ status: 200, body: { ok: true, rows: [{ index: 6, fingerprint: answers[n - 1] ?? 'X' }] } })) // n counts from 1
    await s.edits.submit(tagSpec(6, 'A', 'one')) // A -> B
    await s.edits.submit(tagSpec(6, 'C', 'two')) // the agent made B into C; C -> D
    await s.edits.submit(tagSpec(6, 'C', 'three')) // an editor that saw C: sent as D (own save since), D -> E
    await s.edits.submit(tagSpec(6, 'A', 'four')) // an editor from before the agent's change: left as A
    const sent = s.fetcher.calls.map((r) => (r.op === 'set_tag' && 'fingerprint' in r.row ? r.row.fingerprint : null))
    expect(sent).toEqual(['A', 'C', 'D', 'A'])
  })

  it('returns created_id', async () => {
    const s = await setup(() => ({ status: 200, body: { ok: true, created_id: 'REQ-9', rows: [{ index: 4, fingerprint: 'n' }] } }))
    const r = await s.edits.submit({ op: 'add_requirement', kind: 'requirement', after: null, indent: 0, statement: 'x' })
    expect(r).toMatchObject({ status: 'ok', created_id: 'REQ-9' })
  })
})

describe('row references from a snapshot that does not hold every own edit yet', () => {
  const at = (index: number, fingerprint: string) => ({ index, fingerprint })

  it('rowTransform: where a row is after a move, an add, a delete and a content edit', () => {
    // rows 2 and 3 go below row 6: 0 1 4 5 6 2 3 7 ...
    const move = rowTransform({ op: 'move_rows', rows: [at(2, 'c'), at(3, 'd')], after: at(6, 'g') }, { ok: true })!
    expect([0, 1, 2, 3, 4, 5, 6, 7].map((i) => move(at(i, 'x'))!.index)).toEqual([0, 1, 5, 6, 2, 3, 4, 7])
    // to the top: 4 5 0 1 2 3 6
    const top = rowTransform({ op: 'move_rows', rows: [at(4, 'e'), at(5, 'f')], after: null }, { ok: true })!
    expect([0, 1, 2, 3, 4, 5, 6].map((i) => top(at(i, 'x'))!.index)).toEqual([2, 3, 4, 5, 0, 1, 6])
    // a moved row written at its new place (its indent reduced) gets its new fingerprint
    const reduced = rowTransform({ op: 'move_rows', rows: [at(2, 'c')], after: at(4, 'e') }, { ok: true, rows: [at(4, 'c2')] })!
    expect(reduced(at(2, 'c'))).toEqual(at(4, 'c2'))
    expect(reduced(at(2, 'other'))).toEqual(at(4, 'other')) // not the content the edit replaced: left as it is
    const add = rowTransform({ op: 'add_row', kind: 'note', after: at(3, 'd'), indent: 0, text: 'n' }, { ok: true, rows: [at(4, 'new')] })!
    expect([at(3, 'd'), at(4, 'e'), at(4, 'new')].map(add)).toEqual([at(3, 'd'), at(5, 'e'), at(4, 'new')])
    const del = rowTransform({ op: 'delete_rows', rows: [at(1, 'b'), at(3, 'd')] }, { ok: true })!
    expect([0, 2, 4].map((i) => del(at(i, 'x'))!.index)).toEqual([0, 1, 2])
    const tag = rowTransform(tagSpec(6, 'A', 'x'), { ok: true, rows: [at(6, 'B')] })!
    expect([at(6, 'A'), at(6, 'Z'), at(7, 'A')].map(tag)).toEqual([at(6, 'B'), at(6, 'Z'), at(7, 'A')])
    // not known: rows given to unarranged requirements first; nothing about rows: no change
    expect(rowTransform({ op: 'move_rows', rows: [{ id: 'L1-LIB-012' }], after: at(0, 'a') }, { ok: true })!(at(3, 'd'))).toBeNull()
    expect(rowTransform({ op: 'rename_column', id: 'origin', name: 'O' }, { ok: true })).toBeUndefined()
  })

  it('a reference from a snapshot built between two own edits is carried through the edits that followed (TO #203)', async () => {
    // indent row 6 (A -> B), outdent it (B -> A), move it below row 8; then a snapshot built after the
    // indent arrives: row 6 shows B. Moving it up from there names row 6 as B, which is no longer true.
    const original = example('renovation').register.rows[6]!.fingerprint!
    const answers: Record<string, unknown> = {}
    const s = await setup((request) => ({ status: 200, body: answers[request.op === 'indent_rows' ? `indent${request.delta}` : request.op] ?? { ok: true } }))
    answers['indent1'] = { ok: true, rows: [at(6, 'B')] }
    answers['indent-1'] = { ok: true, rows: [at(6, original)] }
    const notYet = { reflected: () => false }
    await s.edits.submit({ op: 'indent_rows', rows: [at(6, original)], delta: 1 }, notYet)
    await s.edits.submit({ op: 'indent_rows', rows: [at(6, original)], delta: -1 }, notYet)
    await s.edits.submit({ op: 'move_rows', rows: [at(6, original)], after: at(8, rows(s)[8]!.fingerprint!) }, notYet)
    expect(s.fetcher.calls.map((c) => ('rows' in c ? c.rows : null))).toEqual([[at(6, original)], [at(6, 'B')], [at(6, original)]])
    s.service.serve(nextBuild(example('renovation'), 2, (snap) => void Object.assign(snap.register.rows[6]!, { indent: 2, fingerprint: 'B' })))
    await s.ctx.snapshot.refresh()
    const row5 = at(5, rows(s)[5]!.fingerprint!)
    await s.edits.submit({ op: 'move_rows', rows: [at(6, 'B')], after: row5 })
    // after the outdent it is A again, and after the move it is at 8 (7 and 8 moved up one)
    expect(s.fetcher.calls[3]).toMatchObject({ op: 'move_rows', rows: [at(8, original)], after: row5 })
  })

  it('a reference made from the answer of an add is not moved by that add', async () => {
    const s = await setup((request) => ({ status: 200, body: request.op === 'add_row' ? { ok: true, rows: [at(5, 'new')] } : { ok: true, rows: [at(5, 'renamed')] } }))
    await s.edits.submit({ op: 'add_row', kind: 'title', after: at(4, rows(s)[4]!.fingerprint!), indent: 0, text: 'T' })
    await s.edits.submit({ op: 'set_row_text', row: at(5, 'new'), text: 'T2' })
    expect(s.fetcher.calls[1]).toMatchObject({ row: at(5, 'new') })
  })
})
