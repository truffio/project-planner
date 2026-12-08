import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import type { RegisterRow } from '@/contract/snapshot'
import { buildLines } from '../model'
import * as plan from './plan'

// renovation: 0 r0 title (0) · 1 L0-LIB-001 (1) · 2 L1-LIB-010 (2) · 3 L1-LIB-011 (2) · 4 r4 note (2)
//             5 r5 title (0) · 6 L0-ELC-001 (1) · 7 L1-ELC-020 (2) · 8 L1-ELC-021 (2) · 9 ASM-001 (2)
//             10 r10 title (0) · 11 L1-CAT-030 (1) · 12 L1-LIB-012 (0, not in the file)
const make = (collapsed: string[] = []) => {
  const s = example('renovation')
  return { s, lines: buildLines(s.register, s.requirements, new Set(collapsed)) }
}
const keys = (ls: readonly { key: string }[]) => ls.map((l) => l.key)

describe('which rows a command is about', () => {
  it('adds the rows nested under a selected row, once each, in display order', () => {
    const { lines } = make()
    const sel = [lines.byKey.get('r5')!, lines.byKey.get('L1-ELC-020')!, lines.byKey.get('L1-LIB-010')!]
    expect(keys(plan.withNested(lines.all, sel))).toEqual(['L1-LIB-010', 'r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001'])
  })

  it('a row without deeper rows below it has none nested', () => {
    const { lines } = make()
    expect(plan.nestedOf(lines.all, lines.byKey.get('L1-LIB-011')!)).toEqual([])
    expect(keys(plan.nestedOf(lines.all, lines.byKey.get('L0-LIB-001')!))).toEqual(['L1-LIB-010', 'L1-LIB-011', 'r4'])
  })

  it('addresses a row by index and fingerprint, an unarranged requirement by ID', () => {
    const { lines } = make()
    expect(plan.rowRefOf(lines.byKey.get('r5')!.row)).toEqual({ index: 5, fingerprint: '29ac24a5581e' })
    expect(plan.rowRefOf(lines.byKey.get('L1-LIB-012')!.row)).toEqual({ id: 'L1-LIB-012' })
  })
})

describe('indent rules', () => {
  const at = (...p: number[]) => new Set(p)

  it('allows one level deeper than the row above, and not more', () => {
    expect(plan.indentProblem([0, 1, 1], at(2), 1)).toBeNull()
    expect(plan.indentProblem([0, 1, 2], at(1), 1)).toMatch(/one level deeper/)
    expect(plan.indentProblem([0, 0], at(0), 1)).toMatch(/one level deeper/)
  })

  it('does not go below the left edge', () => {
    expect(plan.indentProblem([0, 1], at(0), -1)).toMatch(/edge/)
    expect(plan.indentProblem([0, 1, 2], at(1, 2), -1)).toBeNull()
  })

  it('judges the rows together: a block may go deeper under a row it follows', () => {
    expect(plan.indentProblem([0, 0, 1], at(1, 2), 1)).toBeNull()
    expect(plan.indentProblem([0, 1, 2], at(1, 2), 1)).toMatch(/one level deeper/)
  })

  it('the optimistic indent changes nothing when the service would refuse it', () => {
    const { s } = make()
    const rows = structuredClone(s.register.rows)
    expect(plan.applyIndent(rows, [plan.locatorOf(rows[0]!)], 1)).toBe(false) // the first row
    expect(rows[0]!.indent).toBe(0)
    expect(plan.applyIndent(rows, [plan.locatorOf(rows[1]!)], 1)).toBe(false) // 2 under a 0
    expect(plan.applyIndent(rows, [plan.locatorOf(rows[3]!)], 1)).toBe(true) // 3 under a 2
    expect(rows[3]!.indent).toBe(3)
    expect(plan.applyIndent(rows, [plan.locatorOf(rows[0]!)], -1)).toBe(false) // left of the edge
  })
})

describe('moving by one step (Alt+Up, Alt+Down, the arrows)', () => {
  it('moves a row below the next visible row', () => {
    const { lines } = make()
    const mp = plan.planMoveBy(lines.all, lines.visible, [lines.byKey.get('L1-LIB-010')!], 'down')!
    expect(mp.after!.key).toBe('L1-LIB-011')
    expect(mp.order.slice(0, 5)).toEqual([0, 1, 3, 2, 4])
  })

  it('moves a title with its nested rows together', () => {
    const { lines } = make()
    const block = plan.withNested(lines.all, [lines.byKey.get('r0')!])
    expect(keys(block)).toEqual(['r0', 'L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011', 'r4'])
    const mp = plan.planMoveBy(lines.all, lines.visible, block, 'down')!
    expect(mp.after!.key).toBe('ASM-001') // over the whole next title, not into it
    expect(mp.order).toEqual([5, 6, 7, 8, 9, 0, 1, 2, 3, 4, 10, 11, 12])
  })

  it('goes above the visible row before, and stops at the top and at the bottom', () => {
    const { lines } = make()
    const up = plan.planMoveBy(lines.all, lines.visible, [lines.byKey.get('r5')!, ...plan.nestedOf(lines.all, lines.byKey.get('r5')!)], 'up')!
    expect(up.after).toBeNull() // over the whole title above it, to the top
    expect(up.order).toEqual([5, 6, 7, 8, 9, 0, 1, 2, 3, 4, 10, 11, 12])
    // a row at the end of a section goes into the next section, below its title, and a first row goes out above its title
    const into = plan.planMoveBy(lines.all, lines.visible, [lines.byKey.get('r4')!], 'down')!
    expect(into.after!.key).toBe('r5')
    const out = plan.planMoveBy(lines.all, lines.visible, [lines.byKey.get('L0-ELC-001')!, ...plan.nestedOf(lines.all, lines.byKey.get('L0-ELC-001')!)], 'up')!
    expect(out.after!.key).toBe('r4')
    expect(plan.planMoveBy(lines.all, lines.visible, [lines.all[0]!], 'up')).toBeNull()
    expect(plan.planMoveBy(lines.all, lines.visible, [lines.all[12]!], 'down')).toBeNull()
  })

  it('passes over a collapsed title as one row', () => {
    const { lines } = make(['Power and data#1'])
    const mp = plan.planMoveBy(lines.all, lines.visible, plan.withNested(lines.all, [lines.byKey.get('r0')!]), 'down')!
    expect(mp.after!.key).toBe('ASM-001') // below everything inside the collapsed title
  })

  it('applies the move to the displayed rows and reduces the indents that become too deep', () => {
    const { s } = make()
    const rows = structuredClone(s.register.rows)
    const loc = (i: number) => plan.locatorOf(rows[i]!)
    // PRJ-style: move L1-LIB-010 (2) directly below title r5 (0): it keeps 2, then is reduced to 1
    const order = plan.applyMove(rows, [loc(2)], loc(5))
    expect(order).not.toBeNull()
    const ids = rows.map((r) => r.id ?? r.text)
    expect(ids.slice(0, 4)).toEqual(['Reading spaces', 'L0-LIB-001', 'L1-LIB-011', expect.any(String)])
    const moved = rows.find((r) => r.id === 'L1-LIB-010')!
    expect(moved.indent).toBe(1)
    expect(rows[rows.indexOf(moved) - 1]!.text).toBe('Power and data')
  })
})

describe('dropping', () => {
  it('a drop below a row moves the dragged rows with their nested rows', () => {
    const { lines } = make()
    const set = plan.withNested(lines.all, [lines.byKey.get('r5')!])
    const drop = plan.planDrop(lines.all, lines.visible, set, 12) // before the unarranged L1-LIB-012
    expect(drop.kind).toBe('move')
    if (drop.kind !== 'move') return
    expect(drop.plan.after!.key).toBe('L1-CAT-030')
    expect(keys(set)).toEqual(['r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001'])
    expect(drop.plan.order).toEqual([0, 1, 2, 3, 4, 10, 11, 5, 6, 7, 8, 9, 12])
  })

  it('refuses a drop that puts a row more than one level deeper than the row above', () => {
    const { lines } = make()
    // L1-LIB-010 has indent 2; below the title r10 (indent 0) it could only be 1
    const drop = plan.planDrop(lines.all, lines.visible, [lines.byKey.get('L1-LIB-010')!], 11)
    expect(drop).toEqual({ kind: 'refused', reason: expect.stringMatching(/one level deeper/) })
  })

  it('allows the same row one level deeper, and at the top', () => {
    const { lines } = make()
    expect(plan.planDrop(lines.all, lines.visible, [lines.byKey.get('L1-LIB-010')!], 5).kind).toBe('move') // below the note r4 (2): up to 3
    expect(plan.planDrop(lines.all, lines.visible, [lines.byKey.get('L1-LIB-010')!], 0).kind).toBe('refused') // top: only indent 0
    expect(plan.planDrop(lines.all, lines.visible, [lines.byKey.get('r5')!], 0).kind).toBe('move')
  })

  it('does nothing when the row is dropped where it is or onto itself', () => {
    const { lines } = make()
    const set = plan.withNested(lines.all, [lines.byKey.get('r5')!])
    expect(plan.planDrop(lines.all, lines.visible, set, 5).kind).toBe('none') // just above itself
    expect(plan.planDrop(lines.all, lines.visible, set, 7).kind).toBe('none') // inside itself
    expect(plan.planDrop(lines.all, lines.visible, set, 10).kind).toBe('none') // just below itself
  })

  it('a gap below a collapsed title is below everything inside it', () => {
    const { lines } = make(['Power and data#1'])
    const drop = plan.planDrop(lines.all, lines.visible, [lines.byKey.get('r0')!, ...plan.nestedOf(lines.all, lines.byKey.get('r0')!)], 6)
    expect(drop.kind).toBe('move')
    if (drop.kind === 'move') expect(drop.plan.after!.key).toBe('ASM-001')
  })
})

describe('delete and insert on the displayed rows', () => {
  it('deleting a title moves the rows nested under it up one level', () => {
    const { s } = make()
    const rows: RegisterRow[] = structuredClone(s.register.rows)
    plan.applyDelete(rows, [plan.locatorOf(rows[5]!)])
    expect(rows.find((r) => r.text === 'Power and data')).toBeUndefined()
    expect(rows.find((r) => r.id === 'L0-ELC-001')!.indent).toBe(0)
    expect(rows.find((r) => r.id === 'L1-ELC-020')!.indent).toBe(1)
    expect(rows).toHaveLength(12)
  })

  it('inserts directly below the named row, at the end when it is not shown', () => {
    const { s } = make()
    const rows: RegisterRow[] = structuredClone(s.register.rows)
    const row: RegisterRow = { index: -1, kind: 'note', text: 'n', indent: 1, tags: {}, fingerprint: null, arranged: true }
    plan.applyInsert(rows, { id: 'L1-LIB-010' }, row)
    expect(rows[3]).toBe(row)
    const last: RegisterRow = { ...row, index: -2 }
    plan.applyInsert(rows, { id: 'gone' }, last)
    expect(rows[rows.length - 1]).toBe(last)
    const top: RegisterRow = { ...row, index: -3 }
    plan.applyInsert(rows, null, top)
    expect(rows[0]).toBe(top)
  })
})

// The optimistic edits are applied again to every new snapshot until one shows them, and a snapshot can
// arrive before the answer with the edit already in it (TO #203 under load): applying one twice must
// give what applying it once gives.
describe('optimistic edits on a snapshot that already holds them', () => {
  const rowsOf = (): RegisterRow[] => structuredClone(example('renovation').register.rows)
  const shape = (rows: readonly RegisterRow[]) => rows.map((r) => [r.id ?? r.text, r.indent])

  it('an indent sets the indents it gives, so a second application changes nothing', () => {
    const { lines } = make()
    const set = plan.withNested(lines.all, [lines.byKey.get('L1-LIB-011')!, lines.byKey.get('r4')!])
    const targets = plan.indentTargets(lines.all, set, 1)!
    const once = rowsOf()
    plan.applyIndentTargets(once, targets)
    const twice = structuredClone(once)
    plan.applyIndentTargets(twice, targets)
    expect(shape(twice)).toEqual(shape(once))
    expect(once[3]!.indent).toBe(3)
    expect(once[4]!.indent).toBe(3)
    // what the service would refuse is not shown
    expect(plan.indentTargets(lines.all, [lines.byKey.get('L1-LIB-010')!], 1)).toBeNull()
  })

  it('finds a moved title by its fingerprint when its index changed; a move applied twice stays put', () => {
    const { lines } = make()
    const set = plan.withNested(lines.all, [lines.byKey.get('r0')!])
    const locs = set.map((l) => plan.locatorOf(l.row))
    const after = plan.locatorOf(lines.byKey.get('ASM-001')!.row)
    const once = rowsOf()
    plan.applyMove(once, locs, after)
    // a snapshot with the move in it: the file's indexes are new
    const snap: RegisterRow[] = once.map((r, i) => ({ ...r, index: r.arranged ? i : null }))
    expect(plan.locate(snap, locs[0]!)).toBe(5)
    const again = structuredClone(snap)
    plan.applyMove(again, locs, after)
    expect(shape(again)).toEqual(shape(snap))
  })

  it('finds a title or note by its fingerprint only when no other has it', () => {
    const rows = rowsOf()
    const fp = rows[4]!.fingerprint
    rows[4]!.index = 40 // the note moved
    expect(plan.locate(rows, { index: 4, fingerprint: fp })).toBe(4)
    rows[10] = { ...rows[10]!, fingerprint: fp }
    expect(plan.locate(rows, { index: 4, fingerprint: fp })).toBe(-1)
  })

  it('a move is shown by the order: the moved rows directly below the row they went under', () => {
    const rows = rowsOf()
    const moved = [plan.identityOf(rows[3]!)] // L1-LIB-011
    const under = plan.identityOf(rows[4]!) // the note
    expect(plan.showsMove(rows, moved, under)).toBe(false)
    const done = rowsOf()
    done.splice(4, 0, ...done.splice(3, 1))
    expect(plan.showsMove(done, moved, under)).toBe(true)
    expect(plan.showsMove(rows, [plan.identityOf(rows[0]!)], null)).toBe(true)
  })
})
