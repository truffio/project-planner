// Test helpers for the main view (never imported by the app): a 10,000-row snapshot made by scaling
// up contract/examples/large-1k.json, element sizes for jsdom (it has no layout) and a fake canvas.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import type { Snapshot } from '@/contract/snapshot'

export function large1k(): Snapshot {
  return JSON.parse(readFileSync(resolve(process.cwd(), '../contract/examples/large-1k.json'), 'utf8')) as Snapshot
}

/**
 * large-1k with its programme copied `copies` times under the same root (ids suffixed "~k", WBS
 * numbers renumbered, dependencies copied within each copy). 11 copies give 10,990 rows.
 */
export function scaledSnapshot(copies = 11): Snapshot {
  const base = large1k()
  const [root, ...rest] = base.rows
  const snap: Snapshot = { ...base, rows: [root!], dependencies: [] }
  let phase = 0
  for (let k = 0; k < copies; k++) {
    const map = (id: string): string => (id === root!.id ? id : `${id}~${k}`)
    const wbsMap = new Map<string, string>()
    for (const row of rest) {
      let wbs = row.wbs
      if (row.depth === 1) wbsMap.set(row.wbs, `1.${++phase}`)
      const top = row.wbs.split('.').slice(0, 2).join('.')
      const prefix = wbsMap.get(top)
      if (prefix) wbs = prefix + row.wbs.slice(top.length)
      snap.rows.push({ ...row, id: map(row.id), parent: row.parent === null ? null : map(row.parent), wbs })
    }
    for (const dep of base.dependencies) snap.dependencies.push({ ...dep, id: `${dep.id}~${k}`, pred: map(dep.pred), succ: map(dep.succ) })
  }
  snap.meta = { ...base.meta, snapshot_id: `${base.meta.snapshot_id}-x${copies}` }
  return snap
}

/** jsdom has no layout: give the scroll area, the scrollbar strip and the canvas a size. */
export function stubLayout(size = { width: 1200, height: 600, hbar: 800 }): () => void {
  const proto = HTMLElement.prototype
  const saved = {
    clientWidth: Object.getOwnPropertyDescriptor(proto, 'clientWidth'),
    clientHeight: Object.getOwnPropertyDescriptor(proto, 'clientHeight'),
    offsetWidth: Object.getOwnPropertyDescriptor(proto, 'offsetWidth'),
  }
  const pick = (el: HTMLElement, scroller: number, hbar: number): number =>
    el.classList.contains('scroller') ? scroller : el.classList.contains('hbar') ? hbar : 0
  Object.defineProperty(proto, 'clientWidth', { configurable: true, get(this: HTMLElement) { return pick(this, size.width, size.hbar) } })
  Object.defineProperty(proto, 'offsetWidth', { configurable: true, get(this: HTMLElement) { return pick(this, size.width + 15, size.hbar) } })
  Object.defineProperty(proto, 'clientHeight', { configurable: true, get(this: HTMLElement) { return pick(this, size.height, 20) } })
  const restoreCanvas = stubCanvas()
  return () => {
    for (const [key, desc] of Object.entries(saved)) {
      if (desc) Object.defineProperty(proto, key, desc)
      else delete (proto as unknown as Record<string, unknown>)[key]
    }
    restoreCanvas()
  }
}

export interface FakeContext {
  calls: string[]
}

/** A 2D context that records the methods called (jsdom has no canvas). */
export function stubCanvas(): () => void {
  const original = HTMLCanvasElement.prototype.getContext
  const contexts = new WeakMap<HTMLCanvasElement, unknown>()
  HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement) {
    let ctx = contexts.get(this)
    if (!ctx) {
      const calls: string[] = []
      const target: Record<string, unknown> = { canvas: this, calls }
      ctx = new Proxy(target, {
        get(t, key: string) {
          if (key in t) return t[key]
          if (key === 'measureText') return (s: string) => ({ width: s.length * 6 })
          return (..._args: unknown[]) => {
            calls.push(key)
          }
        },
        set(t, key: string, value) {
          t[key] = value
          return true
        },
      })
      contexts.set(this, ctx)
    }
    return ctx
  } as typeof original
  return () => {
    HTMLCanvasElement.prototype.getContext = original
  }
}
