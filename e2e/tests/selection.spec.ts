import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

/** The row is selected in the WBS and its selection band is drawn in the Gantt. */
async function expectSelectedEverywhere(app: App, id: string): Promise<void> {
  await expect(app.selectedRows).toHaveCount(1)
  await expect(app.row(id)).toHaveAttribute('aria-selected', 'true')
  await expect.poll(async () => (await app.ganttState()).selectedId).toBe(id)
  await expect.poll(async () => (await app.items()).filter((i) => i.kind === 'selection').map((i) => i.id)).toEqual([id])
}

async function inView(app: App, id: string): Promise<boolean> {
  const row = await app.row(id).boundingBox()
  const area = await app.page.getByTestId('main-scroller').boundingBox()
  if (!row || !area) return false
  return row.y >= area.y - 1 && row.y + row.height <= area.y + area.height + 1
}

test('selecting a task selects it everywhere (TO #93)', async ({ app, page, startMore }) => {
  await app.open({ view: 'wbs-gantt' })

  // WBS -> Gantt (B07).
  await app.row('T-PLASTER').click()
  await expectSelectedEverywhere(app, 'T-PLASTER')
  // Gantt -> WBS: click on a bar.
  const demo = (await app.items()).find((i) => i.kind === 'bar' && i.id === 'T-DEMO')!
  await page.mouse.click(demo.x + demo.w / 2, demo.y + demo.h / 2)
  await expectSelectedEverywhere(app, 'T-DEMO')
  // The selection is the same in the other layouts.
  await app.showView('gantt-only')
  expect((await app.ganttState()).selectedId).toBe('T-DEMO')
  await app.showView('wbs-only')
  await expect(app.row('T-DEMO')).toHaveAttribute('aria-selected', 'true')
  await app.showView('wbs-gantt')

  // Requirements tree -> WBS and Gantt.
  await app.showView('requirements')
  await page.locator('[data-testid="req-task"][data-id="T-PAINT"]').click()
  await app.showView('wbs-gantt')
  await expectSelectedEverywhere(app, 'T-PAINT')

  // Loading per person: the overload detail of a person lists tasks; choosing one selects it.
  const over = await startMore('calc/A03')
  await over.app.open({ view: 'loading-person' })
  await page.getByTestId('overload-task-T-SHORT').click()
  await expect(page.getByTestId('overload-task-T-SHORT')).toHaveAttribute('aria-pressed', 'true')
  await over.app.showView('wbs-gantt')
  await expectSelectedEverywhere(over.app, 'T-SHORT')
  await over.app.showView('loading-person')
  await expect(page.getByTestId('overload-task-T-SHORT')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('overload-task-T-LONG').click()
  await over.app.showView('wbs-gantt')
  await expectSelectedEverywhere(over.app, 'T-LONG')

  // A task inside a collapsed group, chosen in the requirements tree, is revealed: the group opens.
  await app.open({ view: 'wbs-gantt' })
  await app.menu('view', 'collapse-all')
  await expect(app.wbsRows).toHaveCount(3)
  await expect(app.row('T-REWIRE')).toHaveCount(0)
  await app.showView('requirements')
  await page.locator('[data-testid="req-task"][data-key="L0-REN-001/L1-ELEC-001/T-REWIRE"]').click()
  await app.showView('wbs-gantt')
  await expect(app.row('T-REWIRE')).toBeVisible()
  await expect(app.row('G-WORKS').getByTestId('wbs-toggle')).toHaveAttribute('aria-expanded', 'true')
  await expect(app.row('G-PREP').getByTestId('wbs-toggle')).toHaveAttribute('aria-expanded', 'false') // only the group needed
  await expectSelectedEverywhere(app, 'T-REWIRE')
  await expect.poll(() => inView(app, 'T-REWIRE')).toBe(true)

  // A task off screen is scrolled into view: in a short window the later rows are below the fold.
  await page.setViewportSize({ width: 1440, height: 380 })
  await app.open({ view: 'wbs-gantt' })
  await app.menu('view', 'expand-all')
  expect(await inView(app, 'T-CLEAN')).toBe(false)
  await app.showView('requirements')
  await page.locator('[data-testid="req-task"][data-id="T-PAINT"]').click()
  await app.showView('wbs-gantt')
  await expect(app.row('T-PAINT')).toHaveAttribute('aria-selected', 'true')
  await expect.soft.poll(() => inView(app, 'T-PAINT'), { message: 'T-PAINT is scrolled into view (PRODUCT BUG: not scrolled after switching from the requirements view)', timeout: 3000 }).toBe(true)
  expect((await app.ganttState()).selectedId).toBe('T-PAINT')
  // The Gantt bar of the task is on screen at the same height as its row.
  await expect.soft.poll(async () => (await app.items()).filter((i) => i.kind === 'selection').map((i) => i.id), { timeout: 3000 }).toEqual(['T-PAINT'])
  const bar = (await app.items()).find((i) => i.kind === 'bar' && i.id === 'T-PAINT')
  const row = await app.row('T-PAINT').boundingBox()
  expect.soft(bar && row && bar.y + bar.h / 2 > row.y && bar.y + bar.h / 2 < row.y + row.height, 'T-PAINT bar level with its row, on screen').toBe(true)
})
