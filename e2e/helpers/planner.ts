// Starts `planner view` on a temporary copy of a fixture (a throw-away Git repository) and stops it again.
import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
export const repoRoot = path.resolve(here, '..', '..')
export const fixturesDir = path.join(repoRoot, 'tests', 'fixtures', 'plans')

export function pythonExe(): string {
  if (process.env.PLANNER_PYTHON) return process.env.PLANNER_PYTHON
  const venv = path.join(repoRoot, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  return fs.existsSync(venv) ? venv : 'python'
}

export function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer()
    srv.once('error', reject)
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address() as net.AddressInfo
      srv.close(() => resolve(port))
    })
  })
}

export function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

export function git(cwd: string, ...args: string[]): string {
  const r = spawnSync('git', args, { cwd, encoding: 'utf8' })
  if (r.status !== 0) throw new Error(`git ${args.join(' ')} failed: ${r.stderr}${r.stdout}`)
  return r.stdout
}

/** Make `dir` a Git repository with everything committed on branch `branch`. */
export function gitInitCommit(dir: string, branch = 'main'): void {
  git(dir, 'init', '-q', '-b', branch)
  git(dir, 'config', 'user.name', 'Planner E2E')
  git(dir, 'config', 'user.email', 'e2e@example.invalid')
  git(dir, 'config', 'commit.gpgsign', 'false')
  git(dir, 'config', 'core.autocrlf', 'false')
  git(dir, 'add', '-A')
  git(dir, 'commit', '-q', '-m', 'fixture')
}

export function copyDir(src: string, dest: string): void {
  fs.cpSync(src, dest, { recursive: true })
}

/** SHA-256 of every file below `dir` (excluding `.git`), keyed by relative path. */
export function hashFolder(dir: string): Record<string, string> {
  const out: Record<string, string> = {}
  // An entry that goes away while the folder is read (a temporary file of the running service) is left
  // out: it is no plan file, and a plan file that went away shows as missing when two hashes are compared.
  const gone = (e: unknown): boolean => (e as NodeJS.ErrnoException).code === 'ENOENT'
  const walk = (d: string): void => {
    let entries: fs.Dirent[]
    try {
      entries = fs.readdirSync(d, { withFileTypes: true })
    } catch (e) {
      if (gone(e)) return
      throw e
    }
    for (const e of entries) {
      // Git's data and the running service's own state (.planner: service.json, logs) are not the plan (#342).
      if (e.name === '.git' || e.name === '.planner') continue
      const p = path.join(d, e.name)
      if (e.isDirectory()) {
        walk(p)
        continue
      }
      try {
        out[path.relative(dir, p).split(path.sep).join('/')] = createHash('sha256').update(fs.readFileSync(p)).digest('hex')
      } catch (err) {
        if (!gone(err)) throw err
      }
    }
  }
  walk(dir)
  return out
}

function killTree(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.pid === undefined) return resolve()
    child.once('exit', () => resolve())
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'])
    else child.kill('SIGKILL')
    setTimeout(resolve, 5000)
  })
}

export interface StartOptions {
  /** Fixture name below tests/fixtures/plans (e.g. `renovation`, `calc/A03`), or an absolute folder to copy. */
  fixture: string
  /** `git init` + commit the copy (default true). */
  git?: boolean
  /** Branch name for the first commit (default `main`). */
  branch?: string
  /** Extra delay before every build (PLANNER_TEST_BUILD_DELAY_MS). */
  buildDelayMs?: number
  /** Do not wait for the first build (used to observe the starting state). */
  noWait?: boolean
}

export interface Plan {
  /** Plan folder (the Git repository root). */
  dir: string
  /** Where `planner view` runs (the folder, which is the repository). */
  url: string
  port: number
  /** Absolute path of a file in the plan folder. */
  file(rel: string): string
  read(rel: string): string
  /** Write (atomically-enough for the watcher: plain write) a file in the plan folder. */
  write(rel: string, content: string): void
  /** Save a file unchanged in content but newer (appends a YAML comment line): triggers a recalculation. */
  touch(rel: string): void
  /** Replace text in a file; throws if `from` is not found. */
  edit(rel: string, from: string | RegExp, to: string): void
  remove(rel: string): void
  git(...args: string[]): string
  /** Fetch the current snapshot JSON from the service. */
  snapshot(): Promise<any>
  /**
   * Write a file directly, the way an agent does (a plain write, no service call), then wait until the
   * service has built a snapshot after it (a new `snapshot_id`, state no longer `recalculating`, and
   * `until` true when given). Resolves with that snapshot.
   */
  agentWrite(rel: string, content: string, until?: (snapshot: any) => boolean): Promise<any>
  /** `edit` as an agent: replace text in a file on disk, then wait for the snapshot. */
  agentEdit(rel: string, from: string | RegExp, to: string, until?: (snapshot: any) => boolean): Promise<any>
  /** Append lines to a file on disk as an agent would (using the file's own line ending), then wait for the snapshot. */
  agentAppend(rel: string, lines: string | string[], until?: (snapshot: any) => boolean): Promise<any>
  /** Wait for a snapshot newer than `afterId` (default: the one served now) that satisfies `until`. */
  waitForSnapshot(afterId?: string, until?: (snapshot: any) => boolean, timeoutMs?: number): Promise<any>
  /** `git diff` of the working tree against HEAD with no context lines: the changed lines, without line endings. */
  diff(...paths: string[]): GitDiff
  /** `git status --porcelain` of the plan folder. */
  status(): string
  restart(): Promise<void>
  stop(): Promise<void>
  /** Server output so far (for diagnosing failures). */
  log(): string
}

/** What `git diff -U0` changed: the removed and added lines (trailing CR dropped), in order, per file. */
export interface GitDiff {
  /** Files with changes. */
  files: string[]
  removed: string[]
  added: string[]
  /** The changed ranges of the old file (1-based first line and number of lines; a pure insertion has count 0). */
  hunks: { file: string; oldStart: number; oldCount: number }[]
  /** The whole diff as Git prints it. */
  raw: string
}

/** Parse the output of `git diff -U0`. */
export function parseDiff(raw: string): GitDiff {
  const out: GitDiff = { files: [], removed: [], added: [], hunks: [], raw }
  for (const line of raw.split('\n')) {
    const l = line.replace(/\r$/, '')
    const hunk = /^@@ -(\d+)(?:,(\d+))? \+/.exec(l)
    if (hunk) out.hunks.push({ file: out.files[out.files.length - 1] ?? '', oldStart: Number(hunk[1]), oldCount: hunk[2] === undefined ? 1 : Number(hunk[2]) })
    else if (l.startsWith('+++ b/')) out.files.push(l.slice(6))
    else if (l.startsWith('+++ ') || l.startsWith('--- ')) continue
    else if (l.startsWith('+')) out.added.push(l.slice(1))
    else if (l.startsWith('-')) out.removed.push(l.slice(1))
  }
  return out
}

async function waitReady(url: string, child: ChildProcess, log: () => string, noWait: boolean): Promise<void> {
  const deadline = Date.now() + 60_000
  let last = ''
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`planner view exited (${child.exitCode}):\n${log()}`)
    if (/ModuleNotFoundError/.test(log())) throw new Error(`planner view cannot run (set PLANNER_PYTHON to the venv with the project installed):
${log()}`)
    try {
      const res = await fetch(`${url}/api/snapshot`)
      if (res.ok) {
        const snap: any = await res.json()
        last = snap?.meta?.state
        if (noWait || last !== 'recalculating') return
      }
    } catch {
      /* not listening yet */
    }
    await sleep(100)
  }
  throw new Error(`planner view not ready after 60 s (state ${last}):\n${log()}`)
}

export async function startPlanner(opts: StartOptions): Promise<Plan> {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pp-e2e-'))
  // 'generated:10000' = the generated plan of that many tasks (made once, on first use).
  const generated = /^generated:(\d+)$/.exec(opts.fixture)
  const src = generated ? generatedPlanFolder(Number(generated[1])) : path.isAbsolute(opts.fixture) ? opts.fixture : path.join(fixturesDir, opts.fixture)
  if (!fs.existsSync(src)) throw new Error(`no such fixture: ${src}`)
  copyDir(src, dir)
  if (opts.git !== false) gitInitCommit(dir, opts.branch ?? 'main')

  const port = await freePort()
  const url = `http://127.0.0.1:${port}`
  let child: ChildProcess | undefined
  let output = ''
  const log = (): string => output

  const launch = async (): Promise<void> => {
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      PYTHONPATH: path.join(repoRoot, 'src'),
      PYTHONUNBUFFERED: '1',
      PYTHONIOENCODING: 'utf-8',
      // Recent projects go to a throw-away settings folder; no system folder dialog in tests.
      PLANNER_CONFIG_DIR: path.join(dir, '..', `${path.basename(dir)}-config`),
      PLANNER_NO_PICKER: '1',
    }
    if (opts.buildDelayMs) env.PLANNER_TEST_BUILD_DELAY_MS = String(opts.buildDelayMs)
    const c = spawn(pythonExe(), ['-m', 'project_planner', 'view', dir, '--port', String(port), '--no-browser'], {
      cwd: repoRoot,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })
    c.stdout?.on('data', (d) => (output += d))
    c.stderr?.on('data', (d) => (output += d))
    child = c
    await waitReady(url, c, log, opts.noWait === true)
  }

  const stop = async (): Promise<void> => {
    if (child) await killTree(child)
    child = undefined
  }

  try {
    await launch()
  } catch (e) {
    await stop()
    fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
    throw e
  }

  const file = (rel: string): string => path.join(dir, rel)
  const currentSnapshot = async (): Promise<any> => (await fetch(`${url}/api/snapshot`)).json()
  const waitForSnapshot = async (afterId?: string, until?: (snapshot: any) => boolean, timeoutMs = 20_000): Promise<any> => {
    const before = afterId ?? (await currentSnapshot())?.meta?.snapshot_id
    const deadline = Date.now() + timeoutMs
    for (;;) {
      try {
        const snap = await currentSnapshot()
        if (snap?.meta?.snapshot_id !== before && snap?.meta?.state !== 'recalculating' && (!until || until(snap))) return snap
      } catch {
        /* the service is busy: ask again */
      }
      if (Date.now() > deadline) throw new Error(`no new snapshot within ${timeoutMs} ms`)
      await sleep(50)
    }
  }
  const agentWrite = async (rel: string, content: string, until?: (snapshot: any) => boolean): Promise<any> => {
    const before = (await currentSnapshot())?.meta?.snapshot_id
    fs.mkdirSync(path.dirname(file(rel)), { recursive: true })
    fs.writeFileSync(file(rel), content)
    return waitForSnapshot(before, until)
  }
  return {
    dir,
    url,
    port,
    file,
    read: (rel) => fs.readFileSync(file(rel), 'utf8'),
    write: (rel, content) => {
      fs.mkdirSync(path.dirname(file(rel)), { recursive: true })
      fs.writeFileSync(file(rel), content)
    },
    touch(rel) {
      fs.appendFileSync(file(rel), `
# touched by the test ${Date.now()}
`)
    },
    edit(rel, from, to) {
      const text = fs.readFileSync(file(rel), 'utf8')
      const next = text.replace(from, to)
      if (next === text) throw new Error(`edit: ${String(from)} not found in ${rel}`)
      fs.writeFileSync(file(rel), next)
    },
    remove: (rel) => fs.rmSync(file(rel), { recursive: true, force: true }),
    git: (...args) => git(dir, ...args),
    snapshot: currentSnapshot,
    agentWrite,
    agentEdit: async (rel, from, to, until) => {
      const text = fs.readFileSync(file(rel), 'utf8')
      const next = text.replace(from, to)
      if (next === text) throw new Error(`agentEdit: ${String(from)} not found in ${rel}`)
      return agentWrite(rel, next, until)
    },
    agentAppend: async (rel, lines, until) => {
      const text = fs.readFileSync(file(rel), 'utf8')
      const eol = text.includes('\r\n') ? '\r\n' : '\n'
      const add = (Array.isArray(lines) ? lines : [lines]).join(eol)
      return agentWrite(rel, text + (text.endsWith('\n') || text === '' ? '' : eol) + add + eol, until)
    },
    waitForSnapshot,
    diff: (...paths) => parseDiff(git(dir, 'diff', '-U0', '--no-color', '--no-ext-diff', 'HEAD', '--', ...paths)),
    status: () => git(dir, 'status', '--porcelain'),
    restart: async () => {
      await stop()
      await launch()
    },
    stop: async () => {
      await stop()
      // Windows can keep the folder busy for a moment after the service is killed (it may have been writing a
      // file): try longer, and leave a temporary folder behind rather than fail a test that has passed.
      try {
        fs.rmSync(dir, { recursive: true, force: true, maxRetries: 25, retryDelay: 200 })
      } catch (e) {
        if (!['EPERM', 'EBUSY'].includes((e as NodeJS.ErrnoException).code ?? '')) throw e
      }
    },
    log,
  }
}

/**
 * A generated benchmark plan folder (tools/plan_to_yaml.py), made once and kept in the temp folder
 * (several workers may ask at once: each generates into its own folder and the first to rename wins).
 */
export function generatedPlanFolder(tasks: number): string {
  const out = path.join(os.tmpdir(), `pp-e2e-gen-${tasks}`)
  if (fs.existsSync(path.join(out, '.complete'))) return out
  const tmp = `${out}-${process.pid}-${Date.now()}`
  const r = spawnSync(pythonExe(), [path.join(repoRoot, 'tools', 'plan_to_yaml.py'), String(tasks), tmp, '--force'], {
    cwd: repoRoot,
    env: { ...process.env, PYTHONPATH: path.join(repoRoot, 'src') },
    encoding: 'utf8',
  })
  if (r.status !== 0) throw new Error(`plan_to_yaml failed: ${r.stderr}${r.stdout}`)
  fs.writeFileSync(path.join(tmp, '.complete'), '')
  // A folder left without its '.complete' mark (an interrupted run, a temp-folder cleanup) is
  // replaced, never reused: it would serve a plan with no rows.
  if (fs.existsSync(out) && !fs.existsSync(path.join(out, '.complete'))) {
    fs.rmSync(out, { recursive: true, force: true })
  }
  try {
    fs.renameSync(tmp, out)
  } catch {
    fs.rmSync(tmp, { recursive: true, force: true }) // another worker was first
  }
  return out
}

/** Remove the generated folders (end of a perf run). */
export function removeGeneratedFolders(): void {
  for (const e of fs.readdirSync(os.tmpdir())) {
    if (e.startsWith('pp-e2e-gen-')) fs.rmSync(path.join(os.tmpdir(), e), { recursive: true, force: true })
  }
}

export interface SseEvent {
  name: string
  t: number
  data: any
}

/** Listens to GET /api/events (Server-Sent Events) from Node, recording every event with its arrival time. */
export async function watchEvents(url: string): Promise<{ events: SseEvent[]; stop(): void; waitFor(name: string, after?: number, timeoutMs?: number): Promise<SseEvent> }> {
  const events: SseEvent[] = []
  const ctl = new AbortController()
  const res = await fetch(`${url}/api/events`, { signal: ctl.signal, headers: { accept: 'text/event-stream' } })
  const reader = res.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  void (async () => {
    try {
      for (;;) {
        const { value, done } = await reader.read()
        if (done) return
        buffer += decoder.decode(value, { stream: true })
        let at: number
        while ((at = buffer.indexOf('\n\n')) >= 0) {
          const block = buffer.slice(0, at)
          buffer = buffer.slice(at + 2)
          const name = /^event: (.*)$/m.exec(block)?.[1]
          const data = /^data: (.*)$/m.exec(block)?.[1]
          if (name) events.push({ name, t: performance.now(), data: data ? JSON.parse(data) : null })
        }
      }
    } catch {
      /* aborted */
    }
  })()
  return {
    events,
    stop: () => ctl.abort(),
    async waitFor(name, after = 0, timeoutMs = 30_000) {
      const deadline = Date.now() + timeoutMs
      while (Date.now() < deadline) {
        const hit = events.find((e) => e.name === name && e.t >= after)
        if (hit) return hit
        await sleep(20)
      }
      throw new Error(`no '${name}' event within ${timeoutMs} ms; got ${events.map((e) => e.name).join(',')}`)
    },
  }
}
