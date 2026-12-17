import { flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { createCommandBus } from '@/app/commands'
import { createRegistry } from '@/app/registry'
import { viewFromUrl } from '@/app/views'
import { example, memoryStorage, nextBuild, startedContext } from '@/app/testing'
import { createPrefsStore, PREFS_STORAGE_KEY } from './prefs'
import { createSelectionStore } from './selection'
import { createToastStore } from './toasts'
import { createViewStore } from './view'
import { createViewportStore } from './viewport'
import { PRESET_PX } from '@/components/time/timeAxis'

const FIRST_GROUP = 'x'

describe('selection store', () => {
  it('holds one selected id for every view', () => {
    const s = createSelectionStore()
    expect(s.selectedId.value).toBeNull()
    s.select('t1')
    expect(s.selectedId.value).toBe('t1')
    s.select('t2')
    expect(s.selectedId.value).toBe('t2')
    s.clear()
    expect(s.selectedId.value).toBeNull()
  })
  it('selects without a reveal request unless asked', () => {
    const s = createSelectionStore()
    s.select('t1')
    expect(s.revealRequest.value).toBeNull()
    s.select('t1', { reveal: true })
    expect(s.revealRequest.value).toEqual({ id: 't1', seq: 1 })
  })
  it('repeats a reveal for the same id as a new request', () => {
    const s = createSelectionStore()
    s.reveal('t1')
    s.reveal('t1')
    expect(s.revealRequest.value).toEqual({ id: 't1', seq: 2 })
    expect(s.selectedId.value).toBe('t1')
  })
  it('keeps the selection only while the id exists', () => {
    const s = createSelectionStore()
    s.select('t1')
    s.reconcile((id) => id === 't1')
    expect(s.selectedId.value).toBe('t1')
    s.reconcile(() => false)
    expect(s.selectedId.value).toBeNull()
  })
})

describe('viewport store: zoom', () => {
  const make = (width = 1000) => {
    const v = createViewportStore({ range: () => ({ start: '2027-03-01', end: '2027-05-23' }), groupIds: () => [], parentOf: () => null })
    v.setVisibleWidth(width)
    return v
  }
  it('starts at the Week scale and names the scale', () => {
    const v = make()
    expect(v.scale.value).toBe('week')
    expect(v.scaleLabel.value).toBe('Week')
  })
  it('steps through Day, Week, Month, Quarter with + and -', () => {
    const v = make()
    v.zoomIn()
    expect(v.scaleLabel.value).toBe('Day')
    v.zoomOut()
    v.zoomOut()
    expect(v.scaleLabel.value).toBe('Month')
    v.zoomOut()
    expect(v.scaleLabel.value).toBe('Quarter')
    expect(v.pxPerDay.value).toBe(PRESET_PX.quarter)
  })
  it('stops at the ends', () => {
    const v = make()
    for (let i = 0; i < 20; i++) v.zoomOut()
    expect(v.canZoomOut.value).toBe(false)
    for (let i = 0; i < 20; i++) v.zoomIn()
    expect(v.canZoomIn.value).toBe(false)
  })
  it('fits the whole project across the visible width', () => {
    const v = make(840)
    v.setScroll(500, 40)
    v.fit()
    expect(v.pxPerDay.value * 84).toBeCloseTo(840)
    expect(v.scrollLeft.value).toBe(0)
    expect(v.scrollTop.value).toBe(40) // vertical position is not a time-axis matter
  })
  it('does nothing for Fit before a view reported its width, or without a plan', () => {
    const v = make(0)
    v.fit()
    expect(v.pxPerDay.value).toBe(PRESET_PX.week)
    const none = createViewportStore({ range: () => null, groupIds: () => [], parentOf: () => null })
    none.setVisibleWidth(500)
    none.fit()
    expect(none.pxPerDay.value).toBe(PRESET_PX.week)
  })
  it('steps from a fitted value to the next preset', () => {
    const v = make(840) // fit gives 10 px/day, between Week (9) and Day (36)
    v.fit()
    v.zoomIn()
    expect(v.scale.value).toBe('day')
    v.fit()
    v.zoomOut()
    expect(v.pxPerDay.value).toBe(PRESET_PX.week)
  })
  it('keeps the date in the middle of the view when zooming', () => {
    const v = make(1000)
    v.setScroll(200, 0)
    const dayInMiddle = (200 + 500) / v.pxPerDay.value
    v.zoomIn()
    expect((v.scrollLeft.value + 500) / v.pxPerDay.value).toBeCloseTo(dayInMiddle, 6)
  })
  it('zooms around the pointer by a factor (Ctrl + wheel)', () => {
    const v = make(1000)
    v.setScroll(100, 0)
    const dayUnderPointer = (100 + 250) / v.pxPerDay.value
    v.zoomBy(1.5, 250)
    expect(v.pxPerDay.value).toBeCloseTo(PRESET_PX.week * 1.5)
    expect((v.scrollLeft.value + 250) / v.pxPerDay.value).toBeCloseTo(dayUnderPointer, 6)
  })
  it('changes nothing about rows: zooming never touches the vertical scroll or expand state', () => {
    const v = make()
    v.setScroll(0, 321)
    v.toggle('g1')
    v.zoomIn()
    v.zoomOut()
    expect(v.scrollTop.value).toBe(321)
    expect(v.isCollapsed('g1')).toBe(true)
  })
})

describe('viewport store: expand state', () => {
  const parents: Record<string, string | null> = { a: null, b: 'a', c: 'b', d: 'a' }
  const make = () =>
    createViewportStore({ range: () => null, groupIds: () => ['a', 'b'], parentOf: (id) => parents[id] ?? null })
  it('collapses and expands all groups', () => {
    const v = make()
    v.collapseAll()
    expect([...v.collapsed.value].sort()).toEqual(['a', 'b'])
    v.expandAll()
    expect(v.collapsed.value.size).toBe(0)
  })
  it('toggles one group', () => {
    const v = make()
    v.toggle('a')
    expect(v.isCollapsed('a')).toBe(true)
    v.toggle('a')
    expect(v.isCollapsed('a')).toBe(false)
  })
  it('expands the groups above a row', () => {
    const v = make()
    v.collapseAll()
    v.expandAncestors('c')
    expect(v.collapsed.value.size).toBe(0)
    v.collapseAll()
    v.expandAncestors('d')
    expect([...v.collapsed.value]).toEqual(['b'])
  })
})

describe('prefs store', () => {
  it('keeps values per folder and persists them', () => {
    const storage = memoryStorage()
    const p = createPrefsStore({ storage })
    p.set('columns', ['a']) // no folder yet: ignored
    expect(p.get('columns', null)).toBeNull()
    p.setFolder('/plans/one')
    p.set('columns', ['wbs', 'name', 'start'])
    p.setFolder('/plans/two')
    expect(p.get('columns', ['default'])).toEqual(['default'])
    p.set('columns', ['wbs'])
    p.setFolder('/plans/one')
    expect(p.get('columns', [])).toEqual(['wbs', 'name', 'start'])

    const again = createPrefsStore({ storage })
    again.setFolder('/plans/two')
    expect(again.get('columns', [])).toEqual(['wbs'])
    expect(JSON.parse(storage.data.get(PREFS_STORAGE_KEY)!)['/plans/one'].columns).toHaveLength(3)
  })
  it('resets a key and survives broken storage', () => {
    const p = createPrefsStore({ storage: memoryStorage({ [PREFS_STORAGE_KEY]: '{not json' }) })
    p.setFolder('/f')
    p.set('x', 1)
    p.reset('x')
    expect(p.get('x', 'fallback')).toBe('fallback')
    const throwing = createPrefsStore({ storage: { getItem: () => null, setItem: () => { throw new Error('quota') } } })
    throwing.setFolder('/f')
    expect(() => throwing.set('x', 1)).not.toThrow()
    expect(throwing.get('x', 0)).toBe(1)
  })
  it('offers a writable ref', () => {
    const p = createPrefsStore({ storage: memoryStorage() })
    p.setFolder('/f')
    const cols = p.ref('columns', ['a'])
    expect(cols.value).toEqual(['a'])
    cols.value = ['b']
    expect(p.get('columns', [])).toEqual(['b'])
  })
})

describe('view store', () => {
  it('takes the view from ?view=<id> (tests, links); ignores unknown ids', () => {
    expect(viewFromUrl('?view=sprint-board')).toBe('sprint-board')
    expect(viewFromUrl('?testhooks&view=team-loading')).toBe('team-loading')
    expect(viewFromUrl('?view=nope')).toBeNull()
    expect(viewFromUrl('')).toBeNull()
    const storage = memoryStorage()
    const p = createPrefsStore({ storage })
    const v = createViewStore(p)
    v.setView('requirements') // as main.ts does before the first snapshot
    p.setFolder('/f') // a remembered view for the folder does not override the URL's
    expect(v.current.value).toBe('requirements')
  })
  it('remembers the view per folder', () => {
    const storage = memoryStorage()
    const p = createPrefsStore({ storage })
    const v = createViewStore(p)
    p.setFolder('/f')
    v.setView('sprint-board')
    v.setDependencyLines(false)

    const p2 = createPrefsStore({ storage })
    const v2 = createViewStore(p2)
    expect(v2.current.value).toBe('wbs-gantt')
    p2.setFolder('/f')
    expect(v2.current.value).toBe('sprint-board')
    expect(v2.showDependencyLines.value).toBe(false)
  })
  it('does not override a view the owner already chose in this session', () => {
    const storage = memoryStorage({ [PREFS_STORAGE_KEY]: JSON.stringify({ '/f': { view: 'requirements' } }) })
    const p = createPrefsStore({ storage })
    const v = createViewStore(p)
    v.setView('wbs-only')
    p.setFolder('/f')
    expect(v.current.value).toBe('wbs-only')
  })
})

describe('toasts', () => {
  it('disappear by themselves and can be dismissed', () => {
    vi.useFakeTimers()
    const t = createToastStore()
    t.push('one')
    const id = t.push('two', { ttl: 100 })
    expect(t.toasts).toHaveLength(2)
    vi.advanceTimersByTime(101)
    expect(t.toasts.map((x) => x.text)).toEqual(['one'])
    t.dismiss(id)
    t.dismiss(t.toasts[0]!.id)
    expect(t.toasts).toHaveLength(0)
    vi.useRealTimers()
  })
})

describe('command bus and registry', () => {
  it('reports whether a command was handled', () => {
    const bus = createCommandBus()
    expect(bus.run('columns.open')).toBe(false)
    const spy = vi.fn()
    const off = bus.on('view.show', spy)
    expect(bus.run('view.show', { view: 'wbs-only' })).toBe(true)
    expect(spy).toHaveBeenCalledWith({ view: 'wbs-only' })
    expect(bus.has('view.show')).toBe(true)
    off()
    expect(bus.has('view.show')).toBe(false)
  })
  it('collects contributions from the feature folders', () => {
    const A = { name: 'A' }
    const B = { name: 'B' }
    const O = { name: 'O' }
    const F = { name: 'F' }
    const E = { name: 'E' }
    const reg = createRegistry([
      { views: { 'wbs-gantt': A, 'wbs-only': A } },
      { views: { 'wbs-gantt': B }, overlays: [O], menubar: [F], states: { empty: E } },
    ])
    expect(reg.view('wbs-gantt')).toBe(B) // a later contribution wins
    expect(reg.view('wbs-only')).toBe(A)
    expect(reg.view('sprint-board')).toBeNull()
    expect(reg.overlays).toEqual([O])
    expect(reg.menubar).toEqual([F])
    expect(reg.emptyState).toBe(E)
  })
})

describe('snapshot store', () => {
  it('loads the snapshot and connects', async () => {
    const { ctx } = await startedContext()
    expect(ctx.snapshot.snapshot.value?.meta.state).toBe('incomplete')
    expect(ctx.snapshot.connection.value).toBe('live')
    expect(ctx.snapshot.hasPlan.value).toBe(true)
    expect(ctx.snapshot.rows.value).toHaveLength(14)
    expect(ctx.prefs.folder.value).toBe(example('renovation').meta.folder)
    ctx.stop()
  })

  it('shows the pending state on recalculating and keeps the previous data', async () => {
    const { ctx, service } = await startedContext()
    const before = ctx.snapshot.snapshot.value
    expect(ctx.snapshot.pending.value).toBe(false)
    service.emit('recalculating', { reason: 'files_changed', files: ['plan.yaml'] })
    expect(ctx.snapshot.pending.value).toBe(true)
    expect(ctx.snapshot.pendingInfo.value?.files).toEqual(['plan.yaml'])
    expect(ctx.snapshot.snapshot.value).toBe(before)
    ctx.stop()
  })

  it('refetches on ready, replaces the data and clears pending', async () => {
    const { ctx, service } = await startedContext()
    const next = nextBuild(example('renovation'), 2, (s) => {
      s.rows[2]!.name = 'Renamed'
    })
    service.serve(next)
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(ctx.snapshot.pending.value).toBe(false)
    expect(ctx.snapshot.rows.value[2]!.name).toBe('Renamed')
    expect(service.fetches.at(-1)!.etag).toBe(example('renovation').meta.snapshot_id)
    ctx.stop()
  })

  it('does not fetch again for a ready it already shows', async () => {
    const { ctx, service } = await startedContext()
    const n = service.fetches.length
    service.emit('recalculating', { reason: 'startup', files: [] })
    service.emit('ready', { snapshot_id: ctx.snapshot.meta.value!.snapshot_id, state: 'incomplete' })
    await flushPromises()
    expect(service.fetches.length).toBe(n)
    expect(ctx.snapshot.pending.value).toBe(false)
    ctx.stop()
  })

  it('stays pending when another recalculation started while the snapshot was being fetched', async () => {
    const { ctx, service } = await startedContext()
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    const release = service.hold()
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    release()
    await flushPromises()
    expect(ctx.snapshot.meta.value!.snapshot_id).toBe(next.meta.snapshot_id)
    expect(ctx.snapshot.pending.value).toBe(true)
    ctx.stop()
  })

  it('applies only the newest of two overlapping fetches', async () => {
    const { ctx, service } = await startedContext()
    const b2 = nextBuild(example('renovation'), 2)
    const b3 = nextBuild(example('renovation'), 3)
    const release = service.hold()
    service.serve(b2)
    service.emit('ready', { snapshot_id: b2.meta.snapshot_id, state: 'incomplete' })
    service.serve(b3)
    service.emit('ready', { snapshot_id: b3.meta.snapshot_id, state: 'incomplete' })
    release()
    await flushPromises()
    expect(ctx.snapshot.meta.value!.snapshot_id).toBe(b3.meta.snapshot_id)
    ctx.stop()
  })

  it('announces a branch switch and shows the new branch until its snapshot arrives', async () => {
    const { ctx, service } = await startedContext()
    service.emit('branch', { branch: 'main', previous: 'agent/estimates-v2' })
    expect(ctx.toasts.toasts.map((t) => t.text)).toEqual(['Now showing branch main (was agent/estimates-v2)'])
    expect(ctx.snapshot.branch.value).toBe('main')
    const next = nextBuild(example('renovation'), 2, (s) => {
      s.meta.branch = 'main'
    })
    service.serve(next)
    service.emit('recalculating', { reason: 'branch_changed', files: [] })
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(ctx.snapshot.branch.value).toBe('main')
    expect(ctx.snapshot.meta.value!.branch).toBe('main')
    ctx.stop()
  })

  it('words the notice for a detached HEAD', async () => {
    const { ctx, service } = await startedContext()
    service.emit('branch', { branch: null, previous: 'main' })
    expect(ctx.toasts.toasts[0]!.text).toBe('No longer on a branch (was main)')
    expect(ctx.snapshot.branch.value).toBeNull()
    ctx.stop()
  })

  it('keeps the results when a build fails, and recovers with the next good snapshot', async () => {
    const { ctx, service } = await startedContext()
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    service.emit('error', { message: 'Build failed', detail: null })
    expect(ctx.snapshot.buildError.value?.message).toBe('Build failed')
    expect(ctx.snapshot.pending.value).toBe(false)
    expect(ctx.snapshot.rows.value).toHaveLength(14)
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: 'incomplete' })
    await flushPromises()
    expect(ctx.snapshot.buildError.value).toBeNull()
    ctx.stop()
  })

  it('reconnects: after a drop it looks at the snapshot again', async () => {
    const { ctx, service } = await startedContext()
    const n = service.fetches.length
    service.drop()
    expect(ctx.snapshot.connection.value).toBe('lost')
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    service.open()
    await flushPromises()
    expect(ctx.snapshot.connection.value).toBe('live')
    expect(service.fetches.length).toBe(n + 1)
    expect(ctx.snapshot.meta.value!.snapshot_id).toBe(next.meta.snapshot_id)
    ctx.stop()
  })

  it('retries by itself when the service cannot be reached', async () => {
    const { createFakeService, manualScheduler } = await import('@/app/testing')
    const { createAppContext } = await import('@/app/context')
    const service = createFakeService(example('renovation'))
    service.failNext(1)
    const scheduler = manualScheduler()
    const ctx = createAppContext({ api: service.api, storage: memoryStorage(), schedule: scheduler.schedule })
    ctx.start()
    await flushPromises()
    expect(ctx.snapshot.snapshot.value).toBeNull()
    expect(ctx.snapshot.loadError.value).toBe('Failed to fetch')
    scheduler.runAll()
    await flushPromises()
    expect(ctx.snapshot.loadError.value).toBeNull()
    expect(ctx.snapshot.snapshot.value).not.toBeNull()
    ctx.stop()
  })

  it('treats the placeholder before the first build as pending until ready', async () => {
    const placeholder = example('empty')
    placeholder.meta.state = 'recalculating'
    const { ctx, service } = await startedContext(placeholder)
    expect(ctx.snapshot.hasPlan.value).toBe(false)
    expect(ctx.snapshot.pending.value).toBe(true)
    const real = example('renovation')
    service.serve(real)
    service.emit('ready', { snapshot_id: real.meta.snapshot_id, state: real.meta.state })
    await flushPromises()
    expect(ctx.snapshot.hasPlan.value).toBe(true)
    expect(ctx.snapshot.pending.value).toBe(false)
    ctx.stop()
  })

  it('closes the stream on stop', async () => {
    const { ctx, service } = await startedContext()
    ctx.stop()
    expect(service.closed).toBe(true)
  })
})

describe('an update keeps selection, scroll, zoom, expand state and the view', () => {
  async function setup() {
    const t = await startedContext(example('sprints'))
    const { ctx } = t
    const group = ctx.snapshot.groupIds.value[0] ?? FIRST_GROUP
    ctx.selection.select(ctx.snapshot.rows.value[3]!.id)
    ctx.viewport.setVisibleWidth(900)
    ctx.viewport.zoomIn()
    ctx.viewport.setScroll(321, 654)
    ctx.viewport.toggle(group)
    ctx.view.setView('sprint-board')
    return { ...t, group }
  }
  const snapshotState = (ctx: Awaited<ReturnType<typeof setup>>['ctx']) => ({
    selected: ctx.selection.selectedId.value,
    px: ctx.viewport.pxPerDay.value,
    left: ctx.viewport.scrollLeft.value,
    top: ctx.viewport.scrollTop.value,
    collapsed: [...ctx.viewport.collapsed.value],
    view: ctx.view.current.value,
  })

  it('after a file change', async () => {
    const { ctx, service } = await setup()
    const before = snapshotState(ctx)
    const next = nextBuild(example('sprints'), 2, (s) => {
      s.rows[0]!.name = 'Changed'
    })
    service.serve(next)
    service.emit('recalculating', { reason: 'files_changed', files: ['plan.yaml'] })
    expect(snapshotState(ctx)).toEqual(before) // while pending
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(ctx.snapshot.rows.value[0]!.name).toBe('Changed')
    expect(snapshotState(ctx)).toEqual(before)
    ctx.stop()
  })

  it('after a branch switch (different folder state, same folder)', async () => {
    const { ctx, service } = await setup()
    const before = snapshotState(ctx)
    const next = nextBuild(example('sprints'), 2, (s) => {
      s.meta.branch = 'main'
    })
    service.serve(next)
    service.emit('branch', { branch: 'main', previous: 'agent/sprints-v1' })
    service.emit('recalculating', { reason: 'branch_changed', files: [] })
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(ctx.snapshot.meta.value!.branch).toBe('main')
    expect(snapshotState(ctx)).toEqual(before)
    expect(ctx.view.current.value).toBe('sprint-board')
    ctx.stop()
  })

  it('drops the selection only when its row is gone', async () => {
    const { ctx, service } = await setup()
    const gone = ctx.selection.selectedId.value!
    const next = nextBuild(example('sprints'), 2, (s) => {
      s.rows = s.rows.filter((r) => r.id !== gone)
    })
    service.serve(next)
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(ctx.selection.selectedId.value).toBeNull()
    expect(ctx.viewport.scrollTop.value).toBe(654)
    ctx.stop()
  })

  it('keeps a selected person, requirement or deliverable while it exists (M16)', async () => {
    const { ctx, service } = await setup()
    const base = example('sprints')
    const ids = [
      base.people[0]?.id,
      base.requirements.records[0]?.id,
      base.deliverables[0]?.id,
    ].filter((id): id is string => typeof id === 'string')
    expect(ids.length).toBeGreaterThan(0)
    let build = 2
    for (const id of ids) {
      ctx.selection.select(id)
      const next = nextBuild(example('sprints'), build++, (s) => {
        s.rows[0]!.name = `Changed ${build}`
      })
      service.serve(next)
      service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
      await flushPromises()
      expect(ctx.selection.selectedId.value).toBe(id)
    }
    ctx.stop()
  })

  it('keeps the selection through the placeholder snapshot of a restart', async () => {
    const { ctx, service } = await setup()
    const selected = ctx.selection.selectedId.value
    const placeholder = example('empty')
    placeholder.meta.state = 'recalculating'
    placeholder.meta.snapshot_id = 'placeholder'
    service.serve(placeholder)
    service.emit('ready', { snapshot_id: 'placeholder', state: 'recalculating' })
    await flushPromises()
    expect(ctx.selection.selectedId.value).toBe(selected)
    ctx.stop()
  })

  it('reveal expands the groups above the row before the views look', async () => {
    const { ctx } = await setup()
    const row = ctx.snapshot.rows.value.find((r) => r.parent !== null)!
    ctx.viewport.collapseAll()
    ctx.selection.reveal(row.id)
    let p = ctx.snapshot.rowsById.value.get(row.id)!.parent
    while (p) {
      expect(ctx.viewport.isCollapsed(p)).toBe(false)
      p = ctx.snapshot.rowsById.value.get(p)!.parent
    }
    ctx.stop()
  })
})

describe('changed events reach the changes store (M12 wiring)', () => {
  const event = (author: 'assistant' | 'owner-viewer') => ({
    author,
    items: [{ kind: 'person' as const, id: 'P-RUIZ', change: 'changed' as const }],
    summary: 'Changed the rate of P-RUIZ',
    files: ['people.yaml'],
  })

  it("marks the assistant's change and says it in a notice", async () => {
    const { ctx, service } = await startedContext()
    service.emit('changed', event('assistant'))
    expect(ctx.changes.attrs('P-RUIZ')).toEqual({ 'data-change': 'changed' })
    expect(ctx.changes.notice.value?.text).toBe('Changed the rate of P-RUIZ')
    ctx.stop()
  })

  it("raises no mark and no notice for the owner's own edit", async () => {
    const { ctx, service } = await startedContext()
    service.emit('changed', event('owner-viewer'))
    expect(ctx.changes.attrs('P-RUIZ')).toEqual({})
    expect(ctx.changes.notice.value).toBeNull()
    expect(ctx.changes.lastChange.value?.author).toBe('owner-viewer')
    ctx.stop()
  })

  it('announces a plan opened by the assistant after the reload, but not one opened from the File menu', async () => {
    sessionStorage.clear()
    const first = await startedContext()
    first.service.emit('project', { folder: 'C:/plans/other', by: 'assistant' })
    first.ctx.stop()
    const second = await startedContext()
    expect(second.ctx.toasts.toasts.map((t) => t.text)).toContain('The assistant opened the plan Library renovation')
    // The File menu here: the service's project event, then the dialog's own projectChanged.
    second.service.emit('project', { folder: 'C:/plans/other' })
    second.ctx.projectChanged()
    second.ctx.stop()
    const third = await startedContext()
    expect(third.ctx.toasts.toasts).toHaveLength(0)
    third.ctx.stop()
  })
})
