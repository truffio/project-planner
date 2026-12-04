// The details panel's content as plain data (DetailsPanel.vue only draws it): banner, inputs as
// entered with their source, results, per-person cost, links. Formatting and lookups only; every
// figure comes computed from the snapshot, nothing is summed here (contract README).
import type { BacklogItem, Dependency, Flag, Row, Snapshot } from '@/contract/snapshot'
import { fmtDays, placementText } from '@/views/sprints/board'
import {
  REPORT_UNIT_LABEL,
  describeProvenance,
  formatDate,
  formatDateTime,
  formatDecimal,
  formatMoney,
  formatQty,
  reportUnitSingular,
  type ProvenanceText,
} from '../shared/format'

export interface Banner {
  /** gap and warning show ⚠; info is plain. */
  severity: Flag['severity']
  code: string
  text: string
}

/** One labelled value, possibly several (one per entry), each with where it came from. */
export interface DetailEntry {
  text: string
  source: ProvenanceText | null
}

export interface DetailLine {
  id: string
  label: string
  entries: DetailEntry[]
  /** A remark in smaller type (why a value is missing). */
  note?: string | null
}

export interface PersonLine {
  personId: string
  name: string
  /** "100%" as entered, when the row has an assignment for the person. */
  percent: string | null
  work: string
  rate: string
  cost: string
}

export interface LinkLine {
  id: string
  /** "L1-ELC-020" */
  key: string
  text: string
}

export interface DetailsModel {
  id: string
  wbs: string
  name: string
  /** A WBS row's kind, or a sprint backlog item's (epic, feature, sub_feature). */
  kind: Row['kind'] | BacklogItem['kind']
  file: string
  description: string | null
  objective: string | null
  banners: Banner[]
  inputs: DetailLine[]
  results: DetailLine[]
  /** Per-person work, rate and cost; empty when nobody is assigned. */
  people: PersonLine[]
  /** Column heads for the per-person figures: "Work (person-days)", "Rate (per person-day)". */
  workHeader: string
  rateHeader: string
  /** The task cost the person lines add up to ("—" or a figure, with * when not complete). */
  total: string | null
  requirements: LinkLine[]
  deliverables: LinkLine[]
  structures: Array<{ structure: string; tag: string }>
}

const dash = (): DetailEntry[] => [{ text: '—', source: null }]

function depPhrase(type: Dependency['type']): string {
  return type === 'FS' ? 'FS after' : `${type} with`
}

function lagText(d: Dependency): string {
  if (!d.lag) return ''
  const n = Number(d.lag.value)
  return ` ${n < 0 ? '−' : '+'} ${Math.abs(n)} ${d.lag.unit}`
}

function rowLabel(row: Row | undefined, fallbackId: string): string {
  return row ? `${row.wbs} ${row.name}` : fallbackId
}

function banners(row: Row): Banner[] {
  const out: Banner[] = (row.flags ?? []).map((f) => ({ severity: f.severity, code: f.code, text: f.text }))
  const reason = row.results.reason
  // No flag explains it: say why the row has no dates (it is also shown under Start / finish).
  if (reason && out.length === 0) out.push({ severity: 'warning', code: 'reason', text: reason })
  return out
}

function inputLines(snap: Snapshot, row: Row, byId: (id: string) => Row | undefined): DetailLine[] {
  const lines: DetailLine[] = []
  const inputs = row.inputs
  const isTask = row.kind === 'task'
  if (isTask || inputs?.sizing) {
    const s = inputs?.sizing ?? null
    lines.push({
      id: 'sizing',
      label: 'Sizing',
      entries: s ? [{ text: formatQty(s.qty, s.mode), source: describeProvenance(s.provenance) }] : [{ text: '— not given —', source: null }],
    })
  }
  const deps = snap.dependencies.filter((d) => d.succ === row.id)
  if (deps.length) {
    lines.push({
      id: 'depends',
      label: 'Depends on',
      entries: deps.map((d) => ({
        text: `${depPhrase(d.type)} ${rowLabel(byId(d.pred), d.pred)}${lagText(d)}`,
        source: describeProvenance(d.provenance),
      })),
    })
  }
  if (inputs?.needs?.length) {
    lines.push({
      id: 'needs',
      label: 'Staffing need',
      entries: inputs.needs.map((n) => ({ text: `${n.role} × ${n.count}${n.percent ? ` at ${n.percent}%` : ''}`, source: describeProvenance(n.provenance) })),
    })
  }
  if (isTask) {
    const people = new Map(snap.people.map((p) => [p.id, p]))
    const assigned = inputs?.assignments ?? []
    lines.push({
      id: 'people',
      label: 'People',
      entries: assigned.length
        ? assigned.map((a) => ({
            text: `${people.get(a.person)?.name ?? a.person} ${a.percent}%`,
            source: describeProvenance(a.provenance),
          }))
        : [{ text: '— none named —', source: null }],
    })
  }
  if (inputs?.assumptions?.length) {
    lines.push({
      id: 'assumptions',
      label: 'Assumption',
      entries: inputs.assumptions.map((a) => ({ text: a.text, source: describeProvenance(a.provenance) })),
    })
  }
  return lines
}

function costNote(row: Row, snap: Snapshot): string | null {
  const people = row.results.people ?? []
  if (row.results.cost !== null || row.kind !== 'task') return null
  if (people.length === 0) return 'no named people, no rate'
  const byId = new Map(snap.people.map((p) => [p.id, p]))
  const missing = people.filter((p) => p.cost === null).map((p) => byId.get(p.person)?.name ?? p.person)
  return missing.length ? `rate missing for ${missing.join(', ')}` : null
}

function resultLines(snap: Snapshot, row: Row, currency: string): DetailLine[] {
  const r = row.results
  const lines: DetailLine[] = []
  const dated = r.start !== null && r.finish !== null
  lines.push({
    id: 'dates',
    label: row.kind === 'milestone' ? 'Date' : 'Start / finish',
    entries: dated
      ? [{ text: row.kind === 'milestone' ? formatDateTime(r.finish, true) : `${formatDateTime(r.start, true)} → ${formatDateTime(r.finish, true)}`, source: null }]
      : dash(),
    note: dated ? null : (r.reason ?? null),
  })
  if (r.duration_days !== null) {
    const cal = r.calendar_days !== null ? ` (${formatDecimal(r.calendar_days, 0)} calendar days)` : ''
    lines.push({ id: 'duration', label: 'Duration', entries: [{ text: `${formatDecimal(r.duration_days)} working days${cal}`, source: null }] })
  }
  lines.push({
    id: 'effort',
    label: 'Effort',
    entries: r.effort_days !== null ? [{ text: `${formatDecimal(r.effort_days)} person-days`, source: null }] : dash(),
  })
  const note = costNote(row, snap)
  lines.push({
    id: 'cost',
    label: 'Cost',
    entries: r.cost !== null ? [{ text: `${formatMoney(r.cost, currency)}${r.cost_complete ? '' : '*'}`, source: null }] : dash(),
    note: r.cost !== null && !r.cost_complete ? '* only the costs that are known' : note,
  })
  return lines
}

function personLines(snap: Snapshot, row: Row, currency: string): PersonLine[] {
  const people = new Map(snap.people.map((p) => [p.id, p]))
  const percents = new Map((row.inputs?.assignments ?? []).map((a) => [a.person, a.percent]))
  return (row.results.people ?? []).map((pr) => {
    const person = people.get(pr.person)
    const percent = percents.get(pr.person)
    return {
      personId: pr.person,
      name: person?.name ?? pr.person,
      percent: percent !== undefined ? `${percent}%` : null,
      work: formatDecimal(pr.work),
      rate: person?.rate ? formatMoney(person.rate, currency) : 'no rate',
      cost: pr.cost !== null ? formatMoney(pr.cost, currency) : '—',
    }
  })
}

/** Everything the panel shows for a row; null when the row is not in the snapshot. */
export function buildDetails(snap: Snapshot, id: string, byId: (id: string) => Row | undefined): DetailsModel | null {
  const row = byId(id)
  if (!row) return null
  const currency = snap.project?.settings.currency.value ?? ''
  const reqs = new Map(snap.requirements.records.map((q) => [q.id, q]))
  const dels = new Map(snap.deliverables.map((d) => [d.id, d]))
  const people = personLines(snap, row, currency)
  const unit = snap.project?.settings.cost_report_unit.value ?? 'person_days'
  return {
    id: row.id,
    wbs: row.wbs,
    name: row.name,
    kind: row.kind,
    file: row.file,
    description: row.description ?? null,
    objective: row.objective ?? null,
    banners: banners(row),
    inputs: inputLines(snap, row, byId),
    results: resultLines(snap, row, currency),
    people,
    workHeader: `Work (${REPORT_UNIT_LABEL[unit]})`,
    rateHeader: `Rate (per ${reportUnitSingular(unit)})`,
    total:
      people.length > 0
        ? row.results.cost !== null
          ? `${formatMoney(row.results.cost, currency)}${row.results.cost_complete ? '' : '*'}`
          : '—'
        : null,
    requirements: (row.requirements ?? []).map((rid) => {
      const q = reqs.get(rid)
      return { id: rid, key: rid, text: q ? q.statement : '' }
    }),
    deliverables: (row.deliverables ?? []).map((did) => {
      const d = dels.get(did)
      return { id: did, key: did, text: d ? `${d.name}${d.date ? ` · ${formatDate(d.date)}` : ''}` : '' }
    }),
    structures: Object.entries(row.structures ?? {}).map(([structure, tag]) => ({ structure, tag })),
  }
}

const ITEM_KINDS: Record<BacklogItem['kind'], string> = { epic: 'Epic', feature: 'Feature', sub_feature: 'Sub-feature' }

function estimateText(item: BacklogItem): string {
  if (item.estimate === null) {
    return Number(item.total_days) > 0 ? `${fmtDays(item.total_days)} pd in its items` : 'none (flagged, not counted)'
  }
  const written = `${fmtDays(item.estimate.value)} ${item.estimate.unit}`
  return item.estimate_days !== null && item.estimate.unit !== 'd' ? `${written} = ${fmtDays(item.estimate_days)} pd` : `${fmtDays(item.estimate_days)} pd`
}

/**
 * What the panel shows for a sprint backlog item (not a WBS row, D31): kind and parent, estimate as
 * entered with its source, the sprint it is placed or forecast in. Null when the id is not a backlog item.
 */
export function buildItemDetails(snap: Snapshot, id: string): DetailsModel | null {
  const items = snap.sprints.backlog
  const item = items.find((i) => i.id === id)
  if (!item) return null
  const parent = item.parent ? items.find((i) => i.id === item.parent) : undefined
  const series = snap.sprints.series.find((s) => s.id === item.series)
  const kind = `${ITEM_KINDS[item.kind]}${parent ? ` in ${parent.id} ${parent.name}` : ''}`
  return {
    id: item.id,
    wbs: item.id,
    name: item.name,
    kind: item.kind,
    file: item.file,
    description: null,
    objective: null,
    banners: (item.flags ?? []).map((f) => ({ severity: f.severity, code: f.code, text: f.text })),
    inputs: [
      { id: 'kind', label: 'Kind', entries: [{ text: kind, source: null }] },
      { id: 'estimate', label: 'Estimate', entries: [{ text: estimateText(item), source: item.estimate ? describeProvenance(item.provenance) : null }] },
    ],
    results: [
      { id: 'sprint', label: 'Sprint', entries: [{ text: placementText(item, series), source: null }] },
      ...(series ? [{ id: 'series', label: 'Series', entries: [{ text: series.name, source: null }] }] : []),
    ],
    people: [],
    workHeader: '',
    rateHeader: '',
    total: null,
    requirements: [],
    deliverables: [],
    structures: [],
  }
}
