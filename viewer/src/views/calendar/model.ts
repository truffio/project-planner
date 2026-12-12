// Working calendar (#238): what the view shows, from the snapshot's project settings. Pure functions:
// the kind of each day of a year, month grids (weeks from Monday), and the checks run before an edit is
// sent (the service checks again; these only spare a round trip for an obvious typo).
import type { CalendarExceptionEntry, Holiday, ProjectSettings, Weekday } from '@/contract/snapshot'

export const WEEKDAYS: readonly Weekday[] = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/** How a day counts: a working day, the weekly rest, a holiday, an exception either way. */
export type DayKind = 'working' | 'weekend' | 'holiday' | 'nonworking' | 'extra'

export interface CalendarDay {
  date: string
  day: number
  kind: DayKind
  /** Holiday or exception name; empty when none. */
  name: string
}

export interface MonthGrid {
  month: number
  label: string
  /** Weeks Monday to Sunday; null where the day belongs to another month. */
  weeks: (CalendarDay | null)[][]
  workingDays: number
}

/** The calendar inputs the grid needs (the snapshot's, or the values just typed). */
export interface CalendarRules {
  weekdays: readonly Weekday[]
  holidays: readonly Holiday[]
  exceptions: readonly CalendarExceptionEntry[]
}

export function rulesOf(settings: ProjectSettings): CalendarRules {
  return { weekdays: settings.working_weekdays.value, holidays: settings.holidays.value, exceptions: settings.exceptions.value }
}

function iso(y: number, m: number, d: number): string {
  return `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

/** Monday = 0 ... Sunday = 6. */
function weekdayIndex(y: number, m: number, d: number): number {
  return (new Date(Date.UTC(y, m, d)).getUTCDay() + 6) % 7
}

export function dayKind(date: string, weekday: number, rules: CalendarRules): { kind: DayKind; name: string } {
  const holiday = rules.holidays.find((h) => h.date === date)
  if (holiday) return { kind: 'holiday', name: holiday.name }
  const exception = rules.exceptions.find((e) => e.date === date)
  if (exception) return { kind: exception.kind === 'working' ? 'extra' : 'nonworking', name: exception.name }
  return { kind: rules.weekdays.includes(WEEKDAYS[weekday]!) ? 'working' : 'weekend', name: '' }
}

export function monthGrid(year: number, month: number, rules: CalendarRules): MonthGrid {
  const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate()
  const weeks: (CalendarDay | null)[][] = []
  let week: (CalendarDay | null)[] = Array.from({ length: weekdayIndex(year, month, 1) }, () => null)
  let workingDays = 0
  for (let d = 1; d <= days; d++) {
    const date = iso(year, month, d)
    const { kind, name } = dayKind(date, weekdayIndex(year, month, d), rules)
    if (kind === 'working' || kind === 'extra') workingDays++
    week.push({ date, day: d, kind, name })
    if (week.length === 7) {
      weeks.push(week)
      week = []
    }
  }
  if (week.length) weeks.push([...week, ...Array.from({ length: 7 - week.length }, () => null)])
  return { month, label: MONTHS[month]!, weeks, workingDays }
}

export function yearGrid(year: number, rules: CalendarRules): MonthGrid[] {
  return MONTHS.map((_, m) => monthGrid(year, m, rules))
}

/** Working days of a year under these rules (the plan's working_days_per_year is separate: it converts years). */
export function workingDaysIn(year: number, rules: CalendarRules): number {
  return yearGrid(year, rules).reduce((n, m) => n + m.workingDays, 0)
}

/** The weekdays after toggling one, in week order. Never empty: the last working weekday stays. */
export function toggleWeekday(days: readonly Weekday[], day: Weekday): Weekday[] {
  const next = days.includes(day) ? days.filter((d) => d !== day) : [...days, day]
  return next.length === 0 ? [...days] : WEEKDAYS.filter((d) => next.includes(d))
}

// --- checks before sending ------------------------------------------------------------------------

/** A message when `text` is not a usable hours-per-day value, else null. */
export function hoursProblem(text: string, startMinutes: number): string | null {
  const n = Number(text.trim())
  if (text.trim() === '' || !Number.isFinite(n) || n <= 0 || n > 24) return 'Hours per day: a number more than 0 and at most 24.'
  if (!Number.isInteger(Math.round(n * 60 * 1000) / 1000)) return 'Hours per day: whole minutes only (7.5 yes, 7.33 no).'
  if (startMinutes + n * 60 > 24 * 60) return 'The working day must end by midnight.'
  return null
}

export function startProblem(text: string, hours: number): string | null {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(text.trim())
  if (!m) return 'Workday start: a time HH:MM, such as 08:30.'
  if (Number(m[1]) * 60 + Number(m[2]) + hours * 60 > 24 * 60) return 'The working day must end by midnight.'
  return null
}

export function daysPerYearProblem(text: string): string | null {
  const n = Number(text.trim())
  return Number.isInteger(n) && n >= 1 && n <= 366 ? null : 'Working days per year: a whole number from 1 to 366.'
}

export function minutesOf(time: string): number {
  const m = /^(\d{2}):(\d{2})$/.exec(time)
  return m ? Number(m[1]) * 60 + Number(m[2]) : 9 * 60
}

/** A message when `date` cannot be added to the holidays or exceptions (`key`), else null. */
export function dayProblem(date: string, key: 'holidays' | 'exceptions', rules: CalendarRules): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || Number.isNaN(Date.parse(`${date}T00:00:00Z`))) return 'Choose a date.'
  if (rules.holidays.some((h) => h.date === date)) return key === 'holidays' ? 'That day is already a holiday.' : 'That day is a holiday; an exception cannot fall on a holiday.'
  if (rules.exceptions.some((e) => e.date === date)) return key === 'exceptions' ? 'That day already has an exception.' : 'That day has an exception; remove it first.'
  return null
}
