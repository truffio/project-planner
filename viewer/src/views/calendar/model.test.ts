import { describe, expect, it } from 'vitest'
import { dayProblem, daysPerYearProblem, hoursProblem, monthGrid, startProblem, toggleWeekday, workingDaysIn, type CalendarRules } from './model'

const rules: CalendarRules = {
  weekdays: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'],
  holidays: [{ date: '2027-03-26', name: 'Good Friday' }],
  exceptions: [
    { date: '2027-03-06', kind: 'working', name: 'Saturday catch-up' },
    { date: '2027-03-08', kind: 'nonworking', name: 'Site closed' },
  ],
}

describe('working calendar model', () => {
  it('lays a month out in weeks from Monday and says how each day counts', () => {
    const march = monthGrid(2027, 2, rules)
    expect(march.label).toBe('March')
    expect(march.weeks[0]!.map((d) => d?.day ?? null)).toEqual([1, 2, 3, 4, 5, 6, 7]) // 1 Mar 2027 is a Monday
    const kind = (date: string) => march.weeks.flat().find((d) => d?.date === date)
    expect(kind('2027-03-05')?.kind).toBe('working')
    expect(kind('2027-03-07')?.kind).toBe('weekend')
    expect(kind('2027-03-06')).toMatchObject({ kind: 'extra', name: 'Saturday catch-up' })
    expect(kind('2027-03-08')).toMatchObject({ kind: 'nonworking', name: 'Site closed' })
    expect(kind('2027-03-26')).toMatchObject({ kind: 'holiday', name: 'Good Friday' })
    // 23 weekdays, minus the closure and the holiday, plus the Saturday
    expect(march.workingDays).toBe(22)
    expect(march.weeks.at(-1)!.length).toBe(7)
  })

  it('counts the working days of a year', () => {
    expect(workingDaysIn(2027, { weekdays: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'], holidays: [], exceptions: [] })).toBe(261)
  })

  it('toggles a weekday in week order and never leaves none', () => {
    expect(toggleWeekday(['Mon', 'Fri'], 'Wed')).toEqual(['Mon', 'Wed', 'Fri'])
    expect(toggleWeekday(['Mon', 'Fri'], 'Mon')).toEqual(['Fri'])
    expect(toggleWeekday(['Fri'], 'Fri')).toEqual(['Fri'])
  })

  it('checks values as plan.yaml allows them', () => {
    expect(hoursProblem('7.5', 9 * 60)).toBeNull()
    expect(hoursProblem('0', 0)).toMatch(/more than 0/)
    expect(hoursProblem('7.33', 0)).toMatch(/whole minutes/)
    expect(hoursProblem('16', 9 * 60)).toMatch(/midnight/)
    expect(startProblem('08:30', 8)).toBeNull()
    expect(startProblem('8:30', 8)).toMatch(/HH:MM/)
    expect(startProblem('20:00', 8)).toMatch(/midnight/)
    expect(daysPerYearProblem('220')).toBeNull()
    expect(daysPerYearProblem('367')).not.toBeNull()
    expect(dayProblem('', 'holidays', rules)).toBe('Choose a date.')
    expect(dayProblem('2027-03-26', 'holidays', rules)).toMatch(/already a holiday/)
    expect(dayProblem('2027-03-26', 'exceptions', rules)).toMatch(/cannot fall on a holiday/)
    expect(dayProblem('2027-03-06', 'holidays', rules)).toMatch(/exception/)
    expect(dayProblem('2027-04-01', 'exceptions', rules)).toBeNull()
  })
})
