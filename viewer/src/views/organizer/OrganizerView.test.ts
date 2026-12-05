import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { registry } from '@/app/registry'
import OrganizerView from './OrganizerView.vue'

afterEach(() => {
  document.body.innerHTML = ''
})

function tagged() {
  const snap = example('renovation')
  const recs = snap.requirements.records
  recs.forEach((r, i) => (r.tags = i % 2 ? ['Brief', 'Electrical'] : ['Brief', 'Finishes']))
  return snap
}

async function mountView(snap = tagged()) {
  const env = await startedContext(snap)
  const wrapper = mountWithContext(OrganizerView, env.ctx, { viewId: 'organizer' })
  await flushPromises()
  return { ...env, wrapper }
}

function dropOn(target: { trigger: (e: string, o?: object) => Promise<void> }, tag: string) {
  const data = new Map<string, string>([['text/x-planner-tag', tag]])
  const dataTransfer = { getData: (k: string) => data.get(k) ?? '', setData: () => {} }
  return target.trigger('drop', { dataTransfer })
}

describe('organizer view', () => {
  it('is registered', () => {
    expect(registry.view('organizer')).toBe(OrganizerView)
  })

  it('lists the tags and groups by the tags dropped into the bar', async () => {
    const { wrapper, ctx } = await mountView()
    const n = wrapper.findAll('[data-testid=org-item]').length
    expect(wrapper.findAll('[data-testid=org-tag]').map((t) => t.attributes('data-tag'))).toEqual(['Brief', 'Finishes', 'Electrical'])
    expect(wrapper.findAll('[data-testid=org-group]')).toHaveLength(0)

    await dropOn(wrapper.find('[data-testid=org-top]'), 'Brief')
    await dropOn(wrapper.find('[data-testid=org-spec][data-tag=Brief]'), 'Electrical')
    await dropOn(wrapper.find('[data-testid=org-spec][data-tag=Brief]'), 'Finishes')
    expect(wrapper.findAll('[data-testid=org-spec]').map((s) => `${s.attributes('data-parent')}>${s.attributes('data-tag')}`)).toEqual([
      '>Brief', 'Brief>Electrical', 'Brief>Finishes',
    ])
    expect(wrapper.findAll('[data-testid=org-group] strong').map((g) => g.text())).toEqual(['Brief', 'Electrical', 'Finishes'])
    expect(wrapper.findAll('[data-testid=org-item]')).toHaveLength(n)
    expect(ctx.prefs.get('organizerTree', [])).toEqual([
      { tag: 'Brief', children: [{ tag: 'Electrical', children: [] }, { tag: 'Finishes', children: [] }] },
    ])
    // Dropping on a group row of the list nests there too.
    await dropOn(wrapper.find('[data-testid=org-group][data-key="/Brief/Electrical"]'), 'Finishes')
    expect(wrapper.findAll('[data-testid=org-spec]').map((s) => s.attributes('data-parent'))).toEqual(['', 'Brief', 'Electrical'])

    await wrapper.find('[data-testid=org-group]').trigger('click')
    expect(wrapper.findAll('[data-testid=org-item]')).toHaveLength(0)
  })

  it('filters by clicking a tag', async () => {
    const { wrapper } = await mountView()
    const all = wrapper.findAll('[data-testid=org-item]').length
    await wrapper.find('[data-tag=Electrical]').trigger('click')
    const only = wrapper.findAll('[data-testid=org-item]').length
    expect(only).toBeLessThan(all)
    await wrapper.find('[data-tag=Electrical]').trigger('click')
    expect(wrapper.findAll('[data-testid=org-item]').length).toBe(all - only)
  })

  it('says so when there are no tags', async () => {
    const { wrapper } = await mountView(example('renovation'))
    expect(wrapper.find('[data-testid=org-no-tags]').exists()).toBe(true)
  })
})
