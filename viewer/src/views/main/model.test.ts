import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { buildModel, flattenRows, planModel } from './model'
import { scaledSnapshot } from './testing'

const ids = (snap: ReturnType<typeof example>, collapsed: string[]): string[] => {
  const m = buildModel(snap)
  const v = flattenRows(m.rows, m.hasChildren, new Set(collapsed))
  return [...v.order].map((i) => m.rows[i]!.id)
}

describe('row flattening', () => {
  const reno = example('renovation')

  it('shows every row when nothing is collapsed', () => {
    expect(ids(reno, [])).toEqual(reno.rows.map((r) => r.id))
  })

  it('hides the descendants of a collapsed group, and only them', () => {
    const shown = ids(reno, ['G-BUILD'])
    expect(shown).toContain('G-BUILD')
    expect(shown).not.toContain('T-STRIP')
    expect(shown).not.toContain('T-REWIRE')
    expect(shown).not.toContain('T-CARPENTRY')
    expect(shown).toContain('G-FITOUT') // the next sibling is back
    expect(shown).toContain('T-FURNITURE')
    expect(shown).toHaveLength(reno.rows.length - 3)
  })

  it('a collapsed root leaves one row; a collapsed group inside a collapsed one changes nothing more', () => {
    expect(ids(reno, ['G-ALL'])).toEqual(['G-ALL'])
    expect(ids(reno, ['G-ALL', 'G-DESIGN'])).toEqual(['G-ALL'])
    expect(ids(reno, ['G-DESIGN', 'G-BUILD'])).toEqual(['G-ALL', 'G-DESIGN', 'G-BUILD', 'G-FITOUT', 'T-FURNITURE', 'T-CATALOGUE', 'M-REOPEN'])
  })

  it('collapsing a leaf does nothing', () => {
    expect(ids(reno, ['T-SURVEY'])).toEqual(reno.rows.map((r) => r.id))
  })

  it('gives each model row its visible position, -1 when hidden', () => {
    const m = buildModel(reno)
    const v = flattenRows(m.rows, m.hasChildren, new Set(['G-DESIGN']))
    expect(v.positionOf[m.indexById.get('G-DESIGN')!]).toBe(1)
    expect(v.positionOf[m.indexById.get('T-SURVEY')!]).toBe(-1)
    expect(v.positionOf[m.indexById.get('G-BUILD')!]).toBe(2)
    for (let p = 0; p < v.count; p++) expect(v.positionOf[v.order[p]!]).toBe(p)
  })
})

describe('plan model', () => {
  it('knows which rows have children', () => {
    const m = buildModel(example('renovation'))
    const groups = m.rows.filter((_, i) => m.hasChildren[i]).map((r) => r.id)
    expect(groups).toEqual(['G-ALL', 'G-DESIGN', 'G-BUILD', 'G-FITOUT'])
  })

  it('describes sprint series and tracks, and groups the sprint bars by track row', () => {
    const m = buildModel(example('sprints'))
    expect(m.nameSuffix.get('S-DEV')).toBe(' · 2 wk · 2 tracks')
    expect(m.nameSuffix.get('TR-A')).toBe(' (3 people)')
    expect(m.sprintCount.get('TR-A')).toBe(7)
    expect(m.barsByRow.get('TR-A')!.map((b) => b.label)).toEqual(['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'])
    expect(m.barsByRow.get('TR-B')).toHaveLength(4)
  })

  it('is built once per snapshot', () => {
    const snap = example('renovation')
    expect(planModel(snap)).toBe(planModel(snap))
  })
})

describe('10,000 rows (D41: respond within 0.5 s)', () => {
  const snap = scaledSnapshot()
  it('builds the model, flattens and collapses well within budget', () => {
    expect(snap.rows.length).toBeGreaterThanOrEqual(10_000)
    let t = performance.now()
    const m = buildModel(snap)
    const build = performance.now() - t
    t = performance.now()
    const all = flattenRows(m.rows, m.hasChildren, new Set())
    const flatten = performance.now() - t
    const groups = m.rows.filter((_, i) => m.hasChildren[i] && m.rows[i]!.depth === 2).map((r) => r.id)
    t = performance.now()
    const some = flattenRows(m.rows, m.hasChildren, new Set(groups.slice(0, 500)))
    const collapse = performance.now() - t
    expect(all.count).toBe(snap.rows.length)
    expect(some.count).toBeLessThan(all.count)
    // eslint-disable-next-line no-console
    console.info(`10k model: build ${build.toFixed(1)} ms, flatten ${flatten.toFixed(2)} ms, collapse 500 groups ${collapse.toFixed(2)} ms`)
    expect(build).toBeLessThan(500)
    expect(flatten + collapse).toBeLessThan(100)
  })
})
