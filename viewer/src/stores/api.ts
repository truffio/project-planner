// The two read-only endpoints of the service (contract/events.md) and a reconnecting event stream.
import type {
  BranchEvent,
  ChangeAuthor,
  ChangedEvent,
  ErrorEvent,
  ReadyEvent,
  RecalculatingEvent,
  Snapshot,
} from '@/contract/snapshot'

/** Another project was opened (File menu, here or in another tab): the page reloads. */
export interface ProjectEvent {
  folder: string | null
  /** Who opened it, when the service says so (not in the contract yet: M12 change request). */
  by?: ChangeAuthor
}

export interface ServiceEvents {
  recalculating: RecalculatingEvent
  ready: ReadyEvent
  branch: BranchEvent
  error: ErrorEvent
  project: ProjectEvent
  changed: ChangedEvent
}
export type ServiceEventName = keyof ServiceEvents

export const EVENT_NAMES: readonly ServiceEventName[] = ['recalculating', 'ready', 'branch', 'error', 'project', 'changed']

/** `GET /api/snapshot` answered 404 NO_PROJECT: the service has no project open (start screen). */
export class NoProjectError extends Error {
  constructor() {
    super('No project is open.')
    this.name = 'NoProjectError'
  }
}

export interface EventStreamHandlers {
  /** An event arrived. */
  onEvent<K extends ServiceEventName>(name: K, data: ServiceEvents[K]): void
  /** The stream is (again) open. */
  onOpen(): void
  /** The stream dropped; it reconnects by itself. */
  onDrop(): void
}

export interface EventStream {
  close(): void
}

/** What the viewer needs from the outside; replaced by a fake in tests. */
export interface SnapshotApi {
  /** The current snapshot, or null when `etag` is still current (HTTP 304). Throws when unreachable. */
  fetchSnapshot(etag: string | null): Promise<Snapshot | null>
  openEvents(handlers: EventStreamHandlers): EventStream
}

/** The slice of EventSource used here (so tests can fake it). */
export interface EventSourceLike {
  readyState: number
  onopen: ((ev: unknown) => void) | null
  onerror: ((ev: unknown) => void) | null
  addEventListener(type: string, listener: (ev: { data: string }) => void): void
  close(): void
}

const CLOSED = 2

export interface HttpApiOptions {
  /** Relative on purpose: the viewer works under any URL prefix. */
  snapshotUrl?: string
  eventsUrl?: string
  fetchImpl?: typeof fetch
  eventSourceFactory?: (url: string) => EventSourceLike
  /** Timer used to reconnect when the browser gives up on the stream. */
  setTimer?: (fn: () => void, ms: number) => unknown
  clearTimer?: (handle: unknown) => void
}

export function createHttpApi(options: HttpApiOptions = {}): SnapshotApi {
  const snapshotUrl = options.snapshotUrl ?? 'api/snapshot'
  const eventsUrl = options.eventsUrl ?? 'api/events'
  const doFetch = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const factory = options.eventSourceFactory ?? ((url: string) => new EventSource(url) as unknown as EventSourceLike)
  const setTimer = options.setTimer ?? ((fn, ms) => setTimeout(fn, ms))
  const clearTimer = options.clearTimer ?? ((h) => clearTimeout(h as ReturnType<typeof setTimeout>))

  return {
    async fetchSnapshot(etag) {
      const headers: Record<string, string> = { Accept: 'application/json' }
      if (etag) headers['If-None-Match'] = `"${etag}"`
      const response = await doFetch(snapshotUrl, { headers, cache: 'no-cache' })
      if (response.status === 304) return null
      if (response.status === 404) throw new NoProjectError()
      if (!response.ok) throw new Error(`The service answered ${response.status} for ${snapshotUrl}`)
      return (await response.json()) as Snapshot
    },

    openEvents(handlers) {
      let source: EventSourceLike | null = null
      let timer: unknown = null
      let closed = false
      let delay = 1000

      function connect(): void {
        if (closed) return
        const es = factory(eventsUrl)
        source = es
        es.onopen = () => {
          delay = 1000
          handlers.onOpen()
        }
        es.onerror = () => {
          handlers.onDrop()
          // Browsers retry a dropped stream themselves; when they give up (CLOSED) we reconnect.
          if (es.readyState === CLOSED && !closed) {
            es.close()
            timer = setTimer(connect, delay)
            delay = Math.min(delay * 2, 10_000)
          }
        }
        for (const name of EVENT_NAMES) {
          es.addEventListener(name, (ev) => {
            let data: unknown
            try {
              data = JSON.parse(ev.data)
            } catch {
              return // a malformed message is ignored; the next one carries the state
            }
            handlers.onEvent(name, data as never)
          })
        }
      }

      connect()
      return {
        close() {
          closed = true
          if (timer !== null) clearTimer(timer)
          source?.close()
        },
      }
    },
  }
}
