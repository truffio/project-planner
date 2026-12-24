import { flushPromises } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import type { RegisterView } from '../context'
import { requestRequirementDelete } from '../deleteRequest'
import { blur, cleanupRegister, click, inBody, mountRegister, press, type, type Mounted, showMoreInfo } from './testkit'

cleanupRegister()

const dialog = () => inBody('delete-dialog')
const records = (m: Mounted) => m.ctx.snapshot.snapshot.value!.requirements.records
const ids = (m: Mounted) => m.register.findAll('[data-testid=register-row]').map((r) => r.attributes('data-key'))

async function openPanel(m: Mounted, id: string): Promise<void> {
  await showMoreInfo(m.row(id))
  await flushPromises()
}

describe('Delete requirement… in the panel (TO #190)', () => {
  it('is offered for a requirement and for an assumption', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    expect(m.panel.get('[data-testid=details-delete]').text()).toBe('Delete requirement…')
    await openPanel(m, 'ASM-001')
    expect(m.panel.get('[data-testid=details-delete]').text()).toBe('Delete requirement…')
  })

  it('asks first, naming the ID and the statement; nothing is sent yet', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    expect(dialog()).not.toBeNull()
    expect(inBody('delete-title')!.textContent).toBe('Delete L1-LIB-010?')
    expect(inBody('delete-body')!.textContent).toContain('The reading room shall seat 80 patrons.')
    expect(inBody('delete-body')!.textContent).toContain('ID will not be reused')
    expect(m.sent).toHaveLength(0)
  })

  it('Cancel changes nothing', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    await click(inBody('delete-cancel'))
    expect(dialog()).toBeNull()
    expect(m.sent).toHaveLength(0)
    expect(ids(m)).toContain('L1-LIB-010')
  })

  it('Esc cancels too', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(dialog()).toBeNull()
    expect(m.sent).toHaveLength(0)
  })

  it('confirming sends delete_requirement and the row is gone at once', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    await click(inBody('delete-confirm'))
    expect(dialog()).toBeNull()
    expect(m.sent).toEqual([{ op: 'delete_requirement', id: 'L1-LIB-010', fingerprint: records(m).find((r) => r.id === 'L1-LIB-010')!.fingerprint, token: 'tok' }])
    expect(ids(m)).not.toContain('L1-LIB-010')
    // the rows under it keep their place; the panel has nothing to show any more
    expect(ids(m)).toContain('L1-LIB-011')
    expect(m.panel.find('[data-testid=details-panel]').exists()).toBe(false)
  })

  it('deletes an assumption the same way', async () => {
    const m = await mountRegister()
    await openPanel(m, 'ASM-001')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    expect(inBody('delete-title')!.textContent).toBe('Delete ASM-001?')
    await click(inBody('delete-confirm'))
    expect(m.sent[0]).toMatchObject({ op: 'delete_requirement', id: 'ASM-001' })
  })

  it('moves up the rows nested under a deleted row in the display', async () => {
    const m = await mountRegister()
    // L0-LIB-001 (indent 1) has L1-LIB-010 and L1-LIB-011 (indent 2) and a note under it
    await openPanel(m, 'L0-LIB-001')
    await m.panel.get('[data-testid=details-delete]').trigger('click')
    await flushPromises()
    await click(inBody('delete-confirm'))
    expect(m.row('L1-LIB-010').attributes('aria-level')).toBe('2')
  })
})

describe('Delete from the toolbar hand-off (TO #190)', () => {
  const view = (m: Mounted) => ({ edits: m.ctx.edits }) as unknown as RegisterView

  it('shows the same confirmation, naming the IDs; Cancel changes nothing', async () => {
    const m = await mountRegister()
    expect(requestRequirementDelete(['L1-LIB-010'], view(m))).toBe(true)
    await flushPromises()
    expect(inBody('delete-title')!.textContent).toBe('Delete L1-LIB-010?')
    await click(inBody('delete-cancel'))
    expect(dialog()).toBeNull()
    expect(m.sent).toHaveLength(0)
  })

  it('confirming sends one delete_requirement per ID, in order', async () => {
    const m = await mountRegister()
    requestRequirementDelete(['L1-LIB-011', 'L1-LIB-010'], view(m))
    await flushPromises()
    expect(inBody('delete-title')!.textContent).toBe('Delete 2 requirements?')
    expect(inBody('delete-body')!.textContent).toContain('L1-LIB-010')
    expect(inBody('delete-body')!.textContent).toContain('L1-LIB-011')
    await click(inBody('delete-confirm'))
    await flushPromises()
    expect(m.sent.map((s) => [s.op, s.id])).toEqual([
      ['delete_requirement', 'L1-LIB-011'],
      ['delete_requirement', 'L1-LIB-010'],
    ])
    expect(ids(m)).not.toContain('L1-LIB-010')
    expect(ids(m)).not.toContain('L1-LIB-011')
  })

  it('does nothing for an ID that is not a requirement', async () => {
    const m = await mountRegister()
    requestRequirementDelete(['nope'], view(m))
    await flushPromises()
    expect(dialog()).toBeNull()
  })
})

describe('conflicts and saving (TO #193, D53)', () => {
  it('a 409 shows a message naming the item, with the owner text and Copy; the display holds the other text', async () => {
    const m = await mountRegister({
      answer: () => ({
        status: 409,
        body: { conflict: { item: { kind: 'requirement', id: 'L1-LIB-010' }, yours: 'Seats 90.', theirs: 'Seats 70.' } },
      }),
    })
    const writeText = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    await m.row('L1-LIB-010').get('[data-testid=register-statement]').trigger('dblclick')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=statement-input]').element as HTMLTextAreaElement
    await type(input, 'Seats 90.')
    await press(input, 'Enter')
    await flushPromises()
    const message = m.register.get('[data-testid=register-conflict]')
    expect(message.text()).toContain('L1-LIB-010')
    expect(m.register.get('[data-testid=register-conflict-yours]').text()).toContain('Seats 90.')
    expect(m.row('L1-LIB-010').get('[data-testid=register-statement]').text()).toBe('The reading room shall seat 80 patrons.')
    await m.register.get('[data-testid=register-conflict-copy]').trigger('click')
    expect(writeText).toHaveBeenCalledWith('Seats 90.')
  })

  it('a conflict from the panel shows the same message and the field goes back', async () => {
    const m = await mountRegister({ answer: () => ({ status: 409, body: { conflict: { item: { kind: 'requirement', id: 'L1-LIB-010' }, yours: 'Done', theirs: 'Draft' } } }) })
    await openPanel(m, 'L1-LIB-010')
    const status = m.panel.get('[data-testid="field-editor-status"]').element as HTMLInputElement
    await type(status, 'Done')
    await blur(status)
    await flushPromises()
    expect(m.register.get('[data-testid=register-conflict]').text()).toContain('L1-LIB-010')
    expect(m.register.get('[data-testid=register-conflict-yours]').text()).toContain('Done')
    expect(status.value).toBe('Approved')
  })

  it('shows Saving… while a locked file is retried, never a failure, then Saved', async () => {
    const m = await mountRegister({
      answer: (_s, n) => (n === 0 ? { status: 503, body: { retry: 1, file: 'requirements.yaml' } } : {}),
    })
    await m.row('L1-LIB-010').get('[data-testid=register-statement]').trigger('dblclick')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=statement-input]').element as HTMLTextAreaElement
    await type(input, 'Seats 90.')
    await press(input, 'Enter')
    await flushPromises()
    expect(m.sent).toHaveLength(1)
    expect(m.register.get('[data-testid=register-saving]').text()).toBe('Saving…')
    // the display already shows the owner's text, and there is no failure message anywhere
    expect(m.row('L1-LIB-010').get('[data-testid=register-statement]').text()).toBe('Seats 90.')
    expect(m.ctx.toasts.toasts).toHaveLength(0)
    expect(m.register.find('[data-testid=register-conflict]').exists()).toBe(false)
    // a second wait is still Saving…
    m.scheduler.runAll()
    await flushPromises()
    expect(m.sent).toHaveLength(2)
    expect(m.sent[1]).toEqual(m.sent[0])
    expect(m.register.find('[data-testid=register-saving]').exists()).toBe(false)
    expect(m.ctx.toasts.toasts).toHaveLength(0)
    expect(m.row('L1-LIB-010').get('[data-testid=register-statement]').text()).toBe('Seats 90.')
  })

  it('keeps showing Saving… while the lock lasts', async () => {
    const m = await mountRegister({
      answer: (_s, n) => (n < 2 ? { status: 503, body: { retry: 1, file: 'register.yaml' } } : {}),
    })
    const cell = m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]')
    await cell.trigger('dblclick')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=tag-input]').element as HTMLInputElement
    await type(input, 'Agent')
    await press(input, 'Enter')
    await flushPromises()
    expect(m.register.find('[data-testid=register-saving]').exists()).toBe(true)
    m.scheduler.runAll()
    await flushPromises()
    expect(m.sent).toHaveLength(2)
    expect(m.register.find('[data-testid=register-saving]').exists()).toBe(true)
    expect(m.ctx.toasts.toasts).toHaveLength(0)
    m.scheduler.runAll()
    await flushPromises()
    expect(m.sent).toHaveLength(3)
    expect(m.register.find('[data-testid=register-saving]').exists()).toBe(false)
  })
})
