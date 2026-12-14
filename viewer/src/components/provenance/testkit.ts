// Test helpers for the origin tests (never imported by the app): example snapshots with every origin kind
// and with the snapshot's `proposed` list the builder fills (M08), which the contract examples do not have.
import type { Provenance, ProposedValue, Snapshot } from '@/contract/snapshot'

export const OWNER: Provenance = { kind: 'owner', by: 'owner', on: '2026-12-12', note: 'said in the chat' }
export const SOURCE: Provenance = { kind: 'source', ref: 'brief.md §4', quote: 'the council answers within four weeks' }
export const PROPOSED: Provenance = { kind: 'proposed', by: 'assistant', on: '2026-12-12', note: '3 rooms × 40 h, from the floor plan' }
export const CONFIRMED: Provenance = { kind: 'confirmed', by: 'owner', on: '2026-12-13' }

/** Seven proposed values of four kinds (row, person, requirement, assumption) for the renovation example. */
export function proposedList(): ProposedValue[] {
  const v = (item: string, item_kind: ProposedValue['item_kind'], name: string, field: string, value: string): ProposedValue => ({
    item,
    item_kind,
    name,
    field,
    value,
    note: 'because',
    by: 'assistant',
    on: '2026-12-12',
  })
  return [
    v('T-DESIGN', 'row', 'Architectural design', 'effort', '80h'),
    v('T-REWIRE', 'row', 'Electrical rewiring', 'effort', '120h'),
    v('T-CARPENTRY', 'row', 'Carpentry and shelving', 'duration', '15d'),
    v('T-CATALOGUE', 'row', 'Catalogue system setup', 'after:T-FURNITURE', 'SS +2d'),
    v('P-CARP', 'person', 'Carol Carpenter', 'hourly_rate', '87.5'),
    v('ASM-001', 'requirement', 'ASM-001', 'item', 'The council does not ask for changes.'),
    v('L1-ELC-021', 'requirement', 'L1-ELC-021', 'item', 'All circuits are tested'),
  ]
}

/** The renovation example (or `base`) with the `proposed` list of the builder. */
export function withProposed(base: Snapshot, list: ProposedValue[] = proposedList()): Snapshot {
  const snap = structuredClone(base)
  snap.proposed = list
  return snap
}
