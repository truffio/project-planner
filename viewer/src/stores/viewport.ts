// Viewport state that must survive a snapshot update and a view switch: the time zoom (shared by the
// Gantt and both loading views, so they stay aligned), horizontal and vertical scroll, and which WBS
// groups are collapsed. Views read it and write their scroll position back; nothing here is reset
// when new data arrives (events.md: keep selection, expand state, scroll and zoom).
import { computed, ref } from 'vue'
import {
  anchoredScroll,
  clampPx,
  fitPx,
  MAX_PX_PER_DAY,
  MIN_PX_PER_DAY,
  PRESET_PX,
  SCALE_LABEL,
  scaleForPx,
  stepPx,
  toDay,
  zoomPx,
} from '@/components/time/timeAxis'

export interface ViewportOptions {
  /** The calendar range of the plan (whole weeks around it), or null without a plan. */
  range: () => { start: string; end: string } | null
  /** Ids of every row that has children (for collapse all). */
  groupIds: () => string[]
  /** Parent id of a row; null for a top-level row or an unknown id. */
  parentOf: (id: string) => string | null
}

export function createViewportStore(options: ViewportOptions) {
  /** Time zoom in pixels per calendar day. Use the scale helpers below to name it. */
  const pxPerDay = ref<number>(PRESET_PX.week)
  const scrollLeft = ref(0)
  const scrollTop = ref(0)
  /** Width of the visible time area; the view that shows a time axis reports it (for Fit and anchoring). */
  const visibleWidth = ref(0)
  const collapsed = ref<ReadonlySet<string>>(new Set())

  const scale = computed(() => scaleForPx(pxPerDay.value))
  const scaleLabel = computed(() => SCALE_LABEL[scale.value])
  const canZoomIn = computed(() => pxPerDay.value < MAX_PX_PER_DAY * (1 - 1e-6))
  const canZoomOut = computed(() => pxPerDay.value > MIN_PX_PER_DAY * (1 + 1e-6))

  function setScroll(left: number, top: number): void {
    scrollLeft.value = Math.max(0, left)
    scrollTop.value = Math.max(0, top)
  }

  function setVisibleWidth(width: number): void {
    visibleWidth.value = Math.max(0, width)
  }

  /** Set the zoom, keeping the date under `anchorX` (default: the middle of the visible area) in place. */
  function setPxPerDay(px: number, anchorX = visibleWidth.value / 2): void {
    const next = clampPx(px)
    if (next === pxPerDay.value) return
    scrollLeft.value = anchoredScroll(scrollLeft.value, anchorX, pxPerDay.value, next)
    pxPerDay.value = next
  }

  const zoomIn = (anchorX?: number): void => setPxPerDay(stepPx(pxPerDay.value, 1), anchorX)
  const zoomOut = (anchorX?: number): void => setPxPerDay(stepPx(pxPerDay.value, -1), anchorX)
  const zoomBy = (factor: number, anchorX?: number): void => setPxPerDay(zoomPx(pxPerDay.value, factor), anchorX)

  /** Show the whole project across the visible width. Does nothing until a view reported its width. */
  function fit(): void {
    const range = options.range()
    if (!range || visibleWidth.value <= 0) return
    const days = toDay(range.end) - toDay(range.start) + 1
    pxPerDay.value = fitPx(days, visibleWidth.value)
    scrollLeft.value = 0
  }

  // --- WBS expand state ---
  const isCollapsed = (id: string): boolean => collapsed.value.has(id)

  function toggle(id: string): void {
    const next = new Set(collapsed.value)
    if (!next.delete(id)) next.add(id)
    collapsed.value = next
  }

  function expandAll(): void {
    if (collapsed.value.size > 0) collapsed.value = new Set()
  }

  function collapseAll(): void {
    collapsed.value = new Set(options.groupIds())
  }

  /** Expand every group above the row, so it becomes visible. */
  function expandAncestors(id: string): void {
    let next: Set<string> | null = null
    const seen = new Set<string>()
    for (let p = options.parentOf(id); p !== null && !seen.has(p); p = options.parentOf(p)) {
      seen.add(p)
      if (collapsed.value.has(p)) {
        next ??= new Set(collapsed.value)
        next.delete(p)
      }
    }
    if (next) collapsed.value = next
  }

  return {
    pxPerDay,
    scale,
    scaleLabel,
    canZoomIn,
    canZoomOut,
    scrollLeft,
    scrollTop,
    visibleWidth,
    collapsed,
    setScroll,
    setVisibleWidth,
    setPxPerDay,
    zoomIn,
    zoomOut,
    zoomBy,
    fit,
    isCollapsed,
    toggle,
    expandAll,
    collapseAll,
    expandAncestors,
  }
}

export type ViewportStore = ReturnType<typeof createViewportStore>
