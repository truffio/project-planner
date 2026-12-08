// The details panel's content for a requirement or assumption (S8) as plain data, like details.ts does
// for tasks: every field of the record, then the row's tags. Nothing about tasks or coverage (D48).
import type { Register, Requirement, Requirements } from '@/contract/snapshot'
import { describeProvenance } from '../shared/format'
import type { DetailLine } from './details'

/**
 * A field of a record as its author laid it out: a folded value written over several lines keeps its
 * lines (`as_written`, #230); any other value is the text as read. `field` is 'statement' or a key of
 * the record's other fields.
 */
export function writtenText(record: Pick<Requirement, 'statement' | 'fields' | 'as_written'>, field: string): string | undefined {
  const written = record.as_written?.[field]
  if (written !== undefined) return written
  return field === 'statement' ? record.statement : record.fields[field]
}

/** One line of a requirement's panel. */
export interface RequirementLine extends DetailLine {
  /**
   * The `field` an edit names (set_field): level, requirement_type, statement, provenance.ref, or a
   * key of the record's other fields (status, rationale, ...). null for the ID, which is never edited.
   */
  field: string | null
  /** The raw value (no dash): what an editor starts with. */
  value: string
  /** Shown with a lock: the ID. */
  locked?: boolean
  /** Long text: edited in a text area. */
  multiline?: boolean
}

export interface RequirementDetailsModel {
  id: string
  kind: Requirement['kind']
  /** The record's fingerprint, for edits. */
  fingerprint: string
  statement: string
  file: string
  line: number
  /** ID, Level, Requirement type, Statement, Source, Status, Rationale, then every other field. */
  lines: RequirementLine[]
  /** The row's tag values, one per column of the register. */
  tags: Array<{ column: string; name: string; value: string }>
}

const FIXED_FIELDS = ['status', 'rationale']

/** "verification_method" becomes "Verification method". */
export function fieldLabel(key: string): string {
  const text = key.replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function sourceText(r: Requirement): string {
  const p = r.provenance
  if (!p?.ref) return '—'
  return p.quote ? `${p.ref} “${p.quote}”` : p.ref
}

/** What the panel shows for a requirement or assumption; null when the id is not a record. */
export function buildRequirementDetails(
  requirements: Pick<Requirements, 'records'>,
  register: Pick<Register, 'columns' | 'rows'>,
  id: string,
): RequirementDetailsModel | null {
  const r = requirements.records.find((q) => q.id === id)
  if (!r) return null
  const plain = (lineId: string, label: string, field: string | null, value: string | null | undefined, extra: Partial<RequirementLine> = {}): RequirementLine => ({
    id: lineId,
    label,
    field,
    value: value ?? '',
    entries: [{ text: value ? value : '—', source: null }],
    ...extra,
  })
  const lines: RequirementLine[] = [
    plain('id', 'ID', null, r.id, { locked: true }),
    plain('level', 'Level', 'level', r.level),
    plain('requirement_type', 'Requirement type', 'requirement_type', r.requirement_type),
    plain('statement', 'Statement', 'statement', writtenText(r, 'statement'), { multiline: true }),
    {
      id: 'source',
      label: 'Source',
      field: 'provenance.ref',
      value: r.provenance?.ref ?? '',
      entries: [{ text: sourceText(r), source: r.provenance ? describeProvenance(r.provenance) : null }],
    },
  ]
  for (const key of FIXED_FIELDS) lines.push(plain(key, fieldLabel(key), key, writtenText(r, key), { multiline: key === 'rationale' || r.as_written?.[key] !== undefined }))
  for (const key of Object.keys(r.fields)) {
    if (!FIXED_FIELDS.includes(key)) {
      const multiline = r.as_written?.[key] !== undefined
      lines.push(plain(`field-${key}`, fieldLabel(key), key, writtenText(r, key), multiline ? { multiline } : {}))
    }
  }
  const row = register.rows.find((x) => x.kind === 'req' && x.id === id)
  const tags = register.columns.map((c) => ({ column: c.id, name: c.name, value: row?.tags[c.id] ?? '' }))
  return { id: r.id, kind: r.kind, fingerprint: r.fingerprint, statement: r.statement, file: r.file, line: r.line, lines, tags }
}
