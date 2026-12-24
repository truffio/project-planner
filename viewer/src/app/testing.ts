// Helpers for tests only (never imported by the app): example snapshots, a fake service and a mounted
// app context. Lives next to the code it supports; the production build does not include it.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import type { Component } from 'vue'
import type { Snapshot } from '@/contract/snapshot'
import { NoProjectError, type EventStream, type EventStreamHandlers, type ServiceEventName, type ServiceEvents, type SnapshotApi } from '@/stores/api'
import type { Scheduler } from '@/stores/toasts'
import { APP_CONTEXT, createAppContext, type AppContext, type AppContextOptions } from './context'

export function example(name: 'renovation' | 'sprints' | 'bad-entries' | 'empty'): Snapshot {
  // Tests run with the viewer folder as the working directory (npm test).
  return JSON.parse(readFileSync(resolve(process.cwd(), '../contract/examples', `${name}.json`), 'utf8')) as Snapshot
}

/** A copy of the snapshot as a later build, with a new id and optional changes. */
export function nextBuild(snap: Snapshot, build: number, patch: (s: Snapshot) => void = () => {}): Snapshot {
  const copy = structuredClone(snap)
  copy.meta.snapshot_id = `${snap.meta.snapshot_id.replace(/-b\d+$/, '')}-b${build}`
  patch(copy)
  return copy
}

export interface FakeService {
  api: SnapshotApi
  /** Push an event to the viewer as the service would. */
  emit<K extends ServiceEventName>(name: K, data: ServiceEvents[K]): void
  /** What GET /api/snapshot returns from now on. */
  serve(snapshot: Snapshot): void
  /** Make the next n snapshot requests fail. */
  failNext(n?: number): void
  /** From now on GET /api/snapshot answers 404 NO_PROJECT (the start screen). */
  noProject(): void
  /** Simulate the stream dropping / reconnecting. */
  drop(): void
  open(): void
  /** Hold snapshot responses until `release()`; returns the release function. */
  hold(): () => void
  fetches: Array<{ etag: string | null }>
  closed: boolean
}

export function createFakeService(initial: Snapshot): FakeService {
  let current = initial
  let handlers: EventStreamHandlers | null = null
  let failures = 0
  let without = false
  let holding: Array<() => void> | null = null
  const service: FakeService = {
    fetches: [],
    closed: false,
    api: {
      async fetchSnapshot(etag) {
        service.fetches.push({ etag })
        const snapshot = current
        if (holding) await new Promise<void>((resolve) => holding!.push(resolve))
        if (without) throw new NoProjectError()
        if (failures > 0) {
          failures--
          throw new Error('Failed to fetch')
        }
        return etag === snapshot.meta.snapshot_id ? null : snapshot
      },
      openEvents(h): EventStream {
        handlers = h
        queueMicrotask(() => h.onOpen())
        return {
          close() {
            service.closed = true
          },
        }
      },
    },
    emit: (name, data) => handlers?.onEvent(name, data),
    serve: (s) => {
      current = s
    },
    failNext: (n = 1) => {
      failures = n
    },
    noProject: () => {
      without = true
    },
    drop: () => handlers?.onDrop(),
    open: () => handlers?.onOpen(),
    hold() {
      holding = []
      return () => {
        const waiting = holding ?? []
        holding = null
        waiting.forEach((r) => r())
      }
    },
  }
  return service
}

/** A scheduler that runs nothing until the test says so. */
export function manualScheduler() {
  const queue: Array<{ fn: () => void; ms: number; cancelled: boolean }> = []
  const schedule: Scheduler = (fn, ms) => {
    const item = { fn, ms, cancelled: false }
    queue.push(item)
    return () => {
      item.cancelled = true
    }
  }
  return {
    schedule,
    queue,
    /** Run everything scheduled so far that was not cancelled. */
    runAll() {
      for (const item of queue.splice(0)) if (!item.cancelled) item.fn()
    },
  }
}

export function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial))
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    data,
  }
}

/** A started app context on a fake service showing `snapshot`. */
export async function startedContext(
  snapshot: Snapshot = example('renovation'),
  extra: Pick<AppContextOptions, 'edits' | 'workspace' | 'standards' | 'onProjectChanged' | 'storage'> & { noProject?: boolean } = {},
) {
  const { noProject, ...options } = extra
  const service = createFakeService(snapshot)
  if (noProject) service.noProject()
  const scheduler = manualScheduler()
  // a test may pass its own storage (it wins: `...options` comes last), to open the plan again with the
  // preferences kept
  const storage = memoryStorage()
  const ctx = createAppContext({ api: service.api, storage, schedule: scheduler.schedule, onProjectChanged: () => {}, ...options })
  ctx.start()
  await flushPromises()
  return { ctx, service, scheduler, storage }
}

export function mountWithContext(component: Component, ctx: AppContext, props: Record<string, unknown> = {}, slots = {}): VueWrapper {
  return mount(component, {
    props,
    slots,
    attachTo: document.body,
    global: { provide: { [APP_CONTEXT as symbol]: ctx } },
  })
}
