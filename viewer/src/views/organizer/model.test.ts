import { describe, expect, it } from 'vitest'
import type { Requirement } from '@/contract/snapshot'
import { OTHER, applyFilter, buildTree, moveTag, removeTag, sanitize, specRows, tagPalette, visibleRows, type GroupNode, type GroupTree } from './model'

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

  it('nests groups as a tree: RFT holds Commercial, Project, Technical and Other', () => {
    const recs = [...RECS, rec('GEN-001', ['RFT'])]
    const g: GroupTree = [{ tag: 'RFT', children: [{ tag: 'Commercial', children: [] }, { tag: 'Project', children: [] }, { tag: 'Technical', children: [{ tag: 'Safety', children: [] }] }] }]
    const tree = buildTree(recs, g)
    expect(labels(tree)).toEqual(['RFT(5)', `${OTHER}(1)`])
    const rft = tree[0] as GroupNode
    expect(labels(rft.children)).toEqual(['Commercial(1)', 'Project(2)', 'Technical(2)', `${OTHER}(1)`])
    expect(rft.uncovered).toBe(1)
    const project = rft.children[1] as GroupNode
    const pm2 = project.children.find((c) => c.kind === 'item' && c.record.id === 'PM-002')
    expect(pm2 && pm2.kind === 'item' && pm2.alsoIn).toEqual(['Technical'])
    const tech = rft.children[2] as GroupNode
    expect(labels(tech.children)).toEqual(['Safety(1)', `${OTHER}(1)`])
  })

  it('places a tag wherever it is nested, like a folder, and keeps empty groups', () => {
    const recs = [...RECS, rec('OPEN-001', ['RFT', 'Open point'])]
    const g: GroupTree = [{ tag: 'RFT', children: [{ tag: 'Commercial', children: [] }, { tag: 'Project', children: [{ tag: 'Open point', children: [] }] }, { tag: 'Technical', children: [] }] }]
    const rft = buildTree(recs, g)[0] as GroupNode
    expect(labels(rft.children)).toEqual(['Commercial(1)', 'Project(3)', 'Technical(2)'])
    const project = rft.children[1] as GroupNode
    expect(labels(project.children)).toEqual(['Open point(1)', `${OTHER}(2)`])
    expect(labels(buildTree(recs, [{ tag: 'Nothing', children: [] }]))).toEqual(['Nothing(0)', `${OTHER}(6)`])
  })

  it('filters by included and excluded tags', () => {
    expect(applyFilter(RECS, new Map([['Technical', 'include']])).map((r) => r.id)).toEqual(['PM-002', 'TECH-001'])
    expect(applyFilter(RECS, new Map([['RFT', 'exclude']])).map((r) => r.id)).toEqual(['DES-001'])
  })

  it('moves tags into the tree, with their sub-groups, at any depth', () => {
    let g = moveTag([], 'RFT', null)
    g = moveTag(g, 'Commercial', 'RFT')
    g = moveTag(g, 'Project', 'RFT')
    g = moveTag(g, 'Safety', 'Project')
    expect(specRows(g).map((r) => `${r.depth}:${r.tag}`)).toEqual(['0:RFT', '1:Commercial', '1:Project', '2:Safety'])
    g = moveTag(g, 'Project', 'Commercial')
    expect(specRows(g).map((r) => `${r.depth}:${r.tag}`)).toEqual(['0:RFT', '1:Commercial', '2:Project', '3:Safety'])
    expect(moveTag(g, 'RFT', 'Safety')).toBe(g)
    expect(specRows(removeTag(g, 'Commercial')).map((r) => r.tag)).toEqual(['RFT'])
    expect(sanitize([{ tag: 'A', children: [{ tag: 'A', children: [] }] }, 3, [['old']]])).toEqual([{ tag: 'A', children: [] }])
  })

  it('hides the children of collapsed groups', () => {
    const tree = buildTree(RECS, [{ tag: 'RFT', children: [] }])
    expect(visibleRows(tree, new Set(['/RFT'])).length).toBe(3)
    expect(visibleRows(tree, new Set()).length).toBe(7)
  })
})
