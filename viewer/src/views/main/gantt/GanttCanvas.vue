<script setup lang="ts">
// The Gantt drawing: one canvas inside the shared vertical scroll content, so the browser moves it with
// the WBS rows (no lag between the panes while scrolling). It covers the visible rows plus a margin
// above and below (moved in chunks of rows), and only the visible time window (horizontal scrolling is
// virtual: `left` comes from the viewport store). Nothing here can be dragged (D30): a click selects
// the row, a double-click opens its details.
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { TimeAxis } from '@/components/time/timeAxis'
import type { NonWorkingSpan } from '@/contract/snapshot'
import type { PlanModel, VisibleRows } from '../model'
import { hitTest, itemTitle, layoutGantt, ROW_HEIGHT, type GanttFrame, type GanttItem } from './layout'
import { paintGantt } from './paint'
import { publishGanttHook } from './testHook'

const props = defineProps<{
  model: PlanModel
  visible: VisibleRows
  axis: TimeAxis
  nonWorking: readonly NonWorkingSpan[]
  /** Horizontal window: content x of the left edge, and the visible width. */
  left: number
  width: number
  /** Vertical scroll of the shared scroller, and its visible height. */
  scrollTop: number
  viewHeight: number
  showDependencies: boolean
  selectedId: string | null
  pending: boolean
  nameLabels: boolean
  viewId: string
}>()

const emit = defineEmits<{ select: [id: string]; open: [id: string] }>()
const { viewport } = useAppContext()

/** The canvas is moved by whole chunks of rows, so small scrolls need no repaint. */
const CHUNK = 8
const canvasRef = ref<HTMLCanvasElement | null>(null)
const dpr = ref(typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1)

const firstRow = computed(() => Math.max(0, Math.floor(props.scrollTop / ROW_HEIGHT / CHUNK) * CHUNK - CHUNK))
const rowSpan = computed(() => Math.ceil(Math.max(0, props.viewHeight) / ROW_HEIGHT) + 3 * CHUNK)
const canvasTop = computed(() => firstRow.value * ROW_HEIGHT)
const canvasHeight = computed(() => rowSpan.value * ROW_HEIGHT)

const frame = computed<GanttFrame>(() => ({
  model: props.model,
  visible: props.visible,
  axis: props.axis,
  firstRow: firstRow.value,
  lastRow: firstRow.value + rowSpan.value,
  left: props.left,
  width: props.width,
  showDependencies: props.showDependencies,
  nameLabels: props.nameLabels,
  selectedId: props.selectedId,
  pending: props.pending,
  nonWorking: props.nonWorking,
}))

const items = computed<GanttItem[]>(() => layoutGantt(frame.value))

function context(): CanvasRenderingContext2D | null {
  try {
    return canvasRef.value?.getContext('2d') ?? null
  } catch {
    return null
  }
}

/** Counts paints (tests and the hook state use it to see that a redraw happened). */
const paints = ref(0)

function paint(): void {
  const canvas = canvasRef.value
  if (!canvas) return
  const w = Math.max(0, Math.round(props.width * dpr.value))
  const h = Math.max(0, Math.round(canvasHeight.value * dpr.value))
  if (canvas.width !== w) canvas.width = w
  if (canvas.height !== h) canvas.height = h
  const ctx = context()
  if (!ctx || w === 0 || h === 0) return
  paintGantt(ctx, items.value, {
    left: props.left,
    top: canvasTop.value,
    width: props.width,
    height: canvasHeight.value,
    dpr: dpr.value,
    firstRow: firstRow.value,
    lastRow: Math.min(props.visible.count, firstRow.value + rowSpan.value),
  })
  paints.value++
}

watch([items, dpr, canvasHeight, () => props.width], paint, { flush: 'post' })

// --- pointer: select, open, tooltip ------------------------------------------------------------

const hover = shallowRef<GanttItem | null>(null)
const title = computed(() => (hover.value ? itemTitle(hover.value, props.model) : ''))

function contentPoint(event: MouseEvent): { x: number; y: number } {
  const rect = canvasRef.value!.getBoundingClientRect()
  return { x: props.left + (event.clientX - rect.left), y: canvasTop.value + (event.clientY - rect.top) }
}

function rowIdAt(event: MouseEvent): string | null {
  const { y } = contentPoint(event)
  const pos = Math.floor(y / ROW_HEIGHT)
  if (pos < 0 || pos >= props.visible.count) return null
  return props.model.rows[props.visible.order[pos]!]?.id ?? null
}

function onClick(event: MouseEvent): void {
  const id = rowIdAt(event)
  if (id) emit('select', id)
}

function onDblClick(event: MouseEvent): void {
  const id = rowIdAt(event)
  if (id) emit('open', id)
}

function onMove(event: MouseEvent): void {
  const p = contentPoint(event)
  const hit = hitTest(items.value, p.x, p.y)
  if (hit !== hover.value) hover.value = hit
}

// --- test hook ---------------------------------------------------------------------------------

function toClient(item: GanttItem, rect: DOMRect): GanttItem {
  const dx = rect.left - props.left
  const dy = rect.top - canvasTop.value
  const out: GanttItem = { ...item, x: item.x + dx, y: item.y + dy }
  if (item.points) out.points = item.points.map((v, i) => (i % 2 === 0 ? v + dx : v + dy))
  return out
}

let unpublish: (() => void) | null = null
onMounted(() => {
  paint()
  unpublish = publishGanttHook({
    items() {
      const canvas = canvasRef.value
      if (!canvas) return []
      const rect = canvas.getBoundingClientRect()
      const top = props.scrollTop
      const bottom = top + Math.max(props.viewHeight, 0)
      const right = props.left + props.width
      return items.value
        .filter((it) => it.x + it.w >= props.left && it.x <= right && it.y + it.h >= top && (props.viewHeight <= 0 || it.y <= bottom))
        .map((it) => toClient(it, rect))
    },
    allItems() {
      return layoutGantt({ ...frame.value, firstRow: 0, lastRow: props.visible.count, left: 0, width: props.axis.width })
    },
    state() {
      return {
        view: props.viewId,
        rowCount: props.visible.count,
        firstRow: Math.floor(props.scrollTop / ROW_HEIGHT),
        scrollTop: props.scrollTop,
        scrollLeft: props.left,
        pxPerDay: viewport.pxPerDay.value,
        scale: viewport.scale.value,
        showDependencyLines: props.showDependencies,
        selectedId: props.selectedId,
        pending: props.pending,
        width: props.width,
        height: props.viewHeight,
      }
    },
  })
})
onBeforeUnmount(() => unpublish?.())

defineExpose({ items, paints, canvasTop, canvasHeight })
</script>

<template>
  <canvas
    ref="canvasRef"
    class="gantt-canvas"
    data-testid="gantt-canvas"
    :data-paints="paints"
    :title="title"
    draggable="false"
    :style="{ top: `${canvasTop}px`, width: `${width}px`, height: `${canvasHeight}px` }"
    @click="onClick"
    @dblclick="onDblClick"
    @mousemove="onMove"
    @mouseleave="hover = null"
    @dragstart.prevent
  />
</template>

<style scoped>
.gantt-canvas {
  position: absolute;
  left: 0;
  display: block;
  cursor: default;
  user-select: none;
}
</style>
