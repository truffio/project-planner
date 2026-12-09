// Resources (#239): the people of the plan as a table, from the snapshot. Pure: one line per person with
// what the table shows (rate, its source, the tasks they are on, their peak loading), and the staffing
// needs listed apart (they are roles written on tasks, never people).
import type { Loading, Person, Row } from '@/contract/snapshot'
import { describeProvenance, type ProvenanceText } from '@/dialogs/shared/format'
import type { PersonField } from '@/contract/edit'

export interface ResourceLine {
  person: Person
  /** The rate is missing: a gap (costs of their work are unknown). */
  missingRate: boolean
  source: ProvenanceText | null
  /** Tasks (and track rows) that name them, with their names. */
  tasks: { id: string; name: string }[]
  peak: string | null
  overloaded: boolean
  /** Can be removed: named by no task or track. */
  removable: boolean
}

export interface NeedLine {
  role: string
  count: string
  tasks: { id: string; name: string }[]
}

export function resourceLines(people: readonly Person[], loading: Loading, rows: readonly Row[]): ResourceLine[] {
  const names = new Map(rows.map((r) => [r.id, r.name]))
  const load = new Map(loading.people.map((l) => [l.person, l]))
  return people.map((person) => {
    const l = load.get(person.id)
    const tasks = (l?.tasks ?? []).map((id) => ({ id, name: names.get(id) ?? id }))
    return {
      person,
      missingRate: person.hourly_rate === null,
      source: person.hourly_rate === null ? null : describeProvenance(person.provenance),
      tasks,
      peak: l ? l.peak_percent : null,
      overloaded: l?.overloaded ?? false,
      removable: tasks.length === 0,
    }
  })
}

export function needLines(loading: Loading, rows: readonly Row[]): NeedLine[] {
  const names = new Map(rows.map((r) => [r.id, r.name]))
  return loading.needs.map((n) => ({ role: n.role, count: n.count, tasks: n.tasks.map((id) => ({ id, name: names.get(id) ?? id })) }))
}

/** A message when `text` cannot be written to `field`, else null. Text is sent as typed (trimmed). */
export function fieldProblem(field: PersonField, text: string): string | null {
  const t = text.trim()
  if (field === 'name' && t === '') return 'A person needs a name.'
  if (field === 'hourly_rate' && t !== '') {
    const n = Number(t)
    if (!Number.isFinite(n) || n < 0) return 'An hourly rate is a number of 0 or more.'
  }
  return null
}

/** The current text of a field, as the editor starts from. */
export function fieldText(person: Person, field: PersonField): string {
  if (field === 'name') return person.name
  if (field === 'role') return person.role ?? ''
  if (field === 'hourly_rate') return person.hourly_rate ?? ''
  return person.description ?? ''
}

export function summary(lines: readonly ResourceLine[]): string {
  const missing = lines.filter((l) => l.missingRate).length
  const people = `${lines.length} ${lines.length === 1 ? 'person' : 'people'}`
  return missing ? `${people} · ${missing} without a rate` : people
}
