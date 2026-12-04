import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'bad-entries' })

async function expectWholePlanShown(app: App): Promise<void> {
  const { page } = app
  await expect(app.wbsRows).toHaveCount(4)
  expect(await app.rowIds()).toEqual(['G-LOFT', 'T-CLEAR', 'T-INSULATE', 'M-DONE'])
  const marks = await app.items()
  expect(marks.filter((i) => i.kind === 'bar').map((i) => i.id)).toEqual(['T-CLEAR', 'T-INSULATE'])
  expect(marks.filter((i) => i.kind === 'milestone').map((i) => i.id)).toEqual(['M-DONE'])
  expect(marks.filter((i) => i.kind === 'group').map((i) => i.id)).toEqual(['G-LOFT'])
  // Nothing covers the panes: the topmost element at points of both panes belongs to the panes themselves,
  // and there is no dialog, overlay or placeholder state.
  await expect(page.getByTestId('body-state')).toHaveCount(0)
  await expect(page.getByTestId('empty-folder')).toHaveCount(0)
  await expect(page.locator('[role="dialog"], [aria-modal="true"]')).toHaveCount(0)
  const covered = await page.evaluate(() => {
    const main = document.querySelector('[data-testid="main-view"]')!
    const points: [string, Element][] = [
      ['wbs', document.querySelector('[data-testid="wbs-row"][data-row-id="T-INSULATE"]')!],
      ['gantt', document.querySelector('[data-testid="gantt-canvas"]')!],
    ]
    return points
      .map(([name, el]) => {
        const r = el.getBoundingClientRect()
        const top = document.elementFromPoint(r.left + Math.min(r.width / 2, 200), r.top + Math.min(r.height / 2, 40))
        return top && main.contains(top) ? null : name
      })
      .filter(Boolean)
  })
  expect(covered, 'panes covered by something else').toEqual([])
}

test('results say entries were not used (TO #52)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  // The viewer still shows results ...
  await expect(app.cell('T-CLEAR', 'start')).toHaveText('Mon 5 Oct')
  await expect(app.cell('T-INSULATE', 'finish')).toHaveText('Wed 7 Oct')
  // ... and the status says entries were not used (B13): not 'Up to date'.
  await expect(app.chip).toHaveAttribute('data-state', 'not-shown')
  await expect(app.chip).toHaveText('2 items not shown')
  await expect(app.chip).not.toContainText('Up to date')
  await expect(app.cell('T-INSULATE', 'status')).toHaveText('⚠ not used')
  await expect(app.cell('T-CLEAR', 'status')).toHaveText('')
  await expect(app.statusbar).toContainText('0 gaps')

  // The finish date and totals affected are not shown as complete (status bar and Project info).
  await page.getByTestId('project-name').click()
  const results = page.getByTestId('project-info-results')
  await expect(results).toBeVisible()
  await expect(results).toContainText('Finish')
  await expect(results).toContainText('Wed 7 Oct 2026')
  await expect(results).toContainText('Cost')
  const marked = await results.locator('.incomplete, [data-incomplete="true"], .mark').count()
  const text = (await results.innerText()).toLowerCase()
  expect.soft(
    marked > 0 || text.includes('incomplete') || text.includes('not used') || text.includes('not shown'),
    'PRODUCT FINDING: with 2 entries not used, Project info shows finish, effort and cost without any incomplete / not-used mark (snapshot totals finish_complete/cost_complete are true)',
  ).toBe(true)
  await expect(page).toHaveScreenshot('not-shown-project-info.png', { mask: [...app.volatile, page.getByTestId('info-folder')] })
})

test('B13 (TO #110)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  await expect(app.chip).toHaveText('2 items not shown')
  await expectWholePlanShown(app)
  await expect(page).toHaveScreenshot('not-shown-main.png', { mask: app.volatile })
  // The same in the other views that show the plan.
  await app.showView('wbs-only')
  await expect(app.wbsRows).toHaveCount(4)
  await expect(page.getByTestId('body-state')).toHaveCount(0)
  await app.showView('gantt-only')
  expect((await app.items()).filter((i) => i.kind === 'bar')).toHaveLength(2)
  await expect(page.getByTestId('body-state')).toHaveCount(0)
})

test('list and fix (TO #111)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  await app.chip.click()
  const list = page.getByTestId('not-shown')
  await expect(list).toBeVisible()
  const entries = page.getByTestId('not-shown-entry')
  await expect(entries).toHaveCount(2)

  // For each entry: file, item, what is wrong, and 'left out' or 'default used'.
  const calendar = entries.filter({ hasText: 'hours_per_day' })
  await expect(calendar.getByTestId('not-shown-file')).toHaveText('plan.yaml:6')
  await expect(calendar.getByTestId('not-shown-problem')).toContainText('hours_per_day 25 is not in (0, 24]')
  await expect(calendar.getByTestId('not-shown-expected')).toContainText('Expected: a number of hours')
  await expect(calendar.getByTestId('not-shown-fallback')).toContainText('Default used')
  await expect(calendar).toHaveAttribute('data-fallback', 'default_used')
  const dep = entries.filter({ hasText: 'T-INSULATE' })
  await expect(dep.getByTestId('not-shown-file')).toContainText('plan.yaml:22')
  await expect(dep.getByTestId('not-shown-item')).toHaveText('T-INSULATE Lay the insulation')
  await expect(dep.getByTestId('not-shown-problem')).toContainText('item T-SURVEY does not exist')
  await expect(dep.getByTestId('not-shown-fallback')).toContainText('Left out')
  await expect(dep).toHaveAttribute('data-fallback', 'left_out')
  await expect(list).toHaveScreenshot('not-shown-list.png')

  // Fix one entry in the file: it leaves the list and the item is restored, with no action in the viewer.
  plan.edit('plan.yaml', 'hours_per_day: 25', 'hours_per_day: 8')
  await expect(entries).toHaveCount(1)
  await expect(entries.first()).toContainText('T-INSULATE')
  await expect(app.chip).toHaveText('1 item not shown')
  // (the calendar entry's item is the project calendar: its default marker goes in Project info)
  // Fix the other: the dependency is real again and the item no longer carries the flag.
  await expect(app.cell('T-INSULATE', 'status')).toHaveText('⚠ not used')
  plan.edit('plan.yaml', 'after: [T-CLEAR, T-SURVEY]', 'after: [T-CLEAR]')
  await expect(page.getByTestId('not-shown-empty')).toHaveText('Every entry in the files is in use.')
  await expect(entries).toHaveCount(0)
  await expect(app.cell('T-INSULATE', 'status')).toHaveText('')
  await expect(app.chip).toHaveAttribute('data-state', 'ready')
  await expect(app.chip).toContainText('Up to date')
  await page.keyboard.press('Escape')
  await page.getByTestId('project-name').click()
  await expect(page.getByTestId('info-hours_per_day')).toContainText('8 h per day')
  await expect(page.getByTestId('info-hours_per_day')).toHaveAttribute('data-default', 'false')
})
