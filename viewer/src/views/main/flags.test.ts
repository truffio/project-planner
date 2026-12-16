import { describe, expect, it } from 'vitest'
import type { Flag, Row } from '@/contract/snapshot'
import { shownFlags, waitsForInput } from './flags'
import { statusCell } from './columns'

const flag = (code: Flag['code'], severity: Flag['severity'], label: string): Flag => ({ code, severity, label, text: label })
const row = (...flags: Flag[]): Row => ({ flags }) as unknown as Row

describe('the main view says nothing about input not entered yet (#347, #348)', () => {
  it('leaves out gaps, incomplete groups and tasks waiting for an undated predecessor', () => {
    for (const r of [
      row(flag('missing_sizing', 'gap', 'sizing')),
      row(flag('missing_people', 'gap', 'people')),
      row(flag('missing_rate', 'gap', 'rate')),
      row(flag('incomplete', 'info', 'incomplete')),
      row(flag('blocked', 'warning', 'blocked')),
    ]) {
      expect(shownFlags(r)).toEqual([])
      expect(statusCell(r).text).toBe('')
      expect(waitsForInput(r)).toBe(true)
    }
  })

  it('keeps real problems of entered data', () => {
    const loop = row(flag('cycle', 'warning', 'loop'))
    expect(statusCell(loop)).toMatchObject({ text: '⚠ loop', className: 'flag' })
    expect(waitsForInput(loop)).toBe(false)
    const over = row(flag('overload', 'warning', '130%'), flag('missing_rate', 'gap', 'rate'))
    expect(statusCell(over).text).toBe('⚠ 130%')
  })
})
