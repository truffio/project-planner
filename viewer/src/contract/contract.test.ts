// Contract round trip on the TypeScript side. `examples.ts` holds the contract examples as typed
// values, so `npm run typecheck` fails if the generated types do not accept them; this test checks
// that those typed values are exactly the JSON files in contract/examples (what the service and the
// Python tests use), and that the edit examples cover every operation and answer.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { ChangeOp, EditOp, EditRequest, RowRef } from './edit'
import {
  assistant,
  changeAnswers,
  changedEvents,
  changeRequests,
  editAnswers,
  editRequests,
  renovation,
} from './examples'
import type { RegisterRow, Snapshot } from './snapshot'

function contractFile(name: string): unknown {
  // Tests run with the viewer folder as the working directory (npm test).
  return JSON.parse(readFileSync(resolve(process.cwd(), '../contract', name), 'utf8'))
}

const OPS: EditOp[] = [
  'add_row',
  'set_row_text',
  'delete_rows',
  'move_rows',
  'indent_rows',
  'add_requirement',
  'set_field',
  'delete_requirement',
  'change_kind',
  'set_tag',
  'add_column',
  'rename_column',
  'move_column',
  'remove_column',
]

// The plan changes of talking to the plan (M01, #323), in the order of the schema's ChangeOp.
const CHANGE_OPS: ChangeOp[] = [
  'add_item',
  'set_item',
  'move_item',
  'delete_item',
  'set_sizing',
  'clear_sizing',
  'add_dependency',
  'set_dependency',
  'remove_dependency',
  'set_assignment',
  'remove_assignment',
  'set_need',
  'remove_need',
  'add_series',
  'set_series',
  'remove_series',
  'add_track',
  'set_track',
  'remove_track',
  'add_backlog_item',
  'set_backlog_item',
  'move_backlog_item',
  'delete_backlog_item',
  'place_item',
  'unplace_item',
  'set_setting',
  'confirm_values',
  'batch',
]

describe('contract examples', () => {
  it('the typed renovation snapshot is the JSON example', () => {
    expect(renovation).toEqual(contractFile('examples/renovation.json'))
  })

  it('the typed edit requests and answers are the JSON examples', () => {
    expect(editRequests).toEqual(contractFile('examples/edit-requests.json'))
    expect(editAnswers).toEqual(contractFile('examples/edit-answers.json'))
  })

  it('every operation of the schema has an example and a TypeScript name', () => {
    const schema = contractFile('edit.schema.json') as { $defs: { EditOp: { enum: string[] } } }
    expect(schema.$defs.EditOp.enum).toEqual(OPS)
    expect(Object.keys(editRequests)).toEqual(OPS)
  })

  it('the typed examples of talking to the plan are the JSON examples', () => {
    expect(assistant).toEqual(contractFile('examples/assistant.json'))
    expect(changeRequests).toEqual(contractFile('examples/change-requests.json'))
    expect(changeAnswers).toEqual(contractFile('examples/change-answers.json'))
    expect(changedEvents).toEqual(contractFile('examples/changed-events.json'))
  })

  it('every plan change of the schema has an example and a TypeScript name', () => {
    const schema = contractFile('edit.schema.json') as { $defs: { ChangeOp: { enum: string[] } } }
    expect(schema.$defs.ChangeOp.enum).toEqual(CHANGE_OPS)
    expect(Object.keys(changeRequests)).toEqual(CHANGE_OPS)
  })

  it('the proposed list of the assistant example names values to confirm', () => {
    const proposed = new Set((assistant.proposed ?? []).map((v) => `${v.item} ${v.field}`))
    expect(proposed.size).toBeGreaterThan(5)
    for (const v of changeRequests.confirm_values.values) {
      expect(proposed).toContain(`${v.item} ${v.field}`)
    }
  })

  it('every answer status is shown', () => {
    const statuses = new Set(Object.values(editAnswers).map((a) => a.status))
    expect([...statuses].sort()).toEqual([200, 400, 403, 409, 503])
  })
})

describe('register and row identity', () => {
  const snap: Snapshot = renovation

  /** How the viewer addresses a register row in an edit. */
  function rowRef(row: RegisterRow): RowRef {
    return row.arranged && row.index !== null && row.fingerprint !== null
      ? { index: row.index, fingerprint: row.fingerprint }
      : { id: row.id ?? '' }
  }

  it('addresses arranged rows by index and fingerprint, unarranged ones by id', () => {
    const refs = snap.register.rows.map(rowRef)
    expect(refs.at(-1)).toEqual({ id: 'L1-LIB-012' })
    expect(refs[0]).toEqual({ index: 0, fingerprint: snap.register.rows[0]!.fingerprint })
  })

  it('the example requests use refs the snapshot gives', () => {
    const refs = snap.register.rows.map((r) => JSON.stringify(rowRef(r)))
    const used: RowRef[] = []
    for (const body of Object.values(editRequests) as EditRequest[]) {
      if ('row' in body) used.push(body.row)
      if ('rows' in body) used.push(...body.rows)
      if ('after' in body && body.after) used.push(body.after)
    }
    expect(used.length).toBeGreaterThan(5)
    for (const ref of used) expect(refs).toContain(JSON.stringify(ref))
  })

  it('counts requirements, assumptions, titles and notes, and nothing about tasks', () => {
    expect(snap.register.counts).toEqual({ requirements: 8, assumptions: 1, titles: 3, notes: 1 })
    expect(JSON.stringify(snap)).not.toMatch(/uncovered|tasks_without_requirement/)
  })
})
