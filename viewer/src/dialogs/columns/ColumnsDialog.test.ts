import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example, memoryStorage, nextBuild, startedContext } from '@/app/testing'
import { PREFS_STORAGE_KEY } from '@/stores/prefs'
import { cleanupOverlays, mountOverlay } from '../shared/testkit'
import ColumnsDialog from './ColumnsDialog.vue'
import { COLUMN_IDS, DEFAULT_COLUMNS, visibleColumns } from './columns'

cleanupOverlays()

async function setup() {
  const t = await startedContext()
  const wrapper = mountOverlay(ColumnsDialog, t.ctx)
  const columns = visibleColumns(t.ctx.prefs)
  const openIt = async () => {
    t.ctx.commands.run('columns.open')
    await flushPromises()
  }
  const ids = () => columns.value.map((c) => c.id)
  const checked = () => wrapper.findAll('[data-testid^="column-"][data-checked="true"]').map((w) => w.attributes('data-testid')!.replace('column-', ''))
  const listed = () => wrapper.findAll('[data-testid="columns-list"] > li').map((w) => w.attributes('data-testid')!.replace('column-', ''))
  return { ...t, wrapper, columns, openIt, ids, checked, listed }
}

describe('Columns dialog', () => {
  it('stays closed until columns.open, then lists every column with the default ticked', async () => {
    const { wrapper, openIt, checked, listed } = await setup()
    expect(wrapper.find('[data-testid="columns-dialog"]').exists()).toBe(false)
    await openIt()
    expect(wrapper.get('[data-testid="columns-dialog"]').text()).toContain('Choose the WBS columns to show. Applies to this folder.')
    expect(listed()).toEqual(COLUMN_IDS)
    expect(checked()).toEqual(DEFAULT_COLUMNS)
  })

  it('ticks Effort, People and Source and unticks Start, shown exactly after Apply', async () => {
    const { wrapper, openIt, ids } = await setup()
    await openIt()
    for (const id of ['effort', 'people', 'source']) await wrapper.get(`[data-testid="column-${id}-check"]`).setValue(true)
    await wrapper.get('[data-testid="column-start-check"]').setValue(false)
    expect(ids()).toEqual(DEFAULT_COLUMNS) // nothing changes before Apply
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(wrapper.find('[data-testid="columns-dialog"]').exists()).toBe(false)
    expect(new Set(ids())).toEqual(new Set(['wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'finish', 'people', 'status']))
  })

  it('moves Status before Duration with the arrows', async () => {
    const { wrapper, openIt, ids } = await setup()
    await openIt()
    // Status sits after Structure in the list; step it up until it is above Duration.
    for (let i = 0; i < 12; i++) {
      const up = wrapper.get('[data-testid="column-status-up"]')
      if (up.attributes('disabled') !== undefined) break
      const order = wrapper.findAll('[data-testid="columns-list"] > li').map((w) => w.attributes('data-testid'))
      if (order.indexOf('column-status') < order.indexOf('column-duration')) break
      await up.trigger('click')
    }
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(ids().indexOf('status')).toBeLessThan(ids().indexOf('duration'))
    expect(ids().slice(0, 2)).toEqual(['wbs', 'name'])
  })

  it('reorders by dragging a row onto another', async () => {
    const { wrapper, openIt, ids } = await setup()
    await openIt()
    const status = wrapper.get('[data-testid="column-status"]')
    const duration = wrapper.get('[data-testid="column-duration"]')
    await status.trigger('dragstart')
    await duration.trigger('dragover')
    await duration.trigger('drop')
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(ids().indexOf('status')).toBeLessThan(ids().indexOf('duration'))
  })

  it('cannot untick or move WBS number and Name, nor drop anything above them', async () => {
    const { wrapper, openIt, listed } = await setup()
    await openIt()
    for (const id of ['wbs', 'name']) {
      expect(wrapper.get(`[data-testid="column-${id}-check"]`).attributes('disabled')).toBeDefined()
      expect(wrapper.get(`[data-testid="column-${id}-up"]`).attributes('disabled')).toBeDefined()
      expect(wrapper.get(`[data-testid="column-${id}-down"]`).attributes('disabled')).toBeDefined()
      expect(wrapper.get(`[data-testid="column-${id}"]`).attributes('draggable')).toBe('false')
    }
    expect(wrapper.get('[data-testid="column-sizing-up"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-testid="column-taskId"]').trigger('dragstart')
    await wrapper.get('[data-testid="column-wbs"]').trigger('dragover')
    await wrapper.get('[data-testid="column-wbs"]').trigger('drop')
    expect(listed().slice(0, 3)).toEqual(['wbs', 'name', 'taskId'])
  })

  it('can show every column once', async () => {
    const { wrapper, openIt, ids } = await setup()
    await openIt()
    for (const id of COLUMN_IDS) {
      const box = wrapper.get(`[data-testid="column-${id}-check"]`)
      if (box.attributes('disabled') === undefined) await box.setValue(true)
    }
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(ids().sort()).toEqual([...COLUMN_IDS].sort())
  })

  it('Cancel and Esc leave the columns as they were', async () => {
    const { wrapper, openIt, ids } = await setup()
    await openIt()
    await wrapper.get('[data-testid="column-cost-check"]').setValue(true)
    await wrapper.get('[data-testid="columns-cancel"]').trigger('click')
    expect(ids()).toEqual(DEFAULT_COLUMNS)
    await openIt()
    expect(wrapper.get('[data-testid="column-cost"]').attributes('data-checked')).toBe('false')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-testid="columns-dialog"]').exists()).toBe(false)
  })

  it('keeps the choice per folder, in the browser storage, and Reset to default restores the standard set', async () => {
    const t = await setup()
    const { wrapper, openIt, ids, ctx, storage, service } = t
    await openIt()
    await wrapper.get('[data-testid="column-effort-check"]').setValue(true)
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(ids()).toContain('effort')
    // stored for this folder only
    const stored = JSON.parse(storage.data.get(PREFS_STORAGE_KEY)!)
    expect(Object.keys(stored)).toEqual([example('renovation').meta.folder])
    expect(stored[example('renovation').meta.folder].columns).toContain('effort')

    // another folder shows the default
    service.serve(nextBuild(example('renovation'), 2, (s) => void (s.meta.folder = '/other/plan')))
    await ctx.snapshot.refresh()
    expect(ids()).toEqual(DEFAULT_COLUMNS)

    // back on the first folder the choice is still there; a new session (new store on the same storage) reads it too
    service.serve(nextBuild(example('renovation'), 3))
    await ctx.snapshot.refresh()
    expect(ids()).toContain('effort')
    const again = await startedContextOn(storage)
    expect(again.ids()).toContain('effort')

    // Reset to default
    await openIt()
    await wrapper.get('[data-testid="columns-reset"]').trigger('click')
    expect(ids()).toEqual(DEFAULT_COLUMNS)
    expect(wrapper.get('[data-testid="column-effort"]').attributes('data-checked')).toBe('false')
    expect(JSON.parse(storage.data.get(PREFS_STORAGE_KEY)!)[example('renovation').meta.folder]?.columns).toBeUndefined()
  })

  it('never writes anything but the browser preference (no plan file, no request)', async () => {
    const { wrapper, openIt, service } = await setup()
    const fetches = service.fetches.length
    await openIt()
    await wrapper.get('[data-testid="column-cost-check"]').setValue(true)
    await wrapper.get('[data-testid="columns-apply"]').trigger('click')
    expect(service.fetches.length).toBe(fetches)
  })
})

async function startedContextOn(storage: ReturnType<typeof memoryStorage>) {
  const { createAppContext } = await import('@/app/context')
  const { createFakeService, manualScheduler } = await import('@/app/testing')
  const service = createFakeService(example('renovation'))
  const ctx = createAppContext({ api: service.api, storage, schedule: manualScheduler().schedule })
  ctx.start()
  await flushPromises()
  const columns = visibleColumns(ctx.prefs)
  return { ids: () => columns.value.map((c) => c.id) }
}
