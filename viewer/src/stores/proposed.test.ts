import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, nextBuild, startedContext } from '@/app/testing'
import { proposedList, withProposed } from '@/components/provenance/testkit'
import { fieldLabel, proposedEntries, proposedFor } from './proposed'

describe('proposed entries', () => {
  it('has none for no snapshot, no list or an empty one', () => {
    expect(proposedEntries(null)).toEqual([])
    expect(proposedEntries(example('renovation'))).toEqual([])
    expect(proposedEntries(withProposed(example('renovation'), []))).toEqual([])
  })

  it('keeps the snapshot order and gives item, field and value, with the WBS number of a row', () => {
    const entries = proposedEntries(withProposed(example('renovation')))
    expect(entries).toHaveLength(7)
    expect(entries.map((e) => e.item)).toEqual(['T-DESIGN', 'T-REWIRE', 'T-CARPENTRY', 'T-CATALOGUE', 'P-CARP', 'ASM-001', 'L1-ELC-021'])
    expect(entries[0]).toMatchObject({ label: '1.1.2', name: 'Architectural design', field: 'effort', value: '80h', itemKind: 'row' })
    expect(entries[3]).toMatchObject({ label: '1.3.2', field: 'depends on T-FURNITURE', value: 'SS +2d' })
    expect(entries[4]).toMatchObject({ label: 'P-CARP', field: 'rate', value: '87.5', itemKind: 'person' })
    expect(entries[5]).toMatchObject({ label: 'ASM-001', field: 'text', itemKind: 'requirement' })
    expect(new Set(entries.map((e) => e.key)).size).toBe(7)
  })

  it('says a field in words', () => {
    expect(fieldLabel('hourly_rate', 'person')).toBe('rate')
    expect(fieldLabel('sprint_length', 'row')).toBe('sprint length')
    expect(fieldLabel('people:P-ANA', 'row')).toBe('person P-ANA')
    expect(fieldLabel('needs:Electrician', 'row')).toBe('need Electrician')
    expect(fieldLabel('after', 'row')).toBe('dependencies')
    expect(fieldLabel('estimate', 'backlog_item')).toBe('estimate')
    expect(fieldLabel('something_new', 'row')).toBe('something_new')
  })
})

describe('proposed store', () => {
  it('counts the list and follows each new snapshot', async () => {
    const t = await startedContext(withProposed(example('renovation')))
    const store = proposedFor(t.ctx)
    expect(store.count.value).toBe(7)
    expect(proposedFor(t.ctx)).toBe(store)

    // three confirmed: the next snapshot has four left
    t.service.serve(nextBuild(withProposed(example('renovation'), proposedList().slice(3)), 2))
    await t.ctx.snapshot.refresh()
    expect(store.count.value).toBe(4)
    expect(store.entries.value.map((e) => e.item)).toEqual(['T-CATALOGUE', 'P-CARP', 'ASM-001', 'L1-ELC-021'])

    // a value corrected in the viewer: the line leaves, nothing else is asked
    t.service.serve(nextBuild(withProposed(example('renovation'), proposedList().slice(4)), 3))
    await t.ctx.snapshot.refresh()
    expect(store.count.value).toBe(3)

    t.service.serve(nextBuild(example('renovation'), 4))
    await t.ctx.snapshot.refresh()
    expect(store.count.value).toBe(0)
  })

  it('selects the item in every view and opens the details of a row, a backlog item or a requirement', async () => {
    const t = await startedContext(withProposed(example('renovation')))
    const store = proposedFor(t.ctx)
    const opened: string[] = []
    let closed = 0
    t.ctx.commands.on('details.open', (p) => opened.push(p.id))
    t.ctx.commands.on('details.close', () => closed++)

    store.select(store.entries.value[1]!)
    await flushPromises()
    expect(t.ctx.selection.selectedId.value).toBe('T-REWIRE')
    expect(t.ctx.selection.revealRequest.value?.id).toBe('T-REWIRE')
    expect(opened).toEqual(['T-REWIRE'])

    store.select(store.entries.value[5]!)
    expect(t.ctx.selection.selectedId.value).toBe('ASM-001')
    expect(opened).toEqual(['T-REWIRE', 'ASM-001'])

    // a person has no details panel: selected only, and an open panel is closed
    store.select(store.entries.value[4]!)
    expect(t.ctx.selection.selectedId.value).toBe('P-CARP')
    expect(opened).toHaveLength(2)
    expect(closed).toBe(1)
  })

  it('expands the collapsed groups above a chosen row', async () => {
    const t = await startedContext(withProposed(example('renovation')))
    t.ctx.viewport.collapseAll()
    expect(t.ctx.viewport.collapsed.value.has('G-BUILD')).toBe(true)
    proposedFor(t.ctx).select({ item: 'T-REWIRE', itemKind: 'row' })
    expect(t.ctx.viewport.collapsed.value.has('G-BUILD')).toBe(false)
  })
})
