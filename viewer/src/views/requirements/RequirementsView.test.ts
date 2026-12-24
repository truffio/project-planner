import { flushPromises } from '@vue/test-utils'
import { h } from 'vue'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { registry } from '@/app/registry'
import type { Snapshot } from '@/contract/snapshot'
import RequirementsView from './RequirementsView.vue'
import EditableRegister from './EditableRegister.vue'

afterEach(() => {
  document.body.innerHTML = ''
})

async function mountView(snap: Snapshot = example('renovation'), options: { token?: boolean; slots?: Record<string, unknown>; fetchImpl?: typeof fetch } = {}) {
  const env = await startedContext(snap, { edits: { token: () => (options.token ? 'tok' : null), ...(options.fetchImpl ? { fetchImpl: options.fetchImpl } : {}) } })
  const opened: string[] = []
  env.ctx.commands.on('details.open', (p) => opened.push(p.id))
  let closed = 0
  env.ctx.commands.on('details.close', () => closed++)
  const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' }, options.slots ?? {})
  await flushPromises()
  return { ...env, wrapper, opened, closes: () => closed }
}
type Mounted = Awaited<ReturnType<typeof mountView>>
const rowEls = (m: Mounted) => m.wrapper.findAll('[data-testid=register-row]')
const keys = (m: Mounted) => rowEls(m).map((r) => r.attributes('data-key'))
const row = (m: Mounted, key: string) => m.wrapper.get(`[data-testid=register-row][data-key="${key}"]`)

describe('registration', () => {
  it('registers the requirements view', () => {
    expect(registry.view('requirements')).toBe(EditableRegister)
  })
})

describe('rows', () => {
  it('shows the rows in the order of the register, the unarranged requirement last and unindented', async () => {
    const m = await mountView()
    const snap = m.ctx.snapshot.snapshot.value!
    const expected = snap.register.rows.map((r) => (r.kind === 'req' ? r.id : `r${r.index}`))
    expect(keys(m)).toEqual(expected)
    expect(keys(m).at(-1)).toBe('L1-LIB-012')
    expect(row(m, 'L1-LIB-012').attributes('aria-level')).toBe('1')
  })

  it('indents by `indent` with aria-level = indent + 1 and the right roles', async () => {
    const m = await mountView()
    expect(m.wrapper.find('[role=treegrid]').exists()).toBe(true)
    const snap = m.ctx.snapshot.snapshot.value!
    for (const r of snap.register.rows) {
      const key = r.kind === 'req' ? r.id! : `r${r.index}`
      const el = row(m, key)
      expect(el.attributes('role')).toBe('row')
      expect(el.attributes('aria-level')).toBe(String(r.indent + 1))
    }
    const pad = (key: string) => row(m, key).get('[data-testid=register-text]').attributes('style')
    expect(pad('L0-LIB-001')).toContain('padding-left: 24px')
    expect(pad('L1-LIB-010')).toContain('padding-left: 48px')
    expect(pad('r0')).toContain('padding-left: 0px')
  })

  it('shows titles in bold with a toggle, notes marked, requirements and assumptions with their ID', async () => {
    const m = await mountView()
    const title = row(m, 'r0')
    expect(title.get('[data-testid=register-title]').element.tagName).toBe('STRONG')
    expect(title.get('[data-testid=register-title]').text()).toBe('Reading spaces')
    expect(title.find('[data-testid=register-toggle]').exists()).toBe(true)
    expect(title.attributes('aria-expanded')).toBe('true')

    const note = row(m, 'r4')
    expect(note.attributes('data-kind')).toBe('note')
    expect(note.get('[data-testid=register-note]').text()).toContain('✎')
    expect(note.get('[data-testid=register-note]').text()).toContain('Confirm the seat count')
    expect(note.find('[data-testid=register-toggle]').exists()).toBe(false)

    const req = row(m, 'L1-LIB-010')
    expect(req.get('[data-testid=register-id]').text()).toBe('L1-LIB-010')
    expect(req.get('[data-testid=register-statement]').text()).toBe('The reading room shall seat 80 patrons.')
    expect(req.find('[data-testid=register-assumption-marker]').exists()).toBe(false)

    const asm = row(m, 'ASM-001')
    expect(asm.get('[data-testid=register-id]').text()).toBe('ASM-001')
    expect(asm.attributes('data-kind')).toBe('assumption')
    expect(asm.find('[data-testid=register-assumption-marker]').exists()).toBe(true)
  })
})

describe('collapsing', () => {
  it('collapses a title to its row count and expands it again', async () => {
    const m = await mountView()
    const before = keys(m)
    await row(m, 'r0').get('[data-testid=register-toggle]').trigger('click')
    expect(row(m, 'r0').get('[data-testid=register-hidden-count]').text()).toBe('(4)')
    expect(row(m, 'r0').attributes('aria-expanded')).toBe('false')
    expect(keys(m)).toEqual(before.filter((k) => !['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011', 'r4'].includes(k!)))
    await row(m, 'r0').get('[data-testid=register-toggle]').trigger('click')
    expect(keys(m)).toEqual(before)
    expect(m.wrapper.find('[data-testid=register-hidden-count]').exists()).toBe(false)
  })

  it('counts nested rows of all levels in an outer title', async () => {
    const snap = example('renovation')
    // a title nested in the first one, holding two requirements
    snap.register.rows[3]!.indent = 3
    snap.register.rows.splice(3, 0, { index: null, kind: 'title', text: 'Inner', indent: 2, tags: {}, fingerprint: null, arranged: true })
    const m = await mountView(snap)
    await row(m, 'r0').get('[data-testid=register-toggle]').trigger('click')
    expect(row(m, 'r0').get('[data-testid=register-hidden-count]').text()).toBe('(5)')
  })

  it('expand all and collapse all commands, and arrow keys', async () => {
    const m = await mountView()
    const all = keys(m)
    m.ctx.commands.run('tree.collapseAll')
    await flushPromises()
    expect(keys(m)).toEqual(['r0', 'r5', 'r10', 'L1-LIB-012'])
    m.ctx.commands.run('tree.expandAll')
    await flushPromises()
    expect(keys(m)).toEqual(all)

    await row(m, 'r0').trigger('click')
    await m.wrapper.get('[data-testid=register-grid]').trigger('keydown', { key: 'ArrowLeft' })
    expect(keys(m)).not.toContain('L1-LIB-010')
    await m.wrapper.get('[data-testid=register-grid]').trigger('keydown', { key: 'ArrowRight' })
    expect(keys(m)).toContain('L1-LIB-010')
  })
})

describe('tag columns', () => {
  it('shows a column per register column, in declared order, with the tag values', async () => {
    const m = await mountView()
    expect(m.wrapper.findAll('[data-testid=register-column]').map((c) => c.text())).toEqual(['Origin', 'Category'])
    const cells = row(m, 'L1-LIB-010').findAll('[data-testid=register-tag]')
    expect(cells.map((c) => c.attributes('data-column'))).toEqual(['origin', 'category'])
    expect(cells.map((c) => c.text())).toEqual(['Brief', 'Capacity'])
    expect(row(m, 'r0').findAll('[data-testid=register-tag]').map((c) => c.text())).toEqual(['Brief', '']) // titles take tags too
    expect(row(m, 'r4').findAll('[data-testid=register-tag]').map((c) => c.text())).toEqual(['', '']) // notes too
  })

  it('has no tag columns when none are declared', async () => {
    const snap = example('renovation')
    snap.register.columns = []
    const m = await mountView(snap)
    expect(m.wrapper.findAll('[data-testid=register-column]')).toHaveLength(0)
    expect(m.wrapper.findAll('[data-testid=register-tag]')).toHaveLength(0)
  })
})

describe('selection and the details panel', () => {
  it('a single click only selects: the closed panel stays closed (#358)', async () => {
    const m = await mountView()
    await row(m, 'L1-LIB-010').trigger('click')
    expect(row(m, 'L1-LIB-010').attributes('aria-selected')).toBe('true')
    expect(row(m, 'L1-LIB-010').classes()).toContain('selected')
    expect(m.opened).toEqual([])
    expect(m.ctx.detailsId.value).toBeNull()
  })

  it('a double-click on a requirement opens the panel on it; on a title it does not (#358)', async () => {
    const m = await mountView()
    await row(m, 'r0').trigger('dblclick')
    expect(m.opened).toEqual([])
    await row(m, 'L1-LIB-010').trigger('click')
    await row(m, 'L1-LIB-010').trigger('dblclick')
    expect(m.opened).toEqual(['L1-LIB-010'])
    expect(m.ctx.detailsId.value).toBe('L1-LIB-010')
    expect(row(m, 'L1-LIB-010').attributes('aria-selected')).toBe('true')
  })

  it('while the panel is open, a click on another requirement switches it; a title or several rows close it (#358)', async () => {
    const m = await mountView()
    await row(m, 'L1-LIB-010').trigger('dblclick')
    await row(m, 'L1-LIB-011').trigger('click')
    expect(m.opened).toEqual(['L1-LIB-010', 'L1-LIB-011'])
    const closesBefore = m.closes()
    await row(m, 'r0').trigger('click')
    expect(m.closes()).toBeGreaterThan(closesBefore)
    expect(m.ctx.detailsId.value).toBeNull()
    // closed now: clicks only select again
    await row(m, 'L1-LIB-010').trigger('click')
    await row(m, 'L1-LIB-011').trigger('click', { shiftKey: true })
    expect(m.wrapper.findAll('[aria-selected=true]').map((r) => r.attributes('data-key'))).toEqual(['L1-LIB-010', 'L1-LIB-011'])
    expect(m.opened).toEqual(['L1-LIB-010', 'L1-LIB-011'])
  })

  it('selects a range with Shift-click and moves with the arrow keys; an open panel follows the keys', async () => {
    const m = await mountView()
    await row(m, 'L0-LIB-001').trigger('click')
    await row(m, 'L1-LIB-011').trigger('click', { shiftKey: true })
    expect(m.wrapper.findAll('[aria-selected=true]').map((r) => r.attributes('data-key'))).toEqual(['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011'])
    await row(m, 'L0-LIB-001').trigger('click')
    await m.wrapper.get('[data-testid=register-grid]').trigger('keydown', { key: 'ArrowDown' })
    expect(row(m, 'L1-LIB-010').attributes('aria-selected')).toBe('true')
    expect(m.opened).toEqual([])
    await row(m, 'L1-LIB-010').trigger('dblclick')
    await m.wrapper.get('[data-testid=register-grid]').trigger('keydown', { key: 'ArrowDown' })
    expect(m.opened.at(-1)).toBe('L1-LIB-011')
  })

  it('does not touch the shared task selection', async () => {
    const m = await mountView()
    await row(m, 'L0-LIB-001').trigger('click')
    expect(m.ctx.selection.selectedId.value).toBeNull()
  })

  it('drops a selected row that is gone from the next snapshot', async () => {
    const m = await mountView()
    await row(m, 'L1-LIB-010').trigger('click')
    const next = structuredClone(m.ctx.snapshot.snapshot.value!)
    next.meta.snapshot_id += '-b2'
    next.register.rows = next.register.rows.filter((r) => r.id !== 'L1-LIB-010')
    next.requirements.records = next.requirements.records.filter((r) => r.id !== 'L1-LIB-010')
    m.service.serve(next)
    await m.ctx.snapshot.refresh()
    await flushPromises()
    expect(m.wrapper.findAll('[aria-selected=true]')).toHaveLength(0)
  })

  it('closes the panel when the view goes away', async () => {
    const m = await mountView()
    const before = m.closes()
    m.wrapper.unmount()
    expect(m.closes()).toBe(before + 1)
  })
})

describe('status bar', () => {
  it('shows the counts of requirements, assumptions, titles and notes, and nothing about coverage', async () => {
    const m = await mountView()
    const text = m.wrapper.get('[data-testid=register-status]').text()
    const c = m.ctx.snapshot.snapshot.value!.register.counts
    expect(c).toEqual({ requirements: 8, assumptions: 1, titles: 3, notes: 1 })
    expect(m.wrapper.get('[data-testid=register-counts]').text()).toBe('8 requirements · 1 assumption · 3 titles · 1 note')
    expect(text).not.toMatch(/task|coverage|without|no task/i)
  })

  it('shows no task rows or coverage text anywhere in the view', async () => {
    const m = await mountView()
    expect(m.wrapper.text()).not.toMatch(/no task|without task|coverage|tasks without requirement/i)
    expect(m.wrapper.find('[data-uncovered]').exists()).toBe(false)
  })

  it('shows Saving… while an edit is on its way', async () => {
    const never = (() => new Promise(() => {})) as unknown as typeof fetch
    const m = await mountView(example('renovation'), { token: true, fetchImpl: never })
    expect(m.wrapper.find('[data-testid=register-saving]').exists()).toBe(false)
    void m.ctx.edits.submit({ op: 'add_column', name: 'Owner' })
    await flushPromises()
    expect(m.wrapper.get('[data-testid=register-saving]').text()).toBe('Saving…')
  })
})

describe('read-only and extension slots', () => {
  const slots = {
    toolbar: () => h('button', { 'data-testid': 'x-toolbar' }, 'toolbar'),
    handle: () => h('span', { 'data-testid': 'x-handle' }, '⋮⋮'),
    statement: (p: { line: { key: string } }) => h('input', { 'data-testid': 'x-statement', 'data-key': p.line.key }),
    tag: (p: { column: { id: string }; value: string }) => h('input', { 'data-testid': 'x-tag', 'data-column': p.column.id, value: p.value }),
    'column-header': (p: { column: { name: string } }) => h('span', { 'data-testid': 'x-col' }, p.column.name),
    'header-end': () => h('button', { 'data-testid': 'x-add-column' }, '+'),
    status: () => h('span', { 'data-testid': 'x-status' }, 'Saved'),
  }

  it('renders no slot content without the edit token', async () => {
    const m = await mountView(example('renovation'), { token: false, slots })
    for (const id of ['x-toolbar', 'x-handle', 'x-statement', 'x-tag', 'x-col', 'x-add-column', 'x-status']) {
      expect(m.wrapper.find(`[data-testid=${id}]`).exists(), id).toBe(false)
    }
    expect(m.wrapper.find('[data-testid=register-statement]').exists()).toBe(true)
    expect(m.wrapper.find('input, textarea, select, [contenteditable]').exists()).toBe(false)
  })

  it('renders the toolbar, handle, statement, tag, header and status slots with the edit token', async () => {
    const m = await mountView(example('renovation'), { token: true, slots })
    expect(m.wrapper.find('[data-testid=x-toolbar]').exists()).toBe(true)
    expect(m.wrapper.findAll('[data-testid=x-handle]')).toHaveLength(m.ctx.snapshot.snapshot.value!.register.rows.length)
    // the statement slot replaces the statement text of requirement and assumption rows only
    expect(m.wrapper.findAll('[data-testid=x-statement]')).toHaveLength(9)
    expect(m.wrapper.find('[data-testid=register-statement]').exists()).toBe(false)
    expect(m.wrapper.findAll('[data-testid=x-tag]')).toHaveLength(2 * 13)
    expect(m.wrapper.findAll('[data-testid=x-col]').map((c) => c.text())).toEqual(['Origin', 'Category'])
    expect(m.wrapper.find('[data-testid=x-add-column]').exists()).toBe(true)
    expect(m.wrapper.find('[data-testid=x-status]').exists()).toBe(true)
  })

  it('shows the register read-only with a notice for the old layout, and nothing editable even with a token', async () => {
    const snap = example('renovation')
    snap.requirements.layout = 'legacy'
    const m = await mountView(snap, { token: true, slots })
    expect(m.wrapper.get('[data-testid=register-legacy-notice]').text()).toContain('planner migrate')
    expect(rowEls(m).length).toBeGreaterThan(0)
    for (const id of ['x-toolbar', 'x-handle', 'x-statement', 'x-tag', 'x-add-column']) {
      expect(m.wrapper.find(`[data-testid=${id}]`).exists(), id).toBe(false)
    }
  })

  it('shows no notice for the new layout', async () => {
    const m = await mountView()
    expect(m.wrapper.find('[data-testid=register-legacy-notice]').exists()).toBe(false)
  })

  it('provides the view context to components in slots', async () => {
    const { useRegisterView } = await import('./context')
    let seen: ReturnType<typeof useRegisterView> | null = null
    const Probe = { setup: () => ((seen = useRegisterView()), () => h('i')) }
    await mountView(example('renovation'), { token: true, slots: { toolbar: () => h(Probe) } })
    expect(seen).not.toBeNull()
    expect(seen!.editable.value).toBe(true)
    expect(seen!.lines.value.visible.length).toBe(13)
  })
})

describe('empty and conflicts', () => {
  it('says so when there are no requirements', async () => {
    const snap = example('renovation')
    snap.requirements = { layout: 'none', files: [], records: [] }
    snap.register = { columns: [], rows: [], counts: { requirements: 0, assumptions: 0, titles: 0, notes: 0 } }
    const m = await mountView(snap)
    expect(m.wrapper.get('[data-testid=register-empty]').text()).toContain('No requirements yet')
    expect(m.wrapper.get('[data-testid=register-counts]').text()).toBe('0 requirements · 0 assumptions · 0 titles · 0 notes')
  })

  it('shows a conflict with your text and Copy', async () => {
    const reply = () => new Response(JSON.stringify({ conflict: { item: { kind: 'requirement', id: 'L1-LIB-010' }, yours: 'My text', theirs: 'Their text' } }), { status: 409 })
    const env = await startedContext(example('renovation'), { edits: { token: () => 'tok', fetchImpl: (async () => reply()) as unknown as typeof fetch } })
    const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' })
    await flushPromises()
    await env.ctx.edits.submit({ op: 'set_field', id: 'L1-LIB-010', fingerprint: 'f', field: 'statement', value: 'My text' })
    await flushPromises()
    expect(wrapper.get('[data-testid=register-conflict]').text()).toContain('L1-LIB-010')
    expect(wrapper.get('[data-testid=register-conflict-yours]').text()).toContain('My text')
    await wrapper.get('[data-testid=register-conflict-dismiss]').trigger('click')
    expect(wrapper.find('[data-testid=register-conflict]').exists()).toBe(false)
  })
})
