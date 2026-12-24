// The edit client of the statement of work (#359). The SOW items are records of requirements.yaml
// (kind sow) arranged in their own outline of register.yaml (sow_columns, sow_rows). The snapshot
// gives that outline as `sow_register`, shaped like `register`. This client is an ordinary edit
// client (stores/edits.ts) that sees `sow_register` as the register, and adds `register: "sow"` to
// every row and column operation it sends, so the register view and its editing parts work on the
// statement of work unchanged.
import { computed } from 'vue'
import type { Register, Snapshot } from '@/contract/snapshot'
import { createEditsStore, type EditsOptions } from './edits'
import type { SnapshotStore } from './snapshot'

/** The operations that name an outline; a record's outline follows its kind. */
const OUTLINE_OPS = new Set([
  'add_row',
  'set_row_text',
  'delete_rows',
  'move_rows',
  'indent_rows',
  'set_tag',
  'add_column',
  'rename_column',
  'move_column',
  'remove_column',
])

const EMPTY: Register = { columns: [], rows: [], counts: { requirements: 0, assumptions: 0, titles: 0, notes: 0 } }

/** The snapshot as the SOW client sees it: the statement of work in place of the register. */
export function sowView(snap: Snapshot): Snapshot {
  return { ...snap, register: snap.sow_register ?? EMPTY }
}

/** A request with `register: "sow"` when it is a row or column operation. */
export function toSow(body: string): string {
  try {
    const request = JSON.parse(body) as Record<string, unknown>
    if (typeof request.op === 'string' && OUTLINE_OPS.has(request.op)) return JSON.stringify({ ...request, register: 'sow' })
  } catch {
    // not JSON: sent as it is
  }
  return body
}

export function createSowEditsStore(options: Omit<EditsOptions, 'snapshot'> & { snapshot: Pick<SnapshotStore, 'snapshot' | 'onApplied'> }) {
  const base = options.snapshot
  const snapshot = {
    snapshot: computed(() => (base.snapshot.value ? sowView(base.snapshot.value) : null)),
    onApplied: (fn: (snap: Snapshot) => void) => base.onApplied((snap) => fn(sowView(snap))),
  } as unknown as Pick<SnapshotStore, 'snapshot' | 'onApplied'>
  const send = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const fetchImpl = ((input: Parameters<typeof fetch>[0], init?: RequestInit) =>
    send(input, init && typeof init.body === 'string' ? { ...init, body: toSow(init.body) } : init)) as typeof fetch
  return createEditsStore({ ...options, snapshot, fetchImpl })
}
