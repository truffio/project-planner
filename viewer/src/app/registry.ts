// The plug-in point for every screen that is not the shell. Each feature folder adds an `index.ts`
// whose default export is a Contribution; this file finds them with a glob, so a new view, dialog or
// state never needs an edit here (or anywhere else owned by the shell).
//
//   src/views/main/index.ts          views:    wbs-gantt, wbs-only, gantt-only        (T11)
//   src/components/find/index.ts     menubar:  the Find box                           (T11)
//   src/dialogs/<name>/index.ts      overlays: Project info, Columns, not-shown list   (T12)
//   src/states/<name>/index.ts       states / overlays: empty folder, details panel    (T12)
//   src/views/loading/index.ts       views:    loading-person, team-loading            (T13)
//   src/views/requirements/index.ts  views:    requirements                            (T14)
//   src/views/sprints/index.ts       views:    sprint-board                            (T15)
//
//   // src/views/main/index.ts
//   import { defineContribution } from '@/app/registry'
//   import MainView from './MainView.vue'
//   export default defineContribution({
//     views: { 'wbs-gantt': MainView, 'wbs-only': MainView, 'gantt-only': MainView },
//   })
import type { Component } from 'vue'
import type { ViewId } from './views'

export interface Contribution {
  /**
   * View components by id. A view is mounted with the prop `viewId` (one component may serve several
   * ids, e.g. the three WBS/Gantt layouts) and fills the whole area between menu bar and status bar.
   */
  views?: Partial<Record<ViewId, Component>>
  /**
   * Components mounted once at the app root, always: dialogs, popovers, the details panel. They take
   * no props, use `useAppContext()`, and open when their command runs (`commands.on('columns.open', ...)`).
   */
  overlays?: Component[]
  /** Components placed at the right end of the menu bar (the Find box). */
  menubar?: Component[]
  /** Replacements for the body shown instead of a view. */
  states?: {
    /** Folder without a plan ("No plan found in this folder"). */
    empty?: Component
    /** No project open: the start screen (open or create one). */
    start?: Component
  }
}

export function defineContribution(contribution: Contribution): Contribution {
  return contribution
}

export interface Registry {
  view(id: ViewId): Component | null
  overlays: readonly Component[]
  menubar: readonly Component[]
  emptyState: Component | null
  startState: Component | null
}

export function createRegistry(contributions: readonly Contribution[]): Registry {
  const views = new Map<ViewId, Component>()
  const overlays: Component[] = []
  const menubar: Component[] = []
  let emptyState: Component | null = null
  let startState: Component | null = null
  for (const c of contributions) {
    for (const [id, component] of Object.entries(c.views ?? {})) {
      if (component) views.set(id as ViewId, component) // a later contribution wins
    }
    overlays.push(...(c.overlays ?? []))
    menubar.push(...(c.menubar ?? []))
    if (c.states?.empty) emptyState = c.states.empty
    if (c.states?.start) startState = c.states.start
  }
  return { view: (id) => views.get(id) ?? null, overlays, menubar, emptyState, startState }
}

type Module = { default?: Contribution | Contribution[] }

const modules = import.meta.glob<Module>(
  [
    '../views/*/index.ts',
    '../components/find/index.ts',
    '../dialogs/*/index.ts',
    '../states/*/index.ts',
  ],
  { eager: true },
)

function fromModules(mods: Record<string, Module>): Contribution[] {
  return Object.keys(mods)
    .sort()
    .flatMap((path) => {
      const exported = mods[path]?.default
      return exported ? (Array.isArray(exported) ? exported : [exported]) : []
    })
}

/** The registry of everything the feature folders contributed. */
export const registry: Registry = createRegistry(fromModules(modules))
