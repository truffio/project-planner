import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { CONFIRMED, OWNER, PROPOSED, SOURCE } from '@/components/provenance/testkit'
import type { Snapshot } from '@/contract/snapshot'
import SprintBoard from './SprintBoard.vue'

let wrapper: { unmount(): void } | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  document.body.innerHTML = ''
})

/** Backlog items of the example: one estimate of each origin kind (an unplaced leaf and a placed card each). */
function plan(): { snap: Snapshot; unplaced: string[]; placed: string[]; bare: string } {
  const snap = structuredClone(example('sprints'))
  const leaves = snap.sprints.backlog.filter((i) => i.estimate !== null)
  const unplaced = leaves.filter((i) => i.placement !== 'explicit')
  const placed = leaves.filter((i) => i.placement === 'explicit')
  const kinds = [OWNER, SOURCE, PROPOSED, CONFIRMED]
  kinds.forEach((p, k) => {
    unplaced[k]!.provenance = p
    placed[k]!.provenance = p
  })
  delete unplaced[4]!.provenance
  return { snap, unplaced: unplaced.map((i) => i.id), placed: placed.map((i) => i.id), bare: unplaced[4]!.id }
}

async function board(snapshot: Snapshot) {
  const t = await startedContext(snapshot)
  wrapper = mountWithContext(SprintBoard, t.ctx, { viewId: 'sprint-board' })
  await flushPromises()
  return { ...t, wrapper: wrapper as ReturnType<typeof mountWithContext> }
}

const KINDS = ['owner', 'source', 'proposed', 'confirmed']

describe('sprint board: origin of an estimate', () => {
  it('marks the estimate of a backlog item with the origin kind, and none without provenance', async () => {
    const { snap, unplaced, bare } = plan()
    const { wrapper: w } = await board(snap)
    unplaced.slice(0, 4).forEach((id, k) => {
      expect(w.get(`[data-testid="backlog-item-${id}"] [data-testid="estimate-days"]`).attributes('data-origin')).toBe(KINDS[k])
    })
    expect(w.get(`[data-testid="backlog-item-${bare}"] [data-testid="estimate-days"]`).attributes('data-origin')).toBeUndefined()
  })

  it('marks the estimate on a sprint card', async () => {
    const { snap, placed } = plan()
    const { wrapper: w } = await board(snap)
    placed.slice(0, 4).forEach((id, k) => {
      const days = w.get(`[data-testid^="card-"][data-testid$="-${id}"] [data-testid="estimate-days"]`)
      expect(days.attributes('data-origin')).toBe(KINDS[k])
    })
  })

  it('does not mark the total of a parent item, which is a sum and not a value', async () => {
    const { snap } = plan()
    const parent = snap.sprints.backlog.find((i) => i.estimate === null && i.kind === 'feature')
    if (parent) parent.provenance = PROPOSED
    const { wrapper: w } = await board(snap)
    expect(w.findAll('[data-testid="epic-days"][data-origin]')).toHaveLength(0)
  })

  it('marks the sprint length with the origin of the series', async () => {
    const snap = structuredClone(example('sprints'))
    const series = snap.sprints.series[0]!
    snap.rows.find((r) => r.id === series.id)!.provenance = { sprint_length: PROPOSED }
    const { wrapper: w } = await board(snap)
    expect(w.get('[data-testid="summary-length"]').attributes('data-origin')).toBe('proposed')
  })
})
