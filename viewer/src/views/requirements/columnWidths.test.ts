// Resizable register columns (#356): defaults (Text a quarter of the window), limits, the grid template,
// and the widths kept per folder and per register in the preferences.
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import RequirementsView from './RequirementsView.vue'
import { DEFAULT_ID, DEFAULT_TAG, KEY_STEP, MIN_COL, MIN_TEXT, defaultWidth, gridTemplate, prefsKey, widthOf } from './columnWidths'

afterEach(() => {
  document.body.innerHTML = ''
})

describe('widths', () => {
  it('starts the Text column at a quarter of the window, the others at fixed defaults', () => {
    expect(defaultWidth('text', 1600)).toBe(400)
    expect(defaultWidth('id', 1600)).toBe(DEFAULT_ID)
    expect(defaultWidth('origin', 1600)).toBe(DEFAULT_TAG)
    expect(defaultWidth('text', 200)).toBe(MIN_TEXT)
  })

  it('uses a stored width, never below the minimum', () => {
    expect(widthOf({ text: 512 }, 'text', 1600)).toBe(512)
    expect(widthOf({ text: 10 }, 'text', 1600)).toBe(MIN_TEXT)
    expect(widthOf({ origin: 3 }, 'origin', 1600)).toBe(MIN_COL)
    expect(widthOf({ origin: Number.NaN }, 'origin', 1600)).toBe(DEFAULT_TAG)
  })

  it('builds the grid template from the widths', () => {
    const columns = [{ id: 'origin', name: 'Origin' }]
    expect(gridTemplate({ origin: 90 }, columns, true, 1600)).toBe(`28px ${DEFAULT_ID}px 400px 90px 36px`)
    expect(gridTemplate({}, columns, false, 1600)).toBe(`28px ${DEFAULT_ID}px 400px ${DEFAULT_TAG}px`)
  })

  it('keeps each register apart', () => {
    expect(prefsKey('requirements')).not.toBe(prefsKey('sow'))
  })
})

async function mountView(storage: Storage) {
  const env = await startedContext(example('renovation'), { storage, edits: { token: () => null } })
  const wrapper = mountWithContext(RequirementsView, env.ctx, { viewId: 'requirements' })
  await flushPromises()
  return { ...env, wrapper }
}

function memoryStorage(): Storage {
  const data = new Map<string, string>()
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
    clear: () => data.clear(),
    key: () => null,
    get length() {
      return data.size
    },
  } as Storage
}

const textWidth = (template: string | undefined) => Number(/^\S+ \S+ (\d+)px/.exec(template ?? '')?.[1])

describe('the register', () => {
  it('has a resize edge on the ID, Text and every tag column', async () => {
    const m = await mountView(memoryStorage())
    const edges = m.wrapper.findAll('[data-testid=column-resizer]').map((e) => e.attributes('data-column'))
    const tags = m.ctx.snapshot.snapshot.value!.register.columns.map((c) => c.id)
    expect(edges).toEqual(['id', 'text', ...tags])
  })

  it('says what an edge does, and keeps it highlighted while it is dragged (#371)', async () => {
    const m = await mountView(memoryStorage())
    const edge = m.wrapper.get('[data-testid=column-resizer][data-column=text]')
    expect(edge.attributes('title')).toBe('Drag to resize the column · double-click for its default width')
    expect(edge.classes()).not.toContain('dragging')
    edge.element.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true, clientX: 300 }))
    await m.wrapper.vm.$nextTick()
    expect(edge.classes()).toContain('dragging')
    expect(m.wrapper.findAll('[data-testid=column-resizer].dragging')).toHaveLength(1)
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 340 }))
    await m.wrapper.vm.$nextTick()
    expect(edge.classes()).not.toContain('dragging')
  })

  it('starts the Text column at a quarter of the window', async () => {
    const m = await mountView(memoryStorage())
    const head = m.wrapper.get('[data-testid=register-header]').element as HTMLElement
    expect(textWidth(head.style.gridTemplateColumns)).toBe(Math.max(MIN_TEXT, Math.round(window.innerWidth / 4)))
  })

  it('resizes with the arrow keys on an edge, and remembers the width when the plan is opened again', async () => {
    const storage = memoryStorage()
    const m = await mountView(storage)
    const edge = m.wrapper.get('[data-testid=column-resizer][data-column=text]')
    const before = Number(edge.attributes('aria-valuenow'))
    await edge.trigger('keydown', { key: 'ArrowRight' })
    await edge.trigger('keydown', { key: 'ArrowRight' })
    const head = () => (m.wrapper.get('[data-testid=register-header]').element as HTMLElement).style.gridTemplateColumns
    expect(textWidth(head())).toBe(before + 2 * KEY_STEP)
    // every row follows the header
    const row = m.wrapper.get('[data-testid=register-row]').element as HTMLElement
    expect(row.style.gridTemplateColumns).toBe(head())
    m.wrapper.unmount()

    const again = await mountView(storage)
    const width = Number(again.wrapper.get('[data-testid=column-resizer][data-column=text]').attributes('aria-valuenow'))
    expect(width).toBe(before + 2 * KEY_STEP)

    // a double-click on the edge puts the default back
    await again.wrapper.get('[data-testid=column-resizer][data-column=text]').trigger('dblclick')
    expect(Number(again.wrapper.get('[data-testid=column-resizer][data-column=text]').attributes('aria-valuenow'))).toBe(before)
  })
})
