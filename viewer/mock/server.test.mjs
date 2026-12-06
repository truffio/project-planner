import { afterEach, describe, expect, it } from 'vitest'
import { listExamples, parseArgs, startMockServer } from './server.mjs'

let server
afterEach(async () => {
  await server?.close()
  server = undefined
})

const start = async (opts = {}) => (server = await startMockServer({ port: 0, quiet: true, delay: 20, ...opts }))

/** Read SSE frames from /api/events until `until(frames)` is true. */
async function frames(url, until, trigger) {
  const controller = new AbortController()
  const res = await fetch(`${url}/api/events`, { signal: controller.signal })
  expect(res.headers.get('content-type')).toContain('text/event-stream')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let text = ''
  const out = []
  let triggered = false
  while (!until(out)) {
    const { value, done } = await reader.read()
    if (done) break
    text += decoder.decode(value)
    for (const block of text.split('\n\n').slice(0, -1)) {
      const ev = /event: (.+)/.exec(block)
      const data = /data: (.+)/.exec(block)
      if (ev && data && !out.some((o) => o.raw === block)) out.push({ raw: block, event: ev[1], data: JSON.parse(data[1]) })
    }
    if (!triggered && out.length >= 1) {
      triggered = true
      await trigger?.()
    }
  }
  controller.abort()
  return out
}

describe('mock service', () => {
  it('lists the contract examples', () => {
    expect(listExamples()).toEqual(expect.arrayContaining(['renovation', 'sprints', 'bad-entries', 'empty']))
  })

  it('serves the chosen example with an ETag and 304', async () => {
    const s = await start({ example: 'sprints' })
    const res = await fetch(`${s.url}/api/snapshot`)
    expect(res.status).toBe(200)
    const snap = await res.json()
    expect(snap.meta.schema_version).toBe('2.0')
    expect(snap.meta.branch).toBe('agent/sprints-v1')
    const etag = res.headers.get('etag')
    expect(etag).toBe(`"${snap.meta.snapshot_id}"`)
    expect((await fetch(`${s.url}/api/snapshot`, { headers: { 'If-None-Match': etag } })).status).toBe(304)
  })

  it('serves a one-off example by query, and rejects bad names', async () => {
    const s = await start()
    expect((await (await fetch(`${s.url}/api/snapshot?example=empty`)).json()).meta.state).toBe('empty')
    expect((await fetch(`${s.url}/api/snapshot?example=../x`)).status).toBe(404)
  })

  it('is read-only', async () => {
    const s = await start()
    expect((await fetch(`${s.url}/api/snapshot`, { method: 'POST' })).status).toBe(405)
  })

  it('sends the current status on connect, then recalculating and ready on demand', async () => {
    const s = await start()
    const out = await frames(
      s.url,
      (f) => f.length >= 3,
      () => fetch(`${s.url}/mock/recalc?json`),
    )
    expect(out.map((o) => o.event)).toEqual(['ready', 'recalculating', 'ready'])
    expect(out[2].data.snapshot_id).not.toBe(out[0].data.snapshot_id)
    const snap = await (await fetch(`${s.url}/api/snapshot`)).json()
    expect(snap.meta.snapshot_id).toBe(out[2].data.snapshot_id)
  })

  it('announces a branch switch before the recalculation', async () => {
    const s = await start()
    const out = await frames(
      s.url,
      (f) => f.length >= 4,
      () => fetch(`${s.url}/mock/branch?name=main&json`),
    )
    expect(out.slice(1).map((o) => o.event)).toEqual(['branch', 'recalculating', 'ready'])
    expect(out[1].data).toEqual({ branch: 'main', previous: 'agent/estimates-v2' })
    expect(out[2].data.reason).toBe('branch_changed')
    expect((await (await fetch(`${s.url}/api/snapshot`)).json()).meta.branch).toBe('main')
  })

  it('switches examples and can send an error event', async () => {
    const s = await start()
    const out = await frames(
      s.url,
      (f) => f.length >= 4,
      async () => {
        await fetch(`${s.url}/mock/error?message=oops&json`)
        await fetch(`${s.url}/mock/example/sprints?json`)
      },
    )
    expect(out[1]).toMatchObject({ event: 'error', data: { message: 'oops' } })
    expect((await (await fetch(`${s.url}/api/snapshot`)).json()).meta.branch).toBe('agent/sprints-v1')
    expect((await fetch(`${s.url}/mock/example/nope?json`)).status).toBe(404)
  })

  it('can start with a placeholder snapshot until the first build is done', async () => {
    const s = await start({ startupDelay: 60 })
    const first = await (await fetch(`${s.url}/api/snapshot`)).json()
    expect(first.meta.state).toBe('recalculating')
    expect(first.project).toBeNull()
    await new Promise((r) => setTimeout(r, 120))
    expect((await (await fetch(`${s.url}/api/snapshot`)).json()).meta.state).toBe('incomplete')
  })

  it('parses options from the command line and the environment', () => {
    expect(parseArgs(['--example', 'sprints', '--port', '1234', '--tick', '500'], {})).toMatchObject({ example: 'sprints', port: 1234, tick: 500 })
    expect(parseArgs([], { MOCK_EXAMPLE: 'empty', MOCK_DELAY: '5' })).toMatchObject({ example: 'empty', delay: 5, port: 5180 })
    expect(() => parseArgs(['--bogus'], {})).toThrow()
  })
})
