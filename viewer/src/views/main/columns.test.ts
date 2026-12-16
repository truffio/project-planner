import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { DEFAULT_COLUMNS_WBS_ONLY } from '@/dialogs/columns/columns'
import { COLUMN_BY_ID, resolveColumns } from './columns'
import { formatDate, formatDays, formatMoney } from './format'
import { buildModel } from './model'

const prefsWith = (value: unknown) => ({ get: <T>(_k: string, fallback: T) => (value === undefined ? fallback : (value as T)) })

describe('column choice (T12 ids and rules)', () => {
  it('uses main-pc.svg columns by default, and the wider set in WBS only', () => {
    expect(resolveColumns(prefsWith(undefined), false).map((c) => c.id)).toEqual(['wbs', 'name', 'sizing', 'duration', 'start', 'finish', 'status'])
    expect(resolveColumns(prefsWith(undefined), true).map((c) => c.id)).toEqual(DEFAULT_COLUMNS_WBS_ONLY)
  })

  it('follows a stored choice in both layouts, WBS number and Name always first, unknown ids dropped', () => {
    const stored = ['cost', 'name', 'bogus', 'taskId', 'cost']
    expect(resolveColumns(prefsWith(stored), false).map((c) => c.id)).toEqual(['wbs', 'name', 'cost', 'taskId'])
    expect(resolveColumns(prefsWith(stored), true).map((c) => c.id)).toEqual(['wbs', 'name', 'cost', 'taskId'])
  })
})

describe('cells', () => {
  const m = buildModel(example('renovation'))
  const row = (id: string) => m.rows[m.indexById.get(id)!]!
  const cell = (col: string, id: string) => COLUMN_BY_ID.get(col)!.cell(row(id), m)

  it('shows sizing as entered, durations, dates and flags as main-pc.svg', () => {
    expect(cell('sizing', 'T-DESIGN').text).toBe('80 h effort')
    expect(cell('sizing', 'T-STRIP').text).toBe('—')
    expect(cell('duration', 'T-SURVEY').text).toBe('5.00')
    expect(cell('duration', 'M-PERMIT-SUB').text).toBe('0')
    expect(cell('start', 'T-SURVEY').text).toBe('Mon 1 Mar')
    expect(cell('finish', 'T-STRIP').text).toBe('—')
    // Input not entered yet is no warning (#348): no sizing, and the group incomplete because of it.
    expect(cell('status', 'T-STRIP').text).toBe('')
    expect(cell('status', 'G-BUILD').text).toBe('')
    expect(cell('status', 'T-FURNITURE').text).toBe('⚠ 130%')
  })

  it('shows people, needs, waiting tasks, cost and source as wbs-only-pc.svg', () => {
    expect(cell('people', 'T-SURVEY').text).toBe('A. Ruiz 100%')
    expect(cell('people', 'T-REWIRE').text).toBe('Electrician ×1 (need)')
    expect(cell('people', 'T-PERMIT-WAIT').text).toBe('— (waiting)')
    expect(cell('people', 'T-CARPENTRY').text).toBe('Carpenter ×2')
    expect(cell('cost', 'T-SURVEY').text).toBe('$4,200.00')
    expect(cell('cost', 'G-ALL').text).toBe('$37,072.00*')
    expect(cell('cost', 'T-STRIP').text).toBe('—')
    expect(cell('source', 'T-SURVEY').text).toBe('from brief')
    expect(cell('source', 'T-DESIGN')).toMatchObject({ text: 'proposed', className: 'strong' })
    expect(cell('taskId', 'T-SURVEY').text).toBe('T-SURVEY')
  })

  it('describes sprint series and tracks', () => {
    const s = buildModel(example('sprints'))
    const c = (col: string, id: string) => COLUMN_BY_ID.get(col)!.cell(s.rows[s.indexById.get(id)!]!, s)
    expect(c('name', 'S-DEV').text).toBe('Development sprints · 2 wk · 2 tracks')
    expect(c('name', 'TR-A').text).toBe('Track A — Team A (3 people)')
    expect(c('duration', 'TR-A').text).toBe('7 sprints')
  })
})

describe('format', () => {
  it('pads days, names dates (year only when it differs) and formats money', () => {
    expect(formatDays('66.2')).toBe('66.20')
    expect(formatDays(null)).toBe('—')
    expect(formatDate('2028-01-03T09:00', 2027)).toBe('Mon 3 Jan 2028')
    expect(formatMoney('1234.5', 'EUR')).toBe('€1,234.50')
    expect(formatMoney('10', 'XYZ1')).toBe('10.00 XYZ1')
  })
})
