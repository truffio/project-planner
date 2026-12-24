// A snapshot with one imported industry standard (#363), for the tests of its view and dialogs.
import { example } from '@/app/testing'
import type { Register, Requirement, Snapshot } from '@/contract/snapshot'

const record = (id: string, statement: string): Requirement => ({
  id,
  kind: 'standard',
  level: null,
  requirement_type: null,
  statement,
  fields: {},
  file: 'requirements.yaml',
  line: 1,
  fingerprint: `fp-${id}`,
})

/** The renovation example with one imported standard: its title and two of its requirements. */
export function withStandard(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const tag = { standard: 'Provincial regulation' }
  const std: Register = {
    columns: [{ id: 'standard', name: 'Standard' }],
    rows: [
      { index: 0, kind: 'title', text: 'Provincial regulation', indent: 0, tags: {}, fingerprint: 't0', arranged: true },
      { index: 1, kind: 'req', id: 'STD-001', indent: 1, tags: tag, fingerprint: 'r1', arranged: true },
      { index: 2, kind: 'req', id: 'STD-002', indent: 1, tags: tag, fingerprint: 'r2', arranged: true },
    ],
    counts: { requirements: 2, assumptions: 0, titles: 1, notes: 0 },
  }
  snap.std_register = std
  snap.requirements.records.push(record('STD-001', 'Every coach holds a first-aid certificate.'), record('STD-002', 'A team has at most eighteen players.'))
  return snap
}
