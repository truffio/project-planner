import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, startedContext } from '@/app/testing'
import type { Provenance, Snapshot } from '@/contract/snapshot'
import DetailsPanel from '@/dialogs/details/DetailsPanel.vue'
import { cleanupOverlays, mountOverlay, textOf } from '@/dialogs/shared/testkit'
import { describeProvenance, sourceWord } from '@/dialogs/shared/format'
import { ORIGIN_KINDS, isProposed, originAttrs, originTitle } from './origin'
import { CONFIRMED, OWNER, PROPOSED, SOURCE } from './testkit'

cleanupOverlays()

describe('origin attributes of a value element', () => {
  it('marks each kind with data-origin and says it in words (not colour alone)', () => {
    expect(ORIGIN_KINDS).toEqual(['owner', 'source', 'proposed', 'confirmed'])
    const cases: Array<[Provenance, string]> = [
      [OWNER, 'Yours · 12 Dec 2026'],
      [SOURCE, 'From the brief: brief.md §4 “the council answers within four weeks”'],
      [PROPOSED, 'Proposed by the assistant · 12 Dec 2026 — not from the brief'],
      [CONFIRMED, 'Confirmed by owner · 13 Dec 2026'],
    ]
    for (const [p, words] of cases) {
      const attrs = originAttrs(p)
      expect(attrs['data-origin']).toBe(p.kind)
      expect(attrs.title).toContain(words)
    }
  })

  it('gives nothing for a value without provenance, and no tooltip when the element has its own', () => {
    expect(originAttrs(undefined)).toEqual({})
    expect(originAttrs(null)).toEqual({})
    expect(originTitle(undefined)).toBeUndefined()
    expect(originAttrs(PROPOSED, true)).toEqual({ 'data-origin': 'proposed' })
  })

  it('only a proposed value is "proposed"', () => {
    expect(ORIGIN_KINDS.filter((kind) => isProposed({ kind }))).toEqual(['proposed'])
    expect(isProposed(undefined)).toBe(false)
  })

  it('has one rule that italicises proposed values and no other origin', () => {
    const css = readFileSync(resolve(process.cwd(), 'src/components/provenance/provenance.css'), 'utf8')
    expect(css).toMatch(/\[data-origin='proposed'\]\s*\{\s*font-style:\s*italic;/)
    expect(css).not.toMatch(/data-origin='(owner|source|confirmed)'/)
  })
})

describe('origin lines of the details (S10 element 2)', () => {
  it('says yours / from the brief: ref / proposed by the assistant: note / confirmed', () => {
    expect(describeProvenance(OWNER)).toEqual({ tone: 'owner', text: 'yours · 12 Dec 2026 · said in the chat' })
    expect(describeProvenance({ kind: 'owner' })).toEqual({ tone: 'owner', text: 'yours' })
    expect(describeProvenance(SOURCE)).toEqual({ tone: 'source', text: 'from the brief: brief.md §4 “the council answers within four weeks”' })
    expect(describeProvenance(PROPOSED)).toEqual({
      tone: 'proposed',
      text: 'proposed by the assistant · 12 Dec 2026 — not from the brief · 3 rooms × 40 h, from the floor plan',
    })
    expect(describeProvenance(CONFIRMED)).toEqual({ tone: 'confirmed', text: 'confirmed by owner · 13 Dec 2026' })
    expect(describeProvenance(undefined)).toEqual({ tone: 'none', text: 'no source recorded' })
  })

  it('the Source column words: yours, from brief, proposed, confirmed', () => {
    expect(ORIGIN_KINDS.map((kind) => sourceWord({ kind }))).toEqual(['yours', 'from brief', 'proposed', 'confirmed'])
  })

  async function panel(patch: (s: Snapshot) => void) {
    const snap = structuredClone(example('renovation'))
    patch(snap)
    const t = await startedContext(snap)
    const wrapper = mountOverlay(DetailsPanel, t.ctx)
    return {
      wrapper,
      open: async (id: string) => {
        t.ctx.commands.run('details.open', { id })
        await flushPromises()
      },
    }
  }

  it('shows the four kinds on a task: sizing, people, needs and dependencies each with its own line', async () => {
    const { wrapper, open } = await panel((s) => {
      const row = s.rows.find((r) => r.id === 'T-CATALOGUE')!
      row.inputs!.sizing!.provenance = PROPOSED
      row.inputs!.assignments![0]!.provenance = OWNER
      row.inputs!.needs![0]!.provenance = SOURCE
      s.dependencies.find((d) => d.succ === 'T-CATALOGUE')!.provenance = CONFIRMED
    })
    await open('T-CATALOGUE')
    const line = (id: string) => wrapper.get(`[data-testid="details-input-${id}"] [data-testid="details-source"]`)
    expect(line('sizing').classes()).toContain('proposed')
    expect(line('sizing').text()).toBe('proposed by the assistant · 12 Dec 2026 — not from the brief · 3 rooms × 40 h, from the floor plan')
    expect(line('people').classes()).toContain('owner')
    expect(line('people').text()).toBe('yours · 12 Dec 2026 · said in the chat')
    expect(line('needs').classes()).toContain('source')
    expect(line('needs').text()).toBe('from the brief: brief.md §4 “the council answers within four weeks”')
    expect(line('depends').classes()).toContain('confirmed')
    expect(line('depends').text()).toBe('confirmed by owner · 13 Dec 2026')
    expect(textOf(wrapper, 'details-input-sizing')).toContain('6 d')
  })

  it('shows the origin of a proposed assumption in the register details', async () => {
    const { wrapper, open } = await panel(() => {})
    await open('ASM-001')
    expect(wrapper.get('[data-testid="details-assumption"]').text()).toContain('Assumption')
    const source = wrapper.get('[data-testid="details-field-source"] [data-testid="details-source"]')
    expect(source.classes()).toContain('proposed')
    expect(source.text()).toContain('proposed by agent/claude · 3 Dec 2026')
  })
})
