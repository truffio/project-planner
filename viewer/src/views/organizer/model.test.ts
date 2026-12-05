import { describe, expect, it } from 'vitest'
import type { Requirement } from '@/contract/snapshot'
import { OTHER, applyFilter, buildTree, normalise, placeTag, removeTag, tagPalette, visibleRows, type GroupNode } from './model'

const rec = (id: string, tags: string[], uncovered = false): Requirement => ({
  id,
  level: 'L0',
  type: 'Requirement',
  statement: `Statement of ${id}`,
  parents: [],
  children: [],
  source: null,
  status: 'Draft',
  tags,
  file: 'requirements/L0.md',
  tasks: uncovered ? [] : ['T-1'],
  uncovered,
})

const RECS = [
  rec('COM-001', ['RFT', 'Commercial'], true),
  rec('PM-001', ['RFT', 'Project']),
  rec('PM-002', ['RFT', 'Project', 'Technical']),
  rec('TECH-001', ['RFT', 'Technical', 'Safety']),
  rec('DES-001', ['Design']),
]
const labels = (nodes: ReturnType<typeof buildTree>) => nodes.map((n) => (n.kind === 'group' ? `${n.label}(${n.count})` : n.record.id))

describe('organizer model', () => {
  it('lists tags in first-seen order with counts', () => {
    expect(tagPalette(RECS).map((t) => `${t.tag}:${t.count}`)).toEqual([
      'RFT:4', 'Commercial:1', 'Project:2', 'Technical:2', 'Safety:1', 'Design:1',
    ])
  })

  it('without grouping is a flat list', () => {
    expect(labels(buildTree(RECS, []))).toEqual(['COM-001', 'PM-001', 'PM-002', 'TECH-001', 'DES-001'])
  })

  it('groups by levels in the given order, with Other for the rest', () => {
    const tree = buildTree(RECS, [['RFT'], ['Commercial', 'Project', 'Technical']])
    expect(labels(tree)).toEqual(['RFT(4)', `${OTHER}(1)`])
    const rft = tree[0] as GroupNode
    expect(labels(rft.children)).toEqual(['Commercial(1)', 'Project(2)', 'Technical(2)'])
    expect(rft.uncovered).toBe(1)
    const tech = rft.children[2] as GroupNode
    const pm2 = tech.children.find((c) => c.kind === 'item' && c.record.id === 'PM-002')
    expect(pm2 && pm2.kind === 'item' && pm2.alsoIn).toEqual(['Project'])
  })

  it('filters by included and excluded tags', () => {
    expect(applyFilter(RECS, new Map([['Technical', 'include']])).map((r) => r.id)).toEqual(['PM-002', 'TECH-001'])
    expect(applyFilter(RECS, new Map([['RFT', 'exclude']])).map((r) => r.id)).toEqual(['DES-001'])
  })

  it('places, moves and removes tags in the grouping', () => {
    let g = placeTag([], 'RFT', 0)
    g = placeTag(g, 'Project', 1)
    g = placeTag(g, 'Commercial', 1, 0)
    expect(g).toEqual([['RFT'], ['Commercial', 'Project']])
    expect(placeTag(g, 'Project', 0)).toEqual([['RFT', 'Project'], ['Commercial']])
    expect(removeTag(g, 'RFT')).toEqual([['Commercial', 'Project']])
    expect(normalise([[], ['A'], ['A', 'B']])).toEqual([['A'], ['B']])
  })

  it('hides the children of collapsed groups', () => {
    const tree = buildTree(RECS, [['RFT']])
    expect(visibleRows(tree, new Set(['/RFT'])).length).toBe(3)
    expect(visibleRows(tree, new Set()).length).toBe(7)
  })
})
