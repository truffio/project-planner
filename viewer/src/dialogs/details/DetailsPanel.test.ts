import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, nextBuild, startedContext } from '@/app/testing'
import { cleanupOverlays, mountOverlay, textOf } from '../shared/testkit'
import DetailsPanel from './DetailsPanel.vue'
import { buildDetails, buildItemDetails } from './details'

cleanupOverlays()

async function setup(snapshot = example('renovation')) {
  const t = await startedContext(snapshot)
  const wrapper = mountOverlay(DetailsPanel, t.ctx)
  const open = async (id: string) => {
    t.ctx.commands.run('details.open', { id })
    await flushPromises()
  }
  const text = (testid: string) => textOf(wrapper, testid)
  return { ...t, wrapper, open, text }
}

describe('details panel', () => {
  it('is hidden until details.open, and a selection alone does not open it', async () => {
    const { wrapper, ctx, open } = await setup()
    ctx.selection.select('T-SURVEY')
    await flushPromises()
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
    await open('T-SURVEY')
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(true)
  })

  it('closes with the ✕ and with Esc', async () => {
    const { wrapper, open } = await setup()
    await open('T-SURVEY')
    await wrapper.get('[data-testid="details-close"]').trigger('click')
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
    await open('T-SURVEY')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
  })

  it('explains an effort task without people in plain words', async () => {
    const { wrapper, open, text } = await setup()
    await open('T-REWIRE')
    expect(text('details-title')).toBe('1.2.2 Electrical rewiring')
    expect(text('details-ids')).toBe('ID T-REWIRE · wbs/20-construction.yaml')
    const banner = wrapper.get('[data-testid="details-banner"]')
    expect(banner.attributes('data-code')).toBe('missing_people')
    expect(banner.text()).toContain('Not scheduled: effort task with no named people')
    // inputs as entered, each with its source
    expect(text('details-input-sizing')).toContain('120 h effort')
    expect(text('details-input-sizing')).toContain('proposed by agent/claude · 3 Dec 2026 — not from the brief')
    expect(text('details-input-needs')).toContain('Electrician × 1')
    expect(text('details-input-needs')).toContain('from the brief: brief.md §3.2 “licensed electrician”')
    expect(text('details-input-people')).toBe('— none named —')
    // each value carries data-origin as in the views (italic when proposed); no origin, no mark
    const origin = (id: string) => wrapper.get(`[data-testid="details-input-${id}"] .v`).attributes('data-origin')
    expect(origin('sizing')).toBe('proposed')
    expect(origin('needs')).toBe('source')
    expect(origin('people')).toBeUndefined()
    // results
    expect(text('details-result-dates')).toContain('—')
    expect(text('details-result-dates')).toContain('Not scheduled — people missing')
    expect(text('details-result-effort')).toBe('15.00 person-days')
    expect(text('details-result-cost')).toContain('no named people, no rate')
    expect(wrapper.find('[data-testid="details-people"]').exists()).toBe(false)
  })

  it('shows a source-derived task with its reference, results and per-person cost adding up', async () => {
    const { wrapper, open, text } = await setup()
    await open('T-SURVEY')
    expect(wrapper.find('[data-testid="details-banner"]').exists()).toBe(false)
    expect(text('details-input-sizing')).toContain('5 d')
    expect(text('details-input-sizing')).toContain('from the brief: brief.md §2.1 “a five-day survey of the existing building”')
    expect(text('details-input-people')).toContain('Ana Ruiz 100%')
    expect(text('details-input-people')).toContain('proposed by agent/claude')
    expect(text('details-result-dates')).toBe('Mon 1 Mar 2027 09:00 → Fri 5 Mar 2027 17:00')
    expect(text('details-result-duration')).toBe('5.00 working days (5 calendar days)')
    expect(text('details-result-effort')).toBe('5.00 person-days')
    expect(text('details-result-cost')).toBe('$4,200.00')
    const person = wrapper.get('[data-testid="details-person"]').text().replace(/\s+/g, ' ')
    expect(person).toContain('Ana Ruiz 100%')
    expect(person).toContain('5.00')
    expect(person).toContain('$840.00')
    expect(person).toContain('$4,200.00')
    expect(text('details-people')).toContain('Work (person-days)')
    expect(text('details-people')).toContain('Rate (per person-day)')
    expect(text('details-total')).toBe('$4,200.00')
    expect(wrapper.find('[data-testid="details-requirements"]').exists()).toBe(false) // no links to requirements (D49)
    expect(text('details-file')).toBe('wbs/10-design.yaml')
    expect(text('details-objective')).toBe('Record the condition of the existing building.')
  })

  it('shows proposed and confirmed provenance, dependencies with lag, deliverables, overload banner', async () => {
    const { wrapper, open, text } = await setup()
    await open('T-FURNITURE')
    expect(text('details-input-sizing')).toContain('4 d')
    expect(text('details-input-sizing')).toContain('confirmed by owner · 2 Dec 2026')
    expect(wrapper.get('[data-testid="details-banner"]').text()).toContain('Jo Okafor is loaded at 130%')
    expect(text('details-deliverables')).toContain('DL-01')
    expect(text('details-deliverables')).toContain('Reopened library')

    await open('T-CATALOGUE')
    expect(text('details-input-depends')).toContain('SS with 1.3.1 Furniture installation + 2 d')
    expect(text('details-input-depends')).toContain('proposed by agent/claude')
    expect(text('details-input-needs')).toContain('IT technician × 1')
  })

  it('explains an assumption and a task without sizing', async () => {
    const { open, text } = await setup()
    await open('T-PERMIT-WAIT')
    expect(text('details-input-assumptions')).toContain('The council does not ask for changes.')
    await open('T-STRIP')
    expect(text('details-input-sizing')).toBe('— not given —')
    expect(text('details-result-dates')).toContain('Not scheduled — sizing missing')
  })

  it('follows a new snapshot and closes by itself when the row is gone', async () => {
    const { wrapper, open, text, service, ctx } = await setup()
    await open('T-SURVEY')
    service.serve(
      nextBuild(example('renovation'), 2, (s) => {
        s.rows.find((r) => r.id === 'T-SURVEY')!.name = 'Site survey (renamed)'
      }),
    )
    await ctx.snapshot.refresh()
    expect(text('details-title')).toBe('1.1.1 Site survey (renamed)')
    service.serve(nextBuild(example('renovation'), 3, (s) => void (s.rows = s.rows.filter((r) => r.id !== 'T-SURVEY'))))
    await ctx.snapshot.refresh()
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
  })

  it('has no way to edit anything', async () => {
    const { wrapper, open } = await setup()
    await open('T-SURVEY')
    expect(wrapper.find('input, textarea, select, [contenteditable]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="details-edit-note"]').text()).toContain('edit wbs/10-design.yaml')
  })

  it('builds the content for a group with only results', async () => {
    const snap = example('renovation')
    const byId = new Map(snap.rows.map((r) => [r.id, r]))
    const model = buildDetails(snap, 'G-BUILD', (id) => byId.get(id))!
    expect(model.inputs.map((l) => l.id)).not.toContain('sizing')
    expect(model.results.find((l) => l.id === 'cost')!.entries[0]!.text).toMatch(/\*$/)
    expect(buildDetails(snap, 'nope', (id) => byId.get(id))).toBeNull()
  })
})

describe('details of a sprint backlog item', () => {
  it('opens on a backlog item id: kind, estimate with its source, sprint', async () => {
    const { wrapper, open, text } = await setup(example('sprints'))
    await open('SF-131')
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(true)
    expect(text('details-title')).toBe('SF-131 Patron login')
    expect(text('details-input-kind')).toContain('Sub-feature in F-13 Patron account')
    expect(text('details-input-estimate')).toContain('72 h = 9 pd')
    expect(text('details-result-sprint')).toBe('Placed in sprint A1')
  })

  it('says when an item has no estimate; null for an unknown id', () => {
    const snap = example('sprints')
    const m = buildItemDetails(snap, 'SF-313')!
    expect(m.inputs.find((l) => l.id === 'estimate')!.entries[0]!.text).toContain('none')
    expect(buildItemDetails(snap, 'nope')).toBeNull()
  })
})

describe('details of a requirement or assumption (S8)', () => {
  it('lists ID, Level, Requirement type, Statement, Source, Status, Rationale, the other fields and the tags', async () => {
    const { wrapper, open, text } = await setup()
    await open('L1-ELC-021')
    expect(wrapper.get('[data-testid="details-panel"]').attributes('data-kind')).toBe('requirement')
    expect(text('details-title')).toBe('L1-ELC-021')
    const labels = wrapper.findAll('[data-testid="details-fields"] dt').map((d) => d.text())
    expect(labels).toEqual(['ID', 'Level', 'Requirement type', 'Statement', 'Source', 'Status', 'Rationale', 'Verification'])
    expect(text('details-field-id')).toContain('L1-ELC-021')
    expect(wrapper.find('[data-testid="details-locked"]').exists()).toBe(true)
    expect(text('details-field-level')).toBe('L1')
    expect(text('details-field-requirement_type')).toBe('Functional')
    expect(text('details-field-statement')).toBe('Every study desk shall have a power outlet.')
    expect(text('details-field-source')).toContain('proposed by agent/claude')
    expect(text('details-field-status')).toBe('Draft')
    expect(text('details-field-rationale')).toBe('—')
    expect(text('details-field-field-verification')).toBe('Inspection')
    expect(text('details-tag-origin')).toBe('Agent')
    expect(text('details-tag-category')).toBe('—')
  })

  it('shows the source reference and quote, and marks an assumption', async () => {
    const { open, text } = await setup()
    await open('L1-LIB-010')
    expect(text('details-field-source')).toContain('brief.md')
    expect(text('details-field-source')).toContain('“seating for 80”')
    await open('ASM-001')
    expect(text('details-assumption')).toContain('Assumption')
    expect(text('details-field-level')).toBe('—')
  })

  it('has no task or coverage content and nothing to edit', async () => {
    const { wrapper, open } = await setup()
    await open('L1-LIB-010')
    expect(wrapper.text()).not.toMatch(/task|coverage|implemented/i)
    expect(wrapper.find('input, textarea, select, [contenteditable]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="details-edit-note"]').text()).toContain('requirements.yaml')
  })

  it('closes when the requirement is gone from a newer snapshot', async () => {
    const { wrapper, open, service, ctx } = await setup()
    await open('L1-LIB-010')
    service.serve(
      nextBuild(example('renovation'), 2, (s) => {
        s.requirements.records = s.requirements.records.filter((r) => r.id !== 'L1-LIB-010')
      }),
    )
    await ctx.snapshot.refresh()
    expect(wrapper.find('[data-testid="details-panel"]').exists()).toBe(false)
  })

  it('draws a registered field editor in place of the text', async () => {
    const { defineComponent, h } = await import('vue')
    const { registerRequirementPanelParts } = await import('./fieldEditor')
    registerRequirementPanelParts({ fieldEditor: defineComponent({ props: ['field', 'value'], setup: (p) => () => h('input', { 'data-testid': `ed-${p.field}`, value: p.value }) }) })
    try {
      const { wrapper, open } = await setup()
      await open('L1-LIB-010')
      expect(wrapper.find('[data-testid="ed-statement"]').exists()).toBe(true)
      expect(wrapper.find('[data-testid="ed-level"]').exists()).toBe(true)
      expect(wrapper.find('[data-testid="ed-id"]').exists()).toBe(false) // the ID is never edited
    } finally {
      registerRequirementPanelParts({ fieldEditor: null })
    }
  })
})
