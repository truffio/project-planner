import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { CONFIRMED, OWNER, PROPOSED, SOURCE } from '@/components/provenance/testkit'
import type { Snapshot } from '@/contract/snapshot'
import ResourcesView from './ResourcesView.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

/** Four people, one rate of each origin kind, and one with no rate (a gap, so no origin). */
function plan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  const [ruiz, okafor, carp] = snap.people
  ruiz!.provenance = OWNER
  okafor!.provenance = SOURCE
  carp!.provenance = PROPOSED
  snap.people.push({ id: 'P-CONF', name: 'Con', role: null, count: 1, hourly_rate: '50', rate: '400', file: 'plan.yaml', provenance: CONFIRMED })
  snap.people.push({ id: 'P-LEE', name: 'Lee', role: null, count: 1, hourly_rate: null, rate: null, file: 'plan.yaml', provenance: PROPOSED })
  return snap
}

async function open() {
  const t = await startedContext(plan())
  const wrapper = mountWithContext(ResourcesView, t.ctx, { viewId: 'resources' })
  document.body.appendChild(wrapper.element)
  mounted.push(wrapper)
  await flushPromises()
  const row = (id: string) => wrapper.get(`[data-testid="resources-row"][data-id="${id}"]`)
  return { ...t, wrapper, row }
}

describe('resources: origin of a rate', () => {
  it('marks the rate, the rate per unit and the rate source with the origin kind', async () => {
    const { row } = await open()
    const expected: Array<[string, string]> = [
      ['P-RUIZ', 'owner'],
      ['P-OKAFOR', 'source'],
      ['P-CARP', 'proposed'],
      ['P-CONF', 'confirmed'],
    ]
    for (const [id, kind] of expected) {
      expect(row(id).get('[data-testid="resources-rate-value"]').attributes('data-origin')).toBe(kind)
      expect(row(id).get('[data-testid="resources-rate-unit"]').attributes('data-origin')).toBe(kind)
      expect(row(id).get('[data-testid="resources-source"]').attributes('data-origin')).toBe(kind)
    }
  })

  it('says it in words, and a missing rate has no origin (it is a gap)', async () => {
    const { row } = await open()
    expect(row('P-CARP').get('[data-testid="resources-rate-value"]').attributes('title')).toContain('Proposed by the assistant')
    expect(row('P-CARP').get('[data-testid="resources-source"]').text()).toContain('proposed by the assistant')
    expect(row('P-RUIZ').get('[data-testid="resources-source"]').text()).toContain('yours')
    const lee = row('P-LEE')
    expect(lee.find('[data-testid="resources-missing-rate"]').exists()).toBe(true)
    expect(lee.find('[data-origin]').exists()).toBe(false)
  })
})
