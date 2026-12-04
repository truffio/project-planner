import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { registry } from '@/app/registry'
import RequirementsView from './RequirementsView.vue'

afterEach(() => {
  document.body.innerHTML = ''
})

async function mountView(snap = example('renovation')) {
  const env = await startedContext(snap)
  const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' })
  await flushPromises()
  return { ...env, wrapper }
}
const ids = (w: Awaited<ReturnType<typeof mountView>>['wrapper'], sel = '[role=treeitem]') => w.findAll(sel).map((r) => r.attributes('data-id'))

describe('registration', () => {
  it('registers the requirements view', () => {
    expect(registry.view('requirements')).toBe(RequirementsView)
  })
})

describe('tree', () => {
  it('shows needs, requirements and tasks with flags and summary', async () => {
    const { wrapper } = await mountView()
    expect(ids(wrapper).slice(0, 5)).toEqual(['N-001', 'L0-LIB-001', 'L1-LIB-010', 'T-CARPENTRY', 'T-FURNITURE'])
    expect(wrapper.findAll('[data-testid=req-flag]')).toHaveLength(1)
    expect(wrapper.find('[data-id=L1-LIB-011]').text()).toContain('⚠ no task')
    expect(wrapper.find('[data-id=L1-ELC-021]').text()).toContain('proposed')
    expect(wrapper.get('[data-testid=req-summary]').text()).toContain('3 needs · 7 requirements · 1 without task · 2 tasks without requirement')
    expect(wrapper.get('[data-testid=req-without]').text()).toContain('Permit approval wait')
  })
  it('collapses and expands', async () => {
    const { wrapper } = await mountView()
    const before = ids(wrapper).length
    await wrapper.get('[data-id=N-001] [data-testid=req-toggle]').trigger('click')
    expect(ids(wrapper).length).toBeLessThan(before)
    expect(ids(wrapper)).not.toContain('L0-LIB-001')
    await wrapper.get('[data-id=N-001] [data-testid=req-toggle]').trigger('click')
    expect(ids(wrapper)).toHaveLength(before)
  })
  it('expand all / collapse all commands', async () => {
    const { wrapper, ctx } = await mountView()
    const before = ids(wrapper).length
    ctx.commands.run('tree.collapseAll')
    await flushPromises()
    expect(ids(wrapper)).toEqual(['N-001', 'N-002', 'N-003'])
    ctx.commands.run('tree.expandAll')
    await flushPromises()
    expect(ids(wrapper)).toHaveLength(before)
  })
  it('shows a message without requirements', async () => {
    const snap = example('renovation')
    snap.requirements = { files: [], records: [], tasks_without_requirement: [] }
    const { wrapper } = await mountView(snap)
    expect(wrapper.get('[data-testid=req-empty]').text()).toContain('No requirements')
  })
})

describe('coverage filter', () => {
  it('shows only items without coverage, other rows as path context', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-testid=req-filter]').setValue(true)
    expect(ids(wrapper)).toEqual(['N-001', 'L0-LIB-001', 'L1-LIB-011'])
    expect(wrapper.findAll('[data-uncovered=true]').map((r) => r.attributes('data-id'))).toEqual(['L1-LIB-011'])
    // the informational list is not a warning and stays
    expect(wrapper.find('[data-testid=req-without]').exists()).toBe(true)
    expect(wrapper.find('[data-testid=req-without]').classes()).not.toContain('flag')
  })
  it('says so when everything is covered', async () => {
    const snap = example('renovation')
    for (const r of snap.requirements.records) r.uncovered = false
    const { wrapper } = await mountView(snap)
    await wrapper.get('[data-testid=req-filter]').setValue(true)
    expect(ids(wrapper)).toEqual([])
    expect(wrapper.find('[data-testid=req-none]').exists()).toBe(true)
  })
})

describe('detail pane', () => {
  it('shows the record fields', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-id=L1-ELC-020]').trigger('click')
    const field = (n: string) => wrapper.get(`[data-testid=req-detail] [data-field=${n}]`).text()
    expect(field('type')).toBe('Functional')
    expect(field('statement')).toBe('Reading room wiring shall meet current code.')
    expect(field('parents')).toBe('L0-ELC-001')
    expect(field('source')).toBe('N-002 · brief.md §3.2')
    expect(field('status')).toBe('Draft')
    expect(field('children')).toBe('—')
    expect(field('tasks')).toContain('Electrical rewiring')
    expect(field('file')).toBe('requirements/L1.md')
  })
  it('flags an uncovered record and follows parent links', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-id=L1-LIB-011]').trigger('click')
    expect(wrapper.get('[data-field=tasks]').text()).toContain('no task')
    await wrapper.get('[data-field=parents] a').trigger('click')
    expect(wrapper.get('[data-testid=req-detail] h2').text()).toBe('L0-LIB-001')
  })
  it('does not touch the shared selection for a record', async () => {
    const { wrapper, ctx } = await mountView()
    await wrapper.get('[data-id=L0-LIB-001]').trigger('click')
    expect(ctx.selection.selectedId.value).toBeNull()
    expect(wrapper.get('[data-id=L0-LIB-001]').classes()).toContain('selected')
  })
})

describe('selection sync', () => {
  it('selecting a task here selects it in the shared store', async () => {
    const { wrapper, ctx } = await mountView()
    await wrapper.get('[data-id=T-CARPENTRY]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-CARPENTRY')
    expect(ctx.selection.revealRequest.value?.id).toBe('T-CARPENTRY')
    expect(wrapper.get('[data-id=T-CARPENTRY]').classes()).toContain('selected')
  })
  it('a task selected elsewhere is revealed here, past collapsed groups and the filter', async () => {
    const { wrapper, ctx } = await mountView()
    await wrapper.get('[data-id=N-002] [data-testid=req-toggle]').trigger('click')
    await wrapper.get('[data-testid=req-filter]').setValue(true)
    expect(ids(wrapper)).not.toContain('T-REWIRE')
    ctx.selection.select('T-REWIRE', { reveal: true })
    await flushPromises()
    expect(ids(wrapper)).toContain('T-REWIRE')
    expect(wrapper.findAll('[data-id=T-REWIRE]').every((r) => r.classes().includes('selected'))).toBe(true)
    expect(wrapper.get('[data-testid=req-detail]').text()).toContain('Electrical rewiring')
    expect(wrapper.get('[data-field=requirements]').text()).toContain('L1-ELC-020')
  })
  it('a plain selection elsewhere also shows it, and a task without requirement is informational', async () => {
    const { wrapper, ctx } = await mountView()
    ctx.selection.select('T-PERMIT-WAIT')
    await flushPromises()
    expect(wrapper.get('[data-field=requirements]').text()).toContain('none')
    expect(wrapper.get('[data-testid=req-without-task][data-id=T-PERMIT-WAIT]').classes()).toContain('selected')
  })
  it('selects a task from the informational list and from the detail pane', async () => {
    const { wrapper, ctx } = await mountView()
    await wrapper.get('[data-testid=req-without-task][data-id=T-STRIP]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-STRIP')
    await wrapper.get('[data-id=L1-ELC-020]').trigger('click')
    await wrapper.get('[data-testid=req-detail-task]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('T-REWIRE')
  })
  it('keyboard moves through rows', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-id=N-001]').trigger('click')
    await wrapper.get('[data-testid=req-tree]').trigger('keydown', { key: 'ArrowDown' })
    expect(wrapper.get('[data-id=L0-LIB-001]').classes()).toContain('selected')
    await wrapper.get('[data-testid=req-tree]').trigger('keydown', { key: 'ArrowLeft' })
    expect(ids(wrapper)).not.toContain('L1-LIB-010')
  })
})
