// Display formatting for the dialogs. Formatting only: every figure arrives computed in the snapshot
// (contract README: "Display-ready values"); nothing here plans or sums anything.
import type { Provenance, ReportUnit, TimeQty, Weekday } from '@/contract/snapshot'

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "Mon 1 Mar" from YYYY-MM-DD or a plan-local datetime; with `year`, "Mon 1 Mar 2027". null gives "—". */
export function formatDate(value: string | null | undefined, year = false): string {
  if (!value) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!m) return value
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])]
  const dow = WEEKDAYS[new Date(Date.UTC(y, mo - 1, d)).getUTCDay()]!
  return `${dow} ${d} ${MONTHS[mo - 1]}${year ? ` ${y}` : ''}`
}

/** "Mon 1 Mar 09:00" (date and time as written, plan-local). */
export function formatDateTime(value: string | null | undefined, year = false): string {
  if (!value) return '—'
  const time = /T(\d{2}:\d{2})/.exec(value)?.[1]
  return time ? `${formatDate(value, year)} ${time}` : formatDate(value, year)
}

/** "5" -> "5.00", "0.5" -> "0.50", "12.345" stays; an absent value gives "—". */
export function formatDecimal(value: string | null | undefined, places = 2): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  if (!Number.isFinite(n)) return value
  const [, frac = ''] = value.split('.')
  return n.toLocaleString('en-US', {
    minimumFractionDigits: Math.max(places, frac.length),
    maximumFractionDigits: Math.max(places, frac.length),
    useGrouping: false,
  })
}

const SYMBOLS: Record<string, string> = { USD: '$', EUR: '€', GBP: '£' }

/** "$4,200.00" (or "4,200.00 CHF" for a currency without a known symbol). */
export function formatMoney(value: string | null | undefined, currency: string): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  if (!Number.isFinite(n)) return value
  const [, frac = ''] = value.split('.')
  const digits = Math.max(2, frac.length)
  const text = Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  const sign = n < 0 ? '−' : ''
  const symbol = SYMBOLS[currency]
  return symbol ? `${sign}${symbol}${text}` : `${sign}${text} ${currency}`
}

/** Sizing as entered: "5 d", "80 h"; a mode word is added for effort ("80 h effort"). */
export function formatQty(qty: TimeQty, mode?: 'duration' | 'effort'): string {
  const base = `${qty.value} ${qty.unit}`
  return mode === 'effort' ? `${base} effort` : base
}

export function formatPercent(value: string): string {
  return `${value}%`
}

export function pluralize(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

export const REPORT_UNIT_LABEL: Record<ReportUnit, string> = {
  person_hours: 'person-hours',
  person_days: 'person-days',
  person_years: 'person-years',
}

/** "h" / "d" / "y" shortcuts for a per-unit rate: "$840 per person-day". */
export function reportUnitSingular(unit: ReportUnit): string {
  return unit === 'person_hours' ? 'person-hour' : unit === 'person_days' ? 'person-day' : 'person-year'
}

/** Working weekdays as a range or list: Mon–Fri, "Mon, Tue, Wed, Thu, Fri, Sat". */
export function formatWeekdays(days: readonly Weekday[]): string {
  const order: Weekday[] = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
  const idx = order.filter((d) => days.includes(d)).map((d) => order.indexOf(d))
  if (idx.length === 0) return 'none'
  const consecutive = idx.every((v, i) => i === 0 || v === idx[i - 1]! + 1)
  if (consecutive && idx.length > 2) return `${order[idx[0]!]}–${order[idx[idx.length - 1]!]}`
  return idx.map((i) => order[i]).join(', ')
}

export type ProvenanceTone = 'owner' | 'source' | 'proposed' | 'confirmed' | 'none'

export interface ProvenanceText {
  tone: ProvenanceTone
  /** One short line, e.g. 'from the brief: brief.md §3.2 "licensed electrician"'. */
  text: string
}

function dated(on: string | null | undefined): string {
  return on ? ` · ${formatDate(on, true).replace(/^\w{3} /, '')}` : ''
}

/** The source line under an input: where the value came from, in plain words (with its note, if any). */
export function describeProvenance(p: Provenance | undefined): ProvenanceText {
  if (!p) return { tone: 'none', text: 'no source recorded' }
  const base = provenanceText(p)
  return p.note ? { ...base, text: `${base.text} · ${p.note}` } : base
}

function provenanceText(p: Provenance): ProvenanceText {
  if (p.kind === 'owner') {
    // Stated by the owner (in the chat or typed in the viewer): "yours" (D67).
    return { tone: 'owner', text: `yours${dated(p.on)}` }
  }
  if (p.kind === 'source') {
    const ref = p.ref ? ` ${p.ref}` : ''
    const quote = p.quote ? ` “${p.quote}”` : ''
    return { tone: 'source', text: `from the brief:${ref}${quote}`.replace(/:$/, '') }
  }
  if (p.kind === 'confirmed') {
    return { tone: 'confirmed', text: `confirmed by ${p.by ?? 'the owner'}${dated(p.on)}` }
  }
  const by = p.by === 'assistant' ? 'the assistant' : (p.by ?? 'an author')
  return { tone: 'proposed', text: `proposed by ${by}${dated(p.on)} — not from the brief` }
}

/** The Source column's word for a provenance. */
export function sourceWord(p: Provenance | undefined): string {
  if (!p) return '—'
  return p.kind === 'source' ? 'from brief' : p.kind === 'owner' ? 'yours' : p.kind
}
