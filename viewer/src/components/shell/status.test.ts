import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { example, mountWithContext, nextBuild, startedContext } from '@/app/testing'
import HeaderBar from './HeaderBar.vue'
import StatusBar from './StatusBar.vue'
import StatusChip from './StatusChip.vue'
import { chipModel, clock, plural, statusBarSegments } from './status'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function chipFor(snapshot = example('renovation')) {
  const t = await startedContext(snapshot)
  const wrapper = mountWithContext(StatusChip, t.ctx)
  mounted.push(wrapper)
  return { ...t, wrapper, chip: () => wrapper.get('[data-testid="status-chip"]') }
}

describe('status chip', () => {
  it('says "Up to date" with the time when everything is complete', async () => {
    const ready = example('renovation')
    ready.meta.state = 'ready'
    ready.totals.counts.gaps = 0
    const { chip } = await chipFor(ready)
    expect(chip().attributes('data-state')).toBe('ready')
    expect(chip().text()).toBe('Up to date · 14:31')
    expect(chip().element.tagName).toBe('SPAN')
  })

  it('says "Incomplete · n gaps"', async () => {
    const { chip } = await chipFor(example('renovation'))
    expect(chip().attributes('data-state')).toBe('incomplete')
    expect(chip().text()).toBe('Incomplete · 2 gaps')
  })

  it('says "↻ Recalculating…" while a build runs and goes back after ready', async () => {
    const { chip, service } = await chipFor()
    service.emit('recalculating', { reason: 'files_changed', files: [] })
    await flushPromises()
    expect(chip().attributes('data-state')).toBe('recalculating')
    expect(chip().text()).toBe('↻ Recalculating…')
    const next = nextBuild(example('renovation'), 2)
    service.serve(next)
    service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: next.meta.state })
    await flushPromises()
    expect(chip().attributes('data-state')).toBe('incomplete')
  })

  it('says "n items not shown" and opens the list when clicked', async () => {
    const { chip, ctx } = await chipFor(example('bad-entries'))
    expect(chip().attributes('data-state')).toBe('not-shown')
    expect(chip().text()).toBe('2 items not shown · 2 gaps')
    expect(chip().element.tagName).toBe('BUTTON')
    const opened = vi.fn()
    ctx.commands.on('notShown.open', opened)
    await chip().trigger('click')
    expect(opened).toHaveBeenCalledOnce()
    expect(ctx.toasts.toasts).toHaveLength(0)
  })

  it('calls a placeholder when nobody lists the items yet', async () => {
    const { chip, ctx } = await chipFor(example('bad-entries'))
    await chip().trigger('click')
    expect(ctx.toasts.toasts[0]!.text).toBe('The list of items not shown is not available yet')
  })

  it('uses the singular for one item and no gap text without gaps', () => {
    const snap = example('bad-entries')
    snap.totals.counts.not_shown = 1
    snap.totals.counts.gaps = 0
    expect(chipModel({ snapshot: snap, pending: false, buildError: null, loadError: null, connection: 'live' }).label).toBe('1 item not shown')
  })

  it('names warnings about entries used as written (fallback reported) and opens the list', () => {
    const snap = example('renovation')
    snap.meta.state = 'ready'
    snap.totals.counts.gaps = 0
    snap.totals.counts.not_shown = 0
    snap.problems = [
      { code: 'SOURCE_WITHOUT_REF', file: 'plan.yaml', line: 3, item: null, item_name: null, field: 'provenance', value: null, message: 'source without ref', expected: null, fallback: 'reported', fallback_text: 'used as written' },
    ]
    const m = chipModel({ snapshot: snap, pending: false, buildError: null, loadError: null, connection: 'live' })
    expect(m.kind).toBe('ready')
    expect(m.label).toBe('Up to date · 14:31 · 1 warning')
    expect(m.clickable).toBe(true)
  })

  it('says "No plan found" for an empty folder', async () => {
    const { chip } = await chipFor(example('empty'))
    expect(chip().attributes('data-state')).toBe('empty')
    expect(chip().text()).toBe('No plan found')
  })

  it('says the last change was not calculated after an error, keeping the results', async () => {
    const { chip, service, ctx } = await chipFor()
    service.emit('error', { message: 'Boom.', detail: null })
    await flushPromises()
    expect(chip().attributes('data-state')).toBe('error')
    expect(chip().attributes('title')).toContain('Boom.')
    expect(ctx.snapshot.rows.value).toHaveLength(14)
  })

  it('says the connection is lost while the stream is down', async () => {
    const { chip, service } = await chipFor()
    service.drop()
    await flushPromises()
    expect(chip().attributes('data-state')).toBe('unreachable')
    service.open()
    await flushPromises()
    expect(chip().attributes('data-state')).toBe('incomplete')
  })

  it('says "Connecting…" before the first snapshot', () => {
    const m = chipModel({ snapshot: null, pending: false, buildError: null, loadError: null, connection: 'connecting' })
    expect(m.label).toBe('Connecting…')
    expect(chipModel({ snapshot: null, pending: false, buildError: null, loadError: 'down', connection: 'lost' }).kind).toBe('unreachable')
  })

  it('formats helpers', () => {
    expect(plural(1, 'gap')).toBe('1 gap')
    expect(plural(3, 'gap')).toBe('3 gaps')
    expect(clock('2026-12-03T14:31:07+01:00')).toBe('14:31')
  })
})

describe('header', () => {
  async function header(snapshot = example('renovation')) {
    const t = await startedContext(snapshot)
    const wrapper = mountWithContext(HeaderBar, t.ctx)
    mounted.push(wrapper)
    return { ...t, wrapper }
  }

  it('shows project name, folder, branch and the status chip', async () => {
    const { wrapper } = await header()
    expect(wrapper.get('[data-testid="project-name"]').text()).toContain('Library renovation')
    expect(wrapper.get('[data-testid="folder"]').text()).toBe('C:\\Users\\owner\\plans\\library-renovation')
    expect(wrapper.get('[data-testid="branch-chip"]').text()).toBe('Branch: agent/estimates-v2')
    expect(wrapper.find('[data-testid="status-chip"]').exists()).toBe(true)
  })

  it('opens Project info from the project name, anchored to it', async () => {
    const { wrapper, ctx } = await header()
    const opened = vi.fn()
    ctx.commands.on('projectInfo.open', opened)
    await wrapper.get('[data-testid="project-name"]').trigger('click')
    expect(opened).toHaveBeenCalledOnce()
    expect((opened.mock.calls[0]![0] as { anchor: HTMLElement }).anchor).toBe(wrapper.get('[data-testid="project-name"]').element)
  })

  it('shows the folder as the title of an empty folder, without a Project info button', async () => {
    const { wrapper } = await header(example('empty'))
    const title = wrapper.get('[data-testid="project-name"]')
    expect(title.element.tagName).toBe('SPAN')
    expect(title.text()).toBe('C:\\Users\\owner\\plans\\new-folder')
  })

  it('follows the branch event at once, before the new plan arrives', async () => {
    const { wrapper, service } = await header()
    service.emit('branch', { branch: 'main', previous: 'agent/estimates-v2' })
    await flushPromises()
    expect(wrapper.get('[data-testid="branch-chip"]').text()).toBe('Branch: main')
  })

  it('says so when the folder is not a Git repository', async () => {
    const snap = example('renovation')
    snap.meta.branch = null
    const { wrapper } = await header(snap)
    expect(wrapper.get('[data-testid="branch-chip"]').text()).toBe('No Git branch')
  })
})

describe('status bar', () => {
  it('shows counts, plan format and the last change with its author', async () => {
    const t = await startedContext()
    const wrapper = mountWithContext(StatusBar, t.ctx)
    mounted.push(wrapper)
    const text = wrapper.findAll('[data-testid^="statusbar-segment-"]').map((e) => e.text())
    expect(text).toEqual([
      '14 nodes · 8 tasks · 2 milestones · 2 gaps',
      'Plan format v0.1',
      'Last change: wbs/20-construction.yaml at 14:31 by agent/claude',
    ])
  })

  it('leaves out what is not known', () => {
    const snap = example('renovation')
    snap.meta.last_change = { file: 'plan.yaml', time: '2026-12-03T09:05:00+01:00', author: null }
    snap.meta.plan_format = null
    snap.totals.counts.gaps = 1
    expect(statusBarSegments(snap)).toEqual(['14 nodes · 8 tasks · 2 milestones · 1 gap', 'Last change: plan.yaml at 09:05'])
    expect(statusBarSegments(example('empty'))).toEqual(['No plan found in this folder'])
    expect(statusBarSegments(null)).toEqual([])
  })
})
