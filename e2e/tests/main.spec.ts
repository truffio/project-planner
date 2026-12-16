import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

test('WBS rows (TO #89)', async ({ app, page, startMore }) => {
  // The WBS-only layout shows the full standard set of columns, incl. Effort.
  await app.open({ view: 'wbs-only' })
  const headers = await page.getByTestId('wbs-column').evaluateAll((els) => els.map((e) => e.getAttribute('data-column')))
  expect(headers).toEqual(expect.arrayContaining(['wbs', 'name', 'sizing', 'duration', 'effort', 'start', 'finish', 'status']))

  // The hierarchy and WBS numbers, in plan order.
  const ids = await app.rowIds()
  expect(ids).toEqual([
    'G-PREP', 'T-SURVEY', 'T-PERMIT-APP', 'T-PERMIT-WAIT', 'M-PERMIT',
    'G-WORKS', 'T-DEMO', 'T-REWIRE', 'T-PLUMB', 'T-PLASTER',
    'G-FINISH', 'T-PAINT', 'T-INSPECT', 'T-CLEAN', 'M-HANDOVER',
  ])
  const wbs = await app.wbsRows.evaluateAll((els) => els.map((e) => e.querySelector('[data-column="wbs"]')?.textContent?.trim()))
  expect(wbs).toEqual(['1', '1.1', '1.2', '1.3', '1.4', '2', '2.1', '2.2', '2.3', '2.4', '3', '3.1', '3.2', '3.3', '3.4'])

  // Each row: name, sizing as entered, duration, effort, start, finish (renovation README).
  const rewire = { name: 'Electrical rewiring', sizing: '12 d effort', duration: '12.00', effort: '12.00', start: 'Wed 31 Mar', finish: 'Thu 15 Apr' }
  for (const [col, text] of Object.entries(rewire)) await expect(app.cell('T-REWIRE', col)).toHaveText(text)
  const inspect = { name: 'Electrical inspection', sizing: '4 h', duration: '0.50', effort: '0.50', start: 'Tue 20 Apr', finish: 'Tue 20 Apr' }
  for (const [col, text] of Object.entries(inspect)) await expect(app.cell('T-INSPECT', col)).toHaveText(text)
  await expect(app.cell('T-PERMIT-WAIT', 'sizing')).toHaveText('15 d')
  await expect(app.cell('T-PERMIT-WAIT', 'start')).toHaveText('Fri 5 Mar')
  await expect(app.cell('T-PERMIT-WAIT', 'finish')).toHaveText('Thu 25 Mar')
  await expect(app.cell('G-WORKS', 'start')).toHaveText('Fri 26 Mar')
  await expect(app.cell('G-WORKS', 'finish')).toHaveText('Wed 21 Apr')

  // Groups expand and collapse.
  await app.row('G-WORKS').getByTestId('wbs-toggle').click()
  await expect(app.row('T-REWIRE')).toHaveCount(0)
  await expect(app.row('G-FINISH')).toBeVisible()
  await expect(app.wbsRows).toHaveCount(11)
  await app.row('G-WORKS').getByTestId('wbs-toggle').click()
  await expect(app.row('T-REWIRE')).toBeVisible()
  await expect(app.wbsRows).toHaveCount(15)
  await expect(page).toHaveScreenshot('wbs-only.png', { mask: app.volatile })

  // Overloads are flagged in the Status column; input not entered yet is not (#348).
  const gaps = await startMore('gaps')
  await gaps.app.open({ view: 'wbs-only' })
  await expect(gaps.app.cell('T-ORDER', 'status')).toHaveText('')
  await expect(gaps.app.cell('T-FIT', 'status')).toHaveText('')
  await expect(gaps.app.cell('T-MEASURE', 'status')).toHaveText('')
  const overload = await startMore('calc/A03')
  await overload.app.open({ view: 'wbs-only' })
  await expect(overload.app.cell('T-LONG', 'status')).toContainText('⚠ 130%')
  await expect(overload.app.cell('T-SHORT', 'status')).toContainText('⚠ 130%')
})

test.describe('sprints plan', () => {
  test.use({ fixture: 'sprints' })

  test('backlog not in WBS (TO #117)', async ({ app, plan, page }) => {
    const snapshot = await plan.snapshot()
    const backlog: { id: string; name: string }[] = snapshot.sprints.backlog
    expect(backlog).toHaveLength(40)

    await app.open({ view: 'wbs-only' })
    await app.menu('view', 'expand-all')
    // The WBS shows the sprint series and its tracks (and the ordinary rows), and none of the 40 items.
    const ids = await app.rowIds()
    expect(ids).toEqual([
      'G-INCEPTION', 'T-WORKSHOP', 'M-BACKLOG', 'G-DEV', 'DEV', 'A', 'B', 'G-RELEASE', 'T-INTEGRATION', 'T-ACCEPT', 'M-GOLIVE',
    ])
    await expect(app.row('DEV')).toHaveAttribute('data-kind', 'sprint_series')
    await expect(app.row('A')).toHaveAttribute('data-kind', 'track')
    await expect(app.row('B')).toHaveAttribute('data-kind', 'track')
    await expect(app.cell('A', 'name')).toContainText('Portal team')
    for (const item of backlog) expect(ids).not.toContain(item.id)
    const text = await page.getByTestId('wbs-pane').innerText()
    for (const item of backlog) expect(text, `${item.id} ${item.name}`).not.toContain(item.name)
  })
})
