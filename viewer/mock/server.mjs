// Mock service for developing the viewer without Python (npm run mock / npm run dev:mock).
//
// Serves the same two endpoints as the real service (contract/events.md) from the example snapshots in
// contract/examples/*.json, and emits Server-Sent Events on demand or on a timer. No dependencies.
//
//   node mock/server.mjs [--port 5180] [--example renovation] [--delay 1200] [--tick 0] [--startup-delay 0]
//   env: MOCK_PORT, MOCK_EXAMPLE, MOCK_DELAY (ms a recalculation lasts), MOCK_TICK (ms between automatic
//        recalculations, 0 = off), MOCK_STARTUP_DELAY (ms the first build lasts: placeholder snapshot)
//
// Endpoints
//   GET /api/snapshot[?example=name]   the current snapshot (ETag, 304, gzip). With ?example= a one-off other example.
//   GET /api/events                    SSE: recalculating, ready, branch, error (+ ping every 15 s)
//   GET /mock                          a page with links to the controls below
//   GET /mock/state                    JSON: current example, build number, listeners
//   GET /mock/recalc[?delay=ms]        recalculating, then ready with a new snapshot_id (and a new generated_at)
//   GET /mock/example/<name>           switch example: recalculating, then ready
//   GET /mock/branch?name=<b>          branch event, then recalculating (branch_changed) and ready with that branch
//   GET /mock/error[?message=text]     an error event (the last snapshot stays valid)
import { createServer } from 'node:http'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { gzipSync } from 'node:zlib'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const EXAMPLES_DIR = resolve(here, '../../contract/examples')

export function listExamples(dir = EXAMPLES_DIR) {
  return readdirSync(dir)
    .filter((f) => f.endsWith('.json'))
    .map((f) => f.slice(0, -'.json'.length))
    .sort()
}

function loadExample(name, dir) {
  if (!/^[a-z0-9-]+$/.test(name)) throw new Error(`bad example name: ${name}`)
  const file = join(dir, `${name}.json`)
  if (!existsSync(file)) throw new Error(`no such example: ${name} (have: ${listExamples(dir).join(', ')})`)
  return JSON.parse(readFileSync(file, 'utf8'))
}

/** Plan-local ISO timestamp with the machine's UTC offset, like the real service writes. */
function nowWithOffset(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  const off = -date.getTimezoneOffset()
  const sign = off >= 0 ? '+' : '-'
  const abs = Math.abs(off)
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}` +
    `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`
  )
}

export function startMockServer(options = {}) {
  const dir = options.examplesDir ?? EXAMPLES_DIR
  const delay = options.delay ?? 1200
  const tick = options.tick ?? 0
  const startupDelay = options.startupDelay ?? 0
  const quiet = options.quiet ?? false
  const log = (...a) => (quiet ? undefined : console.log('[mock]', ...a))

  let exampleName = options.example ?? 'renovation'
  let base = loadExample(exampleName, dir)
  let branchOverride /* undefined = as in example */
  let build = 0
  let nextEventId = 1
  let current = null
  const clients = new Set()
  let timers = []

  function makeSnapshot() {
    build += 1
    const snap = structuredClone(base)
    snap.meta.snapshot_id = `${base.meta.snapshot_id}-b${build}`
    snap.meta.generated_at = nowWithOffset()
    if (branchOverride !== undefined) snap.meta.branch = branchOverride
    return snap
  }

  function placeholder() {
    const snap = structuredClone(loadExample('empty', dir))
    snap.meta.state = 'recalculating'
    snap.meta.snapshot_id = 'placeholder'
    return snap
  }

  function send(name, data) {
    const frame = `id: ${nextEventId++}\nevent: ${name}\ndata: ${JSON.stringify(data)}\n\n`
    for (const res of clients) res.write(frame)
    log('event', name, JSON.stringify(data))
  }

  let building = false
  function after(ms, fn) {
    const t = setTimeout(fn, ms)
    timers.push(t)
  }

  function rebuild({ reason = 'files_changed', files = [], ms = delay } = {}) {
    building = true
    send('recalculating', { reason, files })
    after(ms, () => {
      current = makeSnapshot()
      building = false
      send('ready', { snapshot_id: current.meta.snapshot_id, state: current.meta.state })
    })
  }

  // startup: a placeholder snapshot until the first build is done (like the real service)
  if (startupDelay > 0) {
    current = placeholder()
    building = true
    after(startupDelay, () => {
      current = makeSnapshot()
      building = false
      send('ready', { snapshot_id: current.meta.snapshot_id, state: current.meta.state })
    })
  } else {
    current = makeSnapshot()
  }

  if (tick > 0) timers.push(setInterval(() => rebuild({ files: [base.meta.last_change?.file ?? 'plan.yaml'] }), tick))

  function json(res, status, body) {
    res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-cache' })
    res.end(JSON.stringify(body))
  }

  function serveSnapshot(req, res, url) {
    let snap = current
    const oneOff = url.searchParams.get('example')
    if (oneOff) {
      try {
        snap = loadExample(oneOff, dir)
      } catch (e) {
        return json(res, 404, { error: String(e.message) })
      }
    }
    const etag = `"${snap.meta.snapshot_id}"`
    if (req.headers['if-none-match'] === etag) {
      res.writeHead(304, { ETag: etag, 'Cache-Control': 'no-cache' })
      return res.end()
    }
    const body = Buffer.from(JSON.stringify(snap))
    const headers = { 'Content-Type': 'application/json', ETag: etag, 'Cache-Control': 'no-cache' }
    if (/\bgzip\b/.test(req.headers['accept-encoding'] ?? '')) {
      headers['Content-Encoding'] = 'gzip'
      const zipped = gzipSync(body)
      res.writeHead(200, headers)
      return res.end(zipped)
    }
    res.writeHead(200, headers)
    res.end(body)
  }

  function serveEvents(req, res) {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no',
    })
    res.write('retry: 2000\n\n')
    // current status right after connecting
    const frame = building
      ? ['recalculating', { reason: 'startup', files: [] }]
      : ['ready', { snapshot_id: current.meta.snapshot_id, state: current.meta.state }]
    res.write(`id: ${nextEventId++}\nevent: ${frame[0]}\ndata: ${JSON.stringify(frame[1])}\n\n`)
    clients.add(res)
    const ping = setInterval(() => res.write(': ping\n\n'), 15_000)
    req.on('close', () => {
      clearInterval(ping)
      clients.delete(res)
    })
  }

  function controlsPage() {
    const links = listExamples(dir)
      .map((n) => `<li><a href="/mock/example/${n}">example ${n}</a>${n === exampleName ? ' (current)' : ''}</li>`)
      .join('')
    return `<!doctype html><meta charset="utf-8"><title>Mock service</title>
<h1>Mock service</h1>
<p>Serving <code>contract/examples/${exampleName}.json</code> &middot; ${clients.size} event listener(s) &middot; build ${build}</p>
<ul>${links}
<li><a href="/mock/recalc">recalculate</a> (<a href="/mock/recalc?delay=4000">slow, 4 s</a>)</li>
<li><a href="/mock/branch?name=main">switch to branch main</a> &middot; <a href="/mock/branch?name=agent/estimates-v2">agent/estimates-v2</a></li>
<li><a href="/mock/error">error event</a></li>
<li><a href="/mock/state">state (JSON)</a></li></ul>`
  }

  function control(req, res, url) {
    const path = url.pathname
    const redirect = () => {
      res.writeHead(303, { Location: '/mock' })
      res.end()
    }
    if (path === '/mock') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' })
      return res.end(controlsPage())
    }
    if (path === '/mock/state') return json(res, 200, { example: exampleName, build, listeners: clients.size, building, branch: current.meta.branch })
    if (path === '/mock/recalc') {
      rebuild({ ms: Number(url.searchParams.get('delay') ?? delay) })
      return url.searchParams.has('json') ? json(res, 200, { ok: true }) : redirect()
    }
    if (path.startsWith('/mock/example/')) {
      const name = decodeURIComponent(path.slice('/mock/example/'.length))
      try {
        base = loadExample(name, dir)
      } catch (e) {
        return json(res, 404, { error: String(e.message) })
      }
      exampleName = name
      branchOverride = undefined
      rebuild({ files: ['plan.yaml'], ms: Number(url.searchParams.get('delay') ?? delay) })
      return url.searchParams.has('json') ? json(res, 200, { ok: true, example: name }) : redirect()
    }
    if (path === '/mock/branch') {
      const name = url.searchParams.get('name') ?? 'main'
      const previous = current.meta.branch
      branchOverride = name === 'null' ? null : name
      send('branch', { branch: branchOverride, previous })
      rebuild({ reason: 'branch_changed', ms: Number(url.searchParams.get('delay') ?? delay) })
      return url.searchParams.has('json') ? json(res, 200, { ok: true }) : redirect()
    }
    if (path === '/mock/error') {
      send('error', { message: url.searchParams.get('message') ?? 'The build failed (mock error).', detail: null })
      return url.searchParams.has('json') ? json(res, 200, { ok: true }) : redirect()
    }
    return json(res, 404, { error: 'not found' })
  }

  const server = createServer((req, res) => {
    const url = new URL(req.url ?? '/', 'http://localhost')
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { Allow: 'GET, HEAD' })
      return res.end()
    }
    if (url.pathname === '/api/snapshot') return serveSnapshot(req, res, url)
    if (url.pathname === '/api/events') return serveEvents(req, res)
    if (url.pathname === '/mock' || url.pathname.startsWith('/mock/')) return control(req, res, url)
    return json(res, 404, { error: 'The mock service only serves /api/snapshot, /api/events and /mock.' })
  })

  return new Promise((resolvePromise, reject) => {
    server.once('error', reject)
    server.listen(options.port ?? 5180, options.host ?? '127.0.0.1', () => {
      const port = server.address().port
      log(`serving ${exampleName} on http://127.0.0.1:${port}  (controls: /mock)`)
      resolvePromise({
        port,
        url: `http://127.0.0.1:${port}`,
        rebuild,
        close() {
          for (const t of timers) {
            clearTimeout(t)
            clearInterval(t)
          }
          timers = []
          for (const res of clients) res.end()
          clients.clear()
          server.closeAllConnections?.()
          return new Promise((r) => server.close(() => r()))
        },
      })
    })
  })
}

export function parseArgs(argv, env = process.env) {
  const opts = {
    port: Number(env.MOCK_PORT ?? 5180),
    example: env.MOCK_EXAMPLE ?? 'renovation',
    delay: Number(env.MOCK_DELAY ?? 1200),
    tick: Number(env.MOCK_TICK ?? 0),
    startupDelay: Number(env.MOCK_STARTUP_DELAY ?? 0),
  }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    const v = argv[i + 1]
    if (a === '--port') (opts.port = Number(v)), i++
    else if (a === '--example') (opts.example = v), i++
    else if (a === '--delay') (opts.delay = Number(v)), i++
    else if (a === '--tick') (opts.tick = Number(v)), i++
    else if (a === '--startup-delay') (opts.startupDelay = Number(v)), i++
    else throw new Error(`unknown option ${a}`)
  }
  return opts
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2))
  startMockServer(opts).catch((e) => {
    console.error(String(e.message ?? e))
    process.exit(1)
  })
}
