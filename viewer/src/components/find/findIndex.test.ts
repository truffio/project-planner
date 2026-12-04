import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { scaledSnapshot } from '@/views/main/testing'
import { buildFindIndex, findIndex } from './findIndex'

const reno = example('renovation')

describe('find matching', () => {
  const idx = buildFindIndex(reno.rows)
  const names = (q: string) => idx.search(q).matches.map((m) => m.row.id)

  it('matches part of a name, any case', () => {
    expect(names('rewir')).toEqual(['T-REWIRE'])
    expect(names('REWIRING')).toEqual(['T-REWIRE'])
  })

  it('matches an ID, the exact ID first', () => {
    expect(names('T-REWIRE')).toEqual(['T-REWIRE'])
    expect(names('t-')[0]).toMatch(/^T-/)
    expect(names('m-reopen')).toEqual(['M-REOPEN'])
  })

  it('ranks name prefixes and word starts before matches inside words', () => {
    // "c": Construction / Carpentry / Catalogue (name prefix) before e.g. "Architectural" (inside a word)
    const ids = names('ca')
    expect(ids.indexOf('T-CARPENTRY')).toBeLessThan(ids.indexOf('T-STRIP') === -1 ? Infinity : ids.indexOf('T-STRIP'))
    expect(ids[0]).toBe('T-CARPENTRY')
    // name prefix (Permit approval wait), then word starts in WBS order (Design and permits, Building permit ...)
    expect(names('permit')).toEqual(['T-PERMIT-WAIT', 'G-DESIGN', 'M-PERMIT-SUB'])
  })

  it('finds nothing for no match or an empty query', () => {
    expect(idx.search('zzz')).toEqual({ matches: [], total: 0 })
    expect(idx.search('   ')).toEqual({ matches: [], total: 0 })
  })

  it('limits the list but counts every match', () => {
    const r = idx.search('e', 3)
    expect(r.matches).toHaveLength(3)
    expect(r.total).toBeGreaterThan(3)
  })

  it('is built once per rows array', () => {
    expect(findIndex(reno.rows)).toBe(findIndex(reno.rows))
  })
})

describe('find on 10,000 rows (D41: within 0.5 s per keystroke)', () => {
  it('answers each keystroke of a typed name well within budget', () => {
    const rows = scaledSnapshot().rows
    let t = performance.now()
    const idx = buildFindIndex(rows)
    const build = performance.now() - t
    const typed = 'Task 5.7.3'
    let worst = 0
    let last = 0
    for (let i = 1; i <= typed.length; i++) {
      t = performance.now()
      last = idx.search(typed.slice(0, i)).total
      worst = Math.max(worst, performance.now() - t)
    }
    // eslint-disable-next-line no-console
    console.info(`10k find: index ${build.toFixed(1)} ms, worst keystroke ${worst.toFixed(2)} ms`)
    expect(last).toBe(11) // one per copy of the programme
    expect(build + worst).toBeLessThan(500)
    expect(worst).toBeLessThan(100)
  })
})
