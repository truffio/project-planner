// The edits of fields and tags as the edit client wants them: the request and the optimistic
// display (what the register and the panel show until the next snapshot has the change).
import type { RowRef } from '@/contract/edit'
import type { Provenance, RegisterRow, Requirement } from '@/contract/snapshot'
import type { EditDraft, EditResult, EditsStore } from '@/stores/edits'
import type { RegisterLine } from '../model'

/** Applies a `set_field` to a record as the display should show it. */
export function applyField(record: Requirement | undefined, field: string, value: string | null): void {
  if (!record) return
  // The text sent is the field as laid out now: it replaces the lines as written (#230).
  if (record.as_written && field in record.as_written) {
    const written = { ...record.as_written }
    delete written[field]
    if (Object.keys(written).length > 0) record.as_written = written
    else delete record.as_written
  }
  if (field === 'statement') record.statement = value ?? record.statement
  else if (field === 'level') record.level = value
  else if (field === 'requirement_type') record.requirement_type = value
  else if (field === 'kind') {
    if (value === 'requirement' || value === 'assumption') record.kind = value
  } else if (field.startsWith('provenance.')) {
    const key = field.slice('provenance.'.length)
    const provenance = { ...(record.provenance ?? {}) } as Record<string, unknown>
    if (value === null) delete provenance[key]
    else provenance[key] = value
    record.provenance = provenance as unknown as Provenance
  } else if (value === null) delete record.fields[field]
  else record.fields[field] = value
}

/** Sets one field of a requirement or assumption (`set_field`). */
export function submitSetField(
  edits: Pick<EditsStore, 'submit'>,
  record: { id: string; fingerprint: string },
  field: string,
  value: string | null,
): Promise<EditResult> {
  return edits.submit(
    { op: 'set_field', id: record.id, fingerprint: record.fingerprint, field, value },
    { optimistic: (draft: EditDraft) => applyField(draft.requirements.records.find((r) => r.id === record.id), field, value) },
  )
}

/** How an edit addresses the row of a line: its position in register.yaml, or its ID when it has no line yet. */
export function rowRefOf(line: RegisterLine): RowRef | null {
  const { row } = line
  if (row.arranged && row.index !== null && row.fingerprint !== null) return { index: row.index, fingerprint: row.fingerprint }
  if (line.record) return { id: line.record.id }
  return null
}

function rowOf(draft: EditDraft, ref: RowRef): RegisterRow | undefined {
  return 'index' in ref ? draft.register.rows.find((r) => r.arranged && r.index === ref.index) : draft.register.rows.find((r) => r.kind === 'req' && r.id === ref.id)
}

/** Sets or clears (`null`) one tag of a row (`set_tag`). */
export function submitSetTag(edits: Pick<EditsStore, 'submit'>, row: RowRef, column: string, value: string | null): Promise<EditResult> {
  return edits.submit(
    { op: 'set_tag', row, column, value },
    {
      optimistic: (draft: EditDraft) => {
        const target = rowOf(draft, row)
        if (!target) return
        if (value === null) delete target.tags[column]
        else target.tags[column] = value
      },
    },
  )
}

/**
 * The values already used in a column, for the cell that is being typed in (TO #207): only this column's
 * values, never another's. Those that start with what was typed (any case), most used first, then
 * alphabetical; the value typed itself is left out.
 */
export function tagSuggestions(rows: readonly Pick<RegisterRow, 'tags'>[], column: string, typed: string, limit = 8): string[] {
  const needle = typed.trim().toLowerCase()
  if (needle === '') return []
  const counts = new Map<string, number>()
  for (const row of rows) {
    const value = row.tags[column]
    if (value) counts.set(value, (counts.get(value) ?? 0) + 1)
  }
  return [...counts.entries()]
    .filter(([value]) => value.toLowerCase().startsWith(needle) && value !== typed.trim())
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, limit)
    .map(([value]) => value)
}
