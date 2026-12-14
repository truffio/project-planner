// The shell's side of S11: the notice, the status bar's last change, the header with and without Git,
// the conflict banner and the row marks, on a started app context with the changes store.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { createChangesStore, type ChangesStore } from '@/stores/changes'
import type { ChangedEvent } from '@/contract/snapshot'
import ConflictBanner from './ConflictBanner.vue'
import HeaderBar from './HeaderBar.vue'
import StatusBar from './StatusBar.vue'
import ToastHost from './ToastHost.vue'
import { useChangeAttrs } from './changeMarks'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  vi.useRealTimers()
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

const ITEMS: ChangedEvent['items'] = [
  { kind: 'task', id: 'T-031', change: 'added' },
  { kind: 'task', id: 'T-030', change: 'changed' },
]
const CHANGE: ChangedEvent = { author: 'assistant', items: ITEMS, summary: '1 task added under 1.2 Construction · 1 sizing changed', files: [] }

async function setup(snapshot = example('renovation')) {
  const t = await startedContext(snapshot)
  const changes: ChangesStore = createChangesStore({ toasts: t.ctx.toasts, storage: null })
  Object.assign(t.ctx, { changes }) // what createAppContext does once the glue is in place
  return { ...t, changes }
}

describe('notice', () => {
  it('shows the summary of an assistant change and closes within 10 s', async () => {
    vi.useFakeTimers()
    const { ctx, changes } = await setup()
    const wrapper = mountWithContext(ToastHost, ctx)
    mounted.push(wrapper)
    changes.onChanged(CHANGE)
    await wrapper.vm.$nextTick()
    expect(wrapper.get('[data-testid="change-notice-title"]').text()).toBe('The assistant changed the plan')
    expect(wrapper.get('[data-testid="change-notice-text"]').text()).toBe(CHANGE.summary)
    vi.advanceTimersByTime(10_000)
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="change-notice"]').exists()).toBe(false)
    changes.stop()
  })

  it('can be closed by the owner, and raises nothing for the owner\u2019s own edit', async () => {
    const { ctx, changes } = await setup()
    const wrapper = mountWithContext(ToastHost, ctx)
    mounted.push(wrapper)
    changes.onChanged({ ...CHANGE, author: 'owner-viewer' })
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="change-notice"]').exists()).toBe(false)
    changes.onChanged(CHANGE)
    await wrapper.vm.$nextTick()
    await wrapper.get('[data-testid="change-notice-close"]').trigger('click')
    expect(wrapper.find('[data-testid="change-notice"]').exists()).toBe(false)
    changes.stop()
  })

  it('clears the marks at the next click anywhere in the page', async () => {
    const { ctx, changes } = await setup()
    const wrapper = mountWithContext(ToastHost, ctx)
    mounted.push(wrapper)
    changes.onChanged(CHANGE)
    expect(changes.marks.value.size).toBe(2)
    document.body.click()
    expect(changes.marks.value.size).toBe(0)
    changes.stop()
  })
})

describe('status bar', () => {
  it('names the items and the author after a change', async () => {
    const { ctx, changes } = await setup()
    const wrapper = mountWithContext(StatusBar, ctx)
    mounted.push(wrapper)
    const rows = ctx.snapshot.rowsById.value
    const t30 = rows.get('T-030')
    // an item the snapshot knows is named by its WBS number, one it does not know yet by its ID
    changes.onChanged(CHANGE)
    await wrapper.vm.$nextTick()
    const last = wrapper.findAll('[data-testid^="statusbar-segment-"]').map((e) => e.text()).at(-1)!
    expect(last).toMatch(/^Last change: T-031 added and /)
    expect(last).toContain(t30 ? t30.wbs : 'T-030')
    expect(last).toMatch(/ changed, by the assistant, \d\d:\d\d$/)
    changes.onChanged({ ...CHANGE, author: 'owner-viewer' })
    await wrapper.vm.$nextTick()
    expect(wrapper.findAll('[data-testid^="statusbar-segment-"]').map((e) => e.text()).at(-1)).toContain('by you (viewer)')
    changes.stop()
  })

  it('without an announced change shows the snapshot\u2019s own, with its author', async () => {
    const snap = example('renovation')
    snap.meta.last_change = { file: 'wbs/20.yaml', time: '2026-12-03T14:41:00+01:00', author: 'agent/claude', by: 'assistant', summary: '1 sizing changed' }
    const { ctx } = await setup(snap)
    const wrapper = mountWithContext(StatusBar, ctx)
    mounted.push(wrapper)
    expect(wrapper.findAll('[data-testid^="statusbar-segment-"]').map((e) => e.text()).at(-1)).toBe('Last change: 1 sizing changed, by the assistant, 14:41')
  })
})

describe('header with and without Git', () => {
  async function header(inGit: boolean | undefined) {
    const snap = example('renovation')
    if (inGit === undefined) delete snap.project!.in_git
    else snap.project!.in_git = inGit
    const { ctx } = await setup(snap)
    const wrapper = mountWithContext(HeaderBar, ctx)
    mounted.push(wrapper)
    return wrapper
  }

  it('shows the branch chip in a Git repository', async () => {
    const wrapper = await header(true)
    expect(wrapper.find('[data-testid="branch-chip"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="folder"]').attributes('title')).toBeUndefined()
  })

  it('shows no branch chip without Git, and says changes go straight to the files', async () => {
    const wrapper = await header(false)
    expect(wrapper.find('[data-testid="branch-chip"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="folder"]').attributes('title')).toContain('saved straight to the files')
    expect(wrapper.find('[data-testid="status-chip"]').exists()).toBe(true)
  })

  it('keeps the chip when the service does not say (in_git absent)', async () => {
    const wrapper = await header(undefined)
    expect(wrapper.find('[data-testid="branch-chip"]').exists()).toBe(true)
  })
})

describe('row marks', () => {
  it('bind data-change on the item\u2019s element while the mark lasts', async () => {
    const { ctx, changes } = await setup()
    const Rows = defineComponent({
      setup() {
        const changeAttrs = useChangeAttrs()
        return () => h('div', ['T-031', 'T-030', 'T-001'].map((id) => h('div', { 'data-id': id, ...changeAttrs(id) }, [h('span')])))
      },
    })
    const wrapper = mountWithContext(Rows, ctx)
    mounted.push(wrapper)
    const attr = (id: string) => wrapper.get(`[data-id="${id}"]`).attributes('data-change')
    expect([attr('T-031'), attr('T-030'), attr('T-001')]).toEqual([undefined, undefined, undefined])
    changes.onChanged(CHANGE)
    await wrapper.vm.$nextTick()
    expect([attr('T-031'), attr('T-030'), attr('T-001')]).toEqual(['added', 'changed', undefined])
    changes.clearMarks()
    await wrapper.vm.$nextTick()
    expect(attr('T-031')).toBeUndefined()
    changes.stop()
  })

  it('show nothing when the context has no changes store', async () => {
    const t = await startedContext()
    const Rows = defineComponent({
      setup() {
        const changeAttrs = useChangeAttrs()
        return () => h('div', { 'data-id': 'T-031', ...changeAttrs('T-031') })
      },
    })
    const wrapper = mountWithContext(Rows, t.ctx)
    mounted.push(wrapper)
    expect(wrapper.attributes('data-change')).toBeUndefined()
  })
})

describe('conflict banner', () => {
  async function conflicted(yours: string | null, theirs: string | null) {
    const answer = async () => new Response(JSON.stringify({ conflict: { item: { kind: 'person', id: 'P-LEE' }, yours, theirs } }), { status: 409 })
    const t = await startedContext(example('renovation'), { edits: { fetchImpl: answer as unknown as typeof fetch, token: () => 'tok' } })
    const changes = createChangesStore({ toasts: t.ctx.toasts, storage: null })
    Object.assign(t.ctx, { changes })
    return { ...t, changes }
  }

  it('names the assistant when its change made the conflict, with what was typed and Copy', async () => {
    const { ctx, changes } = await conflicted('15 d', '20 d')
    changes.onChanged({ author: 'assistant', items: [{ kind: 'person', id: 'P-LEE', change: 'changed' }], summary: '1 people changed', files: [] })
    await ctx.edits.submit({ op: 'set_person', id: 'P-LEE', fingerprint: 'x', field: 'rate', value: '15 d' } as never)
    await flushPromises()
    const wrapper = mountWithContext(ConflictBanner, ctx, { edits: ctx.edits, prefix: 'plan' })
    mounted.push(wrapper)
    const banner = wrapper.get('[data-testid="plan-conflict"]')
    expect(banner.text()).toContain('P-LEE was changed by the assistant while you were editing it.')
    expect(wrapper.get('[data-testid="plan-conflict-yours"]').text()).toBe('15 d')
    expect(wrapper.get('[data-testid="plan-conflict-theirs"]').text()).toBe('20 d')
    expect(banner.text()).toContain("The plan shows the assistant's value (20 d).")
    expect(wrapper.find('[data-testid="plan-conflict-copy"]').exists()).toBe(true)
    changes.stop()
  })

  it('says someone else when the assistant did not change it', async () => {
    const { ctx, changes } = await conflicted('15 d', null)
    await ctx.edits.submit({ op: 'set_person', id: 'P-LEE', fingerprint: 'x', field: 'rate', value: '15 d' } as never)
    await flushPromises()
    const wrapper = mountWithContext(ConflictBanner, ctx, { edits: ctx.edits, prefix: 'plan' })
    mounted.push(wrapper)
    expect(wrapper.get('[data-testid="plan-conflict"]').text()).toContain('was changed by someone else while you were editing it.')
    changes.stop()
  })
})
