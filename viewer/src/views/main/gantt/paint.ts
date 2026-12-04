// Paints laid-out Gantt items (layout.ts) on a 2D canvas. Greyscale like the wireframes (main-pc.svg,
// sprints-gantt-pc.svg). The canvas covers the content rectangle [left, left + width] x [top, top +
// height]; devicePixelRatio is applied so lines stay crisp.
import { GEOMETRY, ROW_HEIGHT, type GanttItem } from './layout'

export const COLORS = {
  shade: '#f3f3f3', // non-working days (theme --pp-shade)
  band: '#f7f7f7', // sprint series and track rows
  selected: '#d0d0d0', // theme --pp-selected
  rowLine: '#e6e6e6', // theme --pp-hairline
  barFill: '#bdbdbd',
  barStroke: '#777',
  span: '#555',
  milestone: '#333',
  dependency: '#666',
  text: '#222',
  muted: '#666',
  sprintBg: '#fff',
  sprintOver: '#555',
  forecastFill: '#d6d6d6',
} as const

const FONT = '11px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
const FONT_BOLD = `700 ${FONT}`
const FONT_ITALIC = `italic 12px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`

export interface PaintArea {
  left: number
  top: number
  width: number
  height: number
  dpr: number
  /** Visible positions drawn: row lines are drawn for [firstRow, lastRow). */
  firstRow: number
  lastRow: number
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number): void {
  const rr = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + rr, y)
  ctx.lineTo(x + w - rr, y)
  ctx.arcTo(x + w, y, x + w, y + rr, rr)
  ctx.lineTo(x + w, y + h - rr)
  ctx.arcTo(x + w, y + h, x + w - rr, y + h, rr)
  ctx.lineTo(x + rr, y + h)
  ctx.arcTo(x, y + h, x, y + h - rr, rr)
  ctx.lineTo(x, y + rr)
  ctx.arcTo(x, y, x + rr, y, rr)
  ctx.closePath()
}

/** Crisp 1-px lines: put them on half pixels. */
const half = (v: number): number => Math.round(v) + 0.5

function arrowHead(ctx: CanvasRenderingContext2D, x: number, y: number, dx: number, dy: number): void {
  const len = 5
  const wid = 3.5
  const n = Math.hypot(dx, dy) || 1
  const ux = dx / n
  const uy = dy / n
  ctx.beginPath()
  ctx.moveTo(x, y)
  ctx.lineTo(x - ux * len - uy * wid, y - uy * len + ux * wid)
  ctx.lineTo(x - ux * len + uy * wid, y - uy * len - ux * wid)
  ctx.closePath()
  ctx.fill()
}

function paintDependency(ctx: CanvasRenderingContext2D, it: GanttItem): void {
  const p = it.points
  if (!p || p.length < 4) return
  ctx.strokeStyle = COLORS.dependency
  ctx.fillStyle = COLORS.dependency
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(half(p[0]!), half(p[1]!))
  for (let i = 2; i < p.length; i += 2) ctx.lineTo(half(p[i]!), half(p[i + 1]!))
  ctx.stroke()
  const n = p.length
  arrowHead(ctx, half(p[n - 2]!), half(p[n - 1]!), p[n - 2]! - p[n - 4]!, p[n - 1]! - p[n - 3]!)
}

function paintSprint(ctx: CanvasRenderingContext2D, it: GanttItem): void {
  const over = it.state === 'over'
  ctx.lineWidth = 1
  // Frame = capacity; inner fill = load against capacity (sprints-gantt-pc.svg).
  roundRect(ctx, half(it.x), half(it.y), Math.max(1, Math.round(it.w) - 1), it.h - 1, 2)
  ctx.fillStyle = COLORS.sprintBg
  ctx.fill()
  ctx.strokeStyle = COLORS.barStroke
  if (it.forecast) ctx.setLineDash([3, 2]) // forecast sprints: dashed frame, lighter fill
  ctx.stroke()
  ctx.setLineDash([])
  const fw = Math.max(0, (it.w - 2) * (it.fill ?? 0))
  if (fw > 0.5) {
    roundRect(ctx, it.x + 1, it.y + 1, fw, it.h - 2, 2)
    ctx.fillStyle = over ? COLORS.sprintOver : it.forecast ? COLORS.forecastFill : COLORS.barFill
    ctx.fill()
  }
  if (it.state === 'no_capacity') {
    // No people on the track: a diagonal hatch says there is no capacity at all.
    ctx.save()
    ctx.beginPath()
    ctx.rect(it.x + 1, it.y + 1, it.w - 2, it.h - 2)
    ctx.clip()
    ctx.strokeStyle = '#999'
    ctx.beginPath()
    for (let x = it.x - it.h; x < it.x + it.w; x += 6) {
      ctx.moveTo(x, it.y + it.h)
      ctx.lineTo(x + it.h, it.y)
    }
    ctx.stroke()
    ctx.restore()
  }
  const label = over ? `${it.label ?? ''} ⚠` : (it.label ?? '')
  ctx.font = FONT_BOLD
  if (label && ctx.measureText(label).width + 4 <= it.w) {
    ctx.fillStyle = over ? '#fff' : COLORS.text
    ctx.textAlign = 'center'
    ctx.fillText(label, it.x + it.w / 2, it.y + it.h / 2 + 4)
    ctx.textAlign = 'left'
  }
}

function paintLabel(ctx: CanvasRenderingContext2D, it: GanttItem, text: string, bold: boolean, color: string): void {
  ctx.font = bold ? FONT_BOLD : FONT
  ctx.fillStyle = color
  const cy = it.y + it.h / 2 + 4
  if (it.labelSide === 'left') {
    ctx.textAlign = 'right'
    ctx.fillText(text, it.x - 4, cy)
    ctx.textAlign = 'left'
  } else {
    ctx.fillText(text, it.x + it.w + 8, cy) // clear of a dependency stub (6 px)
  }
}

/** Paint the items. The caller has sized the canvas to width x height CSS pixels times dpr. */
export function paintGantt(ctx: CanvasRenderingContext2D, items: readonly GanttItem[], area: PaintArea): void {
  const { dpr } = area
  ctx.setTransform(1, 0, 0, 1, 0, 0)
  ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height)
  ctx.setTransform(dpr, 0, 0, dpr, -area.left * dpr, -area.top * dpr)
  ctx.textBaseline = 'alphabetic'
  ctx.textAlign = 'left'
  const right = area.left + area.width

  let linesDrawn = false
  const drawRowLines = (): void => {
    linesDrawn = true
    ctx.strokeStyle = COLORS.rowLine
    ctx.lineWidth = 1
    ctx.beginPath()
    for (let pos = area.firstRow; pos < area.lastRow; pos++) {
      const y = half((pos + 1) * ROW_HEIGHT - 1)
      ctx.moveTo(area.left, y)
      ctx.lineTo(right, y)
    }
    ctx.stroke()
  }

  for (const it of items) {
    // Row lines go over the backgrounds and under everything else.
    if (!linesDrawn && it.kind !== 'nonworking' && it.kind !== 'band' && it.kind !== 'selection') drawRowLines()
    ctx.globalAlpha = it.pending ? 0.5 : 1
    switch (it.kind) {
      case 'nonworking':
        ctx.fillStyle = COLORS.shade
        ctx.fillRect(it.x, it.y, it.w, it.h)
        break
      case 'band':
        ctx.fillStyle = COLORS.band
        ctx.fillRect(it.x, it.y, it.w, it.h)
        break
      case 'selection':
        ctx.fillStyle = COLORS.selected
        ctx.fillRect(it.x, it.y, it.w, it.h)
        break
      case 'dependency':
        paintDependency(ctx, it)
        break
      case 'group':
      case 'series':
        ctx.fillStyle = COLORS.span
        ctx.fillRect(it.x, it.y, it.w, it.h)
        if (it.incomplete) {
          // Incomplete rollup: an open, dashed end says more may come once the gaps are filled.
          ctx.strokeStyle = COLORS.span
          ctx.setLineDash([2, 2])
          ctx.beginPath()
          ctx.moveTo(it.x + it.w + 2, half(it.y + it.h / 2))
          ctx.lineTo(it.x + it.w + 12, half(it.y + it.h / 2))
          ctx.stroke()
          ctx.setLineDash([])
        }
        if (it.label) paintLabel(ctx, { ...it, w: it.w + (it.incomplete ? 12 : 0) }, it.label, false, COLORS.muted)
        break
      case 'bar':
        roundRect(ctx, half(it.x), half(it.y), Math.max(1, Math.round(it.w) - 1), it.h - 1, 2)
        ctx.fillStyle = COLORS.barFill
        ctx.fill()
        ctx.strokeStyle = COLORS.barStroke
        ctx.lineWidth = 1
        ctx.stroke()
        if (it.flagLabel) paintLabel(ctx, it, it.flagLabel, true, COLORS.text)
        else if (it.label) paintLabel(ctx, it, it.label, false, COLORS.muted)
        break
      case 'milestone': {
        const cx = it.x + it.w / 2
        const cy = it.y + it.h / 2
        const r = GEOMETRY.milestone.half
        ctx.fillStyle = COLORS.milestone
        ctx.beginPath()
        ctx.moveTo(cx, cy - r)
        ctx.lineTo(cx + r, cy)
        ctx.lineTo(cx, cy + r)
        ctx.lineTo(cx - r, cy)
        ctx.closePath()
        ctx.fill()
        if (it.label) paintLabel(ctx, it, it.label, false, COLORS.muted)
        break
      }
      case 'sprint':
        paintSprint(ctx, it)
        break
      case 'unscheduled':
        ctx.font = FONT_ITALIC
        ctx.fillStyle = COLORS.muted
        ctx.fillText(it.label ?? '', it.x, it.y + ROW_HEIGHT / 2 + 4)
        break
    }
  }
  ctx.globalAlpha = 1
  if (!linesDrawn) drawRowLines()
}
