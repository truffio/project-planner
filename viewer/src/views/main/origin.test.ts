import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { CONFIRMED, OWNER, PROPOSED, SOURCE } from '@/components/provenance/testkit'
import type { Snapshot } from '@/contract/snapshot'
import { COLUMN_BY_ID } from './columns'
import { buildModel } from './model'
import MainView from './MainView.vue'
import { stubLayout } from './testing'

let restore: () => void
const mounted: VueWrapper[] = []
beforeEach(() => {
  restore = stubLayout({ width: 1200, height: 600, hbar: 800 })
})
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
  restore()
})

/** The renovation with one value of each origin kind on a task of its own. */
function plan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const row = (id: string) => snap.rows.find((r) => r.id === id)!
  row('T-SURVEY').inputs!.sizing!.provenance = OWNER // 5 d, duration
  row('T-PERMIT-WAIT').inputs!.sizing!.provenance = SOURCE // 20 d, duration
  row('T-DESIGN').inputs!.sizing!.provenance = PROPOSED // 80 h effort
  row('T-FURNITURE').inputs!.sizing!.provenance = CONFIRMED // 4 d
  row('T-DESIGN').provenance = { name: PROPOSED }
  row('T-SURVEY').provenance = { name: OWNER }
  row('T-REWIRE').provenance = { item: PROPOSED }
  return snap
}

async function view() {
  const t = await startedContext(plan())
  t.ctx.prefs.set('columns', ['wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'people'])
  const wrapper = mountWithContext(MainView, t.ctx, { viewId: 'wbs-only' })
  mounted.push(wrapper)
  await flushPromises()
  await nextTick()
  const cell = (row: string, column: string) => wrapper.get(`[data-testid="wbs-row"][data-row-id="${row}"] [data-column="${column}"]`)
  return { ...t, wrapper, cell }
}

describe('value cells of the WBS: origin per kind', () => {
  it('marks the sizing and its Source word with the origin of the value', async () => {
    const { cell } = await view()
    const expected: Array<[string, string, string]> = [
      ['T-SURVEY', 'owner', 'yours'],
      ['T-PERMIT-WAIT', 'source', 'from brief'],
      ['T-DESIGN', 'proposed', 'proposed'],
      ['T-FURNITURE', 'confirmed', 'confirmed'],
    ]
    for (const [row, kind, word] of expected) {
      expect(cell(row, 'sizing').attributes('data-origin')).toBe(kind)
      expect(cell(row, 'source').attributes('data-origin')).toBe(kind)
      expect(cell(row, 'source').text()).toBe(word)
    }
  })

  it('says the origin in a tooltip, not in colour alone', async () => {
    const { cell } = await view()
    expect(cell('T-DESIGN', 'sizing').attributes('title')).toBe(
      'Proposed by the assistant · 12 Dec 2026 — not from the brief · 3 rooms × 40 h, from the floor plan',
    )
    expect(cell('T-SURVEY', 'sizing').attributes('title')).toBe('Yours · 12 Dec 2026 · said in the chat')
  })

  it('marks the duration column for a duration and the effort column for an effort', async () => {
    const { cell } = await view()
    expect(cell('T-SURVEY', 'duration').attributes('data-origin')).toBe('owner')
    expect(cell('T-SURVEY', 'effort').attributes('data-origin')).toBeUndefined()
    expect(cell('T-DESIGN', 'effort').attributes('data-origin')).toBe('proposed')
    expect(cell('T-DESIGN', 'duration').attributes('data-origin')).toBeUndefined()
  })

  it('marks the name when the name (or the whole item) was proposed', async () => {
    const { cell } = await view()
    const name = (row: string) => cell(row, 'name').get('.text')
    expect(name('T-DESIGN').attributes('data-origin')).toBe('proposed')
    expect(name('T-REWIRE').attributes('data-origin')).toBe('proposed')
    expect(name('T-SURVEY').attributes('data-origin')).toBe('owner')
    expect(name('T-FURNITURE').attributes('data-origin')).toBeUndefined()
    // the name cell keeps its full-name tooltip
    expect(cell('T-DESIGN', 'name').attributes('title')).toBe('Architectural design')
  })

  it('has no mark on a value without provenance, and none on derived columns', async () => {
    const { cell } = await view()
    expect(cell('T-STRIP', 'sizing').attributes('data-origin')).toBeUndefined()
    expect(cell('T-STRIP', 'source').attributes('data-origin')).toBeUndefined()
    expect(cell('G-DESIGN', 'duration').attributes('data-origin')).toBeUndefined()
  })

  it('marks each person and need of the People cell with its own origin', async () => {
    const { cell, ctx } = await view()
    const row = ctx.snapshot.rowsById.value.get('T-CATALOGUE')!
    // T-CATALOGUE: a need and an assignment, both proposed in the example
    const segments = cell('T-CATALOGUE', 'people').findAll('[data-testid="wbs-segment"]')
    expect(segments.length).toBe((row.inputs?.assignments?.length ?? 0) + (row.inputs?.needs?.length ?? 0))
    expect(segments.map((s) => s.attributes('data-origin'))).toEqual(
      [...(row.inputs?.assignments ?? []), ...(row.inputs?.needs ?? [])].map((x) => x.provenance?.kind),
    )
    expect(cell('T-CATALOGUE', 'people').text()).toContain(', ')
  })
})

describe('column cells (model)', () => {
  it('carry the provenance, so a view can mark them', () => {
    const snap = plan()
    const model = buildModel(snap)
    const row = snap.rows.find((r) => r.id === 'T-DESIGN')!
    expect(COLUMN_BY_ID.get('sizing')!.cell(row, model).provenance).toBe(PROPOSED)
    expect(COLUMN_BY_ID.get('source')!.cell(row, model).provenance).toBe(PROPOSED)
    expect(COLUMN_BY_ID.get('effort')!.cell(row, model).provenance).toBe(PROPOSED)
    expect(COLUMN_BY_ID.get('start')!.cell(row, model).provenance).toBeUndefined()
  })
})
