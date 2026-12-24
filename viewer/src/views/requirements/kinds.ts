// Changing the kind of a register row in place (#344): the kinds a row of each outline can be, and
// the `change_kind` edit with what the register shows until the next snapshot has it. Title <-> note
// and requirement <-> assumption show at once; a record made from a title or note shows when the
// snapshot brings its new ID; a record made into a title or note shows as one at once.
import type { RegisterOutline, TargetRowKind } from '@/contract/edit'
import type { EditDraft, EditResult, EditsStore } from '@/stores/edits'
import { rowRefOf } from './fields/submit'
import type { RegisterLine } from './model'

export interface KindChoice {
  kind: TargetRowKind
  label: string
}

const REQUIREMENTS_KINDS: readonly KindChoice[] = [
  { kind: 'title', label: 'Title' },
  { kind: 'note', label: 'Note' },
  { kind: 'requirement', label: 'Requirement' },
  { kind: 'assumption', label: 'Assumption' },
]
const SOW_KINDS: readonly KindChoice[] = [
  { kind: 'title', label: 'Title' },
  { kind: 'note', label: 'Note' },
  { kind: 'sow', label: 'SOW item' },
]
const STANDARD_KINDS: readonly KindChoice[] = [
  { kind: 'title', label: 'Title' },
  { kind: 'note', label: 'Note' },
  { kind: 'standard', label: 'Requirement of a standard' },
]

/** The kinds a row of this outline can be changed into (its own kind among them). */
export function kindsFor(outline: RegisterOutline): readonly KindChoice[] {
  return outline === 'sow' ? SOW_KINDS : outline === 'standards' ? STANDARD_KINDS : REQUIREMENTS_KINDS
}

/** The kind a line is now: title, note, or its record's kind. Null for a row of an unknown ID. */
export function currentKind(line: RegisterLine): TargetRowKind | null {
  if (line.kind === 'title' || line.kind === 'note') return line.kind
  return line.record?.kind ?? null
}

const isRowText = (kind: TargetRowKind): kind is 'title' | 'note' => kind === 'title' || kind === 'note'

/** Sends `change_kind` for the line's row; null when there is nothing to change. */
export function submitChangeKind(edits: Pick<EditsStore, 'submit'>, line: RegisterLine, kind: TargetRowKind): Promise<EditResult> | null {
  const from = currentKind(line)
  const row = rowRefOf(line)
  if (from === null || from === kind || row === null) return null
  const record = line.record
  // A record's row by its ID, so the record's fingerprint can follow earlier saves not yet shown.
  const spec = record ? { op: 'change_kind' as const, row: { id: record.id }, kind, fingerprint: record.fingerprint } : { op: 'change_kind' as const, row, kind }
  return edits.submit(spec, {
    optimistic: (draft: EditDraft) => {
      const ref = spec.row
      const target = draft.register.rows.find((r) => ('index' in ref ? r.arranged && r.index === ref.index : r.kind === 'req' && r.id === ref.id))
      if (!target) return
      if (!record && isRowText(kind)) {
        target.kind = kind
      } else if (record && isRowText(kind)) {
        const statement = draft.requirements.records.find((r) => r.id === record.id)?.statement ?? record.statement
        target.kind = kind
        target.text = statement
        delete target.id
        draft.requirements.records = draft.requirements.records.filter((r) => r.id !== record.id)
      } else if (record && (kind === 'requirement' || kind === 'assumption')) {
        const found = draft.requirements.records.find((r) => r.id === record.id)
        if (found) found.kind = kind
      }
      // a title or note becoming a record: shown when the snapshot brings its ID
    },
  })
}
