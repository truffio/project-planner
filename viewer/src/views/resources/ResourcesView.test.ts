import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import type { Snapshot } from '@/contract/snapshot'
import { needLines, resourceLines, summary } from './model'
import ResourcesView from './ResourcesView.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

/** The renovation example with one more person, who has no rate and no task. */
function plan(): Snapshot {
  const snap = structuredClone(example('renovation'))
  snap.people.push({ id: 'P-LEE', name: 'Lee', role: null, count: 1, hourly_rate: null, rate: null, file: 'plan.yaml', fingerprint: '0123456789ab' })
  return snap
}

async function open(options: { token?: boolean; answer?: (body: Record<string, unknown>) => Response } = {}) {
  const sent: Record<string, unknown>[] = []
  const fetchImpl = vi.fn(async (_url: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>
    sent.push(body)
    return options.answer ? options.answer(body) : reply(200, { ok: true })
  })
  const t = await startedContext(plan(), { edits: { token: () => (options.token === false ? null : 'tok'), fetchImpl: fetchImpl as unknown as typeof fetch } })
  const wrapper = mountWithContext(ResourcesView, t.ctx, { viewId: 'resources' }, {})
  document.body.appendChild(wrapper.element)
  mounted.push(wrapper)
  await flushPromises()
  const row = (id: string) => wrapper.find(`[data-testid="resources-row"][data-id="${id}"]`)
  return { ...t, wrapper, sent, row }
}

describe('resources model', () => {
  it('lists people with their rate gap, tasks and peak, and the needs apart', () => {
    const snap = plan()
    const lines = resourceLines(snap.people, snap.loading, snap.rows)
    const byId = new Map(lines.map((l) => [l.person.id, l]))
    expect(byId.get('P-OKAFOR')).toMatchObject({ missingRate: false, peak: '130', overloaded: true, removable: false })
    expect(byId.get('P-OKAFOR')!.tasks.map((t) => t.id).sort()).toEqual(['T-CATALOGUE', 'T-FURNITURE'])
    expect(byId.get('P-CARP')!.source?.tone).toBe('proposed')
    expect(byId.get('P-LEE')).toMatchObject({ missingRate: true, source: null, tasks: [], peak: null, removable: true })
    expect(summary(lines)).toBe('4 people · 1 without a rate')
    expect(needLines(snap.loading, snap.rows).map((n) => n.role)).toEqual(['Electrician', 'IT technician'])
  })
})

describe('resources view', () => {
  it('shows every person, the missing rate as a gap, and the staffing needs', async () => {
    const { wrapper, row } = await open()
    expect(wrapper.findAll('[data-testid="resources-row"]')).toHaveLength(4)
    expect(row('P-LEE').find('[data-testid="resources-missing-rate"]').exists()).toBe(true)
    expect(row('P-RUIZ').find('[data-testid="resources-rate"]').text()).toContain('105')
    expect(row('P-OKAFOR').find('[data-testid="resources-peak"]').classes()).toContain('over')
    expect(wrapper.findAll('[data-testid="resources-need"]')).toHaveLength(2)
    expect(wrapper.find('[data-testid="resources-summary"]').text()).toBe('4 people · 1 without a rate')
  })

  it('edits a cell: click, type, Enter sends set_person with the fingerprint', async () => {
    const { row, sent } = await open()
    await row('P-LEE').find('[data-testid="resources-rate"]').trigger('click')
    await flushPromises()
    const input = row('P-LEE').find('[data-testid="resources-editor"]')
    await input.setValue('48')
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(sent).toEqual([{ token: 'tok', op: 'set_person', id: 'P-LEE', fingerprint: '0123456789ab', field: 'hourly_rate', value: '48' }])
  })

  describe('when the person changes while the owner types (#389)', () => {
    /** Type `text` (or nothing) as Lee's rate, let the plan change, then press Enter; gives what was sent. */
    async function during(text: string | null, change: (lee: Snapshot['people'][number]) => void) {
      const { row, sent, service, ctx } = await open()
      await row('P-LEE').find('[data-testid="resources-rate"]').trigger('click')
      await flushPromises()
      const input = () => row('P-LEE').find<HTMLInputElement>('[data-testid="resources-editor"]')
      if (text !== null) await input().setValue(text)
      const snap = plan()
      snap.meta.snapshot_id = 'next'
      const lee = snap.people.find((p) => p.id === 'P-LEE')!
      lee.fingerprint = 'bbbbbbbbbbbb'
      change(lee)
      service.serve(snap)
      service.emit('ready', { snapshot_id: 'next', state: snap.meta.state } as never)
      await flushPromises()
      expect(ctx.snapshot.snapshot.value!.meta.snapshot_id).toBe('next')
      if (text !== null) expect(input().element.value).toBe(text)
      await input().trigger('keydown', { key: 'Enter' })
      await flushPromises()
      return sent
    }

    it('names the state the owner started from when that value changed, so it is not overwritten', async () => {
      const sent = await during('48', (lee) => (lee.hourly_rate = '52'))
      expect(sent).toMatchObject([{ value: '48', fingerprint: '0123456789ab' }])
    })

    it('saves as usual when something else of the person changed', async () => {
      const sent = await during('48', (lee) => (lee.role = 'Plumber'))
      expect(sent).toMatchObject([{ value: '48', fingerprint: 'bbbbbbbbbbbb' }])
    })

    it('sends nothing when the owner typed nothing', async () => {
      expect(await during(null, (lee) => (lee.hourly_rate = '52'))).toEqual([])
    })
  })

  it('Escape cancels, and an unchanged value sends nothing', async () => {
    const { row, sent } = await open()
    await row('P-LEE').find('[data-testid="resources-name"]').trigger('click')
    await flushPromises()
    const input = row('P-LEE').find('[data-testid="resources-editor"]')
    await input.setValue('Leo')
    await input.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(row('P-LEE').find('[data-testid="resources-editor"]').exists()).toBe(false)
    await row('P-LEE').find('[data-testid="resources-name"]').trigger('click')
    await flushPromises()
    await row('P-LEE').find('[data-testid="resources-editor"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(sent).toEqual([])
  })

  it('refuses a negative rate before sending', async () => {
    const { wrapper, row, sent } = await open()
    await row('P-RUIZ').find('[data-testid="resources-rate"]').trigger('click')
    await flushPromises()
    await row('P-RUIZ').find('[data-testid="resources-editor"]').setValue('-5')
    await row('P-RUIZ').find('[data-testid="resources-editor"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(sent).toEqual([])
    expect(wrapper.find('[data-testid="resources-problem"]').text()).toMatch(/0 or more/)
  })

  it('adds a person with only what was typed', async () => {
    const { wrapper, sent, ctx } = await open({ answer: () => reply(200, { ok: true, created_id: 'P-GRACE', fingerprint: 'aaaaaaaaaaaa' }) })
    await wrapper.find('[data-testid="resources-add"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-testid="resources-add-name"]').setValue('  Grace  ')
    await wrapper.find('[data-testid="resources-add-save"]').trigger('click')
    await flushPromises()
    expect(sent).toEqual([{ token: 'tok', op: 'add_person', name: 'Grace' }])
    expect(wrapper.find('[data-testid="resources-add-row"]').exists()).toBe(false)
    expect(ctx.selection.selectedId.value).toBe('P-GRACE')
  })

  it('removes only a person no task names, after a confirmation', async () => {
    const { row, sent } = await open()
    expect(row('P-RUIZ').find('[data-testid="resources-remove"]').attributes('disabled')).toBeDefined()
    await row('P-LEE').find('[data-testid="resources-remove"]').trigger('click')
    await row('P-LEE').find('[data-testid="resources-remove-confirm"]').trigger('click')
    await flushPromises()
    expect(sent).toEqual([{ token: 'tok', op: 'delete_person', id: 'P-LEE', fingerprint: '0123456789ab' }])
  })

  it('shows a conflict with what was typed', async () => {
    const { wrapper, row } = await open({ answer: () => reply(409, { conflict: { item: { kind: 'person', id: 'P-LEE' }, yours: '48', theirs: null } }) })
    await row('P-LEE').find('[data-testid="resources-rate"]').trigger('click')
    await flushPromises()
    await row('P-LEE').find('[data-testid="resources-editor"]').setValue('48')
    await row('P-LEE').find('[data-testid="resources-editor"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(wrapper.find('[data-testid="plan-conflict"]').text()).toContain('Lee (P-LEE)')
    expect(wrapper.find('[data-testid="plan-conflict-yours"]').text()).toBe('48')
  })

  it('is read-only without an edit token', async () => {
    const { wrapper } = await open({ token: false })
    expect(wrapper.find('[data-testid="resources-readonly"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="resources-add"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="resources-remove"]').exists()).toBe(false)
    expect(wrapper.find('button[data-testid="resources-name"]').exists()).toBe(false)
  })
})
