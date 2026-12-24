// The fixed catalogue of views (UI proposal S1a). The menu, the shortcuts and the view store are built
// from it. The *components* come from the registry (registry.ts): each view folder contributes its
// own, so adding a view never means editing this file.

export type ViewId =
  | 'wbs-gantt'
  | 'wbs-only'
  | 'loading-person'
  | 'team-loading'
  | 'sow'
  | 'standards'
  | 'requirements'
  | 'sprint-board'
  | 'calendar'
  | 'resources'

/** What a view offers, so the View menu can grey out entries that do nothing there. */
export interface ViewCapabilities {
  /** Has a time axis: zoom in / out / fit apply. */
  timeAxis: boolean
  /** Shows the WBS tree: expand / collapse all apply. */
  tree: boolean
  /** Shows WBS columns: Columns... applies. */
  columns: boolean
  /** Draws dependency lines. */
  dependencies: boolean
}

export interface ViewInfo {
  id: ViewId
  /** Menu text. */
  label: string
  /** Heading shown by the placeholder until the real view is registered. */
  milestone: 'M1' | 'M2' | 'M3'
  capabilities: ViewCapabilities
}

const none: ViewCapabilities = { timeAxis: false, tree: false, columns: false, dependencies: false }

/** In View-menu order. "Gantt" is the WBS beside the Gantt, with a divider the owner drags. */
export const VIEWS: readonly ViewInfo[] = [
  // The customer's statement of work (#359): the same register as Requirements, for the SOW items.
  { id: 'sow', label: 'Statement of work (SOW)', milestone: 'M3', capabilities: { ...none, tree: true } },
  { id: 'standards', label: 'Industry standards', milestone: 'M3', capabilities: { ...none, tree: true } },
  { id: 'requirements', label: 'Requirements', milestone: 'M3', capabilities: { ...none, tree: true } },
  { id: 'wbs-only', label: 'WBS', milestone: 'M1', capabilities: { ...none, tree: true, columns: true } },
  { id: 'wbs-gantt', label: 'Gantt', milestone: 'M1', capabilities: { timeAxis: true, tree: true, columns: true, dependencies: true } },
  { id: 'sprint-board', label: 'Sprint board', milestone: 'M3', capabilities: none },
  { id: 'calendar', label: 'Working calendar', milestone: 'M3', capabilities: none },
  { id: 'resources', label: 'Resources', milestone: 'M3', capabilities: none },
  { id: 'loading-person', label: 'Loading per person', milestone: 'M2', capabilities: { ...none, timeAxis: true } },
  { id: 'team-loading', label: 'Team loading', milestone: 'M2', capabilities: { ...none, timeAxis: true } },
]

export const DEFAULT_VIEW: ViewId = 'wbs-gantt'

export function isViewId(value: unknown): value is ViewId {
  return typeof value === 'string' && VIEWS.some((v) => v.id === value)
}

export function viewInfo(id: ViewId): ViewInfo {
  return VIEWS.find((v) => v.id === id) ?? VIEWS.find((v) => v.id === DEFAULT_VIEW)!
}

/**
 * The view named by the page URL (`?view=<id>`, e.g. `?view=sprint-board`), or null. Lets tests and
 * links open a view directly; it wins over the view remembered for the folder.
 */
export function viewFromUrl(search: string): ViewId | null {
  const id = new URLSearchParams(search).get('view')
  return isViewId(id) ? id : null
}
