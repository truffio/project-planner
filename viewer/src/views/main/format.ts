// Display formatting for the WBS columns. The snapshot carries display-ready values (contract README):
// here they are only formatted (decimals padded, dates named, money with its currency), never computed.
import type { DecimalString, IsoDateTime } from '@/contract/snapshot'
import { toDay, weekday, ymd } from '@/components/time/timeAxis'

export const DASH = '—'

const WEEKDAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "5" -> "5.00"; null -> "—". Values are already rounded by the builder; this only pads. */
export function formatDays(value: DecimalString | null | undefined): string {
  if (value === null || value === undefined || value === '') return DASH
  const n = Number(value)
  return Number.isFinite(n) ? n.toFixed(2) : value
}

/**
 * "2027-03-01T09:00" -> "Mon 1 Mar". The year is added when it differs from `baseYear` (the year the
 * plan starts), so a plan running over a new year stays unambiguous.
 */
export function formatDate(value: IsoDateTime | null | undefined, baseYear?: number): string {
  if (!value) return DASH
  const day = toDay(value)
  if (!Number.isFinite(day)) return value
  const { y, m, d } = ymd(day)
  const text = `${WEEKDAY_SHORT[weekday(day)]} ${d} ${MONTH_SHORT[m - 1]}`
  return baseYear !== undefined && y !== baseYear ? `${text} ${y}` : text
}

const moneyFormats = new Map<string, Intl.NumberFormat | null>()

function moneyFormat(currency: string): Intl.NumberFormat | null {
  let f = moneyFormats.get(currency)
  if (f === undefined) {
    try {
      f = new Intl.NumberFormat('en-US', { style: 'currency', currency, minimumFractionDigits: 2, maximumFractionDigits: 2 })
    } catch {
      f = null // not an ISO currency code: written out below
    }
    moneyFormats.set(currency, f)
  }
  return f
}

/** "4200" -> "$4,200.00"; incomplete -> "$4,200.00*"; null -> "—". */
export function formatMoney(value: DecimalString | null | undefined, currency: string, complete = true): string {
  if (value === null || value === undefined || value === '') return DASH
  const n = Number(value)
  if (!Number.isFinite(n)) return value
  const f = moneyFormat(currency)
  const text = f ? f.format(n) : `${n.toFixed(2)} ${currency}`
  return complete ? text : `${text}*`
}

/** "50" -> "50%". */
export function formatPercent(value: DecimalString): string {
  const n = Number(value)
  return `${Number.isFinite(n) ? String(n) : value}%`
}

/** "Ana Ruiz" -> "A. Ruiz"; a one-word name stays as it is. */
export function shortName(name: string): string {
  const parts = name.trim().split(/\s+/)
  if (parts.length < 2) return name
  return `${parts[0]!.charAt(0)}. ${parts.slice(1).join(' ')}`
}
