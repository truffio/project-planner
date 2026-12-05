import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { buildLines, collapsibleKeys, countLines, rangeKeys, summaryText } from './model'
import { createRegisterSelection } from './selection'

const snap = () => example('renovation')

describe('buildLines', () => {
  it('has one line per row with record, kind and indent', () => {
    const s = snap()
    const lines = buildLines(s.register, s.requirements, new Set())
    expect(lines.all).toHaveLength(13)
    expect(lines.visible).toHaveLength(13)
    expect(lines.all.map((l) => l.kind)).toEqual([
      'title', 'requirement', 'requirement', 'requirement', 'note', 'title', 'requirement', 'requirement', 'requirement', 'assumption', 'title', 'requirement', 'requirement',
    ])
    expect(lines.byKey.get('ASM-001')!.record!.kind).toBe('assumption')
    expect(lines.byKey.get('r4')!.row.text).toContain('Confirm')
  })

  it('counts the rows inside a title and hides them when it is collapsed', () => {
    const s = snap()
    const open = buildLines(s.register, s.requirements, new Set())
    const first = open.all[0]!
    expect([first.collapsible, first.contained, first.collapsed]).toEqual([true, 4, false])
    const closed = buildLines(s.register, s.requirements, new Set([first.collapseKey!]))
    expect(closed.all[0]!.collapsed).toBe(true)
    expect(closed.visible.map((l) => l.key)).toEqual(['r0', 'r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001', 'r10', 'L1-CAT-030', 'L1-LIB-012'])
  })

  it('a title without rows below it cannot be collapsed; titles with the same text have their own keys', () => {
    const s = snap()
    s.register.rows = [
      { index: 0, kind: 'title', text: 'A', indent: 0, tags: {}, fingerprint: 'a', arranged: true },
      { index: 1, kind: 'title', text: 'A', indent: 0, tags: {}, fingerprint: 'b', arranged: true },
      { index: 2, kind: 'note', text: 'n', indent: 1, tags: {}, fingerprint: 'c', arranged: true },
    ]
    const lines = buildLines(s.register, s.requirements, new Set(['A#2']))
    expect(lines.all.map((l) => [l.collapsible, l.collapsed])).toEqual([[false, false], [true, true], [false, false]])
    expect(lines.visible.map((l) => l.key)).toEqual(['r0', 'r1'])
    expect(collapsibleKeys(lines)).toEqual(['A#2'])
  })

  it('counts requirements, assumptions, titles and notes', () => {
    const s = snap()
    const counts = countLines(buildLines(s.register, s.requirements, new Set()))
    expect(counts).toEqual(s.register.counts)
    expect(summaryText(counts)).toBe('8 requirements · 1 assumption · 3 titles · 1 note')
  })

  it('range keys run between two rows in either order', () => {
    const s = snap()
    const { visible } = buildLines(s.register, s.requirements, new Set())
    expect(rangeKeys(visible, 'L0-LIB-001', 'L1-LIB-011')).toEqual(['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011'])
    expect(rangeKeys(visible, 'L1-LIB-011', 'L0-LIB-001')).toEqual(['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011'])
    expect(rangeKeys(visible, 'gone', 'L0-LIB-001')).toEqual(['L0-LIB-001'])
  })
})

describe('register selection', () => {
  it('selects, toggles, extends, clears and reconciles', () => {
    const s = snap()
    const { visible } = buildLines(s.register, s.requirements, new Set())
    const sel = createRegisterSelection()
    sel.select('L0-LIB-001')
    expect(sel.single.value).toBe('L0-LIB-001')
    sel.toggle('L1-LIB-011')
    expect(sel.count.value).toBe(2)
    expect(sel.single.value).toBeNull()
    expect(sel.ordered(visible).map((l) => l.key)).toEqual(['L0-LIB-001', 'L1-LIB-011'])
    sel.select('L0-LIB-001')
    sel.extend('L1-LIB-011', visible)
    expect([...sel.selected.value]).toEqual(['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011'])
    sel.reconcile((k) => k !== 'L1-LIB-010')
    expect([...sel.selected.value]).toEqual(['L0-LIB-001', 'L1-LIB-011'])
    sel.clear()
    expect(sel.count.value).toBe(0)
  })
})
