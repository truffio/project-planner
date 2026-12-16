// The changes store (S11, #262, #263, #252, #258): what the service's `changed` events say about who
// changed the plan, shown as
//   marks         rows the assistant added or changed (`assistant`, `owner-chat`), for 60 s or until the
//                 owner's next click; the owner's own edits (`owner-viewer`) and changes seen in the files
//                 (`file`) raise no mark and no notice (contract/events.md, TO #320)
//   notice        "The assistant changed the plan" + the event's summary, closing by itself within 10 s
//   lastChange    the status bar's "Last change": the items and who changed them
//   announcement  a plan opened from outside this window (the assistant), said once after the reload
// The store holds no plan data; views ask `markOf(id)` and bind the result as `data-change`.
import { shallowRef } from 'vue'
import type { ChangeAuthor, ChangeKind, ChangedEvent, ChangedItem } from '@/contract/snapshot'
import { browserScheduler, type Scheduler, type ToastStore } from './toasts'

/** How long a mark stays (S11: "fades after a minute"). */
export const MARK_MS = 60_000
/** How long the notice stays (#318: closes within 10 s). */
export const NOTICE_MS = 10_000
const ANNOUNCE_KEY = 'planner.opened-project'

/** Authors whose changes the owner has not seen being made: they get marks and a notice. */
export function isAssistantAuthor(author: ChangeAuthor): boolean {
  return author === 'assistant' || author === 'owner-chat'
}

/** The author in words, for "Last change: …, by the assistant, 14:41" (S11 element 3). */
export function authorWords(author: ChangeAuthor): string {
  switch (author) {
    case 'assistant':
      return 'the assistant'
    case 'owner-chat':
      return 'you (chat)'
    case 'owner-viewer':
      return 'you (viewer)'
    default:
      return 'another program'
  }
}

export interface ChangeMark {
  /** `added`: a new row; `changed`: an existing one. */
  change: 'added' | 'changed'
  author: ChangeAuthor
}

export interface ChangeNotice {
  id: number
  title: string
  text: string
  author: ChangeAuthor
}

export interface LastChangeInfo {
  author: ChangeAuthor
  items: ChangedItem[]
  summary: string
  /** HH:MM when the event arrived. */
  time: string
}

export interface ProjectOpened {
  folder?: string | null
  by?: ChangeAuthor
}

/** The slice of Storage used for the "plan opened" announcement (it must survive the page reload). */
export interface AnnounceStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface ChangesOptions {
  toasts: Pick<ToastStore, 'push'>
  schedule?: Scheduler
  now?: () => Date
  markMs?: number
  noticeMs?: number
  storage?: AnnounceStorage | null
}

function defaultStorage(): AnnounceStorage | null {
  try {
    return typeof sessionStorage === 'undefined' ? null : sessionStorage
  } catch {
    return null
  }
}

function hhmm(date: Date): string {
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

const VERBS: Record<ChangeKind, string> = { added: 'added', changed: 'changed', deleted: 'deleted' }
const MAX_NAMED = 4

/**
 * The items of a change in words, for the status bar: "1.2.4, 1.2.5 added and 1.1.4 changed". `label`
 * turns an item into what the owner sees (a task's WBS number; the ID otherwise). Long lists are cut:
 * "1.2.1, 1.2.2, 1.2.3, 1.2.4 and 3 more added".
 */
export function describeItems(items: readonly ChangedItem[], label: (item: ChangedItem) => string): string {
  const parts: string[] = []
  for (const kind of ['added', 'changed', 'deleted'] as const) {
    const names: string[] = []
    for (const item of items) {
      if (item.change !== kind) continue
      const name = label(item)
      if (!names.includes(name)) names.push(name)
    }
    if (names.length === 0) continue
    const shown = names.slice(0, MAX_NAMED).join(', ')
    const more = names.length > MAX_NAMED ? ` and ${names.length - MAX_NAMED} more` : ''
    parts.push(`${shown}${more} ${VERBS[kind]}`)
  }
  return parts.join(' and ')
}

/** "Last change: …" for a change seen by the event stream; `label` as in `describeItems`. */
export function lastChangeText(last: LastChangeInfo, label: (item: ChangedItem) => string): string {
  const what = describeItems(last.items, label) || last.summary
  return `${what}, by ${authorWords(last.author)}, ${last.time}`
}

export function createChangesStore(options: ChangesOptions) {
  const schedule = options.schedule ?? browserScheduler
  const now = options.now ?? (() => new Date())
  const markMs = options.markMs ?? MARK_MS
  const noticeMs = options.noticeMs ?? NOTICE_MS
  const storage = options.storage === undefined ? defaultStorage() : options.storage

  const marks = shallowRef<ReadonlyMap<string, ChangeMark>>(new Map())
  const notice = shallowRef<ChangeNotice | null>(null)
  const lastChange = shallowRef<LastChangeInfo | null>(null)
  /** Who last changed each item, while the answer is still of use (names the author in a conflict). */
  const authors = new Map<string, ChangeAuthor>()

  const markTimers = new Map<string, () => void>()
  let noticeTimer: (() => void) | null = null
  let nextNoticeId = 1

  // --- marks ---------------------------------------------------------------------------------

  function setMarks(next: Map<string, ChangeMark>): void {
    marks.value = next
  }

  function unmark(id: string): void {
    markTimers.get(id)?.()
    markTimers.delete(id)
    if (!marks.value.has(id)) return
    const next = new Map(marks.value)
    next.delete(id)
    setMarks(next)
  }

  function mark(id: string, change: ChangeMark['change'], author: ChangeAuthor): void {
    markTimers.get(id)?.()
    // An item added a moment ago and changed again is still new.
    const kept = marks.value.get(id)?.change === 'added' ? 'added' : change
    const next = new Map(marks.value)
    next.set(id, { change: kept, author })
    setMarks(next)
    markTimers.set(id, schedule(() => unmark(id), markMs))
  }

  /** The mark of an item (a row, a requirement, a person, ...), or null. */
  function markOf(id: string | null | undefined): ChangeMark | null {
    return id ? (marks.value.get(id) ?? null) : null
  }

  /** The attributes a row binds to show its mark: `data-change="added|changed"`; nothing without one. */
  function attrs(id: string | null | undefined): { 'data-change'?: ChangeMark['change'] } {
    const m = markOf(id)
    return m ? { 'data-change': m.change } : {}
  }

  function clearMarks(): void {
    for (const cancel of markTimers.values()) cancel()
    markTimers.clear()
    if (marks.value.size > 0) setMarks(new Map())
  }

  /** The owner's next click clears the marks; returns the function that stops listening. */
  function watchClicks(target: Pick<EventTarget, 'addEventListener' | 'removeEventListener'> = document): () => void {
    const onClick = (): void => clearMarks()
    target.addEventListener('click', onClick)
    return () => target.removeEventListener('click', onClick)
  }

  // --- notice --------------------------------------------------------------------------------

  function dismissNotice(): void {
    noticeTimer?.()
    noticeTimer = null
    notice.value = null
  }

  function showNotice(author: ChangeAuthor, summary: string): void {
    noticeTimer?.()
    const title = author === 'owner-chat' ? 'The assistant changed the plan as you asked' : 'The assistant changed the plan'
    const id = nextNoticeId++
    notice.value = { id, title, text: summary, author }
    noticeTimer = schedule(() => {
      if (notice.value?.id === id) notice.value = null
      noticeTimer = null
    }, noticeMs)
  }

  // --- events --------------------------------------------------------------------------------

  /** A `changed` event (contract/events.md). */
  function onChanged(event: ChangedEvent): void {
    lastChange.value = { author: event.author, items: event.items, summary: event.summary, time: hhmm(now()) }
    for (const item of event.items) authors.set(item.id, event.author)
    if (!isAssistantAuthor(event.author)) return // the owner's own edits and changes in files: no mark, no notice
    for (const item of event.items) {
      if (item.change === 'deleted') unmark(item.id)
      else mark(item.id, item.change, event.author)
    }
    if (event.summary) showNotice(event.author, event.summary)
  }

  /** Who last changed an item (as the events said), or null. */
  function authorOf(id: string | null | undefined): ChangeAuthor | null {
    return id ? (authors.get(id) ?? null) : null
  }

  // --- a plan opened from outside this window (#258) -----------------------------------------

  /**
   * Another project was opened by something other than this window (the `project` event): remember
   * it across the reload the viewer is about to do, and say it afterwards (`consumeOpened`).
   */
  function announceOpened(event: ProjectOpened = {}): void {
    try {
      storage?.setItem(ANNOUNCE_KEY, JSON.stringify({ by: event.by ?? null }))
    } catch {
      // no storage: the page still follows the plan, it only does not say so
    }
  }

  /** This window opened the project itself (File menu): nothing to announce after the reload. */
  function forgetOpened(): void {
    try {
      storage?.removeItem(ANNOUNCE_KEY)
    } catch {
      // ignore
    }
  }

  /** After the reload: say that a plan was opened for the owner, once. Returns true when it did. */
  function consumeOpened(name: string): boolean {
    let raw: string | null = null
    try {
      raw = storage?.getItem(ANNOUNCE_KEY) ?? null
      storage?.removeItem(ANNOUNCE_KEY)
    } catch {
      return false
    }
    if (raw === null) return false
    let by: ChangeAuthor | null = null
    try {
      by = (JSON.parse(raw) as { by?: ChangeAuthor | null }).by ?? null
    } catch {
      // an old or broken value: announce without an author
    }
    options.toasts.push(
      by === 'assistant' ? `The assistant opened the plan ${name}` : `The plan ${name} was opened from outside this window`,
      { ttl: noticeMs },
    )
    return true
  }

  /** Stop every timer (the app stops). */
  function stop(): void {
    clearMarks()
    dismissNotice()
  }

  return {
    marks,
    notice,
    lastChange,
    markOf,
    attrs,
    authorOf,
    clearMarks,
    watchClicks,
    dismissNotice,
    onChanged,
    announceOpened,
    forgetOpened,
    consumeOpened,
    stop,
  }
}

export type ChangesStore = ReturnType<typeof createChangesStore>
