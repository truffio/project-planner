// Gantt geometry: what is drawn for a window of rows and days, as plain items with boxes. Pure, so the
// same items are painted on the canvas (paint.ts), hit-tested for clicks and tooltips, and published
// to browser tests (testHook.ts).
//
// Coordinates are *content* pixels: x = 0 at calendar.start (the time axis), y = 0 at the top of the
// first visible row; row p spans [p * ROW_HEIGHT, (p + 1) * ROW_HEIGHT).
//
// Marks (contract README): every dated row draws one mark from its own results (group / sprint-series
// span, task bar, milestone diamond); track rows draw one bar per sprint from `snapshot.bars`; rows
// without dates draw their reason ("Not scheduled — sizing missing") instead.
import type { DependencyType, Row, SprintState } from '@/contract/snapshot'
import type { TimeAxis } from '@/components/time/timeAxis'
import type { PlanModel, VisibleRows } from '../model'
import { waitsForInput } from '../flags'

export const ROW_HEIGHT = 30

/** Vertical placement of the marks inside a row (as main-pc.svg: 30 px rows). */
export const GEOMETRY = {
  bar: { top: 7, height: 16 },
  span: { top: 11, height: 7 },
  sprint: { top: 5, height: 20, gap: 2 },
  milestone: { half: 8 },
  /** Horizontal stub of a dependency line before it turns. */
  stub: 6,
  /** Where the "Not scheduled" text starts, from the left edge of the visible area. */
  reasonInset: 16,
} as const

/** Below this zoom (px per day) weekends are not shaded: they would only be a grey haze. */
export const WEEKEND_SHADING_MIN_PX = 4

export type ItemKind =
  | 'nonworking'
  | 'band' // background of a sprint-series or track row
  | 'selection' // the selected row's band
  | 'dependency'
  | 'group' // span of a group
  | 'series' // span of a sprint series
  | 'bar' // task bar
  | 'milestone'
  | 'sprint' // one sprint bar on a track row
  | 'unscheduled' // the reason text of a row without dates

export interface GanttItem {
  kind: ItemKind
  /** Row id; sprint id for a sprint bar; dependency id; start date for a non-working span. */
  id: string
  x: number
  y: number
  w: number
  h: number
  /** Row the item belongs to (also for sprint bars). */
  row?: string
  /** Text drawn with the item: sprint label, milestone name, reason, flag label. */
  label?: string
  /** Where a milestone or name label sits. */
  labelSide?: 'left' | 'right'
  /** Bold label after a task bar, e.g. "130%" for an overload. */
  flagLabel?: string
  /** Sprint bar: load against capacity (0..1, capped). */
  fill?: number
  load?: string
  capacity?: string | null
  state?: SprintState
  forecast?: boolean
  /** A rollup with incomplete descendants (or a bar of a row with gap flags). */
  incomplete?: boolean
  /** Results on screen are the previous build's (a recalculation is under way). */
  pending?: boolean
  /** Dependency: type and the polyline, as x, y pairs. */
  type?: DependencyType
  points?: number[]
  /** Non-working span kind. */
  nonWorking?: 'weekend' | 'holiday' | 'nonworking'
}

export interface GanttFrame {
  model: PlanModel
  visible: VisibleRows
  axis: TimeAxis
  /** Visible positions [firstRow, lastRow) to lay out. */
  firstRow: number
  lastRow: number
  /** Horizontal window in content pixels. */
  left: number
  width: number
  showDependencies: boolean
  /** Write each row's name next to its mark (the WBS beside it is dragged almost shut). */
  nameLabels?: boolean
  selectedId?: string | null
  pending?: boolean
  nonWorking?: readonly { start: string; end: string; kind: 'weekend' | 'holiday' | 'nonworking'; name?: string }[]
}

/** Rough text width at 11 px (labels are placed before the canvas measures them). */
export function estimateTextWidth(text: string): number {
  return text.length * 6 + 2
}

export interface MarkRange {
  x0: number
  x1: number
  kind: 'bar' | 'span' | 'milestone' | 'sprints'
}

/** Horizontal extent of a row's mark, or null when the row has no dates. */
export function markRange(row: Row, model: PlanModel, axis: TimeAxis): MarkRange | null {
  const r = row.results
  if (row.kind === 'track') {
    const bars = model.barsByRow.get(row.id)
    if (bars && bars.length > 0) {
      const a = axis.spanX(bars[0]!.start, bars[bars.length - 1]!.finish)
      return { x0: a.x, x1: a.x + a.width, kind: 'sprints' }
    }
  }
  if (!r.start || !r.finish) return null
  if (row.kind === 'milestone') {
    const cx = axis.milestoneX(r.finish)
    return { x0: cx - GEOMETRY.milestone.half, x1: cx + GEOMETRY.milestone.half, kind: 'milestone' }
  }
  const s = axis.spanX(r.start, r.finish)
  return { x0: s.x, x1: s.x + Math.max(2, s.width), kind: row.kind === 'task' ? 'bar' : 'span' }
}

const hasGap = (row: Row): boolean => (row.flags ?? []).some((f) => f.severity === 'gap')
const isIncomplete = (row: Row): boolean => (row.flags ?? []).some((f) => f.code === 'incomplete') || hasGap(row)

/** Items for one row at visible position `pos`. Appends to `out`. */
function rowItems(row: Row, pos: number, frame: GanttFrame, out: GanttItem[]): void {
  const { axis, model } = frame
  const top = pos * ROW_HEIGHT
  const pending = frame.pending || undefined
  const right = frame.left + frame.width
  const visibleX = (x0: number, x1: number, margin = 0): boolean => x1 >= frame.left - margin && x0 <= right + margin

  if (row.kind === 'track') {
    const bars = model.barsByRow.get(row.id) ?? []
    for (const bar of bars) {
      const s = axis.spanX(bar.start, bar.finish)
      const w = Math.max(1, s.width - GEOMETRY.sprint.gap)
      if (!visibleX(s.x, s.x + w)) continue
      const load = Number(bar.load)
      const cap = bar.capacity === null ? NaN : Number(bar.capacity)
      const fill = bar.state === 'over' ? 1 : cap > 0 ? Math.max(0, Math.min(1, load / cap)) : 0
      out.push({
        kind: 'sprint',
        id: bar.sprint,
        row: row.id,
        x: s.x,
        y: top + GEOMETRY.sprint.top,
        w,
        h: GEOMETRY.sprint.height,
        label: bar.label,
        fill,
        load: bar.load,
        capacity: bar.capacity,
        state: bar.state,
        forecast: bar.forecast,
        ...(pending && { pending }),
      })
    }
    return
  }

  const range = markRange(row, model, axis)
  if (!range) {
    // No dates: say why, at the left edge of what is visible (main-pc.svg), but only for a real
    // problem (a loop, an entry not used). Input not entered yet draws nothing (#347).
    if (waitsForInput(row)) return
    const label = row.results.reason ?? ''
    if (!label) return
    out.push({
      kind: 'unscheduled',
      id: row.id,
      row: row.id,
      x: frame.left + GEOMETRY.reasonInset,
      y: top,
      w: estimateTextWidth(label),
      h: ROW_HEIGHT,
      label,
      incomplete: true,
      ...(pending && { pending }),
    })
    return
  }

  const name = frame.nameLabels ? row.name : undefined
  const labelMargin = 260 // labels reach out of the mark: keep marks just off screen for them
  if (!visibleX(range.x0, range.x1, labelMargin)) return

  if (range.kind === 'milestone') {
    const cx = (range.x0 + range.x1) / 2
    const half = GEOMETRY.milestone.half
    const text = row.name
    // Right of the diamond unless it would run past the end of the axis (then left, as main-pc.svg).
    const side = cx + half + 4 + estimateTextWidth(text) > axis.width ? 'left' : 'right'
    out.push({
      kind: 'milestone',
      id: row.id,
      row: row.id,
      x: cx - half,
      y: top + ROW_HEIGHT / 2 - half,
      w: half * 2,
      h: half * 2,
      label: text,
      labelSide: side,
      ...(isIncomplete(row) && { incomplete: true }),
      ...(pending && { pending }),
    })
    return
  }

  if (range.kind === 'bar') {
    const overload = (row.flags ?? []).find((f) => f.code === 'overload')
    const item: GanttItem = {
      kind: 'bar',
      id: row.id,
      row: row.id,
      x: range.x0,
      y: top + GEOMETRY.bar.top,
      w: range.x1 - range.x0,
      h: GEOMETRY.bar.height,
    }
    if (overload) item.flagLabel = overload.label
    if (name) {
      item.label = name
      item.labelSide = 'right'
    }
    if (hasGap(row)) item.incomplete = true
    if (pending) item.pending = true
    out.push(item)
    return
  }

  const item: GanttItem = {
    kind: row.kind === 'sprint_series' ? 'series' : 'group',
    id: row.id,
    row: row.id,
    x: range.x0,
    y: top + GEOMETRY.span.top,
    w: range.x1 - range.x0,
    h: GEOMETRY.span.height,
  }
  if (name) {
    item.label = name
    item.labelSide = 'right'
  }
  if (isIncomplete(row)) item.incomplete = true
  if (pending) item.pending = true
  out.push(item)
}

/**
 * Orthogonal route of a dependency line from the predecessor's finish (or start) to the successor's
 * start (or finish), like main-pc.svg: a short stub out, down (or up) to the successor's row, then in.
 * When the successor begins before the stub, the line goes round through the row boundary.
 */
export function routeDependency(
  type: DependencyType,
  pred: MarkRange,
  predPos: number,
  succ: MarkRange,
  succPos: number,
): number[] {
  const fromFinish = type === 'FS' || type === 'FF'
  const toStart = type === 'FS' || type === 'SS'
  const ax = fromFinish ? pred.x1 : pred.x0
  const ay = predPos * ROW_HEIGHT + ROW_HEIGHT / 2
  const bx = toStart ? succ.x0 : succ.x1
  const by = succPos * ROW_HEIGHT + ROW_HEIGHT / 2
  const out = fromFinish ? 1 : -1
  const inDir = toStart ? 1 : -1 // +1: arrives moving right (into a start)
  const stubX = ax + out * GEOMETRY.stub
  const approachX = bx - inDir * GEOMETRY.stub
  const direct = inDir === 1 ? stubX <= approachX : stubX >= approachX
  if (direct) return [ax, ay, stubX, ay, stubX, by, bx, by]
  const boundary = succPos > predPos ? succPos * ROW_HEIGHT : (succPos + 1) * ROW_HEIGHT
  return [ax, ay, stubX, ay, stubX, boundary, approachX, boundary, approachX, by, bx, by]
}

function dependencyItems(frame: GanttFrame, out: GanttItem[]): void {
  const { model, visible, axis } = frame
  const right = frame.left + frame.width
  for (const dep of model.dependencies) {
    const pi = model.indexById.get(dep.pred)
    const si = model.indexById.get(dep.succ)
    if (pi === undefined || si === undefined) continue
    const pp = visible.positionOf[pi]!
    const sp = visible.positionOf[si]!
    if (pp < 0 || sp < 0) continue // an end is inside a collapsed group
    if (Math.max(pp, sp) < frame.firstRow || Math.min(pp, sp) >= frame.lastRow) continue
    const pr = markRange(model.rows[pi]!, model, axis)
    const sr = markRange(model.rows[si]!, model, axis)
    if (!pr || !sr) continue
    const points = routeDependency(dep.type, pr, pp, sr, sp)
    let x0 = Infinity
    let x1 = -Infinity
    let y0 = Infinity
    let y1 = -Infinity
    for (let i = 0; i < points.length; i += 2) {
      x0 = Math.min(x0, points[i]!)
      x1 = Math.max(x1, points[i]!)
      y0 = Math.min(y0, points[i + 1]!)
      y1 = Math.max(y1, points[i + 1]!)
    }
    if (x1 < frame.left || x0 > right) continue
    const item: GanttItem = { kind: 'dependency', id: dep.id, x: x0, y: y0, w: x1 - x0, h: y1 - y0, type: dep.type, points }
    if (frame.pending) item.pending = true
    out.push(item)
  }
}

/** Everything drawn for the frame, in painting order (background first). */
export function layoutGantt(frame: GanttFrame): GanttItem[] {
  const { model, visible, axis } = frame
  const out: GanttItem[] = []
  const first = Math.max(0, frame.firstRow)
  const last = Math.min(visible.count, frame.lastRow)
  const yTop = first * ROW_HEIGHT
  const height = Math.max(0, (frame.lastRow - first) * ROW_HEIGHT)

  // Non-working days, full height of the frame.
  if (frame.nonWorking) {
    const shadeWeekends = axis.pxPerDay >= WEEKEND_SHADING_MIN_PX
    const spans = shadeWeekends ? frame.nonWorking : frame.nonWorking.filter((s) => s.kind !== 'weekend')
    for (const span of spans) {
      for (const rect of axis.nonWorking([span], frame.left, frame.width)) {
        out.push({ kind: 'nonworking', id: span.start, x: rect.x, y: yTop, w: rect.width, h: height, nonWorking: rect.kind })
      }
    }
  }

  // Row backgrounds: sprint series and tracks (light band), the selected row.
  for (let pos = first; pos < last; pos++) {
    const row = model.rows[visible.order[pos]!]!
    if (row.kind === 'sprint_series' || row.kind === 'track') {
      out.push({ kind: 'band', id: row.id, row: row.id, x: frame.left, y: pos * ROW_HEIGHT, w: frame.width, h: ROW_HEIGHT })
    }
    if (frame.selectedId !== undefined && frame.selectedId !== null && row.id === frame.selectedId) {
      out.push({ kind: 'selection', id: row.id, row: row.id, x: frame.left, y: pos * ROW_HEIGHT, w: frame.width, h: ROW_HEIGHT })
    }
  }

  if (frame.showDependencies) dependencyItems(frame, out)

  for (let pos = first; pos < last; pos++) rowItems(model.rows[visible.order[pos]!]!, pos, frame, out)
  return out
}

/** Kinds a pointer can point at (for tooltips), topmost first. */
const POINTABLE: readonly ItemKind[] = ['sprint', 'milestone', 'bar', 'series', 'group', 'unscheduled']

/** The mark under a content point, if any (a few pixels of tolerance for thin spans). */
export function hitTest(items: readonly GanttItem[], x: number, y: number): GanttItem | null {
  for (let i = items.length - 1; i >= 0; i--) {
    const it = items[i]!
    if (!POINTABLE.includes(it.kind)) continue
    const pad = it.kind === 'group' || it.kind === 'series' ? 4 : 1
    if (x >= it.x - pad && x <= it.x + it.w + pad && y >= it.y - pad && y <= it.y + it.h + pad) return it
  }
  return null
}

/** Visible position of the row at content y, or -1 below the last row. */
export function rowAtY(y: number, count: number): number {
  const pos = Math.floor(y / ROW_HEIGHT)
  return pos >= 0 && pos < count ? pos : -1
}

const STATE_TEXT: Record<SprintState, string> = {
  room: 'room left',
  full: 'full',
  over: 'over capacity',
  no_capacity: 'no capacity (track has no people)',
}

/** Tooltip text of an item. */
export function itemTitle(item: GanttItem, model: PlanModel): string {
  const row = item.row ? model.rows[model.indexById.get(item.row) ?? -1] : undefined
  switch (item.kind) {
    case 'sprint': {
      const cap = item.capacity === null || item.capacity === undefined ? 'no capacity' : `${item.capacity} pd`
      return `${item.label}: ${item.load} pd of ${cap} · ${STATE_TEXT[item.state ?? 'room']}${item.forecast ? ' · forecast' : ''}`
    }
    case 'unscheduled':
      return `${row?.name ?? ''}: ${item.label ?? ''}`
    default: {
      if (!row) return ''
      const r = row.results
      const dates = r.start && r.finish ? ` · ${r.start.replace('T', ' ')} → ${r.finish.replace('T', ' ')}` : ''
      return `${row.wbs} ${row.name}${dates}${item.flagLabel ? ` · ⚠ ${item.flagLabel}` : ''}`
    }
  }
}
