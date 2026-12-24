// The application context: every store, the command bus and the wiring between them, created once
// (main.ts) and provided to the component tree. Tests build their own with a fake api.
import { effectScope, inject, ref, watch, type InjectionKey } from 'vue'
import { createCommandBus, type CommandBus, type CommandId, type CommandMap } from './commands'
import { createHttpApi, type SnapshotApi } from '@/stores/api'
import { createChangesStore } from '@/stores/changes'
import { createEditsStore, type EditsOptions } from '@/stores/edits'
import { createOutlineEditsStore } from '@/stores/outlineEdits'
import { createPrefsStore, type PrefsOptions } from '@/stores/prefs'
import { createSelectionStore } from '@/stores/selection'
import { createSnapshotStore } from '@/stores/snapshot'
import { browserScheduler, createToastStore, type Scheduler } from '@/stores/toasts'
import { createViewStore } from '@/stores/view'
import { createViewportStore } from '@/stores/viewport'
import { createStandardsApi, type StandardsApi } from '@/stores/standards'
import { createWorkspaceApi, type WorkspaceApi } from '@/stores/workspace'

/** The detailsId of the details panel open empty (#365): no row or plan item has this id. */
export const EMPTY_DETAILS = ''

export interface AppContextOptions {
  api?: SnapshotApi
  storage?: PrefsOptions['storage']
  schedule?: Scheduler
  /** The edit client's fetch, url and token (tests). */
  edits?: Pick<EditsOptions, 'fetchImpl' | 'url' | 'token'>
  /** The File menu's client (tests). */
  workspace?: WorkspaceApi
  /** Import and save industry standards (#363); the service's by default. */
  standards?: StandardsApi
  /** Another project was opened: default, reload the page (tests). */
  onProjectChanged?: () => void
}

export function createAppContext(options: AppContextOptions = {}) {
  const scope = effectScope(true)
  return scope.run(() => {
    const schedule = options.schedule ?? browserScheduler
    const commands: CommandBus = createCommandBus()
    const toasts = createToastStore(schedule)
    const prefs = createPrefsStore(options.storage === undefined ? {} : { storage: options.storage })
    /** Another project is open now (File menu, here or in another tab): start over on it. */
    const reload = options.onProjectChanged ?? (() => window.location.reload())
    // Who changed the plan: marks, notice and Last change (M12).
    const changes = createChangesStore({ toasts, schedule })
    /** This window opened it (File menu): nothing to announce after the reload. */
    const projectChanged = () => {
      changes.forgetOpened()
      reload()
    }
    const snapshot = createSnapshotStore({
      api: options.api ?? createHttpApi(),
      toasts,
      schedule,
      // Opened from outside this window (the assistant, another tab): say so after the reload.
      onProjectChanged: (event) => {
        changes.announceOpened(event ?? {})
        reload()
      },
      onChanged: (event) => changes.onChanged(event),
    })
    const workspace = options.workspace ?? createWorkspaceApi()
    const standards = options.standards ?? createStandardsApi()
    const selection = createSelectionStore()
    const edits = createEditsStore({ snapshot, toasts, schedule, ...options.edits })
    // The statement of work (#359) and the industry standards (#363): a client each, reading
    // sow_register or std_register as its register.
    const sowEdits = createOutlineEditsStore('sow', { snapshot, toasts, schedule, ...options.edits })
    const stdEdits = createOutlineEditsStore('standards', { snapshot, toasts, schedule, ...options.edits })
    const view = createViewStore(prefs)
    const viewport = createViewportStore({
      range: () => {
        const cal = snapshot.snapshot.value?.calendar
        if (cal?.start && cal.end) return { start: cal.start, end: cal.end }
        const totals = snapshot.snapshot.value?.totals
        return totals?.start && totals.finish ? { start: totals.start, end: totals.finish } : null
      },
      groupIds: () => snapshot.groupIds.value,
      parentOf: (id) => snapshot.rowsById.value.get(id)?.parent ?? null,
    })

    // A new snapshot: remember which folder it is for; keep the selection while what it names still
    // exists: a row, a sprint backlog item (not rows, D31), a person, a requirement or a deliverable.
    snapshot.onApplied((snap) => {
      prefs.setFolder(snap.meta.folder)
      const placeholder = snap.project === null && snap.meta.state === 'recalculating'
      if (placeholder) return
      changes.consumeOpened(snap.project?.name ?? snap.meta.folder ?? '')
      const others = new Set<string>([
        ...snap.sprints.backlog.map((item) => item.id),
        ...snap.people.map((person) => person.id),
        ...snap.requirements.records.map((record) => record.id),
        ...snap.deliverables.map((deliverable) => deliverable.id),
      ])
      selection.reconcile((id) => snapshot.rowsById.value.has(id) || others.has(id))
    })

    // A reveal request expands the groups above the row before any view looks for it.
    watch(
      selection.revealRequest,
      (request) => {
        if (request) viewport.expandAncestors(request.id)
      },
      { flush: 'sync' },
    )

    // Commands the shell itself handles.
    commands.on('view.show', (p) => view.setView(p.view))
    commands.on('zoom.in', () => viewport.zoomIn())
    commands.on('zoom.out', () => viewport.zoomOut())
    commands.on('zoom.fit', () => viewport.fit())
    commands.on('tree.expandAll', () => viewport.expandAll())
    commands.on('tree.collapseAll', () => viewport.collapseAll())
    commands.on('deps.toggle', () => view.toggleDependencyLines())

    // What the details panel shows: the id given to details.open, null once it is closed (details.close,
    // its ✕ or Esc). Views read it to know whether the panel is open, e.g. the register, where a single
    // click switches an open panel to the clicked row but never opens a closed one (#358).
    const detailsId = ref<string | null>(null)
    // The panel open with nothing to show (#365): detailsId is EMPTY_DETAILS (no row has that id), and
    // this says whose labels to show and why it is empty.
    const detailsEmpty = ref<CommandMap['details.openEmpty'] | null>(null)
    commands.on('details.open', (p) => {
      detailsEmpty.value = null
      detailsId.value = p.id
    })
    commands.on('details.openEmpty', (p) => {
      detailsEmpty.value = { ...p }
      detailsId.value = EMPTY_DETAILS
    })
    commands.on('details.close', () => {
      detailsEmpty.value = null
      detailsId.value = null
    })

    /**
     * Run a command; when nobody handles it yet (a placeholder, until its task lands) say so in a
     * brief notice instead of doing nothing silently.
     */
    function run<K extends CommandId>(id: K, payload?: CommandMap[K], label?: string): boolean {
      const handled = (commands.run as (id: CommandId, payload?: unknown) => boolean)(id, payload)
      if (!handled) toasts.push(`${label ?? id} is not available yet`)
      return handled
    }

    return {
      commands,
      toasts,
      prefs,
      snapshot,
      changes,
      selection,
      edits,
      sowEdits,
      stdEdits,
      view,
      viewport,
      workspace,
      standards,
      detailsId,
      detailsEmpty,
      projectChanged,
      run,
      /** Connect to the service: event stream and first snapshot. */
      start: () => snapshot.start(),
      /** Disconnect and stop every watcher. */
      stop: () => {
        snapshot.stop()
        edits.stop()
        sowEdits.stop()
        stdEdits.stop()
        changes.stop()
        toasts.clear()
        scope.stop()
      },
    }
  })!
}

export type AppContext = ReturnType<typeof createAppContext>

export const APP_CONTEXT: InjectionKey<AppContext> = Symbol('project-planner.app')

/** The application context, inside a component. */
export function useAppContext(): AppContext {
  const ctx = inject(APP_CONTEXT)
  if (!ctx) throw new Error('The app context is not provided (createApp(...).provide(APP_CONTEXT, ctx)).')
  return ctx
}
