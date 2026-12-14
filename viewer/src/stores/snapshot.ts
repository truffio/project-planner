// The snapshot store: loads GET /api/snapshot and follows GET /api/events (contract/events.md).
//
//   recalculating -> `pending` on; the previous snapshot stays on screen and usable
//   ready         -> fetch the snapshot again, replace the data, `pending` off
//   branch        -> brief notice "Now showing branch B (was A)"; the next `ready` brings the new plan
//   error         -> `buildError` set; the last snapshot stays valid and on screen
//   stream drop   -> `connection` = 'lost'; reconnects by itself, then the snapshot is fetched again
//
// The snapshot is held in a shallow ref: a 10,000-row snapshot is never made deeply reactive.
import { computed, ref, shallowRef } from 'vue'
import type { ChangedEvent, ErrorEvent, RecalculatingEvent, Row, Snapshot } from '@/contract/snapshot'
import { NoProjectError, type EventStream, type ProjectEvent, type ServiceEventName, type ServiceEvents, type SnapshotApi } from './api'
import { browserScheduler, type Scheduler, type ToastStore } from './toasts'

export type Connection = 'connecting' | 'live' | 'lost'

export interface SnapshotStoreOptions {
  api: SnapshotApi
  toasts: ToastStore
  schedule?: Scheduler
  /** Another project was opened (`project` event): default, reload the page. */
  onProjectChanged?: (event?: ProjectEvent) => void
  /** The plan files were changed, with the author (`changed` event; the changes store, M12). */
  onChanged?: (event: ChangedEvent) => void
}

const RETRY_MS = [2000, 4000, 8000, 10000]

export function createSnapshotStore(options: SnapshotStoreOptions) {
  const { api, toasts } = options
  const schedule = options.schedule ?? browserScheduler

  const snapshot = shallowRef<Snapshot | null>(null)
  const connection = ref<Connection>('connecting')
  /** A newer build is under way: results on screen are the previous ones. */
  const pending = ref(false)
  const pendingInfo = shallowRef<RecalculatingEvent | null>(null)
  /** The last build failed unexpectedly (events.md `error`); cleared by the next good snapshot. */
  const buildError = shallowRef<ErrorEvent | null>(null)
  /** The snapshot could not be fetched (service unreachable); retried automatically. */
  const loadError = ref<string | null>(null)
  /** The service has no project open: the start screen (File > Open project / New project). */
  const noProject = ref(false)
  /** Branch announced by a `branch` event, until the snapshot that belongs to it arrives. */
  const branchHint = shallowRef<{ name: string | null } | null>(null)
  /** Counts applied snapshots; lets tests and views notice an update. */
  const generation = ref(0)

  const meta = computed(() => snapshot.value?.meta ?? null)
  /** True once a snapshot with a plan arrived (not the placeholder before the first build, not empty). */
  const hasPlan = computed(() => snapshot.value?.project != null)
  const branch = computed<string | null>(() => (branchHint.value ? branchHint.value.name : (meta.value?.branch ?? null)))
  const folder = computed(() => meta.value?.folder ?? null)
  const rows = computed<readonly Row[]>(() => snapshot.value?.rows ?? [])
  const rowsById = computed(() => {
    const map = new Map<string, Row>()
    for (const row of rows.value) map.set(row.id, row)
    return map
  })
  const groupIds = computed(() => {
    const parents = new Set<string>()
    for (const row of rows.value) if (row.parent !== null) parents.add(row.parent)
    return [...parents]
  })

  const appliedListeners = new Set<(snap: Snapshot) => void>()
  /** Call `fn` after each snapshot replaced the data (selection check, folder prefs, ...). */
  function onApplied(fn: (snap: Snapshot) => void): () => void {
    appliedListeners.add(fn)
    return () => appliedListeners.delete(fn)
  }

  function apply(snap: Snapshot): void {
    snapshot.value = snap
    branchHint.value = null
    buildError.value = null
    generation.value++
    for (const fn of appliedListeners) fn(snap)
  }

  // --- fetching --------------------------------------------------------------------------------

  let fetchToken = 0
  let recalcCount = 0
  let retryAttempt = 0
  let cancelRetry: (() => void) | null = null
  let stopped = false

  async function refresh(clearPending: boolean): Promise<void> {
    const token = ++fetchToken
    const recalcAtStart = recalcCount
    cancelRetry?.()
    cancelRetry = null
    try {
      const snap = await api.fetchSnapshot(snapshot.value?.meta.snapshot_id ?? null)
      if (token !== fetchToken || stopped) return // a newer fetch took over
      loadError.value = null
      retryAttempt = 0
      if (snap) apply(snap)
      const placeholder = snap?.meta.state === 'recalculating'
      if (placeholder) pending.value = true
      else if (clearPending && recalcCount === recalcAtStart) pending.value = false
    } catch (e) {
      if (token !== fetchToken || stopped) return
      if (e instanceof NoProjectError) {
        // Not an error to retry: the `project` event says when one is opened.
        noProject.value = true
        loadError.value = null
        return
      }
      loadError.value = e instanceof Error ? e.message : String(e)
      const wait = RETRY_MS[Math.min(retryAttempt++, RETRY_MS.length - 1)]!
      cancelRetry = schedule(() => void refresh(clearPending), wait)
    }
  }

  // --- events ----------------------------------------------------------------------------------

  function branchNotice(name: string | null, previous: string | null): string {
    if (name === null) return previous ? `No longer on a branch (was ${previous})` : 'No longer on a branch'
    return previous ? `Now showing branch ${name} (was ${previous})` : `Now showing branch ${name}`
  }

  function handleEvent<K extends ServiceEventName>(name: K, data: ServiceEvents[K]): void {
    switch (name) {
      case 'recalculating': {
        recalcCount++
        pending.value = true
        pendingInfo.value = data as RecalculatingEvent
        break
      }
      case 'ready': {
        const ev = data as ServiceEvents['ready']
        pendingInfo.value = null
        if (snapshot.value?.meta.snapshot_id === ev.snapshot_id) {
          // Already showing it (for example after a reconnect).
          pending.value = false
          buildError.value = null
        } else {
          void refresh(true)
        }
        break
      }
      case 'branch': {
        const ev = data as ServiceEvents['branch']
        branchHint.value = { name: ev.branch }
        toasts.push(branchNotice(ev.branch, ev.previous))
        break
      }
      case 'error': {
        buildError.value = data as ErrorEvent
        pending.value = false
        pendingInfo.value = null
        break
      }
      case 'project': {
        stop()
        ;(options.onProjectChanged ?? (() => window.location.reload()))(data as ProjectEvent)
        break
      }
      case 'changed': {
        options.onChanged?.(data as ChangedEvent)
        break
      }
    }
  }

  let stream: EventStream | null = null
  let dropped = false

  /** Open the event stream and load the first snapshot. */
  function start(): void {
    stopped = false
    stream = api.openEvents({
      onEvent: handleEvent,
      onOpen() {
        connection.value = 'live'
        // After a drop, events may have been missed: look again (cheap, If-None-Match).
        if (dropped) void refresh(false)
        dropped = false
      },
      onDrop() {
        connection.value = 'lost'
        dropped = true
      },
    })
    void refresh(false)
  }

  function stop(): void {
    stopped = true
    stream?.close()
    stream = null
    cancelRetry?.()
    cancelRetry = null
  }

  return {
    snapshot,
    meta,
    hasPlan,
    branch,
    folder,
    rows,
    rowsById,
    groupIds,
    connection,
    pending,
    pendingInfo,
    buildError,
    loadError,
    noProject,
    generation,
    onApplied,
    start,
    stop,
    refresh: () => refresh(false),
  }
}

export type SnapshotStore = ReturnType<typeof createSnapshotStore>
