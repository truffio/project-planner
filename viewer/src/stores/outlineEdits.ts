// The edit clients of the outlines other than the requirements register: the statement of work
// (#359) and the industry standards (#363). Their records are records of requirements.yaml (kind
// sow, kind standard) arranged in an outline of their own in register.yaml (sow_columns and
// sow_rows, std_columns and std_rows). The snapshot gives each outline shaped like `register`
// (`sow_register`, `std_register`). Such a client is an ordinary edit client (stores/edits.ts)
// that sees its outline as the register, and adds `register: "sow"` or `register: "standards"` to
// every row and column operation it sends, so the register view and its editing parts work on it
// unchanged.
import { computed } from 'vue'
import type { Register, Snapshot } from '@/contract/snapshot'
import { createEditsStore, type EditsOptions } from './edits'
import type { SnapshotStore } from './snapshot'

/** An outline with a client of its own: its `register` value in a request. */
export type Outline = 'sow' | 'standards'

/** The snapshot section of each outline. */
const SECTION = { sow: 'sow_register', standards: 'std_register' } as const satisfies Record<Outline, keyof Snapshot>

/** The operations that name an outline; a record's outline follows its kind. */
const OUTLINE_OPS = new Set([
  'add_row',
  'set_row_text',
  'delete_rows',
  'move_rows',
  'indent_rows',
  'set_tag',
  'change_kind',
  'add_column',
  'rename_column',
  'move_column',
  'remove_column',
])

const EMPTY: Register = { columns: [], rows: [], counts: { requirements: 0, assumptions: 0, titles: 0, notes: 0 } }

/** The snapshot as the outline's client sees it: the outline in place of the register. */
export function outlineView(snap: Snapshot, outline: Outline): Snapshot {
  return { ...snap, register: snap[SECTION[outline]] ?? EMPTY }
}

/** A request with `register: outline` when it is a row or column operation. */
export function toOutline(body: string, outline: Outline): string {
  try {
    const request = JSON.parse(body) as Record<string, unknown>
    if (typeof request.op === 'string' && OUTLINE_OPS.has(request.op)) return JSON.stringify({ ...request, register: outline })
  } catch {
    // not JSON: sent as it is
  }
  return body
}

export function createOutlineEditsStore(
  outline: Outline,
  options: Omit<EditsOptions, 'snapshot'> & { snapshot: Pick<SnapshotStore, 'snapshot' | 'onApplied'> },
) {
  const base = options.snapshot
  const snapshot = {
    snapshot: computed(() => (base.snapshot.value ? outlineView(base.snapshot.value, outline) : null)),
    onApplied: (fn: (snap: Snapshot) => void) => base.onApplied((snap) => fn(outlineView(snap, outline))),
  } as unknown as Pick<SnapshotStore, 'snapshot' | 'onApplied'>
  const send = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const fetchImpl = ((input: Parameters<typeof fetch>[0], init?: RequestInit) =>
    send(input, init && typeof init.body === 'string' ? { ...init, body: toOutline(init.body, outline) } : init)) as typeof fetch
  return createEditsStore({ ...options, snapshot, fetchImpl })
}
