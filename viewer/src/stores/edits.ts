// The edit client: the one place that writes (POST /api/edit, contract/events.md, edit.ts).
//
//   submit(spec, { optimistic })  puts one edit at the end of an ordered queue and returns its result.
//                                 The client sends one request at a time, the next only after the answer.
//   optimistic display            `view` is the snapshot's register and requirements with the edits that
//                                 are not yet reflected applied on top (the `optimistic` callbacks).
//   200                           the display stays; the fingerprints of the answer are used for the next
//                                 request on the same item; the display is dropped when a snapshot shows
//                                 the edit (see "reconciling" below), not merely because a snapshot came.
//   400 / 403                     the edit is undone and the message shown (a toast).
//   409                           the edit is undone and a conflict event is raised (item, yours, theirs);
//                                 the next snapshot shows theirs.
//   503                           the file is locked: the same request is resent after `retry` seconds (a
//                                 little longer each time) until it succeeds. `saving` stays true and
//                                 `lockedFile` names the file: the viewer shows "Saving…", never a failure (D53).
//
// The session token comes from <meta name="planner-edit-token" content="…"> in the served page.
//
// Reconciling. A snapshot is built from the files as they were when its build read them, and a build
// that was already running when an edit was written arrives after the answer without the edit. So a
// new snapshot does not mean "the edits answered so far are in it": an edit's display stays until a
// snapshot holds the edit. The service numbers its writes: the answer gives the number (`edit_seq`), and
// a snapshot says up to which one it holds (`meta.edit_seq`). Without the numbers a snapshot must show
// the edit itself (its witness: the rows and records the answer says were written, or
// what `SubmitOptions.reflected` checks), and a later edit shown means every earlier one is in too (the
// service writes them in order). While an edit is on its way the snapshot may already hold it, so the
// `optimistic` callbacks must give the same result on data that already has the edit (set a value, put
// rows in place; never "add one to the indent").
//
// The row references of a request come from the snapshot shown when it was submitted, which can be one
// built between two of the owner's edits. Before sending, each is carried through the owner's edits
// that snapshot did not hold (`rowTransform`: where a move, an add or a delete put the row, and the
// fingerprint an edit of the row wrote), so the request names the rows as the file has them.
import { computed, ref, shallowRef } from 'vue'
import type {
  ConflictItem,
  EditConflict,
  EditOk,
  EditProblem,
  EditRequest,
  RowAt,
  RowRef,
} from '@/contract/edit'
import type { Register, RegisterRow, Requirements } from '@/contract/snapshot'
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
  /**
   * Applies the edit to the displayed data at once; undone when the edit is refused or conflicts.
   * It must be idempotent: it is also applied to a snapshot that already holds the edit.
   */
  optimistic?: (draft: EditDraft) => void
  /**
   * Whether a snapshot's data shows this edit, after a 200 `answer`: for edits whose answer names no
   * written row or record to look for (a move only changes the order). Default: `reflectedIn`.
   */
  reflected?: (data: EditDraft, answer: EditOk) => boolean
}

/**
 * Whether `data` (a snapshot's) shows the edit `spec` answered 200 with `answer`: every row and record
 * the answer says were written is there with its new fingerprint, and what the operation changes
 * otherwise (a column, a deleted record) is as it says. Null when nothing can tell.
 */
export function reflectedIn(spec: EditSpec, answer: EditOk, data: EditDraft): boolean | null {
  const checks: boolean[] = []
  const { rows } = data.register
  if (answer.rows?.length) {
    checks.push(answer.rows.every((w) => rows.some((r) => r.arranged && r.index === w.index && r.fingerprint === w.fingerprint)))
  }
  const records = new Map(data.requirements.records.map((r) => [r.id, r]))
  if (answer.requirements?.length) checks.push(answer.requirements.every((w) => records.get(w.id)?.fingerprint === w.fingerprint))
  const columns = data.register.columns
  switch (spec.op) {
    case 'add_requirement':
      if (answer.created_id !== undefined) checks.push(records.has(answer.created_id))
      break
    case 'delete_requirement':
      checks.push(!records.has(spec.id))
      break
    case 'change_kind':
      // a title or note made a record (#344): the record is there; a record made a title or note: gone
      if (answer.created_id !== undefined) checks.push(records.has(answer.created_id))
      else if ('id' in spec.row && (spec.kind === 'title' || spec.kind === 'note')) checks.push(!records.has(spec.row.id))
      break
    case 'delete_rows':
      checks.push(spec.rows.every((ref) => !rows.some((r) => r.arranged && r.index === ref.index && r.fingerprint === ref.fingerprint)))
      break
    case 'add_column':
      if (answer.created_id !== undefined) checks.push(columns.some((c) => c.id === answer.created_id))
      break
    case 'rename_column':
      checks.push(columns.find((c) => c.id === spec.id)?.name === spec.name)
      break
    case 'move_column': {
      const at = columns.findIndex((c) => c.id === spec.id)
      checks.push(at >= 0 && at === Math.min(spec.to, columns.length - 1))
      break
    }
    case 'remove_column':
      checks.push(!columns.some((c) => c.id === spec.id))
      break
    default:
      break
  }
  return checks.length === 0 ? null : checks.every(Boolean)
}

/** The key of the calendar block in the chains of plan saves. */
const CALENDAR_KEY = 'calendar'

/** Snapshots after the answer that do not show an edit before its display is dropped anyway (see `prune`). */
export const MAX_MISSES = 3

/** The row references a request carried, by index, so an answer's new fingerprint knows what it replaced. */
function carriedRows(spec: EditSpec): Map<number, string> {
  const out = new Map<number, string>()
  const take = (ref: RowRef | null | undefined): void => {
    if (ref && isRowAt(ref)) out.set(ref.index, ref.fingerprint)
  }
  switch (spec.op) {
    case 'set_row_text':
    case 'set_tag':
    case 'change_kind':
      take(spec.row)
      break
    case 'delete_rows':
    case 'move_rows':
    case 'indent_rows':
      spec.rows.forEach(take)
      break
    default:
      break
  }
  return out
}

/**
 * Where a row of register.yaml is after the edit `spec` (as sent) was answered 200 with `answer`: a row
 * reference from before the edit, as it is after it. A row the edit wrote gets its new fingerprint when
 * the reference carried the one the edit replaced (else it is left as it is: somebody else's change
 * since gives a conflict, as it should). Null when the edit moved rows in a way the answer does not
 * tell (requirements given their first row of the file, a record deleted). Undefined: rows unchanged.
 */
export function rowTransform(spec: EditSpec, answer: EditOk): ((ref: RowAt) => RowAt | null) | undefined {
  const written = new Map((answer.rows ?? []).map((w) => [w.index, w.fingerprint]))
  const carried = carriedRows(spec)
  /** `ref` at `index`: with the fingerprint written there when the edit replaced the one `ref` had. */
  const moved = (ref: RowAt, index: number): RowAt => {
    const to = written.get(index)
    return { index, fingerprint: to !== undefined && carried.get(ref.index) === ref.fingerprint ? to : ref.fingerprint }
  }
  const opaque = (): null => null
  switch (spec.op) {
    case 'set_tag':
    case 'set_row_text':
    case 'indent_rows':
    case 'change_kind': // the row keeps its place (#344)
      return written.size === 0 ? undefined : (ref) => moved(ref, ref.index)
    case 'move_rows': {
      if (!spec.rows.every(isRowAt) || (spec.after !== null && !isRowAt(spec.after))) return opaque
      const from = (spec.rows as RowAt[]).map((r) => r.index)
      const k = from.length
      const above = (j: number): number => from.filter((m) => m < j).length
      // the position of `after` among the rows that stay, -1 for the top
      const afterAt = spec.after === null ? -1 : spec.after.index - above(spec.after.index)
      return (ref) => {
        const at = from.indexOf(ref.index)
        if (at >= 0) return moved(ref, afterAt + 1 + at)
        const rest = ref.index - above(ref.index)
        return moved(ref, rest > afterAt ? rest + k : rest)
      }
    }
    case 'add_row':
    case 'add_requirement': {
      // one row is created at its index; with more (unarranged requirements written first) it is not known where
      const created = answer.rows ?? []
      if ((spec.after !== null && !isRowAt(spec.after)) || created.length !== 1) return opaque
      const { index: c, fingerprint } = created[0]!
      return (ref) => (ref.index < c || (ref.index === c && ref.fingerprint === fingerprint) ? ref : { index: ref.index + 1, fingerprint: ref.fingerprint })
    }
    case 'delete_rows': {
      const gone = spec.rows.map((r) => r.index)
      return (ref) => (gone.includes(ref.index) ? ref : { index: ref.index - gone.filter((g) => g < ref.index).length, fingerprint: ref.fingerprint })
    }
    case 'delete_requirement':
      return opaque
    default:
      return undefined
  }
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
  op: EditSpec['op']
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
  reflected: SubmitOptions['reflected']
  state: EntryState
  /** The snapshot showing when the request was sent: it cannot hold the edit. */
  baseId: string | null
  /** After a 200: the request as sent (fresh fingerprints), the answer, and the snapshot showing when it came. */
  sent: EditSpec | null
  answer: EditOk | null
  ackId: string | null
  /** Snapshots seen after the answer that do not show the edit, and the last one counted. */
  misses: number
  missId: string | null
  /** After a 200: where the rows of register.yaml went (see `rowTransform`). */
  transform: ((ref: RowAt) => RowAt | null) | undefined
  /** At submit: the rows of the snapshot shown, and the edits it did not hold yet (references are from it). */
  baseRows: readonly RegisterRow[]
  before: readonly Entry[]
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
  /** The calendar (CALENDAR_KEY) and people (`person:<id>`): fingerprints chained by the owner's saves. */
  const planSaved = new Map<string, Array<[string, string]>>()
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

  /**
   * Whether the snapshot showing now holds `entry` (answered 200). A snapshot that was showing when the
   * request went out cannot. Otherwise the witness decides; with none, any snapshot after the answer
   * counts. A witness that keeps failing (somebody else changed the item since, or the content came
   * back to what it was) gives up after MAX_MISSES snapshots, so the display never sticks.
   */
  function shown(entry: Entry, data: EditDraft, id: string | null): boolean {
    if (id === entry.baseId || entry.answer === null) return false
    // The numbers tell for sure. The content does not: after down and up again the rows are where they
    // were before both, so a snapshot from before them shows the second move too (#400).
    const written = entry.answer.edit_seq
    const held = snapshot.snapshot.value?.meta.edit_seq
    if (written !== undefined && held !== undefined) return held >= written
    const witness = entry.reflected ? entry.reflected(data, entry.answer) : reflectedIn(entry.sent ?? entry.spec, entry.answer, data)
    if (witness === null) return id !== entry.ackId
    if (witness) return true
    if (entry.missId !== id) {
      entry.missId = id
      entry.misses++
    }
    return entry.misses >= MAX_MISSES
  }

  /** Drop the display of the edits the snapshot holds: the last one it shows and every one before it. */
  function prune(): void {
    const snap = snapshot.snapshot.value
    if (!snap) return
    const data: EditDraft = { register: snap.register, requirements: snap.requirements }
    const id = snap.meta.snapshot_id
    let cut = -1
    entries.value.forEach((entry, i) => {
      if (entry.state === 'acked' && shown(entry, data, id)) cut = i
    })
    if (cut >= 0) setEntries(entries.value.filter((e, i) => i > cut || e.state !== 'acked'))
  }

  snapshot.onApplied(prune)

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

  /**
   * A row reference as the file has it now. `entry.baseRows` is the snapshot the caller saw when it
   * submitted, and `entry.before` the owner's edits that snapshot did not hold yet: a reference to a row
   * of that snapshot is carried through each of them (index and fingerprint). That snapshot can be one
   * built between two of the owner's edits (TO #203 under load). Then the chain of own saves of the row.
   */
  function freshRow<T extends RowRef | null>(ref: T, entry: Entry): T {
    if (ref === null || !isRowAt(ref)) return ref
    const at = followEdits(ref, entry)
    const fp = follow(rowSaved.get(at.index), at.fingerprint)
    if (fp === ref.fingerprint && at.index === ref.index) return ref
    return { index: at.index, fingerprint: fp } as T
  }

  function followEdits(ref: RowAt, entry: Entry): RowAt {
    if (!entry.baseRows.some((r) => r.arranged && r.index === ref.index && r.fingerprint === ref.fingerprint)) return ref
    let at = ref
    for (const e of entry.before) {
      if (!e.transform) continue // refused, or no row changed
      const next = e.transform(at)
      if (next === null) return ref // cannot tell where it went
      at = next
    }
    return at
  }

  /** The request with the fingerprints the last 200 answers returned for the same items. */
  function withFreshFingerprints(entry: Entry): EditSpec {
    const spec = entry.spec
    const fresh = <T extends RowRef | null>(ref: T): T => freshRow(ref, entry)
    switch (spec.op) {
      case 'add_row':
      case 'add_requirement':
        return { ...spec, after: fresh(spec.after) }
      case 'set_row_text':
        return { ...spec, row: fresh(spec.row) }
      case 'set_tag':
        return { ...spec, row: fresh(spec.row) }
      case 'change_kind': {
        // a record's row is named by its ID: its fingerprint follows the owner's last saves (#344)
        if (!('id' in spec.row) || spec.fingerprint === undefined) return { ...spec, row: fresh(spec.row) }
        const fp = follow(reqSaved.get(spec.row.id), spec.fingerprint)
        return fp === spec.fingerprint ? spec : { ...spec, fingerprint: fp }
      }
      case 'delete_rows':
        return { ...spec, rows: spec.rows.map((r) => fresh(r)) }
      case 'move_rows':
        return { ...spec, rows: spec.rows.map((r) => fresh(r)), after: fresh(spec.after) }
      case 'indent_rows':
        return { ...spec, rows: spec.rows.map((r) => fresh(r)) }
      case 'set_field':
      case 'delete_requirement': {
        const fp = follow(reqSaved.get(spec.id), spec.fingerprint)
        return fp === spec.fingerprint ? spec : { ...spec, fingerprint: fp }
      }
      // The calendar and the people (plan.yaml): the chain of the owner's saves of the same item.
      case 'set_calendar':
      case 'set_calendar_days': {
        const fp = follow(planSaved.get(CALENDAR_KEY), spec.fingerprint ?? '')
        return { ...spec, fingerprint: fp === '' ? null : fp }
      }
      case 'set_person':
      case 'delete_person': {
        const fp = follow(planSaved.get(`person:${spec.id}`), spec.fingerprint)
        return fp === spec.fingerprint ? spec : { ...spec, fingerprint: fp }
      }
      default:
        return spec
    }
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
    if ((spec.op === 'set_calendar' || spec.op === 'set_calendar_days') && answer.fingerprint !== undefined) {
      record(planSaved, CALENDAR_KEY, spec.fingerprint ?? '', answer.fingerprint ?? '')
    }
    if (spec.op === 'set_person' && typeof answer.fingerprint === 'string') {
      record(planSaved, `person:${spec.id}`, spec.fingerprint, answer.fingerprint)
    }
    if (spec.op === 'delete_person') planSaved.delete(`person:${spec.id}`)
    if (spec.op === 'set_field') {
      for (const rec of answer.requirements ?? []) {
        if (rec.id === spec.id) record(reqSaved, rec.id, spec.fingerprint, rec.fingerprint)
      }
    }
    if (spec.op === 'change_kind' && 'id' in spec.row && spec.fingerprint !== undefined) {
      const id = spec.row.id
      const rec = (answer.requirements ?? []).find((r) => r.id === id)
      if (rec) record(reqSaved, id, spec.fingerprint, rec.fingerprint)
      else reqSaved.delete(id) // made a title or note: the record is gone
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
    // needed only to send it: let go of the snapshot and the earlier edits
    entry.baseRows = []
    entry.before = []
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
      const request = { ...withFreshFingerprints(entry), token } as EditRequest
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
        entry.sent = request
        entry.transform = rowTransform(request, answer)
        entry.answer = answer
        entry.ackId = snapshot.snapshot.value?.meta.snapshot_id ?? null
        finish(entry, result, true)
        // A snapshot that arrived while the request was out may already hold the edit.
        prune()
        return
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
      const entry: Entry = {
        seq: nextSeq++,
        spec,
        optimistic: submitOptions.optimistic,
        reflected: submitOptions.reflected,
        state: 'queued',
        baseId: null,
        sent: null,
        answer: null,
        ackId: null,
        misses: 0,
        missId: null,
        transform: undefined,
        baseRows: snapshot.snapshot.value?.register.rows ?? [],
        before: entries.value,
        resolve,
      }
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
