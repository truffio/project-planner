import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

test('tree and detail (TO #99)', async ({ app, page }) => {
  await app.open()
  await app.showView('requirements')
  const tree = page.getByTestId('req-tree')
  await expect(tree).toBeVisible()

  // Needs -> requirements by level -> implementing WBS tasks (indent = aria-level).
  const levels = async (): Promise<[string, string, string][]> =>
    page.locator('[data-testid="req-record"], [data-testid="req-task"]').evaluateAll((els) =>
      els.map((e) => [e.getAttribute('data-key') ?? '', e.getAttribute('aria-level') ?? '', e.getAttribute('data-testid') ?? ''] as [string, string, string]),
    )
  const all = await levels()
  const level = (key: string): string => all.find(([k]) => k === key)![1]
  expect(level('L0-REN-001')).toBe('1')
  expect(level('L0-REN-001/L1-ELEC-001')).toBe('2')
  expect(level('L0-REN-001/L1-ELEC-001/T-REWIRE')).toBe('3')
  expect(all.find(([k]) => k === 'L0-REN-001/L1-ELEC-001/T-REWIRE')![2]).toBe('req-task')
  expect(all.find(([k]) => k === 'L0-REN-001/L1-ELEC-001')![2]).toBe('req-record')
  // The task that serves two requirements appears under each.
  expect(all.filter(([k]) => k.endsWith('/T-REWIRE')).map(([k]) => k)).toEqual([
    'L0-REN-001/L1-ELEC-001/T-REWIRE',
    'L0-REN-001/L1-ELEC-002/T-REWIRE',
  ])
  await expect(page.getByTestId('req-summary')).toHaveText('0 needs · 9 requirements · 1 without task · 6 tasks without requirement')
  await expect(page).toHaveScreenshot('requirements.png', { mask: app.volatile })

  // Collapse and expand a branch.
  const l0 = page.locator('[data-testid="req-record"][data-key="L0-REN-001"]')
  await l0.getByTestId('req-toggle').click()
  await expect(page.locator('[data-testid="req-record"][data-key="L0-REN-001/L1-ELEC-001"]')).toHaveCount(0)
  await l0.getByTestId('req-toggle').click()
  await expect(page.locator('[data-testid="req-record"][data-key="L0-REN-001/L1-ELEC-001"]')).toBeVisible()

  // Selecting a record shows its type, statement, parents, source, status, children, tasks and file.
  await expect(page.getByTestId('req-detail')).toContainText('Select a record or a task')
  await page.locator('[data-testid="req-record"][data-key="L0-REN-001/L1-ELEC-001"]').click()
  const detail = page.getByTestId('req-detail')
  await expect(detail).toContainText('L1-ELEC-001')
  await expect(detail).toContainText('Type')
  await expect(detail).toContainText('Functional')
  await expect(detail).toContainText('All the wiring shall be replaced with an installation that passes the electrical inspection.')
  await expect(detail).toContainText('Parent(s)')
  await expect(detail).toContainText('L0-REN-001')
  await expect(detail).toContainText('Source')
  await expect(detail).toContainText('brief.md §2')
  await expect(detail).toContainText('Status')
  await expect(detail).toContainText('Approved')
  await expect(detail).toContainText('Children')
  await expect(detail).toContainText('Implemented by')
  await expect(detail.getByTestId('req-detail-task')).toHaveText([/2\.2\s+Electrical rewiring/, /3\.2\s+Electrical inspection/])
  await expect(detail).toContainText('File')
  await expect(detail).toContainText('requirements/L1.md')

  // Selecting a task there selects it in the WBS and Gantt ...
  await page.locator('[data-testid="req-task"][data-key="L0-REN-001/L1-ELEC-001/T-REWIRE"]').click()
  await expect(detail).toContainText('Electrical rewiring')
  await expect(detail).toContainText('T-REWIRE')
  await app.showView('wbs-gantt')
  await expect(app.selectedRows).toHaveCount(1)
  await expect(app.row('T-REWIRE')).toHaveAttribute('aria-selected', 'true')
  expect((await app.ganttState()).selectedId).toBe('T-REWIRE')
  expect((await app.items()).filter((i) => i.kind === 'selection').map((i) => i.id)).toEqual(['T-REWIRE'])

  // ... and the reverse: a task selected in the WBS is the selected task in the requirements tree.
  await app.row('T-PLUMB').click()
  await app.showView('requirements')
  await expect(page.locator('[data-testid="req-task"][data-id="T-PLUMB"]')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('req-detail')).toContainText('Bathroom plumbing')
  await expect(page.locator('[data-testid="req-task"][aria-selected="true"]')).toHaveCount(1)
})

test('coverage (TO #100)', async ({ app, page }) => {
  await app.open({ view: 'requirements' })
  // A requirement with no implementing task is flagged.
  const flagged = page.locator('[data-testid="req-record"][data-uncovered="true"]')
  await expect(flagged).toHaveCount(1)
  await expect(flagged).toHaveAttribute('data-id', 'L1-HEAT-001')
  await expect(page.getByTestId('req-flag')).toHaveCount(1)
  await expect(page.getByTestId('req-flag')).toHaveText('⚠ no task')
  await expect(page.getByTestId('req-summary')).toContainText('1 without task')

  // 'Only items without coverage' shows exactly such items (their parents only as context).
  const filter = page.getByTestId('req-filter')
  await expect(filter).not.toBeChecked()
  await filter.check()
  await expect(page.locator('[data-testid="req-record"][data-uncovered="true"]')).toHaveCount(1)
  const shown = await page.getByTestId('req-record').evaluateAll((els) =>
    els.map((e) => [e.getAttribute('data-id'), e.getAttribute('data-uncovered') === 'true', e.classList.contains('context')] as const),
  )
  expect(shown).toEqual([
    ['L0-REN-002', false, true],
    ['L1-HEAT-001', true, false],
  ])
  await expect(page.getByTestId('req-task')).toHaveCount(0)
  await expect(page).toHaveScreenshot('requirements-uncovered.png', { mask: app.volatile })
  await filter.uncheck()
  expect(await page.getByTestId('req-record').count()).toBe(9)

  // 'Permit approval wait' serves no requirement: it is in the informational list, not a warning.
  const without = page.getByTestId('req-without')
  await expect(without).toContainText('Permit approval wait')
  await expect(without).not.toContainText('⚠')
  await expect(page.getByTestId('req-flag')).toHaveCount(1) // still only the one requirement
  await app.showView('wbs-only')
  await expect(app.cell('T-PERMIT-WAIT', 'status')).toHaveText('')
  await expect(app.row('T-PERMIT-WAIT')).not.toContainText('⚠')
})
