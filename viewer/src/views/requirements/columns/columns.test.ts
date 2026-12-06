import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { blur, cleanupRegister, click, inBody, mountRegister, press, type, type Mounted } from '../fields/testkit'
import { positionOf, slugId } from './columns'

cleanupRegister()

const headers = (m: Mounted) => m.register.findAll('[data-testid=register-column]').map((h) => h.attributes('data-column'))
const names = (m: Mounted) => m.register.findAll('[data-testid=register-column] [data-testid=column-name]').map((h) => h.text())
const header = (m: Mounted, id: string) => m.register.get(`[data-testid=register-column][data-column=${id}]`)

async function openMenu(m: Mounted, id: string): Promise<void> {
  await header(m, id).get('[data-testid=column-menu-button]').trigger('click')
  await flushPromises()
}

describe('+ in the header: add a column (TO #183)', () => {
  it('is in the last header cell and asks for a name', async () => {
    const m = await mountRegister()
    expect(m.register.get('[data-testid=register-header] [data-testid=column-add]').text()).toBe('+')
    expect(inBody('column-add-dialog')).toBeNull()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    expect(inBody('column-add-dialog')).not.toBeNull()
    expect(inBody('column-add-dialog')!.textContent).toContain('New column')
    expect(document.activeElement).toBe(inBody('column-add-name'))
  })

  it('Add sends add_column with the name and the column appears at once, last', async () => {
    const m = await mountRegister()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    await type(inBody<HTMLInputElement>('column-add-name')!, '  Responsible ')
    await click(inBody('column-add-confirm'))
    expect(inBody('column-add-dialog')).toBeNull()
    expect(m.sent).toEqual([{ op: 'add_column', name: 'Responsible', token: 'tok' }])
    expect(names(m)).toEqual(['Origin', 'Category', 'Responsible'])
    expect(headers(m)).toEqual(['origin', 'category', 'responsible'])
  })

  it('Enter in the box adds; Add is disabled without a name', async () => {
    const m = await mountRegister()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    expect((inBody('column-add-confirm') as HTMLButtonElement).disabled).toBe(true)
    const input = inBody<HTMLInputElement>('column-add-name')!
    await type(input, 'Phase')
    expect((inBody('column-add-confirm') as HTMLButtonElement).disabled).toBe(false)
    inBody<HTMLFormElement>('column-add-dialog')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()
    expect(m.sent[0]).toMatchObject({ op: 'add_column', name: 'Phase' })
  })

  it('Cancel and Esc change nothing', async () => {
    const m = await mountRegister()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    await type(inBody<HTMLInputElement>('column-add-name')!, 'Phase')
    await click(inBody('column-add-cancel'))
    expect(inBody('column-add-dialog')).toBeNull()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(inBody('column-add-dialog')).toBeNull()
    expect(m.sent).toHaveLength(0)
    expect(headers(m)).toEqual(['origin', 'category'])
  })

  it('refuses a name another column already has', async () => {
    const m = await mountRegister()
    await m.register.get('[data-testid=column-add]').trigger('click')
    await flushPromises()
    await type(inBody<HTMLInputElement>('column-add-name')!, 'Origin')
    expect(inBody('column-add-problem')!.textContent).toContain('Origin')
    expect((inBody('column-add-confirm') as HTMLButtonElement).disabled).toBe(true)
  })

  it('slugId forms an ID from the name, unique among the columns', () => {
    expect(slugId('Responsible', [])).toBe('responsible')
    expect(slugId('Owner / Team', ['owner-team'])).toBe('owner-team-2')
    expect(slugId('Ünïcode  name', [])).toBe('unicode-name')
    expect(slugId('???', [])).toBe('column')
    expect(positionOf([{ id: 'a' }, { id: 'b' }], 'b')).toBe(1)
  })
})

describe('header menu (TO #183)', () => {
  it('opens with ▾ and with a right-click, lists the four items, and closes on Esc and outside clicks', async () => {
    const m = await mountRegister()
    await openMenu(m, 'origin')
    const menu = inBody('column-menu')!
    expect([...menu.querySelectorAll('[role=menuitem]')].map((i) => i.textContent?.trim())).toEqual(['Rename', 'Move left', 'Move right', 'Remove column…'])
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(inBody('column-menu')).toBeNull()

    await header(m, 'category').get('[data-testid=column-name]').trigger('contextmenu')
    await flushPromises()
    expect(inBody('column-menu')).not.toBeNull()
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(inBody('column-menu')).toBeNull()
    expect(m.sent).toHaveLength(0)
  })

  it('Rename: Enter sends rename_column and the header shows the new name', async () => {
    const m = await mountRegister()
    await openMenu(m, 'origin')
    await click(inBody('column-rename'))
    const input = header(m, 'origin').get('[data-testid=column-rename-input]').element as HTMLInputElement
    expect(input.value).toBe('Origin')
    await type(input, 'Owner')
    await press(input, 'Enter')
    expect(m.sent).toEqual([{ op: 'rename_column', id: 'origin', name: 'Owner', token: 'tok' }])
    expect(names(m)).toEqual(['Owner', 'Category'])
  })

  it('Rename: Esc cancels, an unchanged or taken name sends nothing', async () => {
    const m = await mountRegister()
    await openMenu(m, 'origin')
    await click(inBody('column-rename'))
    let input = header(m, 'origin').get('[data-testid=column-rename-input]').element as HTMLInputElement
    await type(input, 'Owner')
    await press(input, 'Escape')
    expect(names(m)).toEqual(['Origin', 'Category'])
    await openMenu(m, 'origin')
    await click(inBody('column-rename'))
    input = header(m, 'origin').get('[data-testid=column-rename-input]').element as HTMLInputElement
    await press(input, 'Enter')
    await openMenu(m, 'origin')
    await click(inBody('column-rename'))
    input = header(m, 'origin').get('[data-testid=column-rename-input]').element as HTMLInputElement
    await type(input, 'Category')
    await blur(input)
    expect(m.sent).toHaveLength(0)
    expect(names(m)).toEqual(['Origin', 'Category'])
  })

  it('Move right sends move_column with the new position; Move left the reverse', async () => {
    const m = await mountRegister()
    await openMenu(m, 'origin')
    await click(inBody('column-move-right'))
    expect(m.sent[0]).toEqual({ op: 'move_column', id: 'origin', to: 1, token: 'tok' })
    expect(headers(m)).toEqual(['category', 'origin'])
    await openMenu(m, 'origin')
    await click(inBody('column-move-left'))
    expect(m.sent[1]).toEqual({ op: 'move_column', id: 'origin', to: 0, token: 'tok' })
    expect(headers(m)).toEqual(['origin', 'category'])
  })

  it('cannot move the first column left or the last one right', async () => {
    const m = await mountRegister()
    await openMenu(m, 'origin')
    expect((inBody('column-move-left') as HTMLButtonElement).disabled).toBe(true)
    expect((inBody('column-move-right') as HTMLButtonElement).disabled).toBe(false)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    await openMenu(m, 'category')
    expect((inBody('column-move-right') as HTMLButtonElement).disabled).toBe(true)
    expect((inBody('column-move-left') as HTMLButtonElement).disabled).toBe(false)
  })

  it('the arrow keys move through the items', async () => {
    const m = await mountRegister()
    await openMenu(m, 'category')
    const first = document.activeElement as HTMLElement
    expect(first.textContent?.trim()).toBe('Rename')
    await press(first, 'ArrowDown')
    expect((document.activeElement as HTMLElement).textContent?.trim()).toBe('Move left') // Move right is disabled
    await press(document.activeElement!, 'ArrowUp')
    expect((document.activeElement as HTMLElement).textContent?.trim()).toBe('Rename')
  })
})

describe('Remove column (TO #184)', () => {
  async function askRemove(m: Mounted, id: string): Promise<void> {
    await openMenu(m, id)
    await click(inBody('column-remove'))
  }

  it('asks first, naming the column and how many rows have a value; nothing is sent', async () => {
    const m = await mountRegister()
    await askRemove(m, 'category')
    expect(inBody('column-remove-dialog')!.textContent).toContain('Remove column “Category”?')
    const withValue = example('renovation').register.rows.filter((r) => r.tags.category).length
    expect(inBody('column-remove-body')!.textContent).toContain(`${withValue} rows`)
    expect(m.sent).toHaveLength(0)
  })

  it('Cancel changes nothing', async () => {
    const m = await mountRegister()
    await askRemove(m, 'category')
    await click(inBody('column-remove-cancel'))
    expect(inBody('column-remove-dialog')).toBeNull()
    expect(m.sent).toHaveLength(0)
    expect(headers(m)).toEqual(['origin', 'category'])
    expect(m.row('L1-LIB-010').get('[data-column=category] [data-testid=tag-cell]').text()).toBe('Capacity')
  })

  it('Esc cancels too', async () => {
    const m = await mountRegister()
    await askRemove(m, 'category')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(inBody('column-remove-dialog')).toBeNull()
    expect(m.sent).toHaveLength(0)
  })

  it('confirming sends remove_column and the column and its tags are gone at once', async () => {
    const m = await mountRegister()
    await askRemove(m, 'category')
    await click(inBody('column-remove-confirm'))
    expect(inBody('column-remove-dialog')).toBeNull()
    expect(m.sent).toEqual([{ op: 'remove_column', id: 'category', token: 'tok' }])
    expect(headers(m)).toEqual(['origin'])
    expect(m.register.find('[data-column=category]').exists()).toBe(false)
    expect(m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]').text()).toBe('Brief')
  })
})
