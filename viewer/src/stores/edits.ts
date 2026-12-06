// The edit client: the one place that writes (POST /api/edit, contract/events.md, edit.ts).
//
//   submit(spec, { optimistic })  puts one edit at the end of an ordered queue and returns its result.
//                                 The client sends one request at a time, the next only after the answer.
//   optimistic display            `view` is the snapshot's register and requirements with the edits that
//                                 are not yet reflected applied on top (the `optimistic` callbacks).
//   200                           the display stays; the fingerprints of the answer are used for the next
//                                 request on the same item; the next snapshot replaces the display.
//   400 / 403                     the edit is undone and the message shown (a toast).
//   409                           the edit is undone and a conflict event is raised (item, yours, theirs);
//                                 the next snapshot shows theirs.
//   503                           the file is locked: the same request is resent after `retry` seconds (a
//                                 little longer each time) until it succeeds. `saving` stays true and
//                                 `lockedFile` names the file: the viewer shows "Saving…", never a failure (D53).
//
// The session token comes from <meta name="planner-edit-token" content="…"> in the served page.
import { computed, ref, shallowRef } from 'vue'
import type {
  ConflictItem,
  EditConflict,
  EditOk,
  EditOp,
  EditProblem,
  EditRequest,
  RowAt,
  RowRef,
} from '@/contract/edit'
import type { Register, Requirements } from '@/contract/snapshot'
import type { SnapshotStore } from './snapshot'
import { browserScheduler, type Scheduler, type ToastStore } from './toasts'

type DistributiveOmit<T, K extends keyof never> = T extends unknown ? Omit<T, K> : never

/** An edit as the caller writes it: an `EditRequest` without the token (the client adds it). */
export type EditSpec = DistributiveOmit<EditRequest, 'token'>

/** The data an optimistic edit changes; copies of the snapshot's, so a callback may mutate them freely. */
export interface EditDraft {
  register: Register
  requirements: Requirements
}

export interface SubmitOptions {
  /** Applies the edit to the displayed data at once; undone when the edit is refused or conflicts. */
  optimistic?: (draft: EditDraft) => void
}

export type EditResult =
  | { status: 'ok'; answer: EditOk; created_id?: string }
  /** 400: refused, nothing written, the optimistic display is undone. */
  | { status: 'rejected'; problem: EditProblem }
  /** 403: the guard refused the request (a page from before a restart): reload the page. */
  | { status: 'forbidden'; problem: EditProblem }
  /** 409: somebody else changed the item; a conflict event was raised. */
  | { status: 'conflict'; conflict: EditConflict }
  /** The service could not be reached or answered something unexpected; nothing is known to be written. */
  | { status: 'failed'; message: string }
  /** The client was stopped before the edit was sent. */
  | { status: 'cancelled' }

export interface ConflictEvent {
  id: number
  op: EditOp
  item: ConflictItem
  /** What the request carried (shown with Copy so it is not lost); null for edits without text. */
  yours: string | null
  /** The item's text in the file now; null when it no longer exists or has no text. */
  theirs: string | null
}

export interface EditsOptions {
  snapshot: Pick<SnapshotStore, 'snapshot' | 'onApplied'>
  toasts?: Pick<ToastStore, 'push'>
  schedule?: Scheduler
  fetchImpl?: typeof fetch
  /** Relative on purpose: the viewer works under any URL prefix. */
  url?: string
  /** The session token; default: the `planner-edit-token` meta tag of the page. */
  token?: () => string | null
}

type EntryState = 'queued' | 'sending' | 'acked'

interface Entry {
  seq: number
  spec: EditSpec
  optimistic: ((draft: EditDraft) => void) | undefined
  state: EntryState
  /** The snapshot showing when the request was sent: a different one at the answer may already hold the edit. */
  baseId: string | null
  resolve: (result: EditResult) => void
}

/** The retry delay: the service's `retry` seconds, 1.5 times longer each time, at most 30 s. */
export function retryDelayMs(retrySeconds: number, attempt: number): number {
  const base = Math.max(0.1, retrySeconds) * 1000
  return Math.min(base * 1.5 ** attempt, Math.max(base, 30_000))
}

export function readEditToken(): string | null {
  if (typeof document === 'undefined') return null
  const content = document.querySelector('meta[name="planner-edit-token"]')?.getAttribute('content')
  return content ? content : null
}

function isRowAt(ref: RowRef): ref is RowAt {
  return 'index' in ref
}

export function createEditsStore(options: EditsOptions) {
  const { snapshot, toasts } = options
  const schedule = options.schedule ?? browserScheduler
  const url = options.url ?? 'api/edit'
  const doFetch = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const readToken = options.token ?? readEditToken

  /** Every edit that is queued, in flight or answered 200 but not yet reflected by a snapshot, in order. */
  const entries = shallowRef<Entry[]>([])
  /** The file is locked and the edit is being resent (503). */
  const lockedFile = ref<string | null>(null)
  const conflicts = shallowRef<ConflictEvent[]>([])
  /** When the last edit was answered 200. */
  const lastSavedAt = ref<Date | null>(null)

  /** Edits not yet answered 200 (queued, in flight, waiting for the lock). */
  const pending = computed(() => entries.value.filter((e) => e.state !== 'acked').length)
  /** Show "Saving…": an edit is on its way. */
  const saving = computed(() => pending.value > 0)
  /** The edit in flight is waiting for a locked file (503); still "Saving…", never a failure. */
  const waitingForLock = computed(() => lockedFile.value !== null)
  /** A page without the token (no service) cannot write. */
  function canEdit(): boolean {
    return readToken() !== null
  }

  let nextSeq = 1
  let nextConflictId = 1
  let running = false
  let stopped = false
  let cancelSleep: (() => void) | null = null
  let wake: (() => void) | null = null
  /** The owner's own saves (answered 200), per row index and per record ID, oldest first: [from, to].
   * They are kept after the next snapshot: an editor that started before the owner's own save still
   * holds the old fingerprint, and that change is the owner's, not someone else's. */
  const rowSaved = new Map<number, Array<[string, string]>>()
  const reqSaved = new Map<string, Array<[string, string]>>()
  const conflictListeners = new Set<(event: ConflictEvent) => void>()

  // --- optimistic display ------------------------------------------------------------------------

  /** The register and requirements to show: the snapshot's, with the edits not yet reflected applied. */
  const view = computed<EditDraft | null>(() => {
    const snap = snapshot.snapshot.value
    if (!snap) return null
    const patches = entries.value.filter((e) => e.optimistic)
    if (patches.length === 0) return { register: snap.register, requirements: snap.requirements }
    const draft: EditDraft = { register: structuredClone(snap.register), requirements: structuredClone(snap.requirements) }
    for (const entry of patches) {
      try {
        entry.optimistic!(draft)
      } catch {
        // a display patch that does not fit the data is skipped; the next snapshot is the truth
      }
    }
    return draft
  })

  function setEntries(next: Entry[]): void {
    entries.value = next
  }
  function remove(entry: Entry): void {
    setEntries(entries.value.filter((e) => e !== entry))
  }

  // A new snapshot: the edits answered 200 are reflected by now.
  snapshot.onApplied(() => {
    if (entries.value.some((e) => e.state === 'acked')) setEntries(entries.value.filter((e) => e.state !== 'acked'))
  })

  // --- fingerprints --------------------------------------------------------------------------------

  /**
   * The item's fingerprint after the owner's last save, when `fp` leads to it through the owner's own
   * saves only (each save started where the one before ended); otherwise `fp` itself. A change by
   * somebody else between two saves breaks the chain, so an editor that started before it keeps its
   * old fingerprint and gets 409. Content can come back (indent then outdent): the chain then holds a
   * fingerprint twice, which is fine, since only membership counts.
   */
  function follow(saves: Array<[string, string]> | undefined, fp: string): string {
    if (!saves || saves.length === 0) return fp
    const latest = saves[saves.length - 1]![1]
    let head = latest
    for (let i = saves.length - 1; i >= 0; i--) {
      const [from, to] = saves[i]!
      if (to !== head) break
      if (fp === to || fp === from) return latest
      head = from
    }
    return fp
  }

  function record<K>(chains: Map<K, Array<[string, string]>>, key: K, from: string, to: string): void {
    let saves = chains.get(key)
    if (!saves) chains.set(key, (saves = []))
    saves.push([from, to])
    if (saves.length > 50) saves.shift()
  }

  function freshRow<T extends RowRef | null>(ref: T): T {
    if (ref === null || !isRowAt(ref)) return ref
    const fp = follow(rowSaved.get(ref.index), ref.fingerprint)
    return (fp === ref.fingerprint ? ref : { index: ref.index, fingerprint: fp }) as T
  }

  /** The request with the fingerprints the last 200 answers returned for the same items. */
  function withFreshFingerprints(spec: EditSpec): EditSpec {
    switch (spec.op) {
      case 'add_row':
      case 'add_requirement':
        return { ...spec, after: freshRow(spec.after) }
      case 'set_row_text':
        return { ...spec, row: freshRow(spec.row) }
      case 'set_tag':
        return { ...spec, row: freshRow(spec.row) }
      case 'delete_rows':
        return { ...spec, rows: spec.rows.map((r) => freshRow(r)) }
      case 'move_rows':
        return { ...spec, rows: spec.rows.map((r) => freshRow(r)), after: freshRow(spec.after) }
      case 'indent_rows':
        return { ...spec, rows: spec.rows.map((r) => freshRow(r)) }
      case 'set_field':
      case 'delete_requirement': {
        const fp = follow(reqSaved.get(spec.id), spec.fingerprint)
        return fp === spec.fingerprint ? spec : { ...spec, fingerprint: fp }
      }
      default:
        return spec
    }
  }

  /** The row references a request carried, by index, so an answer's new fingerprint knows what it replaced. */
  function carriedRows(spec: EditSpec): Map<number, string> {
    const out = new Map<number, string>()
    const take = (ref: RowRef | null | undefined): void => {
      if (ref && isRowAt(ref)) out.set(ref.index, ref.fingerprint)
    }
    switch (spec.op) {
      case 'set_row_text':
      case 'set_tag':
        take(spec.row)
        break
      case 'delete_rows':
        spec.rows.forEach(take)
        break
      case 'move_rows':
      case 'indent_rows':
        spec.rows.forEach(take)
        break
      default:
        break
    }
    return out
  }

  /** `spec` as submitted: its fingerprints are the ones the caller had (from the snapshot). */
  function remember(spec: EditSpec, answer: EditOk): void {
    // These shift the indexes of the rows below: what was remembered for an index no longer holds.
    if (['add_row', 'add_requirement', 'delete_rows', 'delete_requirement', 'move_rows'].includes(spec.op)) rowSaved.clear()
    if (spec.op === 'delete_requirement') reqSaved.delete(spec.id)
    const carried = carriedRows(spec)
    for (const row of answer.rows ?? []) {
      const from = carried.get(row.index)
      if (from !== undefined) record(rowSaved, row.index, from, row.fingerprint)
    }
    if (spec.op === 'set_field') {
      for (const rec of answer.requirements ?? []) {
        if (rec.id === spec.id) record(reqSaved, rec.id, spec.fingerprint, rec.fingerprint)
      }
    }
  }

  // --- sending ---------------------------------------------------------------------------------------

  function sleep(ms: number): Promise<boolean> {
    return new Promise((resolve) => {
      const cancel = schedule(() => {
        cancelSleep = null
        wake = null
        resolve(true)
      }, ms)
      cancelSleep = cancel
      wake = () => resolve(false)
    })
  }

  async function readBody(response: Response): Promise<unknown> {
    try {
      return await response.json()
    } catch {
      return null
    }
  }

  function problemOf(body: unknown, status: number): EditProblem {
    const problem = (body as { problem?: EditProblem } | null)?.problem
    if (problem && typeof problem.message === 'string') return problem
    return { code: 'INVALID_REQUEST', message: `The service answered ${status}.` }
  }

  function finish(entry: Entry, result: EditResult, keep = false): void {
    if (keep) {
      entry.state = 'acked'
      setEntries([...entries.value]) // the state change is a change of the list
    } else {
      remove(entry)
    }
    entry.resolve(result)
  }

  function raiseConflict(entry: Entry, conflict: EditConflict): void {
    const event: ConflictEvent = { id: nextConflictId++, op: entry.spec.op, item: conflict.item, yours: conflict.yours, theirs: conflict.theirs }
    conflicts.value = [...conflicts.value, event]
    for (const fn of [...conflictListeners]) fn(event)
  }

  async function send(entry: Entry): Promise<void> {
    entry.state = 'sending'
    entry.baseId = snapshot.snapshot.value?.meta.snapshot_id ?? null
    setEntries([...entries.value])
    let attempt = 0
    for (;;) {
      if (stopped) return finish(entry, { status: 'cancelled' })
      const token = readToken()
      if (token === null) {
        const problem: EditProblem = { code: 'FORBIDDEN', message: 'This page has no edit token. Reload the page.' }
        toasts?.push(problem.message, { kind: 'warning' })
        return finish(entry, { status: 'forbidden', problem })
      }
      const request = { ...withFreshFingerprints(entry.spec), token } as EditRequest
      let response: Response
      try {
        response = await doFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(request) })
      } catch (e) {
        const message = e instanceof Error ? e.message : String(e)
        toasts?.push(`The change could not be sent: ${message}`, { kind: 'warning' })
        return finish(entry, { status: 'failed', message })
      }
      const body = await readBody(response)

      if (response.status === 200) {
        lockedFile.value = null
        const answer = (body ?? { ok: true }) as EditOk
        remember(request, answer) // as sent: a save made from a fresh fingerprint extends the chain
        lastSavedAt.value = new Date()
        const result: EditResult = answer.created_id === undefined ? { status: 'ok', answer } : { status: 'ok', answer, created_id: answer.created_id }
        // A snapshot that arrived while the request was out may already hold the edit.
        const reflected = (snapshot.snapshot.value?.meta.snapshot_id ?? null) !== entry.baseId
        return finish(entry, result, !reflected)
      }
      if (response.status === 503) {
        const info = body as { retry?: number; file?: string } | null
        lockedFile.value = typeof info?.file === 'string' ? info.file : ''
        const retry = Number(info?.retry ?? response.headers.get('Retry-After') ?? 1)
        const waited = await sleep(retryDelayMs(Number.isFinite(retry) ? retry : 1, attempt++))
        if (!waited) return finish(entry, { status: 'cancelled' })
        continue
      }
      lockedFile.value = null
      if (response.status === 409) {
        const conflict = (body as { conflict?: EditConflict } | null)?.conflict ?? { item: { kind: 'row' as const }, yours: null, theirs: null }
        raiseConflict(entry, conflict)
        return finish(entry, { status: 'conflict', conflict })
      }
      const problem = problemOf(body, response.status)
      toasts?.push(problem.message, { kind: 'warning' })
      return finish(entry, response.status === 403 ? { status: 'forbidden', problem } : { status: 'rejected', problem })
    }
  }

  async function pump(): Promise<void> {
    if (running) return
    running = true
    try {
      for (;;) {
        const next = entries.value.find((e) => e.state === 'queued')
        if (!next || stopped) break
        await send(next)
      }
    } finally {
      running = false
      lockedFile.value = null
    }
  }

  /**
   * Queue one edit. The returned promise settles with the answer; the edits go out strictly in the order
   * they were submitted, one at a time.
   */
  function submit(spec: EditSpec, submitOptions: SubmitOptions = {}): Promise<EditResult> {
    if (stopped) return Promise.resolve({ status: 'cancelled' })
    return new Promise<EditResult>((resolve) => {
      const entry: Entry = { seq: nextSeq++, spec, optimistic: submitOptions.optimistic, state: 'queued', baseId: null, resolve }
      setEntries([...entries.value, entry])
      void pump()
    })
  }

  function dismissConflict(id: number): void {
    conflicts.value = conflicts.value.filter((c) => c.id !== id)
  }

  /** Listen to conflicts (409). Returns the function that stops listening. */
  function onConflict(fn: (event: ConflictEvent) => void): () => void {
    conflictListeners.add(fn)
    return () => conflictListeners.delete(fn)
  }

  /** Stop: queued edits are cancelled and the retry timer is cleared. */
  function stop(): void {
    stopped = true
    cancelSleep?.()
    wake?.()
    for (const entry of entries.value) if (entry.state === 'queued') entry.resolve({ status: 'cancelled' })
    setEntries(entries.value.filter((e) => e.state === 'sending'))
  }

  return { view, pending, saving, waitingForLock, lockedFile, canEdit, lastSavedAt, conflicts, submit, dismissConflict, onConflict, stop }
}

export type EditsStore = ReturnType<typeof createEditsStore>
