import { expect, test } from '../helpers/fixtures'
import { hashFolder } from '../helpers/planner'

test.use({ fixture: 'sprints' })

const SPRINTS_A = ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7']
const SPRINTS_B = ['B1', 'B2', 'B3', 'B4', 'B5', 'B6', 'B7']
const original = (file: string, plan: { read(f: string): string }) => plan.read(file)

test('unestimated (TO #116)', async ({ app, page, plan }) => {
  const backlog = original('backlog.yaml', plan)
  expect(backlog).toContain('{id: SF-A07, name: Search availability, estimate: 8pd')
  plan.edit('backlog.yaml', /\{id: SF-A07, name: Search availability, estimate: 8pd, provenance: \{estimate: \{kind: proposed, by: tech-lead-agent\}\}\}/, '{id: SF-A07, name: Search availability}')
  await app.open({ view: 'sprint-board' })
  await expect(page.getByTestId('sprint-board')).toBeVisible()
  await expect(app.chip).toHaveAttribute('data-state', /incomplete|ready/)
  // The item is flagged ...
  await expect(page.getByTestId('unestimated-flag-SF-A07')).toBeVisible()
  await expect(page.getByTestId('backlog-item-SF-A07')).toContainText('Search availability')
  await expect(page.getByTestId('backlog-item-SF-A07')).toHaveAttribute('data-unestimated', 'true')
  // ... the backlog total excludes it (274 - 8 = 266) and says one item is unestimated.
  await expect(page.getByTestId('sprint-summary')).toContainText('Backlog 266 pd')
  await expect(page.getByTestId('backlog-unestimated-note')).toContainText('SF-A07 has no estimate')
  await expect(page.getByTestId('backlog-unestimated-note')).toContainText('not counted')
  await expect(page.locator('[data-testid^="unestimated-flag-"]')).toHaveCount(1)
  // The other items are unflagged.
  await expect(page.getByTestId('unestimated-flag-SF-A08')).toHaveCount(0)
  const snap = await plan.snapshot()
  expect(snap.sprints.series[0].unestimated).toBe(1)
  expect(snap.sprints.series[0].backlog_days).toBe('266')
  await expect(page).toHaveScreenshot('sprint-board-unestimated.png', { mask: app.volatile })
})

test('B11 (TO #122)', async ({ app, page }) => {
  await app.open({ view: 'sprint-board' })
  const text = (id: string) => page.getByTestId(`load-text-${id}`)
  await expect(text('A1')).toHaveText('22 / 24 pd · room for 2 pd')
  await expect(text('A2')).toHaveText('24 / 24 pd · full')
  await expect(text('A3')).toHaveText('26.5 / 24 pd ⚠ over capacity')
  await expect(page.getByTestId('sprint-A3')).toHaveAttribute('data-state', 'over')
  await expect(page.getByTestId('sprint-A1')).toHaveAttribute('data-state', 'room')
  await expect(page.getByTestId('sprint-A2')).toHaveAttribute('data-state', 'full')
  await expect(page.locator('[data-testid^="sprint-"][data-state="over"]')).toHaveCount(1)
  await expect(page.getByTestId('load-bar-A3')).toHaveAttribute('aria-valuenow', '26.5')
  await expect(page.getByTestId('load-bar-A3')).toHaveAttribute('aria-valuemax', '24')
  // Items not placed stay in the backlog column: 274 - 72.5 placed = 201.5 pd.
  await expect(page.getByTestId('backlog-total')).toHaveText('201.5 pd')
  for (const id of ['SF-A01', 'SF-A02', 'SF-A05', 'SF-A06']) await expect(page.getByTestId(`backlog-item-${id}`), id).toHaveCount(0)
  for (const id of ['SF-A07', 'SF-B01']) await expect(page.getByTestId(`backlog-item-${id}`), id).toHaveCount(1)
  await expect(page).toHaveScreenshot('sprint-board-loads.png', { mask: app.volatile })

  // The overloaded sprint is flagged on its Gantt bar, too.
  await app.showView('wbs-gantt')
  const bars = (await app.allItems()).filter((i) => i.kind === 'sprint')
  expect(bars.filter((i) => i.state === 'over').map((i) => i.id)).toEqual(['A3'])
  expect(bars.find((i) => i.id === 'A1')!.state).toBe('room')
  expect(bars.find((i) => i.id === 'A2')!.state).toBe('full')
})

test('forecast (TO #124)', async ({ app, page, plan }) => {
  await app.open({ view: 'sprint-board' })
  const summary = page.getByTestId('sprint-summary')
  await expect(summary).toContainText('Backlog 274 pd')
  await expect(summary).toContainText('capacity per sprint: A 24 pd, B 16 pd')
  await expect(summary).toContainText('needed: A 7, B 7 sprints')
  await expect(summary).toContainText('development ends Fri 11 Jun 2027')
  await expect(summary).toContainText('forecast')
  // Explicit placements stay where they are ...
  for (const [sprint, cards] of Object.entries({ A1: ['SF-A01', 'SF-A02'], A2: ['SF-A03', 'SF-A04'], A3: ['SF-A05', 'SF-A06'] })) {
    for (const c of cards) {
      await expect(page.getByTestId(`card-${sprint}-${c}`)).toHaveAttribute('data-forecast', 'false')
      await expect(page.getByTestId(`card-${sprint}-${c}`)).not.toHaveClass(/forecast/)
    }
  }
  // ... the rest fills the following sprints in backlog order.
  const placed = await page.locator('[data-testid^="card-"]').evaluateAll((els) => els.map((e) => (e.getAttribute('data-testid') ?? '').replace('card-', '')))
  const forecast = await page.locator('[data-testid^="card-"][data-forecast="true"]').evaluateAll((els) => els.map((e) => (e.getAttribute('data-testid') ?? '').replace('card-', '')))
  expect(placed).toHaveLength(32)
  expect(forecast).toHaveLength(26)
  expect(forecast.slice(0, 6)).toEqual(['A4-SF-A07', 'A4-SF-A08', 'A4-SF-A09', 'A5-SF-A10', 'A5-SF-A11', 'A5-SF-A12'])
  expect(forecast.filter((c) => c.startsWith('A')).map((c) => c.split('-')[0]).join(',')).toBe(['A4', 'A4', 'A4', 'A5', 'A5', 'A5', 'A6', 'A6', 'A6', 'A7', 'A7', 'A7'].join(','))
  expect(forecast.filter((c) => c.startsWith('B')).map((c) => c.slice(0, 2)).join(',')).toBe('B1,B1,B2,B2,B3,B3,B4,B4,B5,B5,B6,B6,B7,B7')
  // Forecast sprints and cards look different from explicit ones.
  await expect(page.getByTestId('forecast-badge')).toHaveCount(11)
  await expect(page.getByTestId('sprint-A4')).toHaveClass(/forecast/)
  await expect(page.getByTestId('sprint-A3')).not.toHaveClass(/forecast/)
  await expect(page.getByTestId('sprint-A4').getByTestId('forecast-badge')).toHaveText('forecast')
  const look = (testId: string) =>
    page.getByTestId(testId).evaluate((el) => {
      const s = getComputedStyle(el)
      return [s.borderStyle, s.backgroundColor, s.borderTopColor, s.opacity].join('|')
    })
  expect(await look('card-A4-SF-A07')).not.toBe(await look('card-A1-SF-A01'))
  expect(await look('sprint-A4')).not.toBe(await look('sprint-A1'))
  await expect(page.getByTestId('forecast-tag-SF-A07')).toBeVisible() // 'forecast' tag in the backlog column as well
  const snap = await plan.snapshot()
  expect(snap.sprints.series[0].tracks.map((t: any) => t.sprints_needed)).toEqual([7, 7])
  expect(snap.sprints.series[0].finish).toBe('2027-06-11T17:00')
  expect(snap.sprints.series[0].finish_forecast).toBe(true)
  await expect(page).toHaveScreenshot('sprint-board-forecast.png', { mask: app.volatile })
})

test('board (TO #127)', async ({ app, page }) => {
  await app.open({ view: 'sprint-board' })
  const summary = page.getByTestId('sprint-summary')
  // The summary line: sprint length, tracks, total backlog, capacity, sprints needed, development end.
  await expect(summary).toContainText('Development sprints')
  await expect(summary).toContainText('2 weeks')
  await expect(summary).toContainText('2 tracks')
  await expect(summary).toContainText('Backlog 274 pd')
  await expect(summary).toContainText('A 24 pd')
  await expect(summary).toContainText('B 16 pd')
  await expect(summary).toContainText('needed: A 7, B 7')
  await expect(summary).toContainText('Fri 11 Jun 2027')

  // The backlog column lists unplaced items by epic and feature with estimates.
  const backlog = page.getByTestId('backlog-column')
  await expect(backlog).toContainText('Backlog — not in a sprint')
  await expect(page.getByTestId('backlog-epic-E-PORTAL')).toContainText('Customer portal')
  await expect(page.getByTestId('backlog-epic-E-PORTAL')).toContainText('164.5 pd')
  await expect(page.getByTestId('backlog-epic-E-OPS')).toContainText('Back office')
  await expect(page.getByTestId('backlog-epic-E-OPS')).toContainText('109.5 pd')
  await expect(page.getByTestId('backlog-item-SF-A09')).toContainText('Confirm a booking')
  await expect(page.getByTestId('backlog-item-SF-A09')).toContainText('8 pd') // 64h = 8 pd
  await expect(page.locator('[data-testid^="backlog-item-"]')).toHaveCount(31)
  await expect(page.locator('[data-testid^="unestimated-flag-"]')).toHaveCount(0)

  // Sprints are laid out with tracks as rows and sprints as columns in time order, each with dates, a load bar and cards.
  await expect(page.getByTestId('track-A')).toContainText('Portal team')
  await expect(page.getByTestId('track-B')).toContainText('Back-office team')
  const box = (id: string) => page.getByTestId(id).boundingBox().then((b) => b!)
  const a = await Promise.all(SPRINTS_A.map((s) => box(`sprint-${s}`)))
  const b = await Promise.all(SPRINTS_B.map((s) => box(`sprint-${s}`)))
  expect(new Set(a.map((x) => Math.round(x.y))).size).toBe(1) // one row per track
  expect(b[0]!.y).toBeGreaterThan(a[0]!.y)
  expect(a[0]!.x).toBeLessThan(a[1]!.x)
  await expect(page.getByTestId('sprint-A1')).toContainText('8–19 Mar')
  await expect(page.getByTestId('sprint-A3')).toContainText('5–16 Apr')
  await expect(page.getByTestId('sprint-A4')).toContainText('19–30 Apr')
  await expect(page.getByTestId('load-bar-A1')).toBeVisible()
  await expect(page.getByTestId('card-A1-SF-A01')).toContainText('Sign-up form')
  await expect(page.getByTestId('card-A1-SF-A01')).toContainText('6 pd')
  for (let i = 1; i < SPRINTS_A.length; i++) expect(a[i]!.x, SPRINTS_A[i]).toBeGreaterThan(a[i - 1]!.x) // in time order, left to right
  // Later sprints are reached by scrolling sideways.
  const grid = page.getByTestId('sprint-grid')
  const scroller = grid.locator('xpath=ancestor-or-self::*[contains(@class,"scroll")][1]')
  const hasScroll = await page.evaluate(() => {
    const g = document.querySelector('[data-testid="sprint-grid"]')!
    for (let el: Element | null = g; el; el = el.parentElement) {
      if ((el as HTMLElement).scrollWidth > (el as HTMLElement).clientWidth + 1 && getComputedStyle(el).overflowX !== 'visible') return true
    }
    return false
  })
  expect(hasScroll).toBe(true)
  void scroller
  const before = (await box('sprint-A7')).x
  await page.getByTestId('sprint-A7').scrollIntoViewIfNeeded()
  const viewport = page.viewportSize()!
  const after = await box('sprint-A7')
  expect(after.x + after.width).toBeLessThanOrEqual(viewport.width + 1)
  expect(after.x).toBeLessThan(before)
  await expect(page.getByTestId('card-A7-SF-A18')).toBeVisible()

  // Selecting an item shows its details.
  await page.getByTestId('card-A1-SF-A02').click()
  await expect(page.getByTestId('card-A1-SF-A02')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('card-A1-SF-A02').dblclick() // (like the other views: click selects, double-click opens the details)
  const panel = page.getByTestId('details-panel')
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('Sign-in and sessions')
  await expect(panel).toContainText('SF-A02')
  await expect(panel).toContainText('16 pd')
  await expect(panel).toContainText('proposed by tech-lead-agent')
  await expect(panel).toContainText('A1')
  await page.keyboard.press('Escape')
  await page.getByTestId('backlog-item-SF-B03').dblclick()
  await expect(panel).toContainText('Closures')
  await expect(panel).toHaveScreenshot('sprint-item-details.png')
  await page.keyboard.press('Escape')
  await page.getByTestId('sprint-A1').scrollIntoViewIfNeeded()
  await expect(page).toHaveScreenshot('sprint-board.png', { mask: app.volatile })
})

test('read only (TO #128)', async ({ app, page, plan }) => {
  await app.open({ view: 'sprint-board' })
  const files = hashFolder(plan.dir)
  const before = await plan.git('status', '--porcelain')

  // Drag a card onto another sprint and into the backlog: nothing moves.
  const card = page.getByTestId('card-A2-SF-A04')
  const c = (await card.boundingBox())!
  const target = (await page.getByTestId('sprint-A1').boundingBox())!
  await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2)
  await page.mouse.down()
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 12 })
  await page.mouse.up()
  await expect(card).toHaveCount(1)
  await expect(page.getByTestId('card-A1-SF-A04')).toHaveCount(0)
  await expect(page.getByTestId('card-A2-SF-A04')).toBeVisible()
  const bl = (await page.getByTestId('backlog-column').boundingBox())!
  await page.getByTestId('card-A2-SF-A03').hover()
  await page.mouse.down()
  await page.mouse.move(bl.x + 80, bl.y + 200, { steps: 12 })
  await page.mouse.up()
  await page.getByTestId('backlog-item-SF-A07').dragTo(page.getByTestId('sprint-A1'))
  await expect(page.getByTestId('card-A1-SF-A07')).toHaveCount(0)
  await expect(page.getByTestId('card-A2-SF-A03')).toBeVisible()
  await expect(page.getByTestId('backlog-item-SF-A07')).toBeVisible()
  await expect(page.getByTestId('load-text-A1')).toHaveText('22 / 24 pd · room for 2 pd')
  expect(hashFolder(plan.dir)).toEqual(files)
  expect(await plan.git('status', '--porcelain')).toBe(before)
  expect(await plan.git('status', '--porcelain')).toBe('')

  // Moving an item to another sprint in the file moves its card on the board, with no action.
  plan.edit('sprints.yaml', /A1: \[SF-A01, SF-A02\]/, 'A1: [SF-A01, SF-A02, SF-A04]')
  plan.edit('sprints.yaml', /A2: \[SF-A03, SF-A04\]/, 'A2: [SF-A03]')
  await expect(page.getByTestId('card-A1-SF-A04')).toBeVisible()
  await expect(page.getByTestId('card-A2-SF-A04')).toHaveCount(0)
  await expect(page.getByTestId('card-A1-SF-A04')).toHaveAttribute('data-forecast', 'false')
  await expect(page.getByTestId('load-text-A1')).toHaveText('30 / 24 pd ⚠ over capacity')
  await expect(page.getByTestId('load-text-A2')).toHaveText('16 / 24 pd · room for 8 pd')
  await expect(app.chip).toContainText(/Up to date|Incomplete/)
})
