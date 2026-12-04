import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

const DEFAULT = ['wbs', 'name', 'sizing', 'duration', 'start', 'finish', 'status']

const headers = (app: App): Promise<string[]> => app.page.getByTestId('wbs-column').evaluateAll((els) => els.map((e) => e.getAttribute('data-column')!))
const dialogOrder = (app: App): Promise<string[]> =>
  app.page.getByTestId('columns-list').locator('li').evaluateAll((els) => els.map((e) => (e.getAttribute('data-testid') ?? '').replace('column-', '')))
const checked = (app: App): Promise<string[]> =>
  app.page.getByTestId('columns-list').locator('li[data-checked="true"]').evaluateAll((els) => els.map((e) => (e.getAttribute('data-testid') ?? '').replace('column-', '')))

test('choose and order (TO #105)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  expect(await headers(app)).toEqual(DEFAULT)

  // Columns… -> tick Effort, People, Source; untick Start; Apply.
  await app.menu('view', 'columns')
  await expect(page.getByTestId('columns-dialog')).toBeVisible()
  expect(await checked(app)).toEqual(DEFAULT)
  await page.getByTestId('column-effort-check').check()
  await page.getByTestId('column-people-check').check()
  await page.getByTestId('column-source-check').check()
  await page.getByTestId('column-start-check').uncheck()
  await expect(page.getByTestId('columns-dialog')).toHaveScreenshot('columns-dialog.png')
  await page.getByTestId('columns-apply').click()
  await expect(page.getByTestId('columns-dialog')).toHaveCount(0)
  const shown = await headers(app)
  expect([...shown].sort()).toEqual(['duration', 'effort', 'finish', 'name', 'people', 'sizing', 'source', 'status', 'wbs'].sort())
  expect(shown.slice(0, 2)).toEqual(['wbs', 'name'])
  await expect(app.cell('T-REWIRE', 'effort')).toHaveText('12.00')
  await expect(app.cell('T-REWIRE', 'people')).toHaveText('Ana 100%')
  await expect(app.cell('T-REWIRE', 'source')).toHaveText('proposed')
  await expect(app.cell('T-REWIRE', 'start')).toHaveCount(0)

  // Move Status before Duration.
  await app.menu('view', 'columns')
  let order = await dialogOrder(app)
  expect(order.indexOf('status')).toBeGreaterThan(order.indexOf('duration'))
  while ((await dialogOrder(app)).indexOf('status') > (await dialogOrder(app)).indexOf('duration')) {
    await page.getByTestId('column-status-up').click()
  }
  order = await dialogOrder(app)
  expect(order.indexOf('status')).toBeLessThan(order.indexOf('duration'))
  await page.getByTestId('columns-apply').click()
  const moved = await headers(app)
  expect(moved.indexOf('status')).toBeLessThan(moved.indexOf('duration'))
  expect(moved.indexOf('status')).toBe(order.filter((id) => moved.includes(id)).indexOf('status'))
  expect([...moved].sort()).toEqual([...shown].sort())

  // WBS number and Name cannot be removed (or moved).
  await app.menu('view', 'columns')
  for (const id of ['wbs', 'name']) {
    await expect(page.getByTestId(`column-${id}-check`)).toBeDisabled()
    await expect(page.getByTestId(`column-${id}-check`)).toBeChecked()
    await expect(page.getByTestId(`column-${id}-up`)).toBeDisabled()
  }
  // Nothing can be moved above them: the first movable column cannot go up.
  await expect(page.getByTestId('column-sizing-up')).toBeDisabled()
  expect((await dialogOrder(app)).slice(0, 2)).toEqual(['wbs', 'name'])

  // Show every column once.
  for (const id of await dialogOrder(app)) {
    const box = page.getByTestId(`column-${id}-check`)
    if (!(await box.isChecked())) await box.check()
  }
  await page.getByTestId('columns-apply').click()
  const all = await headers(app)
  expect([...all].sort()).toEqual(
    ['wbs', 'name', 'sizing', 'source', 'duration', 'effort', 'start', 'finish', 'people', 'cost', 'structure', 'status', 'taskId', 'file'].sort(),
  )
  expect(new Set(all).size).toBe(14)
  await expect(app.cell('T-REWIRE', 'sizing')).toHaveText('12 d effort')
  await expect(app.cell('T-REWIRE', 'duration')).toHaveText('12.00')
  await expect(app.cell('T-REWIRE', 'start')).toHaveText('Wed 31 Mar')
  await expect(app.cell('T-REWIRE', 'finish')).toHaveText('Thu 15 Apr')
  await expect(app.cell('T-REWIRE', 'cost')).toHaveText('€5,280.00')
  await expect(app.cell('T-REWIRE', 'structure')).toContainText('Electrical')
  await expect(app.cell('T-REWIRE', 'taskId')).toHaveText('T-REWIRE')
  await expect(app.cell('T-REWIRE', 'file')).toHaveText('wbs/20-works.yaml')
  // a task with a gap-free plan has an empty Status; the column itself is there
  await expect(app.cell('T-REWIRE', 'status')).toHaveCount(1)
  await expect(page).toHaveScreenshot('wbs-all-columns.png', { mask: app.volatile })
})

test('kept and reset (TO #106)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  await app.menu('view', 'columns')
  await page.getByTestId('column-cost-check').check()
  await page.getByTestId('column-start-check').uncheck()
  await page.getByTestId('columns-apply').click()
  const chosen = await headers(app)
  expect(chosen).toContain('cost')
  expect(chosen).not.toContain('start')

  // Stop and restart `planner view` on the same folder (same address), reload.
  await plan.restart()
  await page.reload()
  await app.waitLoaded()
  await expect(app.row('T-REWIRE')).toBeVisible()
  expect(await headers(app)).toEqual(chosen)
  // The choice is not in the plan files.
  expect(plan.git('status', '--porcelain')).toBe('')

  // Reset to default restores the standard set.
  await app.menu('view', 'columns')
  await page.getByTestId('columns-reset').click()
  if (await page.getByTestId('columns-dialog').isVisible()) await page.getByTestId('columns-apply').click()
  await expect(page.getByTestId('columns-dialog')).toHaveCount(0)
  expect(await headers(app)).toEqual(DEFAULT)
  await page.reload()
  await app.waitLoaded()
  expect(await headers(app)).toEqual(DEFAULT)
})
