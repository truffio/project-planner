import { expect, test, App, type ViewId } from '../helpers/fixtures'
import { git, hashFolder } from '../helpers/planner'

test.use({ fixture: 'renovation' })

const ALL_VIEWS: ViewId[] = ['wbs-gantt', 'wbs-only', 'loading-person', 'team-loading', 'requirements', 'sprint-board', 'calendar', 'resources']
const MENU_ENTRIES: Record<string, string[]> = {
  view: [
    'columns', 'zoom-in', 'zoom-out', 'zoom-fit', 'expand-all', 'collapse-all', 'expand-all', 'dependency-lines', 'dependency-lines',
  ],
  project: ['project-info'],
  help: ['format-guide'],
}

/** Drag from (x0,y0) to (x1,y1) with the mouse, in client coordinates. */
async function drag(app: App, x0: number, y0: number, x1: number, y1: number): Promise<void> {
  const { mouse } = app.page
  await mouse.move(x0, y0)
  await mouse.down()
  await mouse.move((x0 + x1) / 2, (y0 + y1) / 2, { steps: 4 })
  await mouse.move(x1, y1, { steps: 4 })
  await mouse.up()
}

async function useEverything(app: App, opts: { details?: string; notShown?: boolean }): Promise<void> {
  const { page } = app
  for (const view of ALL_VIEWS) {
    // by menu, and by shortcut
    await app.showView(view)
    await page.keyboard.press('Escape')
    // every enabled entry of every menu
    for (const [menuId, entries] of Object.entries(MENU_ENTRIES)) {
      for (const entry of entries) {
        await app.openMenu(menuId as 'view' | 'project' | 'help')
        const item = page.getByTestId(`menu-item-${entry}`)
        if (await item.isDisabled()) continue
        if (entry === 'format-guide') {
          const popup = page.waitForEvent('popup')
          await item.click()
          await (await popup).close()
          continue
        }
        await item.click()
        // Dialogs: look at them, change something, and leave.
        if (entry === 'columns') {
          await expect(page.getByTestId('columns-dialog')).toBeVisible()
          await page.getByTestId('column-effort-check').click()
          await page.getByTestId('column-status-up').click()
          await page.getByTestId('columns-apply').click()
          await expect(page.getByTestId('columns-dialog')).toHaveCount(0)
        } else if (entry === 'project-info') {
          await expect(page.getByTestId('project-info')).toBeVisible()
          await page.keyboard.press('Escape')
        }
      }
    }
    await page.keyboard.press('Escape')
  }

  // Details, the project name, the status chip.
  await app.showView('wbs-gantt')
  if (opts.details) {
    await app.row(opts.details).dblclick()
    await expect(page.getByTestId('details-panel')).toBeVisible()
    await page.keyboard.press('Escape')
  }
  await page.getByTestId('project-name').click()
  await expect(page.getByTestId('project-info')).toBeVisible()
  await page.keyboard.press('Escape')
  if (opts.notShown) {
    await app.chip.click()
    await expect(page.getByTestId('not-shown')).toBeVisible()
    await page.keyboard.press('Escape')
  }

  // Try to drag: every bar and milestone on the Gantt, WBS rows, a column in the Columns dialog.
  await app.showView('wbs-gantt')
  const items = (await app.items()).filter((i) => i.kind === 'bar' || i.kind === 'milestone' || i.kind === 'group')
  expect(items.length).toBeGreaterThan(3)
  for (const it of items.slice(0, 8)) {
    const x = it.x + Math.min(it.w, 6) / 2 + 2
    const y = it.y + it.h / 2
    await drag(app, x, y, x + 120, y + 30)
  }
  const row = app.wbsRows.nth(2)
  const box = (await row.boundingBox())!
  await drag(app, box.x + 120, box.y + 10, box.x + 120, box.y + 150)
  await app.menu('view', 'columns')
  const from = (await page.getByTestId('column-status').boundingBox())!
  const to = (await page.getByTestId('column-sizing').boundingBox())!
  await drag(app, from.x + 20, from.y + 10, to.x + 20, to.y + 2)
  await page.getByTestId('columns-cancel').click()
}

test('the viewer cannot change the plan (TO #87)', async ({ app, plan, page, startMore }) => {
  // It goes through every view, menu and dialog twice: close to a minute on the CI runner.
  test.setTimeout(150_000)
  const writes: string[] = []
  page.on('request', (r) => {
    if (r.method() !== 'GET') writes.push(`${r.method()} ${r.url()}`)
  })

  const before = hashFolder(plan.dir)
  expect(Object.keys(before).length).toBeGreaterThan(5)
  expect(plan.git('status', '--porcelain')).toBe('')

  await app.open()
  await useEverything(app, { details: 'T-REWIRE' })

  // Files byte for byte unchanged; Git sees no change.
  expect(hashFolder(plan.dir)).toEqual(before)
  expect(plan.git('status', '--porcelain')).toBe('')

  // The service accepts no writes at all (its routes are GET only).
  for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
    for (const path of ['/api/snapshot', '/api/events', '/api/plan', '/']) {
      const res = await fetch(`${plan.url}${path}`, { method, body: method === 'DELETE' ? undefined : '{}' })
      expect([404, 405], `${method} ${path} -> ${res.status}`).toContain(res.status)
    }
  }

  // The same with the other plans that have the other dialogs and screens: entries not used list, sprint board.
  for (const [fixture, opts] of [
    ['bad-entries', { details: 'T-INSULATE', notShown: true }],
    ['sprints', { details: 'T-INTEGRATION' }],
  ] as const) {
    const other = await startMore(fixture)
    const h = hashFolder(other.plan.dir)
    await other.app.open()
    await useEverything(other.app, opts)
    if (fixture === 'sprints') {
      await other.app.showView('sprint-board')
      const cards = page.locator('[data-testid^="card-"]')
      await expect(cards.first()).toBeVisible()
      const box = (await cards.first().boundingBox())!
      const target = (await page.getByTestId('sprint-A2').boundingBox())!
      await drag(other.app, box.x + 10, box.y + 8, target.x + 40, target.y + 60)
    }
    expect(hashFolder(other.plan.dir)).toEqual(h)
    expect(git(other.plan.dir, 'status', '--porcelain')).toBe('')
  }

  // Not one request changed anything.
  expect(writes).toEqual([])
})
