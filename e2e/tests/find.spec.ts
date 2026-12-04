import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

async function inView(app: App, id: string): Promise<boolean> {
  const row = await app.row(id).boundingBox()
  const area = await app.page.getByTestId('main-scroller').boundingBox()
  return !!row && !!area && row.y >= area.y - 1 && row.y + row.height <= area.y + area.height + 1
}

test('find jumps to any task by name or ID (TO #108)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  const input = page.getByTestId('find-input')
  const results = page.getByTestId('find-result')

  // Ctrl+F goes to the find box.
  await page.keyboard.press('Control+f')
  await expect(input).toBeFocused()

  // 'rewir' lists 'Electrical rewiring'.
  await input.fill('rewir')
  await expect(page.getByTestId('find-results')).toBeVisible()
  await expect(results).toHaveCount(1)
  await expect(results.first()).toContainText('Electrical rewiring')
  await expect(results.first()).toHaveAttribute('data-row-id', 'T-REWIRE')
  // Its ID lists it too (any case).
  await input.fill('t-rewire')
  await expect(results.first()).toHaveAttribute('data-row-id', 'T-REWIRE')
  await expect(results.first()).toContainText('T-REWIRE')
  await expect(page).toHaveScreenshot('find-results.png', { mask: app.volatile })

  // A search with no match says there is none.
  await input.fill('zzz')
  await expect(page.getByTestId('find-empty')).toHaveText('No match')
  await expect(results).toHaveCount(0)

  // Choosing a match inside a collapsed group expands its groups and selects it in every view.
  await input.fill('')
  await page.keyboard.press('Escape')
  await app.menu('view', 'collapse-all')
  await expect(app.row('T-PLASTER')).toHaveCount(0)
  await input.fill('plaster')
  await expect(results).toHaveCount(1)
  await results.first().click()
  await expect(app.row('T-PLASTER')).toBeVisible()
  await expect(app.row('G-WORKS').getByTestId('wbs-toggle')).toHaveAttribute('aria-expanded', 'true')
  await expect(app.row('G-PREP').getByTestId('wbs-toggle')).toHaveAttribute('aria-expanded', 'false')
  await expect(app.row('T-PLASTER')).toHaveAttribute('aria-selected', 'true')
  await expect.poll(async () => (await app.ganttState()).selectedId).toBe('T-PLASTER')
  await expect.poll(async () => (await app.items()).some((i) => i.kind === 'selection' && i.id === 'T-PLASTER')).toBe(true)
  await app.showView('requirements')
  await expect.poll(async () => page.locator('[data-testid="req-detail"]').innerText()).toContain('Plastering')
  await app.showView('wbs-only')
  await expect(app.row('T-PLASTER')).toHaveAttribute('aria-selected', 'true')

  // Choosing by keyboard (arrow + Enter), and the match is scrolled into view when off screen.
  await page.setViewportSize({ width: 1440, height: 380 })
  await app.showView('wbs-gantt')
  await app.menu('view', 'expand-all')
  await page.getByTestId('main-scroller').evaluate((el) => {
    el.scrollTop = 0
  })
  await expect.poll(() => inView(app, 'T-CLEAN')).toBe(false)
  await input.fill('final clean')
  await expect(results).toHaveCount(1)
  await input.press('Enter')
  await expect(app.row('T-CLEAN')).toHaveAttribute('aria-selected', 'true')
  await expect.poll(() => inView(app, 'T-CLEAN')).toBe(true)
  await expect.poll(async () => (await app.items()).some((i) => i.kind === 'selection' && i.id === 'T-CLEAN')).toBe(true)
})
