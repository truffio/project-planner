// Test hook: the Gantt is a canvas, so browser tests (T19) cannot read its marks from the DOM. When test
// hooks are on, the Gantt publishes what it drew on `window.__planner.gantt`:
//
//   window.__planner.gantt.items()     drawn items on screen, in client (viewport) CSS pixels, the same
//                                      space as getBoundingClientRect(), so a bar can be compared with
//                                      its WBS row (`[data-testid="wbs-row"][data-row-id="..."]`)
//   window.__planner.gantt.allItems()  every visible row (current expand state) over the whole time
//                                      axis, in content pixels (x = 0 at calendar.start, y = 0 at the
//                                      top of the first row; rows are 30 px)
//   window.__planner.gantt.state()     zoom, scroll, row count, dependency switch, selection, pending
//
// Each item is { kind, id, x, y, w, h, ... }: kind is one of nonworking, band, selection, dependency,
// group, series, bar, milestone, sprint, unscheduled (see layout.ts GanttItem for the extra fields:
// row, label, fill, state, forecast, incomplete, pending, type, points).
//
// Test hooks are on in Vitest (`import.meta.env.MODE === 'test'`), in the dev server, in a build made
// with `VITE_TEST_HOOKS=1`, and in any build when the page URL has `?testhooks` (or `&testhooks`), which
// is what browser tests against the packaged viewer use: `http://127.0.0.1:8765/?testhooks`.
import type { GanttItem } from './layout'

export interface GanttHookState {
  view: string
  rowCount: number
  /** First visible position at the top of the scroll area. */
  firstRow: number
  scrollTop: number
  scrollLeft: number
  pxPerDay: number
  scale: string
  showDependencyLines: boolean
  selectedId: string | null
  /** A recalculation is under way: the Gantt shows the previous results, dimmed. */
  pending: boolean
  /** Width and height of the visible Gantt area, CSS pixels. */
  width: number
  height: number
}

export interface GanttHook {
  items(): GanttItem[]
  allItems(): GanttItem[]
  state(): GanttHookState
}

interface PlannerHooks {
  gantt?: GanttHook
  [key: string]: unknown
}

declare global {
  interface Window {
    __planner?: PlannerHooks
  }
}

export function testHooksEnabled(): boolean {
  const env = import.meta.env
  if (env.MODE === 'test' || env.DEV || env.VITE_TEST_HOOKS === '1') return true
  try {
    return typeof location !== 'undefined' && new URLSearchParams(location.search).has('testhooks')
  } catch {
    return false
  }
}

/** Publish the hook; returns the function that removes it (only if it is still ours). */
export function publishGanttHook(hook: GanttHook): () => void {
  if (typeof window === 'undefined' || !testHooksEnabled()) return () => {}
  const planner = (window.__planner ??= {})
  planner.gantt = hook
  return () => {
    if (window.__planner?.gantt === hook) delete window.__planner.gantt
  }
}
