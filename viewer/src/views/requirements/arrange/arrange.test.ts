// The arranging part in the register view: + Element, the selection, the keyboard, the drag handles,
// titles and notes edited in place, and the status bar. The service is a fake fetch that records the
// requests, so each test says exactly what a button, a key or a drag sends.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { h } from 'vue'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, nextBuild, startedContext } from '@/app/testing'
import type { EditRequest } from '@/contract/edit'
import type { Snapshot } from '@/contract/snapshot'
import RequirementsView from '../RequirementsView.vue'
import { onRequirementDeleteRequest } from '../deleteRequest'
import { resetArrangeState } from './controller'
import { slots } from './index'

// renovation, as the view shows it:
//   r0 Reading spaces · L0-LIB-001 · L1-LIB-010 · L1-LIB-011 · r4 (note)
//   r5 Power and data · L0-ELC-001 · L1-ELC-020 · L1-ELC-021 · ASM-001
//   r10 Catalogue · L1-CAT-030 · L1-LIB-012 (not in register.yaml)
const SLOTS = Object.fromEntries(Object.entries(slots).map(([name, comp]) => [name, (props: Record<string, unknown>) => h(comp!, props)]))

type Request = EditRequest
interface Reply {
  status?: number
  body?: unknown
}

type Answer = (request: Request, n: number) => Reply | Promise<Reply>

function fakeFetch(reply: Answer = () => ({})) {
  const calls: Request[] = []
  const impl = (async (_url: string, init: RequestInit) => {
    const request = JSON.parse(String(init.body)) as Request
    calls.push(request)
    const r = await reply(request, calls.length)
    return new Response(JSON.stringify(r.body ?? { ok: true }), { status: r.status ?? 200 })
  }) as unknown as typeof fetch
  return { impl, calls }
}

const mounted: VueWrapper[] = []

async function mountRegister(snap: Snapshot = example('renovation'), reply?: Answer) {
  const fetcher = fakeFetch(reply)
  const env = await startedContext(snap, { edits: { token: () => 'tok', fetchImpl: fetcher.impl } })
  const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' }, SLOTS)
  mounted.push(wrapper)
  await flushPromises()
  return { ...env, wrapper, calls: fetcher.calls }
}
type M = Awaited<ReturnType<typeof mountRegister>>

const rowEl = (m: M, key: string) => m.wrapper.get(`[data-testid=register-row][data-key="${key}"]`)
const keys = (m: M) => m.wrapper.findAll('[data-testid=register-row]').map((r) => r.attributes('data-key'))
const click = async (m: M, key: string, init: MouseEventInit = {}) => {
  rowEl(m, key).element.dispatchEvent(new MouseEvent('click', { bubbles: true, ...init }))
  await flushPromises()
}
const selectRows = async (m: M, ...ks: string[]) => {
  await click(m, ks[0]!)
  for (const k of ks.slice(1)) await click(m, k, { ctrlKey: true })
}
const selectedKeys = (m: M) => [...m.wrapper.findAll('[data-testid=register-row][aria-selected=true]').map((r) => r.attributes('data-key'))]
const tb = (m: M, id: string) => m.wrapper.get(`[data-testid=${id}]`)
const press = async (m: M, init: KeyboardEventInit, target: Element = m.wrapper.get('[data-testid=register-grid]').element) => {
  target.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }))
  await flushPromises()
}
const ref = (m: M, key: string) => {
  const row = m.ctx.snapshot.snapshot.value!.register.rows.find((r) => (r.kind === 'req' ? r.id : `r${r.index}`) === key)!
  return row.arranged ? { index: row.index, fingerprint: row.fingerprint } : { id: row.id }
}
const type = async (m: M, text: string) => {
  const input = m.wrapper.get('[data-testid=register-new-input]')
  await input.setValue(text)
}

beforeEach(() => resetArrangeState())
afterEach(() => {
  onRequirementDeleteRequest(null)
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

describe('the toolbar', () => {
  it('is shown with the edit token, in the order of the wireframe, with "0 selected"', async () => {
    const m = await mountRegister()
    const bar = m.wrapper.get('[data-testid=register-toolbar]')
    expect(bar.findAll('button, select').map((e) => e.attributes('aria-label') || e.text())).toEqual(['+ Element', 'Type of the new element', '⇤ Outdent', '⇥ Indent', 'Move up', 'Move down', 'Delete', 'Details'])
    expect(tb(m, 'register-selected-count').text()).toBe('0 selected')
    expect(tb(m, 'register-indent').attributes('disabled')).toBeDefined()
    expect(tb(m, 'register-delete').attributes('disabled')).toBeDefined()
  })

  it('offers Requirement, Assumption, Title and Note, Requirement first', async () => {
    const m = await mountRegister()
    const select = tb(m, 'register-add-type')
    expect(select.findAll('option').map((o) => o.text())).toEqual(['Requirement', 'Assumption', 'Title', 'Note'])
    expect((select.element as HTMLSelectElement).value).toBe('requirement')
  })

  it('remembers the last type chosen', async () => {
    const m = await mountRegister()
    await tb(m, 'register-add-type').setValue('note')
    await tb(m, 'register-add').trigger('click')
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(true)
    expect((tb(m, 'register-add-type').element as HTMLSelectElement).value).toBe('note')
    m.wrapper.unmount()
    const again = mountWithContext(RequirementsView, m.ctx, { viewId: 'requirements' }, SLOTS)
    await flushPromises()
    expect((again.get('[data-testid=register-add-type]').element as HTMLSelectElement).value).toBe('note')
  })

  it('shows how many rows are selected: Shift-click a range, Ctrl-click one away', async () => {
    const m = await mountRegister()
    await click(m, 'L0-LIB-001')
    await click(m, 'L1-LIB-011', { shiftKey: true })
    expect(tb(m, 'register-selected-count').text()).toBe('3 selected')
    await click(m, 'L1-LIB-010', { ctrlKey: true })
    expect(selectedKeys(m)).toEqual(['L0-LIB-001', 'L1-LIB-011'])
    expect(tb(m, 'register-selected-count').text()).toBe('2 selected')
  })
})

describe('+ Element', () => {
  it('puts the new requirement below the selected row, at its indent, with the cursor in its text', async () => {
    const m = await mountRegister()
    await click(m, 'L1-LIB-010')
    await tb(m, 'register-add').trigger('click')
    const draft = m.wrapper.get('[data-testid=register-new-row]')
    expect(draft.element.previousElementSibling).toBe(rowEl(m, 'L1-LIB-010').element)
    expect(draft.attributes('data-indent')).toBe('2')
    expect(m.wrapper.get('[data-testid=register-new-input]').element).toBe(document.activeElement)
    expect(m.calls).toHaveLength(0) // nothing is written until text is typed
  })

  it('sends add_requirement {after, indent, statement, kind} on Enter and shows the row at once', async () => {
    const m = await mountRegister(undefined, () => ({ body: { ok: true, created_id: 'L1-LIB-020', rows: [{ index: 4, fingerprint: 'new', id: 'L1-LIB-020' }], requirements: [{ id: 'L1-LIB-020', fingerprint: 'rf' }] } }))
    await click(m, 'L1-LIB-010')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'The desks shall be adjustable.')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls).toEqual([{ token: 'tok', op: 'add_requirement', kind: 'requirement', after: ref(m, 'L1-LIB-010'), indent: 2, statement: 'The desks shall be adjustable.' }])
    expect(keys(m).slice(2, 5)).toEqual(['L1-LIB-010', 'L1-LIB-020', 'L1-LIB-011'])
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(false)
    // the new row is the selection, under the ID the service formed
    expect(selectedKeys(m)).toEqual(['L1-LIB-020'])
    expect(rowEl(m, 'L1-LIB-020').get('[data-testid=register-id]').text()).toBe('L1-LIB-020')
    expect(rowEl(m, 'L1-LIB-020').attributes('data-indent')).toBe('2')
  })

  it('adds an assumption with its kind', async () => {
    const m = await mountRegister()
    await tb(m, 'register-add-type').setValue('assumption')
    await click(m, 'ASM-001')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'Suppliers deliver on time.')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ op: 'add_requirement', kind: 'assumption', after: ref(m, 'ASM-001'), indent: 2 })
  })

  it('adds a title or a note with add_row', async () => {
    const m = await mountRegister(undefined, () => ({ body: { ok: true, rows: [{ index: 5, fingerprint: 'tt' }] } }))
    await tb(m, 'register-add-type').setValue('title')
    await click(m, 'L1-LIB-011')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'Payment terms')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls).toEqual([{ token: 'tok', op: 'add_row', kind: 'title', after: ref(m, 'L1-LIB-011'), indent: 2, text: 'Payment terms' }])
    const titles = m.wrapper.findAll('[data-testid=register-title]').map((t) => t.text())
    expect(titles).toContain('Payment terms')
    expect(keys(m).slice(3, 6)).toEqual(['L1-LIB-011', expect.stringMatching(/^r-\d+$/), 'r4'])
  })

  it('with nothing selected the row goes at the end, after the last row', async () => {
    const m = await mountRegister()
    await tb(m, 'register-add').trigger('click')
    const draft = m.wrapper.get('[data-testid=register-new-row]')
    expect(draft.element.previousElementSibling).toBe(rowEl(m, 'L1-LIB-012').element)
    await type(m, 'Last one')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ op: 'add_requirement', after: { id: 'L1-LIB-012' }, indent: 0, statement: 'Last one' })
  })

  it('a note deselected before its snapshot comes in stays deselected, so the next row goes at the end (TO #201)', async () => {
    const m = await mountRegister(undefined, () => ({ body: { ok: true, rows: [{ index: 13, fingerprint: 'nn' }] } }))
    await tb(m, 'register-add-type').setValue('note')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'Ask the architect')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const added = keys(m).at(-1)!
    expect(selectedKeys(m)).toEqual([added])
    // the owner Ctrl-clicks the new note (focus stays on it) before the service's snapshot arrives
    await click(m, added, { ctrlKey: true })
    expect(selectedKeys(m)).toEqual([])
    const next = nextBuild(m.ctx.snapshot.snapshot.value!, 2, (s) => {
      s.register.rows.push({ index: s.register.rows.length, kind: 'note', text: 'Ask the architect', indent: 0, tags: {}, fingerprint: 'nn', arranged: true })
    })
    m.service.serve(next)
    m.service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: 'incomplete' })
    await flushPromises()
    expect(selectedKeys(m)).toEqual([])
    await tb(m, 'register-add').trigger('click')
    const draft = m.wrapper.get('[data-testid=register-new-row]')
    expect(draft.element.previousElementSibling?.getAttribute('data-key')).toBe(keys(m).at(-1))
    expect(draft.attributes('data-indent')).toBe('0')
  })

  it('below the last selected row when several are selected, and below a collapsed title after its rows', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-011', 'L0-LIB-001')
    await tb(m, 'register-add').trigger('click')
    expect(m.wrapper.get('[data-testid=register-new-row]').element.previousElementSibling).toBe(rowEl(m, 'L1-LIB-011').element)
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Escape' })
    await m.wrapper.get(`[data-testid=register-row][data-key=r5] [data-testid=register-toggle]`).trigger('click')
    await click(m, 'r5')
    await tb(m, 'register-add').trigger('click')
    expect(m.wrapper.get('[data-testid=register-new-row]').element.previousElementSibling).toBe(rowEl(m, 'r5').element)
    await type(m, 'After the title')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ after: ref(m, 'ASM-001'), indent: 0 }) // below everything inside the collapsed title
  })

  it('Esc on a row that is still empty drops it without any request (TO #202)', async () => {
    const m = await mountRegister()
    await click(m, 'L1-LIB-010')
    await tb(m, 'register-add').trigger('click')
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(true)
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(false)
    expect(m.calls).toHaveLength(0)
    expect(keys(m)).toHaveLength(13)
  })

  it('Esc after typing cancels too, and leaving an empty row drops it', async () => {
    const m = await mountRegister()
    await tb(m, 'register-add').trigger('click')
    await type(m, 'abc')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    await tb(m, 'register-add').trigger('click')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('blur')
    await flushPromises()
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(false)
    expect(m.calls).toHaveLength(0)
  })

  it('offers the typed text again when the service refuses the row', async () => {
    const m = await mountRegister(undefined, () => ({ status: 400, body: { problem: { code: 'INVALID_VALUE', message: 'No.' } } }))
    await tb(m, 'register-add').trigger('click')
    await type(m, 'Keep me')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(keys(m)).toHaveLength(13)
    expect((m.wrapper.get('[data-testid=register-new-input]').element as HTMLInputElement).value).toBe('Keep me')
  })

  it('a second + Element sends the first row before it opens the next', async () => {
    const m = await mountRegister(undefined, (_r, n) => ({ body: { ok: true, created_id: `NEW-00${n}`, rows: [{ index: 1, fingerprint: 'f' }] } }))
    await click(m, 'L1-LIB-010')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'First')
    await tb(m, 'register-add').trigger('click')
    await flushPromises()
    expect(m.calls).toHaveLength(1)
    expect(m.wrapper.find('[data-testid=register-new-row]').exists()).toBe(true)
  })
})

describe('Indent, Outdent and the keyboard', () => {
  it('Indent and Outdent send indent_rows with every selected row and the rows nested under them', async () => {
    const m = await mountRegister()
    await selectRows(m, 'r5')
    await tb(m, 'register-outdent').trigger('click') // r5 is at the left edge: the service says no
    await flushPromises()
    expect(m.calls[0]).toEqual({
      token: 'tok',
      op: 'indent_rows',
      delta: -1,
      rows: ['r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001'].map((k) => ref(m, k)),
    })
  })

  it('Tab, Shift+Tab, Alt+Down and Alt+Up send the same request as their buttons', async () => {
    const buttons = await mountRegister()
    await selectRows(buttons, 'L1-LIB-011')
    const asked = async (m: M, act: () => Promise<void>) => {
      const before = m.calls.length
      await act()
      await flushPromises()
      return m.calls.slice(before)
    }
    const viaButtons = {
      indent: await asked(buttons, () => tb(buttons, 'register-indent').trigger('click')),
      outdent: await asked(buttons, () => tb(buttons, 'register-outdent').trigger('click')),
      down: await asked(buttons, () => tb(buttons, 'register-move-down').trigger('click')),
      up: await asked(buttons, () => tb(buttons, 'register-move-up').trigger('click')),
    }
    buttons.wrapper.unmount()

    resetArrangeState()
    const keysM = await mountRegister()
    await selectRows(keysM, 'L1-LIB-011')
    const viaKeys = {
      indent: await asked(keysM, () => press(keysM, { key: 'Tab' })),
      outdent: await asked(keysM, () => press(keysM, { key: 'Tab', shiftKey: true })),
      down: await asked(keysM, () => press(keysM, { key: 'ArrowDown', altKey: true })),
      up: await asked(keysM, () => press(keysM, { key: 'ArrowUp', altKey: true })),
    }
    expect(viaKeys).toEqual(viaButtons)
    expect(viaKeys.indent[0]).toMatchObject({ op: 'indent_rows', delta: 1, rows: [ref(keysM, 'L1-LIB-011')] })
    expect(viaKeys.outdent[0]).toMatchObject({ op: 'indent_rows', delta: -1 })
    expect(viaKeys.down[0]).toMatchObject({ op: 'move_rows', after: ref(keysM, 'r4'), rows: [ref(keysM, 'L1-LIB-011')] })
    // no snapshot since the move down: the request names L1-LIB-011 where the file has it now (below r4)
    expect(viaKeys.up[0]).toMatchObject({ op: 'move_rows', after: ref(keysM, 'L1-LIB-010'), rows: [{ ...ref(keysM, 'L1-LIB-011'), index: 4 }] })
  })

  it('keys do not indent or move while a cell is being edited', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-010')
    await rowEl(m, 'r4').get('[data-testid=register-note]').trigger('dblclick')
    const input = m.wrapper.get('[data-testid=register-row-input]')
    await press(m, { key: 'Tab' }, input.element)
    await press(m, { key: 'ArrowDown', altKey: true }, input.element)
    expect(m.calls).toHaveLength(0)
  })

  it('Tab with nothing selected is left to the browser', async () => {
    const m = await mountRegister()
    const event = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    m.wrapper.get('[data-testid=register-grid]').element.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
    expect(m.calls).toHaveLength(0)
  })

  it('Alt+Arrow moves the rows and not the selection', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-010')
    await press(m, { key: 'ArrowDown', altKey: true })
    expect(selectedKeys(m)).toEqual(['L1-LIB-010'])
    expect(keys(m).slice(1, 5)).toEqual(['L0-LIB-001', 'L1-LIB-011', 'L1-LIB-010', 'r4'])
  })

  it('the arrows are off at the top and at the bottom of the register', async () => {
    const m = await mountRegister()
    await selectRows(m, 'r0')
    expect(tb(m, 'register-move-up').attributes('disabled')).toBeDefined()
    await selectRows(m, 'L1-LIB-012')
    expect(tb(m, 'register-move-down').attributes('disabled')).toBeDefined()
    expect(tb(m, 'register-move-up').attributes('disabled')).toBeUndefined()
  })

  it('moving a title moves its nested rows with it, and the selection follows the key from the next snapshot', async () => {
    const m = await mountRegister()
    await selectRows(m, 'r0')
    await tb(m, 'register-move-down').trigger('click')
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ op: 'move_rows', after: ref(m, 'ASM-001'), rows: ['r0', 'L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011', 'r4'].map((k) => ref(m, k)) })
    // on screen at once: Power and data and its rows first, then Reading spaces and its rows
    expect(keys(m).slice(0, 11)).toEqual(['r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001', 'r0', 'L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011', 'r4', 'r10'])
    expect(selectedKeys(m)).toEqual(['r0'])
    // the next snapshot: the file's indexes changed, so the title is now r1 (the row that was at 5 is r0)
    const next = nextBuild(m.ctx.snapshot.snapshot.value!, 2, (s) => {
      const order = [5, 6, 7, 8, 9, 0, 1, 2, 3, 4, 10, 11, 12]
      const old = structuredClone(s.register.rows)
      s.register.rows = order.map((p, i) => ({ ...old[p]!, index: old[p]!.arranged ? i : null }))
    })
    m.service.serve(next)
    m.service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: 'incomplete' })
    await flushPromises()
    const movedTitle = m.wrapper.findAll('[data-testid=register-row]').find((r) => r.find('[data-testid=register-title]').exists() && r.get('[data-testid=register-title]').text() === 'Reading spaces')!
    expect(movedTitle.attributes('data-key')).toBe('r5')
    expect(selectedKeys(m)).toEqual(['r5'])
  })

  it('down, up and down again goes one place, with late snapshots from before and between the moves (#400)', async () => {
    let release = (): void => {}
    const m = await mountRegister(undefined, async (_r, n) => {
      if (n === 2) await new Promise<void>((resolve) => (release = resolve))
      return { body: { ok: true, edit_seq: 100 + n } }
    })
    const first = structuredClone(m.ctx.snapshot.snapshot.value!)
    const serve = async (build: number, seq: number, order: number[]) => {
      const next = nextBuild(first, build, (s) => {
        s.meta.edit_seq = seq
        const old = structuredClone(s.register.rows)
        s.register.rows = order.map((p, i) => ({ ...old[p]!, index: old[p]!.arranged ? i : null }))
      })
      m.service.serve(next)
      m.service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: 'incomplete' })
      await flushPromises()
    }
    const original = [...first.register.rows.keys()]
    const down = original.map((p) => (p === 2 ? 3 : p === 3 ? 2 : p))
    const top = () => keys(m).slice(1, 5)
    const refs = { rows: [ref(m, 'L1-LIB-010')], after: ref(m, 'L1-LIB-011') }

    await selectRows(m, 'L1-LIB-010')
    await press(m, { key: 'ArrowDown', altKey: true })
    await press(m, { key: 'ArrowUp', altKey: true })
    expect(m.calls).toHaveLength(2)
    // while Up is on its way: a build from before both moves, which already has the rows where Up puts them
    await serve(2, 100, original)
    release()
    await flushPromises()
    // then the build that was running when Up was written: it holds Down only
    await serve(3, 101, down)
    expect(top()).toEqual(['L0-LIB-001', 'L1-LIB-010', 'L1-LIB-011', 'r4'])

    await tb(m, 'register-move-down').trigger('click')
    await flushPromises()
    expect(m.calls[2]).toMatchObject({ op: 'move_rows', ...refs })
    expect(top()).toEqual(['L0-LIB-001', 'L1-LIB-011', 'L1-LIB-010', 'r4'])
    await serve(4, 103, down)
    expect(top()).toEqual(['L0-LIB-001', 'L1-LIB-011', 'L1-LIB-010', 'r4'])
    expect(m.ctx.edits.view.value!.register).toBe(m.ctx.snapshot.snapshot.value!.register) // nothing left on top
  })

  it('shows the display of a refused indent undone and tells why', async () => {
    const m = await mountRegister(undefined, () => ({ status: 400, body: { problem: { code: 'INDENT_NOT_ALLOWED', message: 'Row two levels deeper.' } } }))
    await selectRows(m, 'L1-LIB-010')
    await tb(m, 'register-indent').trigger('click')
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ op: 'indent_rows', delta: 1 })
    expect(rowEl(m, 'L1-LIB-010').attributes('data-indent')).toBe('2')
    expect(m.ctx.toasts.toasts.map((t) => t.text)).toContain('Row two levels deeper.')
  })

  it('indents the selected rows at once and keeps them selected', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-011', 'r4')
    await tb(m, 'register-indent').trigger('click')
    await flushPromises()
    expect(rowEl(m, 'L1-LIB-011').attributes('data-indent')).toBe('3')
    expect(rowEl(m, 'r4').attributes('data-indent')).toBe('3')
    expect(selectedKeys(m)).toEqual(['L1-LIB-011', 'r4'])
  })
})

describe('Delete', () => {
  it('deletes titles and notes with delete_rows, the rows under a title move up one level', async () => {
    const m = await mountRegister()
    await selectRows(m, 'r5')
    await tb(m, 'register-delete').trigger('click')
    await flushPromises()
    expect(m.calls).toEqual([{ token: 'tok', op: 'delete_rows', rows: [ref(m, 'r5')] }])
    expect(keys(m)).not.toContain('r5')
    expect(rowEl(m, 'L0-ELC-001').attributes('data-indent')).toBe('0')
    expect(rowEl(m, 'ASM-001').attributes('data-indent')).toBe('1')
    expect(tb(m, 'register-selected-count').text()).toBe('0 selected')
  })

  it('hands requirements and assumptions to the confirmation and sends nothing for them', async () => {
    const asked: string[][] = []
    onRequirementDeleteRequest((ids) => asked.push(ids))
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-010', 'ASM-001')
    await tb(m, 'register-delete').trigger('click')
    await flushPromises()
    expect(asked).toEqual([['L1-LIB-010', 'ASM-001']])
    expect(m.calls).toHaveLength(0)
  })

  it('without a confirmation handler, a requirement is not deleted', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-010')
    await tb(m, 'register-delete').trigger('click')
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    expect(keys(m)).toContain('L1-LIB-010')
  })

  it('a mixed selection deletes the title now and asks for the requirement', async () => {
    const asked: string[][] = []
    onRequirementDeleteRequest((ids) => asked.push(ids))
    const m = await mountRegister()
    await selectRows(m, 'r4', 'L1-LIB-010')
    await tb(m, 'register-delete').trigger('click')
    await flushPromises()
    expect(m.calls).toEqual([{ token: 'tok', op: 'delete_rows', rows: [ref(m, 'r4')] }])
    expect(asked).toEqual([['L1-LIB-010']])
    expect(selectedKeys(m)).toEqual(['L1-LIB-010'])
  })
})

describe('titles and notes in place', () => {
  it('double-click, type, Enter sends set_row_text and shows the new text', async () => {
    const m = await mountRegister()
    await rowEl(m, 'r5').get('[data-testid=register-title]').trigger('dblclick')
    const input = m.wrapper.get('[data-testid=register-row-input]')
    expect((input.element as HTMLInputElement).value).toBe('Power and data')
    await input.setValue('Power')
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls).toEqual([{ token: 'tok', op: 'set_row_text', row: ref(m, 'r5'), text: 'Power' }])
    expect(rowEl(m, 'r5').get('[data-testid=register-title]').text()).toBe('Power')
    expect(m.wrapper.find('[data-testid=register-row-input]').exists()).toBe(false)
  })

  it('Esc cancels without a request, and so does Enter on unchanged or empty text', async () => {
    const m = await mountRegister()
    await rowEl(m, 'r4').get('[data-testid=register-note]').trigger('dblclick')
    await m.wrapper.get('[data-testid=register-row-input]').setValue('changed')
    await m.wrapper.get('[data-testid=register-row-input]').trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(rowEl(m, 'r4').get('[data-testid=register-note]').text()).toContain('Confirm the seat count')
    await rowEl(m, 'r0').get('[data-testid=register-title]').trigger('dblclick')
    await m.wrapper.get('[data-testid=register-row-input]').trigger('keydown', { key: 'Enter' })
    await rowEl(m, 'r0').get('[data-testid=register-title]').trigger('dblclick')
    await m.wrapper.get('[data-testid=register-row-input]').setValue('   ')
    await m.wrapper.get('[data-testid=register-row-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    expect(rowEl(m, 'r0').get('[data-testid=register-title]').text()).toBe('Reading spaces')
  })

  it('stays open with what is typed when a row is added above, and renames the same title (#392)', async () => {
    const m = await mountRegister()
    const before = ref(m, 'r5')
    await rowEl(m, 'r5').get('[data-testid=register-title]').trigger('dblclick')
    const input = m.wrapper.get('[data-testid=register-row-input]')
    await input.setValue('Power')

    const next = structuredClone(example('renovation'))
    next.meta.snapshot_id = 'next'
    next.register.rows.unshift({ index: 0, kind: 'note', text: 'Added above', indent: 0, tags: {}, fingerprint: 'cccccccccccc', arranged: true })
    next.register.rows.forEach((r, i) => i > 0 && r.arranged && r.index !== null && r.index++)
    m.service.serve(next)
    m.service.emit('ready', { snapshot_id: 'next', state: next.meta.state } as never)
    await flushPromises()
    expect(m.wrapper.text()).toContain('Added above')
    expect(m.calls).toHaveLength(0) // nothing half-typed was saved
    const now = m.wrapper.get('[data-testid=register-row-input]')
    expect(now.element).toBe(input.element)
    expect((now.element as HTMLInputElement).value).toBe('Power')

    await now.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls).toMatchObject([{ op: 'set_row_text', row: before, text: 'Power' }])
    expect(rowEl(m, 'r6').get('[data-testid=register-title]').text()).toBe('Power')
  })

  it('a title added a moment ago can be renamed before the next snapshot, using the index of the answer', async () => {
    const m = await mountRegister(undefined, (r) => (r.op === 'add_row' ? { body: { ok: true, rows: [{ index: 6, fingerprint: 'abc123abc123' }] } } : {}))
    await tb(m, 'register-add-type').setValue('title')
    await click(m, 'L1-LIB-011')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'Payment terms')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const title = m.wrapper.findAll('[data-testid=register-title]').find((t) => t.text() === 'Payment terms')!
    await title.trigger('dblclick')
    await m.wrapper.get('[data-testid=register-row-input]').setValue('Payments')
    await m.wrapper.get('[data-testid=register-row-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.calls[1]).toEqual({ token: 'tok', op: 'set_row_text', row: { index: 6, fingerprint: 'abc123abc123' }, text: 'Payments' })
  })
})

describe('the status bar', () => {
  it('shows "Saved hh:mm" and the last change after a save, and nothing before', async () => {
    const m = await mountRegister()
    expect(m.wrapper.find('[data-testid=register-saved]').exists()).toBe(false)
    await selectRows(m, 'L1-LIB-010')
    await tb(m, 'register-move-down').trigger('click')
    await flushPromises()
    expect(m.wrapper.get('[data-testid=register-saved]').text()).toMatch(/^Saved \d\d:\d\d$/)
    expect(m.wrapper.get('[data-testid=register-last-change]').text()).toBe('Last change: Moved down L1-LIB-010')
  })

  it('does not mark or count new rows', async () => {
    const m = await mountRegister()
    expect(m.wrapper.get('[data-testid=register-status]').text()).not.toMatch(/new/i)
  })
})

describe('drag handles', () => {
  it('has a handle on every row with a glyph of at least 14 px (TO #204)', async () => {
    const m = await mountRegister()
    const handles = m.wrapper.findAll('[data-testid=register-handle]')
    expect(handles).toHaveLength(13)
    for (const handle of handles) {
      expect(handle.text()).toBe('⋮⋮')
      expect(parseFloat((handle.element as HTMLElement).style.fontSize)).toBeGreaterThanOrEqual(14)
    }
  })

  /** Row boxes for the pointer: 30 px per visible row from the top of the grid. */
  function layout(m: M) {
    const grid = m.wrapper.get('[data-testid=register-grid]').element
    grid.getBoundingClientRect = () => ({ top: 0, left: 10, width: 800, height: 400, bottom: 400, right: 810, x: 10, y: 0, toJSON: () => ({}) })
    m.wrapper.findAll('[data-testid=register-row]').forEach((r, i) => {
      r.element.getBoundingClientRect = () => ({ top: i * 30, left: 10, width: 800, height: 30, bottom: i * 30 + 30, right: 810, x: 10, y: i * 30, toJSON: () => ({}) })
    })
  }
  const pointer = (type: string, y: number, target: EventTarget = window) => target.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: 20, clientY: y, button: 0 }))
  const handleOf = (m: M, key: string) => rowEl(m, key).get('[data-testid=register-handle]').element
  const indicator = () => document.querySelector<HTMLElement>('[data-testid=register-drop-indicator]')

  it('drags a title with its nested rows below another row and shows a drop indicator while dragging', async () => {
    const m = await mountRegister()
    layout(m)
    pointer('pointerdown', 5 * 30 + 15, handleOf(m, 'r5'))
    pointer('pointermove', 12 * 30 + 1) // before the 13th row (L1-LIB-012)
    await flushPromises()
    expect(indicator()).not.toBeNull()
    expect(indicator()!.style.top).toBe(`${12 * 30 - 1}px`)
    expect(indicator()!.getAttribute('data-refused')).toBe('false')
    pointer('pointerup', 12 * 30 + 1)
    await flushPromises()
    expect(indicator()).toBeNull()
    expect(m.calls).toEqual([
      { token: 'tok', op: 'move_rows', after: ref(m, 'L1-CAT-030'), rows: ['r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001'].map((k) => ref(m, k)) },
    ])
    expect(keys(m).slice(5)).toEqual(['r10', 'L1-CAT-030', 'r5', 'L0-ELC-001', 'L1-ELC-020', 'L1-ELC-021', 'ASM-001', 'L1-LIB-012'])
    expect(selectedKeys(m)).toEqual(['r5'])
  })

  it('drags the whole selection when the dragged row is selected', async () => {
    const m = await mountRegister()
    layout(m)
    await selectRows(m, 'L1-LIB-010', 'L1-ELC-020')
    pointer('pointerdown', 2 * 30 + 15, handleOf(m, 'L1-LIB-010'))
    pointer('pointermove', 11 * 30 + 1) // between r10 and L1-CAT-030: indent 2 under 0, too deep
    pointer('pointerup', 11 * 30 + 1)
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    pointer('pointerdown', 2 * 30 + 15, handleOf(m, 'L1-LIB-010'))
    pointer('pointermove', 12 * 30 + 1) // below L1-CAT-030 (1): indent 2 is one deeper
    pointer('pointerup', 12 * 30 + 1)
    await flushPromises()
    expect(m.calls[0]).toMatchObject({ op: 'move_rows', after: ref(m, 'L1-CAT-030'), rows: [ref(m, 'L1-LIB-010'), ref(m, 'L1-ELC-020')] })
  })

  it('refuses a drop that would be more than one level deeper than the row above: nothing changes', async () => {
    const m = await mountRegister()
    layout(m)
    pointer('pointerdown', 2 * 30 + 15, handleOf(m, 'L1-LIB-010')) // indent 2
    pointer('pointermove', 11 * 30 + 1) // directly below the title Catalogue (indent 0)
    await flushPromises()
    expect(indicator()!.getAttribute('data-refused')).toBe('true')
    pointer('pointerup', 11 * 30 + 1)
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    expect(keys(m)).toHaveLength(13)
    expect(keys(m)[2]).toBe('L1-LIB-010')
    expect(rowEl(m, 'L1-LIB-010').attributes('data-indent')).toBe('2')
    expect(m.ctx.toasts.toasts.map((t) => t.text).join()).toContain('one level deeper')
    expect(indicator()).toBeNull()
  })

  it('a press without a move is a click: it does not drag', async () => {
    const m = await mountRegister()
    layout(m)
    pointer('pointerdown', 2 * 30 + 15, handleOf(m, 'L1-LIB-010'))
    pointer('pointerup', 2 * 30 + 15)
    await flushPromises()
    expect(m.calls).toHaveLength(0)
    expect(indicator()).toBeNull()
  })

  it('Esc during a drag cancels it', async () => {
    const m = await mountRegister()
    layout(m)
    pointer('pointerdown', 5 * 30 + 15, handleOf(m, 'r5'))
    pointer('pointermove', 12 * 30 + 1)
    await flushPromises()
    expect(indicator()).not.toBeNull()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))
    await flushPromises()
    pointer('pointerup', 12 * 30 + 1)
    await flushPromises()
    expect(indicator()).toBeNull()
    expect(m.calls).toHaveLength(0)
  })

  it('dropping where the row already is sends nothing', async () => {
    const m = await mountRegister()
    layout(m)
    pointer('pointerdown', 5 * 30 + 15, handleOf(m, 'r5'))
    pointer('pointermove', 5 * 30 + 1)
    pointer('pointerup', 5 * 30 + 1)
    await flushPromises()
    expect(m.calls).toHaveLength(0)
  })
})

// TO #203 under load: snapshots are built while the owner keeps arranging. A build that read the file
// before an edit was written arrives after its answer; one that read it after can arrive before.
describe('snapshots that arrive while arranging', () => {
  const serveBuild = async (m: M, build: number, patch?: (s: Snapshot) => void) => {
    const next = nextBuild(example('renovation'), build, patch)
    m.service.serve(next)
    m.service.emit('ready', { snapshot_id: next.meta.snapshot_id, state: 'incomplete' })
    await flushPromises()
  }

  it('a snapshot built before a move was written does not undo it on screen, and the next move starts from it', async () => {
    const m = await mountRegister()
    await selectRows(m, 'L1-LIB-011')
    await press(m, { key: 'ArrowDown', altKey: true })
    expect(keys(m).slice(0, 5)).toEqual(['r0', 'L0-LIB-001', 'L1-LIB-010', 'r4', 'L1-LIB-011'])
    await serveBuild(m, 2) // read before the move was written: the old order
    expect(keys(m).slice(0, 5)).toEqual(['r0', 'L0-LIB-001', 'L1-LIB-010', 'r4', 'L1-LIB-011'])
    await press(m, { key: 'ArrowUp', altKey: true })
    // back below L1-LIB-010, where it came from; not below L0-LIB-001 (one step up from the old order)
    expect(m.calls[1]).toMatchObject({ op: 'move_rows', after: ref(m, 'L1-LIB-010') })
  })

  /** The register with a service whose answers wait for `release()`. */
  async function mountHeld(reply: (request: Request) => Reply) {
    const waiting: Array<() => void> = []
    const calls: Request[] = []
    const impl = (async (_url: string, init: RequestInit) => {
      const request = JSON.parse(String(init.body)) as Request
      calls.push(request)
      await new Promise<void>((resolve) => waiting.push(resolve))
      const r = reply(request)
      return new Response(JSON.stringify(r.body ?? { ok: true }), { status: r.status ?? 200 })
    }) as unknown as typeof fetch
    const env = await startedContext(example('renovation'), { edits: { token: () => 'tok', fetchImpl: impl } })
    const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' }, SLOTS)
    mounted.push(wrapper)
    await flushPromises()
    const m: M = { ...env, wrapper, calls }
    const release = async () => {
      waiting.shift()?.()
      await flushPromises()
    }
    return { m, release }
  }

  it('a snapshot that already holds an outdent still on its way shows it once, not twice', async () => {
    const { m, release } = await mountHeld(() => ({ body: { ok: true, rows: [{ index: 3, fingerprint: 'outdented' }] } }))
    await selectRows(m, 'L1-LIB-011')
    await press(m, { key: 'Tab', shiftKey: true })
    expect(rowEl(m, 'L1-LIB-011').attributes('data-indent')).toBe('1')
    await serveBuild(m, 2, (s) => void Object.assign(s.register.rows[3]!, { indent: 1, fingerprint: 'outdented' }))
    expect(rowEl(m, 'L1-LIB-011').attributes('data-indent')).toBe('1') // not 0
    await release()
    expect(rowEl(m, 'L1-LIB-011').attributes('data-indent')).toBe('1')
    expect(m.ctx.edits.view.value!.register).toBe(m.ctx.snapshot.snapshot.value!.register)
  })

  it('a move of a row whose adding failed is not dropped silently: the owner is told', async () => {
    const { m, release } = await mountHeld((request) => (request.op === 'add_row' ? { status: 400, body: { problem: { code: 'INVALID_VALUE', message: 'No.' } } } : {}))
    await selectRows(m, 'L1-LIB-011')
    await tb(m, 'register-add-type').setValue('note')
    await tb(m, 'register-add').trigger('click')
    await type(m, 'new note')
    await m.wrapper.get('[data-testid=register-new-input]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const temp = keys(m).find((k) => k?.startsWith('r-'))!
    await selectRows(m, temp)
    await press(m, { key: 'ArrowUp', altKey: true }) // waits for the row to be added
    await release() // ... which fails
    await flushPromises()
    expect(m.calls.map((c) => c.op)).toEqual(['add_row'])
    expect(m.ctx.toasts.toasts.map((t) => t.text)).toContain('Not moved: a row is not saved yet. Try again in a moment.')
  })
})

describe('without the edit token', () => {
  it('shows none of it', async () => {
    const env = await startedContext(example('renovation'), { edits: { token: () => null } })
    const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' }, SLOTS)
    await flushPromises()
    for (const id of ['register-add', 'register-handle', 'register-selected-count']) expect(wrapper.find(`[data-testid=${id}]`).exists(), id).toBe(false)
    // the details panel can still be read: its toolbar button stays (#365)
    expect(wrapper.find('[data-testid=register-details-button]').exists()).toBe(true)
    expect(wrapper.get('[data-testid=register-title]').element.tagName).toBe('STRONG')
  })
})
