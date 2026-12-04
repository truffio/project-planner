import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { buildTree, groupKeys, visibleRows } from './model'

const snap = example('renovation')
const rowsById = new Map(snap.rows.map((r) => [r.id, r]))
const tree = buildTree(snap.requirements, rowsById)

describe('buildTree', () => {
  it('builds needs -> requirements -> tasks', () => {
    expect(tree.roots.map((r) => r.id)).toEqual(['N-001', 'N-002', 'N-003'])
    const l0 = tree.roots[0]!.children[0]!
    expect(l0.id).toBe('L0-LIB-001')
    expect(l0.children.map((c) => `${c.kind}:${c.id}`)).toEqual(['req:L1-LIB-010', 'req:L1-LIB-011', 'task:T-SURVEY', 'task:T-DESIGN'])
    const l1 = l0.children[0]!
    expect(l1.children.map((c) => c.id)).toEqual(['T-CARPENTRY', 'T-FURNITURE'])
  })
  it('gives each occurrence its own key', () => {
    expect(tree.byId.get('T-REWIRE')!.map((n) => n.key)).toHaveLength(2)
    expect(new Set(tree.byId.get('T-REWIRE')!.map((n) => n.key)).size).toBe(2)
  })
  it('counts and lists tasks without requirement', () => {
    expect(tree.counts).toEqual({ needs: 3, requirements: 7, uncovered: 1, tasksWithout: 2 })
    expect(tree.tasksWithout.map((t) => t.id)).toEqual(['T-PERMIT-WAIT', 'T-STRIP'])
  })
  it('survives cycles and unknown ids', () => {
    const reqs = structuredClone(snap.requirements)
    reqs.records[1]!.children.push('N-001', 'NOPE')
    reqs.records[1]!.tasks.push('NOPE')
    expect(() => buildTree(reqs, rowsById)).not.toThrow()
    expect(buildTree(null, rowsById).roots).toEqual([])
  })
})

describe('visibleRows', () => {
  it('skips collapsed branches', () => {
    const all = visibleRows(tree, new Set(), false)
    const some = visibleRows(tree, new Set(['N-001']), false)
    expect(some.length).toBeLessThan(all.length)
    expect(some.find((r) => r.node.id === 'N-001')!.expanded).toBe(false)
    expect(some.some((r) => r.node.id === 'L0-LIB-001')).toBe(false)
    expect(visibleRows(tree, new Set(groupKeys(tree)), false).map((r) => r.node.id)).toEqual(['N-001', 'N-002', 'N-003'])
  })
  it('the coverage filter keeps uncovered records and their path only', () => {
    const rows = visibleRows(tree, new Set(), true)
    expect(rows.map((r) => r.node.id)).toEqual(['N-001', 'L0-LIB-001', 'L1-LIB-011'])
    expect(rows.filter((r) => !r.context).map((r) => r.node.id)).toEqual(['L1-LIB-011'])
  })
})
