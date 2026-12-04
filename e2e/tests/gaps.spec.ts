import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'gaps' })

/** Project info's "results so far": which lines carry an incomplete mark. */
async function incompleteLines(app: App): Promise<string[]> {
  const { page } = app
  await page.getByTestId('project-name').click()
  const results = page.getByTestId('project-info-results')
  await expect(results).toBeVisible()
  const marked = await results.evaluate((el) =>
    [...el.querySelectorAll('[data-incomplete="true"], .incomplete')].map((e) => (e.closest('dd, li, div')?.textContent ?? '').trim()),
  )
  const text = await results.innerText()
  await page.keyboard.press('Escape')
  return marked.length > 0 ? marked : text.toLowerCase().includes('incomplete') ? [text] : []
}

test('partial plan never looks complete (TO #69)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })

  // With gaps present the status says 'Incomplete', scheduled tasks still show their dates.
  await expect(app.chip).toHaveAttribute('data-state', 'incomplete')
  await expect(app.chip).toHaveText('Incomplete · 3 gaps')
  await expect(app.statusbar).toContainText('3 gaps')
  await expect(app.cell('T-MEASURE', 'start')).toHaveText('Mon 5 Oct')
  await expect(app.cell('T-TILE', 'finish')).toHaveText('Wed 7 Oct')
  await expect(app.cell('T-ORDER', 'start')).toHaveText('—')
  await expect(app.cell('T-ORDER', 'status')).toContainText('⚠ sizing')
  await expect(app.cell('T-FIT', 'status')).toContainText('⚠ people')
  await expect(app.cell('G-KITCHEN', 'status')).toHaveText('incomplete')
  const gantt = await app.allItems()
  expect(gantt.find((i) => i.kind === 'group')!.incomplete).toBe(true)
  expect(gantt.filter((i) => i.kind === 'unscheduled')).toHaveLength(2)

  // The finish date and the cost totals are marked incomplete (Project info; the WBS cost column of the group).
  const snap = await plan.snapshot()
  expect(snap.totals.finish_complete).toBe(false)
  expect(snap.totals.cost_complete).toBe(false)
  await page.getByTestId('project-name').click()
  const results = page.getByTestId('project-info-results')
  await expect(results).toContainText('Wed 7 Oct 2026')
  await expect(results).toContainText('Cost')
  await expect(results).toContainText('$480.00*')
  expect((await results.locator('.incomplete, [data-incomplete="true"]').count()) + (await results.getByText('incomplete').count())).toBeGreaterThanOrEqual(3)
  await expect(page).toHaveScreenshot('gaps-project-info.png', { mask: [...app.volatile, page.getByTestId('info-folder')] })
  await page.keyboard.press('Escape')
  await app.menu('view', 'columns')
  await page.getByTestId('column-cost-check').check()
  await page.getByTestId('columns-apply').click()
  await expect(app.cell('G-KITCHEN', 'cost')).toContainText('*')
  await expect(app.cell('T-TILE', 'cost')).toHaveText('—')
  await expect(app.cell('T-MEASURE', 'cost')).toHaveText('$480.00')
  await expect(page.getByTestId('main-legend')).toContainText('incomplete')
  await expect(page).toHaveScreenshot('gaps-main.png', { mask: app.volatile })

  // Fill two gaps in the files: still incomplete, with one gap left.
  plan.edit('plan.yaml', 'name: Order the units', 'name: Order the units\n        duration: 1d')
  plan.edit('plan.yaml', 'effort: 16h', 'effort: 16h\n        people: [P-ALICE]')
  await expect(app.chip).toHaveText('Incomplete · 1 gap')
  await expect(app.cell('T-ORDER', 'start')).toHaveText('Tue 6 Oct')
  await expect(app.cell('T-FIT', 'start')).not.toHaveText('—')
  await expect(app.cell('T-TILE', 'cost')).toHaveText('—')
  await expect(app.cell('G-KITCHEN', 'cost')).toContainText('*')
  expect((await incompleteLines(app)).length).toBeGreaterThan(0)

  // Fill the last gap (the missing rate): every 'incomplete' marker goes, with no other action.
  plan.edit('plan.yaml', '{id: P-NORATE, name: Noor, role: Tiler}', '{id: P-NORATE, name: Noor, role: Tiler, hourly_rate: 40}')
  await expect(app.chip).toHaveAttribute('data-state', 'ready')
  await expect(app.chip).toContainText('Up to date')
  await expect(app.statusbar).toContainText('0 gaps')
  await expect(app.cell('G-KITCHEN', 'status')).toHaveText('')
  await expect(app.cell('T-TILE', 'cost')).toHaveText('$640.00')
  await expect(app.cell('G-KITCHEN', 'cost')).not.toContainText('*')
  await expect(page.getByTestId('main-legend')).not.toContainText('incomplete:')
  for (const id of ['T-ORDER', 'T-FIT', 'T-TILE']) await expect(app.cell(id, 'status'), id).toHaveText('')
  const done = await app.allItems()
  expect(done.some((i) => i.incomplete)).toBe(false)
  expect(done.filter((i) => i.kind === 'unscheduled')).toHaveLength(0)
  expect(await incompleteLines(app)).toEqual([])
  const after = await plan.snapshot()
  expect(after.totals.finish_complete).toBe(true)
  expect(after.totals.cost_complete).toBe(true)
})
