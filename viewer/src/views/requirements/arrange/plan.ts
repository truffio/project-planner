// Arranging the register: the rules, as pure functions on lines and rows (no Vue, no DOM), so that
// they are easy to test. What goes in a request, what the screen shows before the answer (the
// optimistic edits) and which drops are refused are all decided here.
//
// Row identity: a line addresses a row of register.yaml with `{index, fingerprint}` (`rowRefOf`);
// a requirement not yet in the file is addressed by its ID. The optimistic edits find a row in the
// displayed data with a `Locator`, which is what the displayed row itself says (`locatorOf`), so
// they keep working while the displayed rows still carry the indexes of the last snapshot.
import type { RowRef } from '@/contract/edit'
import type { RegisterRow } from '@/contract/snapshot'
import type { RegisterLine } from '../model'

// --- addressing ------------------------------------------------------------------------------------

/** The row as a request names it. */
export function rowRefOf(row: RegisterRow): RowRef | null {
  if (row.arranged && row.index !== null && row.index >= 0 && row.fingerprint !== null) return { index: row.index, fingerprint: row.fingerprint }
  if (row.kind === 'req' && row.id) return { id: row.id }
  return null
}

/** A row of the displayed data: by ID for requirements, else by the index and fingerprint it shows. */
export type Locator = { id: string } | { index: number | null; fingerprint: string | null }

export function locatorOf(row: RegisterRow): Locator {
  return row.kind === 'req' && row.id ? { id: row.id } : { index: row.index, fingerprint: row.fingerprint }
}

/**
 * Position of the row in `rows`, or -1. A title or note is found at its index, else as the one title or
 * note with its fingerprint (as the service finds it): the optimistic edits are also applied to a
 * snapshot that already holds an earlier move, where the row has another index.
 */
export function locate(rows: readonly RegisterRow[], loc: Locator): number {
  if ('id' in loc) return rows.findIndex((r) => r.kind === 'req' && r.id === loc.id)
  const at = rows.findIndex((r) => r.kind !== 'req' && r.index === loc.index && r.fingerprint === loc.fingerprint)
  if (at >= 0 || loc.fingerprint === null) return at
  let found = -1
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i]!
    if (r.kind === 'req' || r.fingerprint !== loc.fingerprint) continue
    if (found >= 0) return -1
    found = i
  }
  return found
}

// --- which rows a command is about -----------------------------------------------------------------

/** The rows nested under `line`: the rows after it that are indented deeper, up to the next row at its level or higher. */
export function nestedOf(all: readonly RegisterLine[], line: RegisterLine): RegisterLine[] {
  const out: RegisterLine[] = []
  for (let i = line.position + 1; i < all.length && all[i]!.indent > line.indent; i++) out.push(all[i]!)
  return out
}

/** The selected rows with every row nested under them, once each, in display order. */
export function withNested(all: readonly RegisterLine[], selected: readonly RegisterLine[]): RegisterLine[] {
  const positions = new Set<number>()
  for (const line of selected) {
    positions.add(line.position)
    for (const n of nestedOf(all, line)) positions.add(n.position)
  }
  return [...positions].sort((a, b) => a - b).map((p) => all[p]!)
}

/** The row a move or a drop names as "directly below": a collapsed title stands for everything inside it. */
export function endOfBlock(all: readonly RegisterLine[], line: RegisterLine): RegisterLine {
  return line.collapsed ? (all[line.position + line.contained] ?? line) : line
}

// --- indent ----------------------------------------------------------------------------------------

/**
 * Why indenting (+1) or outdenting (-1) the rows at `changed` (positions) would be refused, or null.
 * The service's rule (edit.ts, IndentRows): no row below 0 and none more than one level deeper than
 * the row above it.
 */
export function indentProblem(indents: readonly number[], changed: ReadonlySet<number>, delta: 1 | -1): string | null {
  let prev = -1
  for (let i = 0; i < indents.length; i++) {
    const value = indents[i]! + (changed.has(i) ? delta : 0)
    if (changed.has(i)) {
      if (value < 0) return 'A row cannot go further left than the edge of the register.'
      if (value > prev + 1) return 'A row cannot be more than one level deeper than the row above it.'
    }
    prev = value
  }
  return null
}

export function indentProblemOfLines(all: readonly RegisterLine[], rows: readonly RegisterLine[], delta: 1 | -1): string | null {
  return indentProblem(
    all.map((l) => l.indent),
    new Set(rows.map((l) => l.position)),
    delta,
  )
}

/** The indent each row gets: what an indent of `rows` (with the rows nested under them) gives. */
export type IndentTargets = ReadonlyArray<readonly [Locator, number]>

/**
 * The indents an Indent (+1) or Outdent (-1) of `rows` gives, from the lines shown now; null when the
 * service would refuse it. Applied with `applyIndentTargets`, which sets them: the same result on data
 * that already holds the indent (a snapshot can arrive before the answer), unlike adding `delta` again.
 */
export function indentTargets(all: readonly RegisterLine[], rows: readonly RegisterLine[], delta: 1 | -1): IndentTargets | null {
  if (rows.length === 0 || indentProblemOfLines(all, rows, delta) !== null) return null
  return rows.map((l) => [locatorOf(l.row), l.indent + delta] as const)
}

export function applyIndentTargets(rows: RegisterRow[], targets: IndentTargets): void {
  for (const [loc, indent] of targets) {
    const at = locate(rows, loc)
    if (at >= 0) rows[at]!.indent = indent
  }
}

/** Optimistic indent: nothing changes when the service would refuse it. Returns whether it was applied. */
export function applyIndent(rows: RegisterRow[], locs: readonly Locator[], delta: 1 | -1): boolean {
  const changed = new Set(locs.map((l) => locate(rows, l)).filter((p) => p >= 0))
  if (changed.size === 0 || indentProblem(rows.map((r) => r.indent), changed, delta) !== null) return false
  for (const p of changed) rows[p]!.indent += delta
  return true
}

// --- move ------------------------------------------------------------------------------------------

/**
 * The positions in their new order after moving `moved` (positions) to directly below `afterPos`
 * (null: the top). `afterPos` must not be one of the moved rows.
 */
export function reordered(count: number, moved: ReadonlySet<number>, afterPos: number | null): number[] {
  const rest: number[] = []
  for (let i = 0; i < count; i++) if (!moved.has(i)) rest.push(i)
  const movedList = [...moved].sort((a, b) => a - b)
  const at = afterPos === null ? 0 : rest.indexOf(afterPos) + 1
  return [...rest.slice(0, at), ...movedList, ...rest.slice(at)]
}

const isIdentity = (order: readonly number[]): boolean => order.every((p, i) => p === i)

/**
 * After a move the service keeps the indents and then reduces every row from the first moved row
 * on where needed, so that none is more than one level deeper than the row above it.
 */
export function normaliseIndents(rows: RegisterRow[], from: number): void {
  for (let i = Math.max(0, from); i < rows.length; i++) {
    const limit = i === 0 ? 0 : rows[i - 1]!.indent + 1
    if (rows[i]!.indent > limit) rows[i]!.indent = limit
  }
}

/** Optimistic move; `after` null is the top. Returns the new order of the old positions, or null when nothing moved. */
export function applyMove(rows: RegisterRow[], locs: readonly Locator[], after: Locator | null): number[] | null {
  const moved = new Set(locs.map((l) => locate(rows, l)).filter((p) => p >= 0))
  const afterPos = after === null ? null : locate(rows, after)
  if (moved.size === 0 || (after !== null && afterPos! < 0) || (afterPos !== null && moved.has(afterPos))) return null
  const order = reordered(rows.length, moved, afterPos)
  if (isIdentity(order)) return null
  const next = order.map((p) => rows[p]!)
  rows.splice(0, rows.length, ...next)
  normaliseIndents(rows, order.findIndex((p) => moved.has(p)))
  return order
}

export interface MovePlan {
  /** The row they go directly below; null for the top. */
  after: RegisterLine | null
  /** The new order, as the old positions. */
  order: number[]
}

function planMoveBelow(all: readonly RegisterLine[], set: readonly RegisterLine[], after: RegisterLine | null): MovePlan | null {
  const moved = new Set(set.map((l) => l.position))
  if (after !== null && moved.has(after.position)) return null
  const order = reordered(all.length, moved, after === null ? null : after.position)
  return isIdentity(order) ? null : { after, order }
}

/**
 * Alt+Up / Alt+Down and the arrow buttons: one step. The rows (with their nested rows) swap places
 * with the next row at their level, nested rows included, so a title goes over a whole title; a row
 * that meets a shallower row (the first or last row of its section) goes in or out of that section.
 * Null at the top or bottom of the register.
 */
export function planMoveBy(
  all: readonly RegisterLine[],
  visible: readonly RegisterLine[],
  set: readonly RegisterLine[],
  direction: 'up' | 'down',
): MovePlan | null {
  if (set.length === 0) return null
  const inSet = new Set(set.map((l) => l.position))
  const level = set[0]!.indent
  if (direction === 'down') {
    const last = set[set.length - 1]!.position
    const next = visible.find((l) => l.position > last && !inSet.has(l.position))
    if (!next) return null
    const inside = next.indent >= level ? nestedOf(all, next) : []
    return planMoveBelow(all, set, inside[inside.length - 1] ?? next)
  }
  const first = set[0]!.position
  const before = visible.filter((l) => l.position < first && !inSet.has(l.position))
  let at = before.length - 1
  if (at < 0) return null
  // a deeper row is the end of a block: go over the whole block, up to the row that opens it at this level
  while (at > 0 && before[at]!.indent > level) {
    const open = before[at]!.indent
    let k = at - 1
    while (k > 0 && before[k]!.indent >= open) k--
    if (before[k]!.indent >= open) break
    at = k
  }
  let q = before[at]!.position - 1
  while (q >= 0 && inSet.has(q)) q--
  return planMoveBelow(all, set, q >= 0 ? all[q]! : null)
}

/** What a row is, whatever its index: the ID of a requirement row, the kind and text of a title or note. */
export type RowIdentity = { kind: 'req'; id: string } | { kind: 'title' | 'note'; text: string }

export function identityOf(row: RegisterRow): RowIdentity {
  return row.kind === 'req' ? { kind: 'req', id: row.id ?? '' } : { kind: row.kind, text: row.text ?? '' }
}

const sameRow = (row: RegisterRow | undefined, who: RowIdentity): boolean =>
  row !== undefined && row.kind === who.kind && (who.kind === 'req' ? row.id === who.id : row.text === who.text)

/**
 * Whether `rows` show a move done: the `moved` rows, in this order, directly below `after` (null: at the
 * top). The witness of a move for the edit client, whose answer names no row when no line changed.
 */
export function showsMove(rows: readonly RegisterRow[], moved: readonly RowIdentity[], after: RowIdentity | null): boolean {
  if (moved.length === 0) return true
  const startsAt = (p: number): boolean => moved.every((who, k) => sameRow(rows[p + k], who))
  if (after === null) return startsAt(0)
  for (let p = 0; p < rows.length; p++) if (sameRow(rows[p], after) && startsAt(p + 1)) return true
  return false
}

export type DropPlan =
  | { kind: 'move'; plan: MovePlan }
  /** Dropped where it already is, or onto itself: nothing to do. */
  | { kind: 'none' }
  /** The first moved row would be more than one level deeper than the row above it. */
  | { kind: 'refused'; reason: string }

/**
 * A drop in the gap before `visible[gap]` (`visible.length` is the end). The rows keep their
 * indents, so a drop is refused when the first moved row would be more than one level deeper than
 * the row above it.
 */
export function planDrop(all: readonly RegisterLine[], visible: readonly RegisterLine[], set: readonly RegisterLine[], gap: number): DropPlan {
  if (set.length === 0) return { kind: 'none' }
  const above = gap <= 0 ? null : visible[Math.min(gap, visible.length) - 1]!
  const after = above === null ? null : endOfBlock(all, above)
  const plan = planMoveBelow(all, set, after)
  if (!plan) return { kind: 'none' }
  const limit = (after?.indent ?? -1) + 1
  if (set[0]!.indent > limit) return { kind: 'refused', reason: 'A row cannot be more than one level deeper than the row above it.' }
  return { kind: 'move', plan }
}

// --- delete ----------------------------------------------------------------------------------------

/** Optimistic delete of titles and notes: the rows nested under a deleted row move up one level. */
export function applyDelete(rows: RegisterRow[], locs: readonly Locator[]): void {
  const positions = locs.map((l) => locate(rows, l)).filter((p) => p >= 0)
  for (const p of [...new Set(positions)].sort((a, b) => b - a)) {
    const level = rows[p]!.indent
    for (let i = p + 1; i < rows.length && rows[i]!.indent > level; i++) rows[i]!.indent -= 1
    rows.splice(p, 1)
  }
}

// --- insert ----------------------------------------------------------------------------------------

/** Optimistic insert directly below `after` (null: the top). */
export function applyInsert(rows: RegisterRow[], after: Locator | null, row: RegisterRow): void {
  const found = after === null ? -1 : locate(rows, after)
  // an `after` that is not shown (it went away meanwhile) puts the row at the end
  const at = after === null ? 0 : found < 0 ? rows.length : found + 1
  rows.splice(at, 0, row)
}
