import { expect, test, type ViewId } from '../helpers/fixtures'

const VIEWS: { id: ViewId; label: string; digit: string; marker: string }[] = [
  { id: 'sow', label: 'Statement of work (SOW)', digit: '1', marker: 'requirements-view' },
  { id: 'requirements', label: 'Requirements', digit: '2', marker: 'requirements-view' },
  { id: 'wbs-only', label: 'WBS', digit: '3', marker: 'wbs-row' },
  { id: 'wbs-gantt', label: 'Gantt', digit: '4', marker: 'gantt' },
  { id: 'sprint-board', label: 'Sprint board', digit: '5', marker: 'sprint-board' },
  { id: 'calendar', label: 'Working calendar', digit: '6', marker: 'calendar-view' },
  { id: 'resources', label: 'Resources', digit: '7', marker: 'resources-table' },
  { id: 'loading-person', label: 'Loading per person', digit: '8', marker: 'loading-chart' },
  { id: 'team-loading', label: 'Team loading', digit: '9', marker: 'team-chart' },
]

test.describe('sprints plan', () => {
  test.use({ fixture: 'sprints' })

  test('views (TO #96)', async ({ app, page, plan }) => {
    plan.git('checkout', '-q', '-b', 'other')
    plan.edit('wbs/10-inception.yaml', /name: Backlog workshop/, 'name: Backlog workshop (other)')
    plan.git('commit', '-qam', 'other branch')
    plan.git('checkout', '-q', 'main')
    await app.open({ view: 'wbs-gantt' })

    // Each view is reached from the View menu (labelled and checked) ...
    await app.openMenu('view')
    for (const v of VIEWS) await expect(page.getByTestId(`menu-item-view-${v.id}`)).toContainText(v.label)
    await expect(page.getByTestId('menu-item-view-wbs-gantt')).toHaveAttribute('data-checked', 'true')
    await expect(page.getByTestId('menu-view-list')).toHaveScreenshot('view-menu.png')
    await app.closeMenus()
    for (const v of VIEWS) {
      await app.showView(v.id)
      await expect(page.getByTestId(v.marker).first(), v.id).toBeVisible()
      await app.openMenu('view')
      await expect(page.getByTestId(`menu-item-view-${v.id}`)).toHaveAttribute('data-checked', 'true')
      for (const other of VIEWS.filter((o) => o.id !== v.id)) {
        await expect(page.getByTestId(`menu-item-view-${other.id}`)).toHaveAttribute('data-checked', 'false')
      }
      await app.closeMenus()
    }

    // ... and by its keyboard shortcut (Ctrl+1 .. Ctrl+9). The viewer's keydown handler takes them.
    for (const v of [...VIEWS].reverse().concat(VIEWS[2]!)) {
      await page.locator('body').click({ position: { x: 5, y: 300 } })
      await page.keyboard.press(`Control+${v.digit}`)
      await expect(app.body, `Ctrl+${v.digit}`).toHaveAttribute('data-view', v.id)
      await expect(page.getByTestId(v.marker).first()).toBeVisible()
    }
    await app.openMenu('view')
    await expect(page.getByTestId('menu-item-view-wbs-only')).toContainText('Ctrl+3')
    await app.closeMenus()

    // WBS only uses the full width for columns; in Gantt the divider gives the timeline any width.
    await app.showView('wbs-gantt')
    const split = await page.getByTestId('wbs-row').first().evaluate((el) => el.getBoundingClientRect().width)
    const total = await page.getByTestId('app-body').evaluate((el) => el.getBoundingClientRect().width)
    expect(split).toBeLessThan(total * 0.75)
    await app.showView('wbs-only')
    await expect(page.getByTestId('gantt')).toHaveCount(0)
    const wide = await app.wbsRows.first().evaluate((el) => el.getBoundingClientRect().width)
    expect(wide).toBeGreaterThan(total * 0.9)
    // (wbs-only shows more columns than the split view)
    expect(await page.getByTestId('wbs-column').count()).toBeGreaterThan(7)
    await expect(page).toHaveScreenshot('wbs-only-sprints.png', { mask: app.volatile })
    await app.showView('wbs-gantt')
    const splitter = page.getByTestId('wbs-splitter')
    const automatic = await splitter.getAttribute('aria-valuenow')
    const box = (await splitter.boundingBox())!
    await page.mouse.move(box.x + box.width / 2, box.y + 200)
    await page.mouse.down()
    await page.mouse.move(0, box.y + 200, { steps: 5 })
    await page.mouse.up()
    await expect(splitter).toHaveAttribute('aria-valuenow', '0')
    const gw = await page.getByTestId('gantt').evaluate((el) => el.getBoundingClientRect().width)
    expect(gw).toBeGreaterThan(total * 0.9)
    await expect(page).toHaveScreenshot('gantt-wbs-shut-sprints.png', { mask: app.volatile })
    await splitter.dblclick()
    await expect(splitter).toHaveAttribute('aria-valuenow', automatic!)

    // The chosen view is kept when the plan updates ...
    await app.showView('team-loading')
    plan.edit('wbs/10-inception.yaml', /name: Backlog workshop/, 'name: Backlog workshop (edited)')
    await expect(app.chip).toHaveAttribute('data-state', /recalculating|ready|incomplete/)
    await expect(app.chip).toContainText(/Up to date|Incomplete/)
    await expect.poll(async () => (await plan.snapshot()).rows.find((r: any) => r.id === 'T-WORKSHOP').name).toBe('Backlog workshop (edited)')
    await expect(app.body).toHaveAttribute('data-view', 'team-loading')
    await expect(page.getByTestId('team-chart')).toBeVisible()
    // ... and when the branch changes.
    plan.git('checkout', '-q', '-f', 'main')
    plan.git('checkout', '-q', 'other')
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: other')
    await expect.poll(async () => (await plan.snapshot()).rows.find((r: any) => r.id === 'T-WORKSHOP').name).toBe('Backlog workshop (other)')
    await expect(app.chip).toContainText(/Up to date|Incomplete/)
    await expect(app.body).toHaveAttribute('data-view', 'team-loading')
    await expect(page.getByTestId('team-chart')).toBeVisible()
    await app.showView('sprint-board')
    plan.git('checkout', '-q', 'main')
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: main')
    await expect(app.chip).toContainText(/Up to date|Incomplete/)
    await expect(app.body).toHaveAttribute('data-view', 'sprint-board')
    await expect(page.getByTestId('sprint-board')).toBeVisible()
  })
})

test.describe('renovation plan', () => {
  test.use({ fixture: 'renovation' })

  test('secondary controls (TO #97)', async ({ app, page }) => {
    await app.open({ view: 'wbs-gantt' })
    const item = (id: string) => page.getByTestId(`menu-item-${id}`)

    // Columns...
    await app.menu('view', 'columns')
    await expect(page.getByTestId('columns-dialog')).toBeVisible()
    await page.getByTestId('columns-cancel').click()
    await expect(page.getByTestId('columns-dialog')).toHaveCount(0)

    // Zoom in / out / fit.
    await page.getByTestId('zoom-fit').click()
    const fitted = (await app.ganttState()).pxPerDay
    await app.menu('view', 'zoom-in')
    await expect.poll(async () => (await app.ganttState()).pxPerDay).toBeGreaterThan(fitted)
    const zoomed = (await app.ganttState()).pxPerDay
    await app.menu('view', 'zoom-out')
    await expect.poll(async () => (await app.ganttState()).pxPerDay).toBeLessThan(zoomed)
    await app.menu('view', 'zoom-in')
    await app.menu('view', 'zoom-fit')
    await expect.poll(async () => (await app.ganttState()).pxPerDay).toBeCloseTo(fitted, 3)

    // Collapse all / expand all.
    const all = await app.rowIds()
    expect(all.length).toBe(15)
    await app.menu('view', 'collapse-all')
    await expect.poll(() => app.wbsRows.count()).toBeLessThan(all.length)
    const collapsed = await app.rowIds()
    expect(collapsed.length).toBeLessThan(all.length)
    expect(collapsed.every((id) => all.includes(id))).toBe(true)
    const toggles = page.getByTestId('wbs-toggle')
    expect(await toggles.evaluateAll((els) => els.every((e) => e.getAttribute('aria-expanded') === 'false'))).toBe(true)
    await app.menu('view', 'expand-all')
    await expect(app.wbsRows).toHaveCount(15)

    // Show dependency lines: on / off, checked state follows.
    await app.openMenu('view')
    await expect(item('dependency-lines')).toHaveAttribute('data-checked', 'true')
    await app.closeMenus()
    expect((await app.items()).filter((i) => i.kind === 'dependency').length).toBeGreaterThan(0)
    await app.menu('view', 'dependency-lines')
    await expect.poll(async () => (await app.items()).filter((i) => i.kind === 'dependency').length).toBe(0)
    await app.openMenu('view')
    await expect(item('dependency-lines')).toHaveAttribute('data-checked', 'false')
    await app.closeMenus()
    await app.menu('view', 'dependency-lines')
    await expect.poll(async () => (await app.items()).filter((i) => i.kind === 'dependency').length).toBeGreaterThan(0)

    // In views where a control does nothing, its entry is greyed out.
    await app.showView('requirements')
    await app.openMenu('view')
    for (const id of ['columns', 'zoom-in', 'zoom-out', 'zoom-fit', 'dependency-lines']) await expect(item(id), id).toBeDisabled()
    await expect(item('expand-all')).toBeEnabled()
    await app.closeMenus()
    await app.showView('sprint-board')
    await app.openMenu('view')
    for (const id of ['columns', 'zoom-in', 'zoom-fit', 'expand-all', 'collapse-all', 'dependency-lines']) await expect(item(id), id).toBeDisabled()
  })
})
