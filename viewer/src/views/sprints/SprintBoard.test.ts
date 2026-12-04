import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { example, mountWithContext, nextBuild, startedContext } from '@/app/testing'
import { createRegistry } from '@/app/registry'
import contribution from './index'
import SprintBoard from './SprintBoard.vue'

async function mountBoard(snapshot = example('sprints')) {
  const started = await startedContext(snapshot)
  const wrapper = mountWithContext(SprintBoard, started.ctx, { viewId: 'sprint-board' })
  return { ...started, wrapper }
}

let mounted: { unmount(): void } | null = null
afterEach(() => {
  mounted?.unmount()
  mounted = null
})
async function board(snapshot?: Parameters<typeof mountBoard>[0]) {
  const b = await mountBoard(snapshot)
  mounted = b.wrapper
  return b
}

describe('registration', () => {
  it('contributes the sprint-board view', () => {
    expect(createRegistry([contribution]).view('sprint-board')).toBe(SprintBoard)
  })
})

describe('summary line', () => {
  it('gives length, tracks, backlog, capacities, sprints needed and the end', async () => {
    const { wrapper } = await board()
    const t = (id: string) => wrapper.get(`[data-testid="${id}"]`).text().replace(/\s+/g, ' ')
    expect(t('summary-lead')).toContain('Development sprints')
    expect(t('summary-length')).toBe('2 weeks')
    expect(t('summary-tracks')).toBe('2 tracks')
    expect(t('summary-backlog')).toBe('198 pd')
    expect(t('summary-capacity')).toBe('A 24 pd, B 16 pd')
    expect(t('summary-needed')).toBe('A 7, B 4 sprints')
    expect(t('summary-end')).toBe('Fri 25 Jun 2027')
    expect(t('summary-end-forecast')).toBe('(forecast)')
    expect(t('summary-unestimated')).toContain('1 without estimate')
  })
})

describe('backlog column', () => {
  it('groups unplaced items by epic and feature with estimates', async () => {
    const { wrapper } = await board()
    const column = wrapper.get('[data-testid="backlog-column"]')
    expect(column.get('[data-testid="backlog-total"]').text()).toBe('61.5 pd')
    const order = column.findAll('[data-testid^="backlog-epic-"], [data-testid^="backlog-item-"]').map((e) => e.attributes('data-testid'))
    expect(order.indexOf('backlog-epic-E-03')).toBeLessThan(order.indexOf('backlog-item-F-31'))
    expect(order.indexOf('backlog-item-F-31')).toBeLessThan(order.indexOf('backlog-item-SF-311'))
    expect(order.indexOf('backlog-item-SF-313')).toBeLessThan(order.indexOf('backlog-epic-E-04'))
    expect(column.get('[data-testid="backlog-item-SF-311"]').text()).toContain('5 pd')
    expect(column.get('[data-testid="backlog-epic-E-03"]').text()).toContain('E-03')
    expect(order).not.toContain('backlog-item-F-11') // explicitly placed
  })
  it('flags the unestimated item and does not count it', async () => {
    const { wrapper } = await board()
    const item = wrapper.get('[data-testid="backlog-item-SF-313"]')
    expect(item.attributes('data-unestimated')).toBe('true')
    expect(item.get('[data-testid="unestimated-flag-SF-313"]').text()).toBe('—')
    expect(item.text()).not.toContain(' pd')
    expect(wrapper.get('[data-testid="backlog-unestimated-note"]').text()).toContain('SF-313 has no estimate')
  })
  it('collapses an epic', async () => {
    const { wrapper } = await board()
    await wrapper.get('[data-testid="backlog-epic-E-03"] button').trigger('click')
    expect(wrapper.find('[data-testid="backlog-item-F-31"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="backlog-epic-E-04"]').exists()).toBe(true)
  })
})

describe('grid', () => {
  it('has a row per track and a cell per sprint in time order, with dates', async () => {
    const { wrapper } = await board()
    const rowA = wrapper.get('[data-testid="track-TR-A"]')
    expect(rowA.text()).toContain('Track A')
    const labels = rowA.findAll('article').map((c) => c.get('h4').text())
    expect(labels).toHaveLength(7)
    expect(labels.slice(0, 3)).toEqual([
      'Sprint A1 · 22 Mar–2 Apr',
      'Sprint A2 · 5–16 Apr',
      'Sprint A3 · 19–30 Apr',
    ])
    expect(wrapper.get('[data-testid="track-TR-B"]').findAll('article')).toHaveLength(4)
  })

  it('shows room, full and over capacity (B11: 22, 24, 26.5 pd against 24)', async () => {
    const { wrapper } = await board()
    const text = (id: string) => wrapper.get(`[data-testid="load-text-S-DEV/${id}"]`).text().replace(/\s+/g, ' ')
    expect(text('A1')).toBe('22 / 24 pd · room for 2 pd')
    expect(text('A2')).toBe('24 / 24 pd · full')
    expect(text('A3')).toBe('26.5 / 24 pd ⚠ over capacity')
    const state = (id: string) => wrapper.get(`[data-testid="sprint-S-DEV/${id}"]`).attributes('data-state')
    expect([state('A1'), state('A2'), state('A3')]).toEqual(['room', 'full', 'over'])
    const fill = (id: string) => wrapper.get(`[data-testid="load-fill-S-DEV/${id}"]`).attributes('style')
    expect(fill('A1')).toContain('91.66')
    expect(fill('A2')).toContain('100%')
    expect(fill('A3')).toContain('100%')
    expect(wrapper.get('[data-testid="load-text-S-DEV/A3"]').classes()).toContain('over')
    expect(wrapper.get('[data-testid="load-text-S-DEV/A1"]').classes()).not.toContain('over')
  })

  it('shows cards with their estimates', async () => {
    const { wrapper } = await board()
    const card = wrapper.get('[data-testid="card-S-DEV/A1-F-11"]')
    expect(card.text()).toContain('F-11 Search catalogue')
    expect(card.text()).toContain('8 pd')
    expect(wrapper.get('[data-testid="card-S-DEV/A1-SF-131"]').text()).toContain('9 pd')
  })

  it('styles forecast sprints and cards differently from explicit ones', async () => {
    const { wrapper } = await board()
    const a1 = wrapper.get('[data-testid="sprint-S-DEV/A1"]')
    const a5 = wrapper.get('[data-testid="sprint-S-DEV/A5"]')
    expect(a1.attributes('data-forecast')).toBe('false')
    expect(a5.attributes('data-forecast')).toBe('true')
    expect(a1.classes()).not.toContain('forecast')
    expect(a5.classes()).toContain('forecast')
    expect(a1.find('[data-testid="forecast-badge"]').exists()).toBe(false)
    expect(a5.find('[data-testid="forecast-badge"]').exists()).toBe(true)
    const explicit = wrapper.get('[data-testid="card-S-DEV/A1-F-11"]')
    const forecast = wrapper.get('[data-testid="card-S-DEV/A5-SF-311"]')
    expect(explicit.classes()).not.toContain('forecast')
    expect(forecast.classes()).toContain('forecast')
    expect(forecast.attributes('data-forecast')).toBe('true')
    // forecast items in the backlog column carry the same marking and their sprint
    expect(wrapper.get('[data-testid="backlog-item-SF-311"]').classes()).toContain('forecast')
    expect(wrapper.get('[data-testid="forecast-tag-SF-311"]').text()).toBe('→ A5')
  })

  it('scrolls sideways for later sprints', async () => {
    const { wrapper } = await board()
    expect(wrapper.find('[data-testid="sprint-grid"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-testid="track-TR-A"] article')).toHaveLength(7)
  })
})

describe('read only', () => {
  it('has nothing draggable and ignores a drag', async () => {
    const { wrapper } = await board()
    const cards = wrapper.findAll('[data-testid^="card-"]')
    expect(cards.length).toBeGreaterThan(20)
    for (const card of cards) expect(card.attributes('draggable')).toBe('false')
    expect(wrapper.find('[draggable="true"]').exists()).toBe(false)
    expect(wrapper.find('input, textarea, select, [contenteditable]').exists()).toBe(false)
    const event = new Event('dragstart', { cancelable: true, bubbles: true })
    cards[0]!.element.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
  })
})

describe('selection', () => {
  it('selecting a card selects the item and shows its details; the backlog and card agree', async () => {
    const { wrapper, ctx } = await board()
    expect(wrapper.find('[data-testid="item-details"]').exists()).toBe(false)
    await wrapper.get('[data-testid="card-S-DEV/A1-SF-131"]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('SF-131')
    const details = wrapper.get('[data-testid="item-details"]')
    expect(details.get('[data-testid="details-title"]').text()).toBe('SF-131 Patron login')
    expect(details.get('[data-testid="details-estimate"]').text()).toBe('72 h = 9 pd')
    expect(details.get('[data-testid="details-placement"]').text()).toBe('Placed in sprint A1')
    expect(details.get('[data-testid="details-kind"]').text()).toContain('Sub-feature in F-13 Patron account')
    expect(wrapper.get('[data-testid="card-S-DEV/A1-SF-131"]').classes()).toContain('selected')
  })

  it('selecting a backlog item shows details of an unplaced, unestimated item', async () => {
    const { wrapper, ctx } = await board()
    await wrapper.get('[data-testid="backlog-item-SF-313"]').trigger('click')
    expect(ctx.selection.selectedId.value).toBe('SF-313')
    expect(wrapper.get('[data-testid="details-estimate"]').text()).toContain('none')
    expect(wrapper.get('[data-testid="backlog-item-SF-313"]').classes()).toContain('selected')
  })

  it('follows a selection made elsewhere and works from the keyboard', async () => {
    const { wrapper, ctx } = await board()
    ctx.selection.select('F-32')
    await flushPromises()
    expect(wrapper.get('[data-testid="details-title"]').text()).toContain('F-32')
    await wrapper.get('[data-testid="backlog-item-F-31"]').trigger('keydown', { key: 'Enter' })
    expect(ctx.selection.selectedId.value).toBe('F-31')
  })

  it('keeps the selected item across a new snapshot', async () => {
    const { wrapper, ctx, service } = await board()
    await wrapper.get('[data-testid="card-S-DEV/A2-F-14"]').trigger('click')
    service.serve(nextBuild(example('sprints'), 2))
    service.emit('ready', { snapshot_id: nextBuild(example('sprints'), 2).meta.snapshot_id } as never)
    await flushPromises()
    expect(ctx.selection.selectedId.value).toBe('F-14')
    expect(wrapper.find('[data-testid="item-details"]').exists()).toBe(true)
  })
})

describe('other snapshots', () => {
  it('says so when the plan has no sprint series', async () => {
    const { wrapper } = await board(example('renovation'))
    expect(wrapper.find('[data-testid="sprint-board-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="sprint-summary"]').exists()).toBe(false)
  })
})
