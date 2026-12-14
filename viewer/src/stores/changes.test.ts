// The changes store (S11): marks per author, their expiry (60 s, next click), the notice, the last
// change and the announcement of a plan opened from outside. Fake timers drive the real scheduler.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChangedEvent } from '@/contract/snapshot'
import { createChangesStore, describeItems, lastChangeText, MARK_MS, NOTICE_MS, type ChangesStore } from './changes'
import { createToastStore } from './toasts'

const SUMMARY = '2 tasks added under 1.2 Construction · 1 sizing changed'

function event(author: ChangedEvent['author'], items: ChangedEvent['items'] = [], summary = SUMMARY): ChangedEvent {
  return { author, items, summary, files: ['wbs/20-construction.yaml'] }
}
const ITEMS: ChangedEvent['items'] = [
  { kind: 'task', id: 'T-124', change: 'added' },
  { kind: 'task', id: 'T-125', change: 'added' },
  { kind: 'task', id: 'T-114', change: 'changed' },
]

let store: ChangesStore
let toasts: ReturnType<typeof createToastStore>
beforeEach(() => {
  vi.useFakeTimers()
  toasts = createToastStore()
  store = createChangesStore({ toasts, now: () => new Date(2026, 11, 12, 14, 41), storage: null })
})
afterEach(() => {
  store.stop()
  toasts.clear()
  vi.useRealTimers()
})

describe('marks per author', () => {
  it.each(['assistant', 'owner-chat'] as const)('marks the added and changed items of %s', (author) => {
    store.onChanged(event(author, ITEMS))
    expect(store.markOf('T-124')).toMatchObject({ change: 'added', author })
    expect(store.markOf('T-125')?.change).toBe('added')
    expect(store.markOf('T-114')?.change).toBe('changed')
    expect(store.markOf('T-1')).toBeNull()
    expect(store.attrs('T-124')).toEqual({ 'data-change': 'added' })
    expect(store.attrs('T-1')).toEqual({})
  })

  it.each(['owner-viewer', 'file'] as const)('raises no mark and no notice for %s', (author) => {
    store.onChanged(event(author, ITEMS))
    expect(store.marks.value.size).toBe(0)
    expect(store.notice.value).toBeNull()
    // it is still the last change
    expect(store.lastChange.value?.author).toBe(author)
  })

  it('does not mark a deleted item and takes its mark away', () => {
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'changed' }]))
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'deleted' }]))
    expect(store.markOf('T-1')).toBeNull()
  })

  it('keeps an item added a moment ago as added when it is changed again', () => {
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'added' }]))
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'changed' }]))
    expect(store.markOf('T-1')?.change).toBe('added')
  })
})

describe('marks expire', () => {
  it('after 60 s', () => {
    store.onChanged(event('assistant', ITEMS))
    vi.advanceTimersByTime(MARK_MS - 1)
    expect(store.markOf('T-124')).not.toBeNull()
    vi.advanceTimersByTime(1)
    expect(store.markOf('T-124')).toBeNull()
    expect(store.marks.value.size).toBe(0)
  })

  it('count from the latest change of the item', () => {
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'changed' }]))
    vi.advanceTimersByTime(40_000)
    store.onChanged(event('assistant', [{ kind: 'task', id: 'T-1', change: 'changed' }]))
    vi.advanceTimersByTime(40_000)
    expect(store.markOf('T-1')).not.toBeNull()
    vi.advanceTimersByTime(20_000)
    expect(store.markOf('T-1')).toBeNull()
  })

  it('at the next click', () => {
    const target = new EventTarget()
    const stop = store.watchClicks(target)
    store.onChanged(event('assistant', ITEMS))
    expect(store.marks.value.size).toBe(3)
    target.dispatchEvent(new Event('click'))
    expect(store.marks.value.size).toBe(0)
    // a later change is marked again; after stopping, clicks no longer matter
    store.onChanged(event('assistant', ITEMS))
    stop()
    target.dispatchEvent(new Event('click'))
    expect(store.marks.value.size).toBe(3)
  })
})

describe('notice', () => {
  it('says what the assistant did, from the summary', () => {
    store.onChanged(event('assistant', ITEMS))
    expect(store.notice.value).toMatchObject({ title: 'The assistant changed the plan', text: SUMMARY, author: 'assistant' })
  })

  it('says it was as the owner asked for a change from the chat', () => {
    store.onChanged(event('owner-chat', ITEMS, '1 sizing changed'))
    expect(store.notice.value).toMatchObject({ title: 'The assistant changed the plan as you asked', text: '1 sizing changed' })
  })

  it('closes by itself within 10 s', () => {
    store.onChanged(event('assistant', ITEMS))
    vi.advanceTimersByTime(NOTICE_MS - 1)
    expect(store.notice.value).not.toBeNull()
    vi.advanceTimersByTime(1)
    expect(store.notice.value).toBeNull()
    expect(NOTICE_MS).toBeLessThanOrEqual(10_000)
  })

  it('is replaced by the next one, which gets its own 10 s', () => {
    store.onChanged(event('assistant', ITEMS, 'first'))
    vi.advanceTimersByTime(6000)
    store.onChanged(event('assistant', ITEMS, 'second'))
    vi.advanceTimersByTime(6000)
    expect(store.notice.value?.text).toBe('second')
    vi.advanceTimersByTime(4000)
    expect(store.notice.value).toBeNull()
  })

  it('can be closed by the owner', () => {
    store.onChanged(event('assistant', ITEMS))
    store.dismissNotice()
    expect(store.notice.value).toBeNull()
  })
})

describe('last change', () => {
  const label = (item: { id: string }) => ({ 'T-124': '1.2.4', 'T-125': '1.2.5', 'T-114': '1.1.4' })[item.id] ?? item.id

  it('names the items and the author', () => {
    store.onChanged(event('assistant', ITEMS))
    expect(lastChangeText(store.lastChange.value!, label)).toBe('1.2.4, 1.2.5 added and 1.1.4 changed, by the assistant, 14:41')
  })

  it.each([
    ['owner-chat', 'by you (chat)'],
    ['owner-viewer', 'by you (viewer)'],
  ] as const)('says %s as "%s"', (author, words) => {
    store.onChanged(event(author, [{ kind: 'task', id: 'T-114', change: 'changed' }]))
    expect(lastChangeText(store.lastChange.value!, label)).toBe(`1.1.4 changed, ${words}, 14:41`)
  })

  it('falls back to the summary when no items are named (a change seen in the files)', () => {
    store.onChanged(event('file', [], 'plan.yaml changed'))
    expect(lastChangeText(store.lastChange.value!, label)).toBe('plan.yaml changed, by another program, 14:41')
  })

  it('cuts a long list', () => {
    const items = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => ({ kind: 'task' as const, id, change: 'added' as const }))
    expect(describeItems(items, (i) => i.id)).toBe('a, b, c, d and 2 more added')
  })

  it('remembers who changed an item', () => {
    store.onChanged(event('assistant', ITEMS))
    expect(store.authorOf('T-114')).toBe('assistant')
    expect(store.authorOf('nobody')).toBeNull()
  })
})

describe('a plan opened from outside this window', () => {
  function memory() {
    const data = new Map<string, string>()
    return {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
      data,
    }
  }

  it('is announced once after the reload, naming the assistant when the service says so', () => {
    const storage = memory()
    const before = createChangesStore({ toasts, storage })
    before.announceOpened({ folder: 'C:\\plans\\harbour', by: 'assistant' })
    const after = createChangesStore({ toasts, storage }) // the reloaded page
    expect(after.consumeOpened('Harbour fit-out')).toBe(true)
    expect(toasts.toasts.map((t) => t.text)).toEqual(['The assistant opened the plan Harbour fit-out'])
    expect(after.consumeOpened('Harbour fit-out')).toBe(false)
    expect(toasts.toasts).toHaveLength(1)
  })

  it('does not claim the assistant when the service does not say who', () => {
    const storage = memory()
    const s = createChangesStore({ toasts, storage })
    s.announceOpened({ folder: 'C:\\plans\\harbour' })
    s.consumeOpened('Harbour fit-out')
    expect(toasts.toasts[0]!.text).toBe('The plan Harbour fit-out was opened from outside this window')
  })

  it('is not announced when this window opened it itself', () => {
    const storage = memory()
    const s = createChangesStore({ toasts, storage })
    s.announceOpened({ folder: 'C:\\plans\\harbour' })
    s.forgetOpened()
    expect(s.consumeOpened('Harbour fit-out')).toBe(false)
    expect(toasts.toasts).toHaveLength(0)
  })
})
