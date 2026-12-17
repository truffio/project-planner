import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, nextBuild, startedContext } from '@/app/testing'
import StatusBar from '@/components/shell/StatusBar.vue'
import DetailsPanel from '@/dialogs/details/DetailsPanel.vue'
import { proposedList, withProposed } from './testkit'
import ProposedChip from './ProposedChip.vue'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function setup(snapshot = withProposed(example('renovation'))) {
  const t = await startedContext(snapshot)
  const bar = mountWithContext(StatusBar, t.ctx)
  const panel = mountWithContext(DetailsPanel, t.ctx)
  mounted.push(bar, panel)
  await flushPromises()
  const chip = () => bar.find('[data-testid="proposed-chip"]')
  const list = () => document.body.querySelector('[data-testid="proposed-list"]')
  const lines = () => [...document.body.querySelectorAll('[data-testid="proposed-line"]')].map((l) => (l.textContent ?? '').replace(/\s+/g, ' ').trim())
  const open = async () => {
    await chip().trigger('click')
    await flushPromises()
  }
  const serve = async (snap: ReturnType<typeof withProposed>, build: number) => {
    t.service.serve(nextBuild(snap, build))
    await t.ctx.snapshot.refresh()
    await flushPromises()
  }
  return { ...t, bar, panel, chip, list, lines, open, serve }
}

describe('the "n proposed" chip', () => {
  it('shows the count at the right end of the status bar', async () => {
    const { chip, bar } = await setup()
    expect(chip().text()).toBe('7 proposed')
    expect(chip().attributes('aria-haspopup')).toBe('dialog')
    expect(chip().attributes('aria-expanded')).toBe('false')
    // after the counts, plan format and last change
    expect(bar.find('[data-testid="statusbar"]').element.lastElementChild).toBe(chip().element)
  })

  it('is not there when nothing is proposed', async () => {
    const { chip } = await setup(example('renovation'))
    expect(chip().exists()).toBe(false)
    const none = await setup(withProposed(example('renovation'), []))
    expect(none.chip().exists()).toBe(false)
  })

  it('opens the list with item, field and value of every proposed value, and the hint', async () => {
    const { chip, list, lines, open } = await setup()
    expect(list()).toBeNull()
    await open()
    expect(chip().attributes('aria-expanded')).toBe('true')
    expect(list()!.getAttribute('role')).toBe('dialog')
    expect(document.body.querySelector('[data-testid="proposed-list-title"]')!.textContent).toBe('7 proposed values to review')
    expect(lines()).toEqual([
      '1.1.2 Architectural design effort 80h',
      '1.2.2 Electrical rewiring effort 120h',
      '1.2.3 Carpentry and shelving duration 15d',
      '1.3.2 Catalogue system setup depends on T-FURNITURE SS +2d',
      'P-CARP Carol Carpenter rate 87.5',
      'ASM-001 text The council does not ask for changes.',
      'L1-ELC-021 text All circuits are tested',
    ])
    expect(document.body.querySelector('[data-testid="proposed-list-hint"]')!.textContent).toContain('tell the assistant: “keep those”')
    // the value is italic like in the views
    expect(document.body.querySelector('[data-testid="proposed-line"] [data-origin="proposed"]')!.textContent).toBe('80h')
  })

  it('selects the item in every view and opens its details with the reasoning', async () => {
    const { ctx, panel, open } = await setup()
    await open()
    ;(document.body.querySelectorAll('[data-testid="proposed-line"]')[1] as HTMLElement).click()
    await flushPromises()
    expect(ctx.selection.selectedId.value).toBe('T-REWIRE')
    expect(panel.get('[data-testid="details-panel"]').attributes('data-row')).toBe('T-REWIRE')
    expect(panel.get('[data-testid="details-input-sizing"]').text()).toContain('proposed by agent/claude')

    // a requirement or assumption: its details open too
    ;(document.body.querySelectorAll('[data-testid="proposed-line"]')[5] as HTMLElement).click()
    await flushPromises()
    expect(ctx.selection.selectedId.value).toBe('ASM-001')
    expect(panel.get('[data-testid="details-panel"]').attributes('data-row')).toBe('ASM-001')
  })

  it('follows confirmations and changes without any action, and goes away with the last one', async () => {
    const { chip, lines, open, serve } = await setup()
    await open()
    expect(lines()).toHaveLength(7)
    await serve(withProposed(example('renovation'), proposedList().slice(3)), 2)
    expect(chip().text()).toBe('4 proposed')
    expect(lines()).toHaveLength(4)
    expect(document.body.querySelector('[data-testid="proposed-list-title"]')!.textContent).toBe('4 proposed values to review')
    await serve(withProposed(example('renovation'), proposedList().slice(6)), 3)
    expect(chip().text()).toBe('1 proposed')
    expect(document.body.querySelector('[data-testid="proposed-list-title"]')!.textContent).toBe('1 proposed value to review')
    await serve(withProposed(example('renovation'), []), 4)
    expect(chip().exists()).toBe(false)
    expect(document.body.querySelector('[data-testid="proposed-list"]')).toBeNull()
    // and it comes back with the next proposal
    await serve(withProposed(example('renovation')), 5)
    expect(chip().text()).toBe('7 proposed')
  })

  it('closes on the chip, ✕, Esc and a click outside', async () => {
    const { chip, list, open } = await setup()
    await open()
    await chip().trigger('click')
    expect(list()).toBeNull()
    await open()
    ;(document.body.querySelector('[data-testid="proposed-list-close"]') as HTMLElement).click()
    await flushPromises()
    expect(list()).toBeNull()
    await open()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(list()).toBeNull()
    await open()
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(list()).toBeNull()
  })

  it('stays open while the list is clicked', async () => {
    const { list, open } = await setup()
    await open()
    list()!.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(list()).not.toBeNull()
  })

  it('is a component of its own (ProposedChip) too', async () => {
    const t = await startedContext(withProposed(example('renovation')))
    const w = mountWithContext(ProposedChip, t.ctx)
    mounted.push(w)
    await flushPromises()
    expect(w.text()).toBe('7 proposed')
  })
})
