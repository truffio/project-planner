<script setup lang="ts">
// The main screen (UI proposal S1, S1b, S1c): WBS on the left, Gantt on the right, sharing rows.
//
// Layout
//   heads     WBS column headers | time scale (TimeScaleHeader)        -- outside the scroller
//   scroller  ONE vertical scroll element holding both panes: the WBS rows (TanStack Virtual: only the
//             rows on screen are in the DOM) and the Gantt canvas, both placed in the same content
//             coordinates, so a bar is always level with its row, also after collapsing a group
//   footer    the Gantt's horizontal scrollbar and the zoom control (TimeFooter)
//
// Horizontal scrolling exists only in the Gantt and is virtual: `viewport.scrollLeft` moves the
// canvas window and the time scale; the WBS columns never move (in WBS only, the table may scroll
// sideways natively when its columns are wider than the window). One component serves both layouts
// (wbs-gantt, shown as "Gantt", and wbs-only); switching keeps scroll, zoom and expand state.
// In Gantt, the divider between the panes is dragged (or moved with the arrow keys) to give the WBS
// any width, down to none; the width is remembered per plan folder, double-click returns to automatic.
import { useVirtualizer } from '@tanstack/vue-virtual'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import TimeFooter from '@/components/time/TimeFooter.vue'
import TimeScaleHeader from '@/components/time/TimeScaleHeader.vue'
import { createTimeAxis } from '@/components/time/timeAxis'
import { applyWheelZoom } from '@/components/time/useCtrlWheelZoom'
import { resolveColumns } from './columns'
import GanttCanvas from './gantt/GanttCanvas.vue'
import { markRange, ROW_HEIGHT } from './gantt/layout'
import { flattenRows, parentIndex, planModel, type VisibleRows } from './model'
import WbsRow from './WbsRow.vue'

const props = defineProps<{ viewId: ViewId }>()
const ctx = useAppContext()
const { snapshot, selection, view, viewport, prefs } = ctx

const showGantt = computed(() => props.viewId !== 'wbs-only')

// --- data ----------------------------------------------------------------------------------------

const EMPTY_ROWS: VisibleRows = { order: new Int32Array(0), positionOf: new Int32Array(0), count: 0 }
const model = computed(() => (snapshot.snapshot.value ? planModel(snapshot.snapshot.value) : null))
const visible = computed<VisibleRows>(() => {
  const m = model.value
  return m ? flattenRows(m.rows, m.hasChildren, viewport.collapsed.value) : EMPTY_ROWS
})
const axis = computed(() => createTimeAxis(model.value?.axisStart ?? '2000-01-01', model.value?.axisEnd ?? '2000-01-01', viewport.pxPerDay.value))
const nonWorking = computed(() => snapshot.snapshot.value?.calendar.non_working ?? [])
const columns = computed(() => resolveColumns(prefs, props.viewId === 'wbs-only'))
const hasSprints = computed(() => (snapshot.snapshot.value?.sprints?.series.length ?? 0) > 0)
const costNote = computed(
  () => columns.value.some((c) => c.id === 'cost') && (model.value?.rows.some((r) => r.results.cost !== null && !r.results.cost_complete) ?? false),
)

// --- sizes ---------------------------------------------------------------------------------------

const rootRef = ref<HTMLElement | null>(null)
const scrollerRef = ref<HTMLElement | null>(null)
const ganttRef = ref<HTMLElement | null>(null)
const timeHeadRef = ref<HTMLElement | null>(null)
const hbarRef = ref<HTMLElement | null>(null)

const clientWidth = ref(0)
const clientHeight = ref(0)
const gutter = ref(0) // width of the vertical scrollbar
const hbarWidth = ref(0)
const scrollTop = ref(0)
const wbsScrollLeft = ref(0)

function measure(): void {
  const el = scrollerRef.value
  if (el) {
    clientWidth.value = el.clientWidth
    clientHeight.value = el.clientHeight
    gutter.value = Math.max(0, el.offsetWidth - el.clientWidth)
  }
  hbarWidth.value = hbarRef.value?.clientWidth ?? 0
}

/** Column widths the owner set by dragging a header border (px by column id), per plan folder. */
const chosenColumnWidths = prefs.ref<Record<string, number>>('columnWidths', {})
/** The narrowest a column can be dragged. */
const MIN_COLUMN_WIDTH = 40
/** A column's width before the Gantt divider takes its share: the owner's width, else the default. */
function baseWidth(col: { id: string; width: number }): number {
  const w = chosenColumnWidths.value[col.id]
  return typeof w === 'number' && w >= MIN_COLUMN_WIDTH ? w : col.width
}

const naturalWbsWidth = computed(() => columns.value.reduce((sum, c) => sum + baseWidth(c), 0))

/** The Gantt keeps at least this width when the divider is dragged right. */
const MIN_GANTT_WIDTH = 160
/** Below this WBS width the Gantt writes the names next to the bars. */
const NAME_LABELS_BELOW = 60
/** The divider position the owner chose (WBS width in px), per plan folder; null = automatic. */
const chosenSplit = prefs.ref<number | null>('wbsSplit', null)
/** The width while the divider is being dragged (saved on release). */
const dragWidth = ref<number | null>(null)

function clampSplit(width: number): number {
  return Math.round(Math.max(0, Math.min(width, clientWidth.value - MIN_GANTT_WIDTH)))
}

/**
 * WBS pane width. WBS only: its columns, at least the window width. Gantt: where the owner put the divider, else its columns
 * up to 60 % of the width. Name absorbs the difference (it shrinks first and grows when wider).
 */
const wbsWidth = computed(() => {
  // WBS only: the columns fill the window at least; Name takes the spare width.
  if (!showGantt.value) return Math.max(naturalWbsWidth.value, clientWidth.value)
  if (clientWidth.value <= 0) return naturalWbsWidth.value
  const chosen = dragWidth.value ?? chosenSplit.value
  if (typeof chosen === 'number') return clampSplit(chosen)
  const cap = Math.max(320, Math.floor(clientWidth.value * 0.6))
  return Math.min(naturalWbsWidth.value, cap)
})
const columnWidths = computed(() => {
  const shrink = naturalWbsWidth.value - wbsWidth.value
  return columns.value.map((c) => (c.id === 'name' ? Math.max(Math.min(120, baseWidth(c)), baseWidth(c) - shrink) : baseWidth(c)))
})
const nameLabels = computed(() => showGantt.value && wbsWidth.value < NAME_LABELS_BELOW)
const ganttWidth = computed(() => (showGantt.value ? Math.max(0, clientWidth.value - wbsWidth.value) : 0))
const LEGEND_HEIGHT = 64
const rowsHeight = computed(() => visible.value.count * ROW_HEIGHT)
const contentHeight = computed(() => Math.max(rowsHeight.value + LEGEND_HEIGHT, clientHeight.value))
const maxLeft = computed(() => Math.max(0, axis.value.width - ganttWidth.value))
const scrollLeft = computed(() => Math.min(viewport.scrollLeft.value, maxLeft.value))

// --- virtual rows (WBS) --------------------------------------------------------------------------

const virtualizer = useVirtualizer(
  computed(() => ({
    count: visible.value.count,
    getScrollElement: () => scrollerRef.value,
    estimateSize: () => ROW_HEIGHT,
    overscan: 10,
  })),
)
const virtualRows = computed(() => {
  const m = model.value
  if (!m) return []
  return virtualizer.value.getVirtualItems().map((item) => {
    const index = visible.value.order[item.index]!
    return { key: m.rows[index]!.id, index, start: item.index * ROW_HEIGHT }
  })
})

// --- scrolling -----------------------------------------------------------------------------------

function onScroll(): void {
  const el = scrollerRef.value
  if (!el) return
  scrollTop.value = el.scrollTop
  wbsScrollLeft.value = showGantt.value ? 0 : el.scrollLeft
  viewport.setScroll(viewport.scrollLeft.value, el.scrollTop)
}

function setLeft(left: number): void {
  viewport.setScroll(Math.max(0, Math.min(left, maxLeft.value)), viewport.scrollTop.value)
}

// Keep the scroll inside the axis after a zoom or a resize.
watch([() => viewport.scrollLeft.value, maxLeft, ganttWidth], ([left, max, width]) => {
  if (width > 0 && left > max) viewport.setScroll(max, viewport.scrollTop.value)
})

// The footer scrollbar and the virtual scroll follow each other.
const hbarSpacer = computed(() => maxLeft.value + hbarWidth.value)
function onHbarScroll(): void {
  const el = hbarRef.value
  if (el && Math.abs(el.scrollLeft - viewport.scrollLeft.value) >= 1) setLeft(el.scrollLeft)
}
watch(
  scrollLeft,
  (left) => {
    const el = hbarRef.value
    if (el && Math.abs(el.scrollLeft - left) >= 1) el.scrollLeft = left
  },
  { flush: 'post' },
)

/** Wheel over the Gantt or its scale: Ctrl zooms, sideways (or Shift) scrolls the time axis. */
function onWheel(event: WheelEvent): void {
  const gantt = ganttRef.value
  if (!showGantt.value || !gantt) return
  const target = event.target as Node | null
  const inTime = !!target && (gantt.contains(target) || !!timeHeadRef.value?.contains(target) || !!hbarRef.value?.contains(target))
  if (!inTime) return
  if (event.ctrlKey) {
    applyWheelZoom(event, gantt, viewport)
    return
  }
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? ganttWidth.value : 1
  const dx = event.shiftKey && event.deltaX === 0 ? event.deltaY : Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : 0
  if (dx !== 0) {
    event.preventDefault()
    setLeft(viewport.scrollLeft.value + dx * unit)
  }
}

// --- width for Fit, first fit ----------------------------------------------------------------------

watch(
  [ganttWidth, () => snapshot.hasPlan.value],
  ([width, hasPlan]) => {
    if (width <= 0) return
    viewport.setVisibleWidth(width)
    if (hasPlan && !fitted.has(viewport)) {
      fitted.add(viewport)
      viewport.fit()
    }
  },
  { immediate: true },
)

// --- selection, reveal, details --------------------------------------------------------------------

const selectedId = computed(() => selection.selectedId.value)

function select(id: string): void {
  selection.select(id)
}

function openDetails(id: string): void {
  selection.select(id)
  ctx.run('details.open', { id }, 'Task details')
}

function toggle(id: string): void {
  viewport.toggle(id)
}

/** Scroll the row at visible position `pos` into sight (centred when it was out of sight). */
function scrollToPosition(pos: number): void {
  const el = scrollerRef.value
  if (!el || pos < 0) return
  const top = pos * ROW_HEIGHT
  const height = el.clientHeight
  if (top < el.scrollTop || top + ROW_HEIGHT > el.scrollTop + height) {
    el.scrollTop = Math.max(0, top - Math.max(0, height - ROW_HEIGHT) / 2)
    onScroll()
  }
}

/** Bring a row's bar into the time window when it is outside. */
function revealInTime(index: number): void {
  const m = model.value
  if (!m || !showGantt.value || ganttWidth.value <= 0) return
  const range = markRange(m.rows[index]!, m, axis.value)
  if (!range) return
  const left = scrollLeft.value
  if (range.x1 < left || range.x0 > left + ganttWidth.value) setLeft(range.x0 - Math.min(80, ganttWidth.value / 4))
}

function reveal(id: string): void {
  const m = model.value
  const index = m?.indexById.get(id)
  if (!m || index === undefined) return
  const pos = visible.value.positionOf[index]!
  scrollToPosition(pos)
  revealInTime(index)
}

watch(
  () => selection.revealRequest.value,
  (request) => {
    // The app wiring has expanded the groups above the row (sync); wait for the rows to render.
    if (request) void nextTick(() => reveal(request.id))
  },
)

// Keyboard on the row area: up / down move the selection, left / right collapse / expand, Enter opens.
function onKeydown(event: KeyboardEvent): void {
  const m = model.value
  if (!m || event.ctrlKey || event.metaKey || event.altKey) return
  const vis = visible.value
  const current = selectedId.value !== null ? m.indexById.get(selectedId.value) : undefined
  const pos = current !== undefined ? vis.positionOf[current]! : -1
  const moveTo = (p: number): void => {
    const clamped = Math.max(0, Math.min(vis.count - 1, p))
    const id = m.rows[vis.order[clamped]!]?.id
    if (id) {
      selection.select(id)
      scrollToPosition(clamped)
    }
  }
  switch (event.key) {
    case 'ArrowDown':
      moveTo(pos + 1)
      break
    case 'ArrowUp':
      moveTo(pos < 0 ? 0 : pos - 1)
      break
    case 'ArrowRight':
      if (current !== undefined && m.hasChildren[current] && viewport.isCollapsed(m.rows[current]!.id)) viewport.toggle(m.rows[current]!.id)
      break
    case 'ArrowLeft': {
      if (current === undefined) return
      const id = m.rows[current]!.id
      if (m.hasChildren[current] && !viewport.isCollapsed(id)) viewport.toggle(id)
      else {
        const parent = parentIndex(m, current)
        if (parent >= 0) moveTo(vis.positionOf[parent]!)
      }
      break
    }
    case 'Enter':
      if (current !== undefined) openDetails(m.rows[current]!.id)
      break
    default:
      return
  }
  event.preventDefault()
}

// --- divider between WBS and Gantt ------------------------------------------------------------------

let dragStartX = 0
let dragStartWidth = 0

function onSplitDown(event: PointerEvent): void {
  if (event.button !== 0) return
  ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
  dragStartX = event.clientX
  dragStartWidth = wbsWidth.value
  dragWidth.value = wbsWidth.value
}

function onSplitMove(event: PointerEvent): void {
  if (dragWidth.value === null) return
  dragWidth.value = clampSplit(dragStartWidth + event.clientX - dragStartX)
}

function onSplitUp(): void {
  if (dragWidth.value === null) return
  chosenSplit.value = dragWidth.value
  dragWidth.value = null
}

/** Double-click: back to the automatic width. */
function onSplitReset(): void {
  chosenSplit.value = null
}

/** Arrow keys move the divider (Shift: further); Home and End close and open the WBS. */
function onSplitKey(event: KeyboardEvent): void {
  const step = event.shiftKey ? 64 : 16
  const moves: Record<string, number> = {
    ArrowLeft: wbsWidth.value - step,
    ArrowRight: wbsWidth.value + step,
    Home: 0,
    End: clientWidth.value,
  }
  const target = moves[event.key]
  if (target === undefined) return
  event.preventDefault()
  chosenSplit.value = clampSplit(target)
}

// --- column widths (drag a header's right border) -------------------------------------------------

/** The column being resized, while its border is dragged. */
const resizingColumn = ref<string | null>(null)
let colStartX = 0
let colStartWidth = 0
let colStartSplit: number | null = null

function onColumnDown(event: PointerEvent, id: string, index: number): void {
  if (event.button !== 0) return
  ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
  resizingColumn.value = id
  colStartX = event.clientX
  colStartWidth = columnWidths.value[index] ?? MIN_COLUMN_WIDTH
  // In Gantt with a divider the owner placed, the WBS pane grows with the column (else Name absorbs it).
  colStartSplit = showGantt.value && typeof chosenSplit.value === 'number' ? wbsWidth.value : null
}

function onColumnMove(event: PointerEvent): void {
  const id = resizingColumn.value
  if (id === null) return
  const width = Math.max(MIN_COLUMN_WIDTH, Math.round(colStartWidth + event.clientX - colStartX))
  chosenColumnWidths.value = { ...chosenColumnWidths.value, [id]: width }
  if (colStartSplit !== null) chosenSplit.value = clampSplit(colStartSplit + width - colStartWidth)
}

function onColumnUp(): void {
  resizingColumn.value = null
}

/** Double-click a border: that column back to its default width. */
function onColumnReset(id: string): void {
  const { [id]: _dropped, ...rest } = chosenColumnWidths.value
  chosenColumnWidths.value = rest
}

// --- lifecycle -----------------------------------------------------------------------------------

let resizeObserver: ResizeObserver | null = null
onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => measure())
    if (scrollerRef.value) resizeObserver.observe(scrollerRef.value)
    if (hbarRef.value) resizeObserver.observe(hbarRef.value)
  } else {
    window.addEventListener('resize', measure)
  }
  rootRef.value?.addEventListener('wheel', onWheel, { passive: false })
  // Restore the vertical position the owner left (view switch); the horizontal one is in the store.
  void nextTick(() => {
    const el = scrollerRef.value
    if (!el) return
    el.scrollTop = viewport.scrollTop.value
    scrollTop.value = el.scrollTop
  })
})

// The time pane appears and disappears with the layout: watch its elements too.
watch([hbarRef, () => props.viewId], () => {
  if (hbarRef.value) resizeObserver?.observe(hbarRef.value)
  void nextTick(measure)
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  window.removeEventListener('resize', measure)
  rootRef.value?.removeEventListener('wheel', onWheel)
})

defineExpose({ visible, scrollTop, scrollToPosition })
</script>

<script lang="ts">
/** Viewports already fitted once (first load); a later view switch keeps the owner's zoom. */
const fitted = new WeakSet<object>()
</script>

<template>
  <section
    ref="rootRef"
    class="main-view"
    :class="{ 'wbs-only': !showGantt, pending: snapshot.pending.value, resizing: dragWidth !== null || resizingColumn !== null }"
    data-testid="main-view"
    :data-view="viewId"
  >
    <div class="heads">
      <div class="wbs-head" :style="{ width: `${wbsWidth}px` }" data-testid="wbs-header">
        <div class="wbs-head-inner" :style="{ transform: `translateX(${-wbsScrollLeft}px)` }">
          <div
            v-for="(col, i) in columns"
            :key="col.id"
            class="th"
            :style="{ width: `${columnWidths[i]}px` }"
            data-testid="wbs-column"
            :data-column="col.id"
            :title="col.longLabel"
          >
            {{ col.label }}
            <span
              class="col-resize"
              role="separator"
              aria-orientation="vertical"
              :aria-label="`Resize the ${col.longLabel} column`"
              title="Drag to resize the column; double-click for its default width"
              data-testid="wbs-column-resize"
              @mousedown.prevent
              @pointerdown="onColumnDown($event, col.id, i)"
              @pointermove="onColumnMove"
              @pointerup="onColumnUp"
              @pointercancel="onColumnUp"
              @dblclick="onColumnReset(col.id)"
            />
          </div>
        </div>
      </div>
      <div v-if="showGantt" ref="timeHeadRef" class="time-head" :style="{ width: `${ganttWidth}px` }">
        <TimeScaleHeader :axis="axis" :scroll-left="scrollLeft" :viewport-width="ganttWidth" />
      </div>
      <div class="gutter" />
    </div>

    <div
      ref="scrollerRef"
      class="scroller"
      tabindex="0"
      data-testid="main-scroller"
      aria-label="Work breakdown structure"
      @scroll="onScroll"
      @keydown="onKeydown"
    >
      <div class="content" :style="{ height: `${contentHeight}px`, width: showGantt ? undefined : `${wbsWidth}px` }">
        <div v-if="model" class="wbs-pane" :style="{ width: `${wbsWidth}px` }" data-testid="wbs-pane">
          <WbsRow
            v-for="vr in virtualRows"
            :key="vr.key"
            :row="model.rows[vr.index]!"
            :model="model"
            :columns="columns"
            :widths="columnWidths"
            :has-children="model.hasChildren[vr.index] === 1"
            :collapsed="viewport.isCollapsed(vr.key)"
            :selected="vr.key === selectedId"
            :style="{ transform: `translateY(${vr.start}px)` }"
            @select="select"
            @open="openDetails"
            @toggle="toggle"
          />
        </div>
        <div
          v-if="showGantt && model"
          ref="ganttRef"
          class="gantt-pane"
          :style="{ width: `${ganttWidth}px`, left: `${wbsWidth}px` }"
          data-testid="gantt"
          :data-scroll-left="scrollLeft"
        >
          <GanttCanvas
            :model="model"
            :visible="visible"
            :axis="axis"
            :non-working="nonWorking"
            :left="scrollLeft"
            :width="ganttWidth"
            :scroll-top="scrollTop"
            :view-height="clientHeight"
            :show-dependencies="view.showDependencyLines.value"
            :selected-id="selectedId"
            :pending="snapshot.pending.value"
            :name-labels="nameLabels"
            :view-id="viewId"
            @select="select"
            @open="openDetails"
          />
        </div>
        <div class="legend" :style="{ top: `${rowsHeight + 12}px` }" data-testid="main-legend">
          <p>◆ milestone &nbsp; ▬ group span &nbsp; shaded = non-working days &nbsp; ⚠ = gap or overload</p>
          <p v-if="hasSprints">
            ↻ track = one row, one bar per sprint; fill = sprint load vs capacity; dashed = forecast; ⚠ = overloaded. Features
            inside sprints are not WBS lines — see them on the Sprint board.
          </p>
          <p v-if="costNote" class="note">* incomplete: tasks without people or rates are not counted; shown as — rather than guessed.</p>
        </div>
      </div>
    </div>

    <div v-if="showGantt" class="footer">
      <div class="footer-spacer" :style="{ width: `${wbsWidth}px` }" />
      <TimeFooter>
        <div ref="hbarRef" class="hbar" data-testid="gantt-hscroll" @scroll="onHbarScroll">
          <div class="hbar-spacer" :style="{ width: `${hbarSpacer}px` }" />
        </div>
      </TimeFooter>
    </div>

    <div
      v-if="showGantt"
      class="splitter"
      :style="{ left: `${wbsWidth}px` }"
      role="separator"
      aria-orientation="vertical"
      aria-label="Divider between the WBS and the Gantt"
      :aria-valuenow="wbsWidth"
      aria-valuemin="0"
      :aria-valuemax="Math.max(0, clientWidth - MIN_GANTT_WIDTH)"
      tabindex="0"
      title="Drag to resize the WBS; double-click for the automatic width"
      data-testid="wbs-splitter"
      @mousedown.prevent
      @pointerdown="onSplitDown"
      @pointermove="onSplitMove"
      @pointerup="onSplitUp"
      @pointercancel="onSplitUp"
      @dblclick="onSplitReset"
      @keydown="onSplitKey"
    />

    <div v-if="snapshot.pending.value && showGantt" class="pending-badge" data-testid="gantt-pending" role="status">
      Recalculating… showing the previous results
    </div>
  </section>
</template>

<style scoped>
.main-view {
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  background: var(--pp-bg);
}
.heads {
  display: flex;
  flex: none;
  height: 30px;
  background: var(--pp-bg);
  border-bottom: 1px solid var(--pp-hairline);
}
.wbs-head {
  flex: none;
  overflow: hidden;
  border-right: 1px solid var(--pp-hairline);
}
.wbs-only .wbs-head {
  border-right: 0;
}
.wbs-head-inner {
  display: flex;
  height: 100%;
}
.th {
  position: relative;
  flex: none;
  padding: 0 8px;
  line-height: 29px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--pp-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.col-resize {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: 7px;
  cursor: col-resize;
  touch-action: none;
}
.col-resize::after {
  content: '';
  position: absolute;
  top: 6px;
  bottom: 6px;
  right: 0;
  width: 1px;
  background: var(--pp-hairline);
}
.col-resize:hover::after {
  top: 0;
  bottom: 0;
  width: 3px;
  background: var(--pp-accent);
}
.time-head {
  flex: none;
  overflow: hidden;
}
.time-head :deep(.time-scale) {
  border-bottom: 0;
}
.gutter {
  flex: 1;
}
.scroller {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  outline: none;
}
.wbs-only .scroller {
  overflow-x: auto;
}
.scroller:focus-visible {
  box-shadow: inset 0 0 0 2px var(--pp-accent);
}
.content {
  position: relative;
  min-width: 100%;
}
.wbs-pane {
  position: absolute;
  top: 0;
  left: 0;
  height: 100%;
  border-right: 1px solid var(--pp-hairline);
  overflow: hidden;
}
.wbs-only .wbs-pane {
  border-right: 0;
}
.gantt-pane {
  position: absolute;
  top: 0;
  height: 100%;
  overflow: hidden;
}
.legend {
  position: absolute;
  left: 16px;
  font-size: 11px;
  color: var(--pp-muted);
  pointer-events: none;
}
.legend p {
  margin: 0 0 4px;
}
.legend .note {
  font-style: italic;
}
.footer {
  display: flex;
  flex: none;
  border-top: 1px solid var(--pp-hairline);
}
.footer-spacer {
  flex: none;
  border-right: 1px solid var(--pp-hairline);
}
.footer :deep(.time-footer) {
  flex: 1;
  min-width: 0;
}
.hbar {
  height: 100%;
  overflow-x: auto;
  overflow-y: hidden;
}
.hbar-spacer {
  height: 1px;
}
.splitter {
  position: absolute;
  top: 0;
  bottom: 0;
  z-index: 5;
  width: 9px;
  margin-left: -4px;
  cursor: col-resize;
  touch-action: none;
}
.splitter::after {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  left: 3px;
  width: 3px;
  background: transparent;
  transition: background-color 0.1s;
}
.splitter:hover::after,
.splitter:focus-visible::after,
.resizing .splitter::after {
  background: var(--pp-accent);
}
.splitter:focus-visible {
  outline: none;
}
.resizing {
  cursor: col-resize;
  user-select: none;
}
.pending-badge {
  position: absolute;
  top: 36px;
  right: 24px;
  padding: 2px 10px;
  border: 1px solid var(--pp-border);
  border-radius: 10px;
  background: var(--pp-bg);
  font-size: 11px;
  color: var(--pp-muted);
  pointer-events: none;
}
</style>
