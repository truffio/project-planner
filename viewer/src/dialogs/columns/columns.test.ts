import { describe, expect, it } from 'vitest'
import { createPrefsStore } from '@/stores/prefs'
import {
  COLUMNS,
  COLUMN_IDS,
  DEFAULT_COLUMNS,
  DEFAULT_COLUMNS_WBS_ONLY,
  choicesFor,
  chosenColumnIds,
  isDefaultColumns,
  moveChoice,
  moveChoiceTo,
  normalizeColumns,
  visibleColumns,
  visibleOf,
} from './columns'

describe('column definitions', () => {
  it('lists every column of the wireframe, WBS number and Name fixed', () => {
    expect(COLUMN_IDS).toEqual([
      'wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'start', 'finish', 'people', 'cost', 'structure', 'status', 'taskId', 'file',
    ])
    expect(COLUMNS.filter((c) => c.fixed).map((c) => c.id)).toEqual(['wbs', 'name'])
  })

  it('has the standard set of the wireframe as default', () => {
    expect(DEFAULT_COLUMNS).toEqual(['wbs', 'name', 'sizing', 'duration', 'start', 'finish', 'status'])
  })
})

describe('normalizeColumns', () => {
  it('gives the default for a missing or unusable value', () => {
    expect(normalizeColumns(undefined)).toEqual([...DEFAULT_COLUMNS])
    expect(normalizeColumns('x')).toEqual([...DEFAULT_COLUMNS])
  })
  it('puts WBS number and Name first, drops unknown and repeated ids', () => {
    expect(normalizeColumns(['cost', 'nope', 'name', 'cost', 'effort'])).toEqual(['wbs', 'name', 'cost', 'effort'])
    expect(normalizeColumns([])).toEqual(['wbs', 'name'])
  })
})

describe('the dialog list', () => {
  it('reads like the wireframe for the default choice', () => {
    const list = choicesFor([...DEFAULT_COLUMNS])
    expect(list.map((c) => c.id)).toEqual(COLUMN_IDS)
    expect(list.filter((c) => c.checked).map((c) => c.id)).toEqual(DEFAULT_COLUMNS)
  })

  it('keeps ticked columns in their order and unticked ones next to their neighbours', () => {
    const list = choicesFor(['wbs', 'name', 'status', 'duration', 'cost'])
    expect(list.filter((c) => c.checked).map((c) => c.id)).toEqual(['wbs', 'name', 'status', 'duration', 'cost'])
    expect(list).toHaveLength(COLUMN_IDS.length)
    expect(visibleOf(list)).toEqual(['wbs', 'name', 'status', 'duration', 'cost'])
  })

  it('moves a column up and down but never above WBS number and Name', () => {
    const list = choicesFor([...DEFAULT_COLUMNS])
    const up = moveChoice(list, 'sizing', -1)
    expect(up).toBe(list) // already right below Name
    const status = moveChoice(list, 'status', -1)
    expect(status.map((c) => c.id).indexOf('status')).toBe(list.map((c) => c.id).indexOf('status') - 1)
    expect(moveChoice(list, 'wbs', 1)).toBe(list)
    expect(moveChoiceTo(list, 'file', 0).map((c) => c.id).slice(0, 3)).toEqual(['wbs', 'name', 'file'])
  })

  it('moves Status before Duration', () => {
    let list = choicesFor([...DEFAULT_COLUMNS])
    const target = list.findIndex((c) => c.id === 'duration')
    list = moveChoiceTo(list, 'status', target)
    const ids = visibleOf(list)
    expect(ids.indexOf('status')).toBeLessThan(ids.indexOf('duration'))
  })

  it('recognises the default set', () => {
    expect(isDefaultColumns(DEFAULT_COLUMNS)).toBe(true)
    expect(isDefaultColumns(['wbs', 'name'])).toBe(false)
  })
})

describe('visibleColumns (what the WBS table reads)', () => {
  it('is reactive and per folder', () => {
    const prefs = createPrefsStore({ storage: null })
    const columns = visibleColumns(prefs)
    expect(columns.value.map((c) => c.id)).toEqual(DEFAULT_COLUMNS)
    prefs.setFolder('/a')
    prefs.set('columns', ['wbs', 'name', 'cost'])
    expect(columns.value.map((c) => c.id)).toEqual(['wbs', 'name', 'cost'])
    prefs.setFolder('/b')
    expect(columns.value.map((c) => c.id)).toEqual(DEFAULT_COLUMNS)
    prefs.setFolder('/a')
    expect(columns.value.map((c) => c.id)).toEqual(['wbs', 'name', 'cost'])
  })
})

describe('one default rule for both layouts', () => {
  it('uses the layout default while nothing is stored, the stored choice in both once applied', () => {
    const prefs = createPrefsStore({ storage: null })
    prefs.setFolder('/a')
    expect(chosenColumnIds(prefs, false)).toEqual(DEFAULT_COLUMNS)
    expect(chosenColumnIds(prefs, true)).toEqual(DEFAULT_COLUMNS_WBS_ONLY)
    expect(visibleColumns(prefs, true).value.map((c) => c.id)).toEqual(DEFAULT_COLUMNS_WBS_ONLY)
    expect(isDefaultColumns([...DEFAULT_COLUMNS_WBS_ONLY], true)).toBe(true)
    expect(isDefaultColumns([...DEFAULT_COLUMNS_WBS_ONLY])).toBe(false)
    prefs.set('columns', ['wbs', 'name', 'cost'])
    expect(chosenColumnIds(prefs, false)).toEqual(['wbs', 'name', 'cost'])
    expect(chosenColumnIds(prefs, true)).toEqual(['wbs', 'name', 'cost'])
  })
})
