import { expect, test } from '../helpers/fixtures'
import { sleep, watchEvents } from '../helpers/planner'

test.use({ fixture: 'renovation' })

test('save updates results (TO #75)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  await page.evaluate(() => {
    ;(window as any).__e2eNoReload = true
  })
  const events = await watchEvents(plan.url)
  try {
    await events.waitFor('ready') // the status the service sends on connect: not the answer to our save
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.00')
    await expect(app.cell('G-WORKS', 'finish')).toHaveText('Wed 21 Apr')

    // Change one task's duration in the file and save: dates and finish follow without any click.
    const saved = performance.now()
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 5d')
    const ready = await events.waitFor('ready', saved)
    const readyAfter = ready.t - saved
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('5.00')
    const onScreen = performance.now() - saved
    console.log(`TO #75 renovation: save -> ready push ${Math.round(readyAfter)} ms, save -> new dates on screen ${Math.round(onScreen)} ms`)
    await expect(app.cell('T-DEMO', 'finish')).toHaveText('Thu 1 Apr')
    await expect(app.cell('T-REWIRE', 'start')).toHaveText('Fri 2 Apr')
    await expect(app.cell('G-WORKS', 'finish')).toHaveText('Fri 23 Apr')
    await expect(app.cell('M-HANDOVER', 'finish')).toHaveText('Fri 30 Apr')
    expect(await page.evaluate(() => (window as any).__e2eNoReload === true)).toBe(true)
    // The project finish (completion date) moved too.
    await page.getByTestId('project-name').click()
    await expect(page.getByTestId('info-finish')).toContainText('Fri 30 Apr 2027')
    await page.keyboard.press('Escape')
    // The Gantt bar moved with it.
    const snap = await plan.snapshot()
    expect(snap.totals.finish).toBe('2027-04-30T16:00')

    // Results include start and finish of each task and milestone, group dates, and the working span and the
    // calendar span, labelled distinctly (details of a group).
    for (const id of ['T-DEMO', 'M-PERMIT', 'G-WORKS']) {
      await expect(app.cell(id, 'start')).not.toHaveText('—')
      await expect(app.cell(id, 'finish')).not.toHaveText('—')
    }
    await app.row('G-WORKS').dblclick()
    await expect(page.getByTestId('details-result-duration')).toContainText('working days')
    await expect(page.getByTestId('details-result-duration')).toContainText('calendar days')
    expect(snap.totals.working_span_days).toBeDefined()
    expect(snap.totals.calendar_span_days).toBeDefined()
    expect(snap.totals.working_span_days).not.toBe(snap.totals.calendar_span_days)
  } finally {
    events.stop()
  }
})

test.describe('slow recalculation', () => {
  test.use({ buildDelayMs: 2000 })

  test('recalculating is shown (TO #76)', async ({ app, page, plan, startMore }) => {
    await app.open({ view: 'wbs-gantt' })
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.00')
    const marks = JSON.stringify((await app.allItems()).filter((i) => i.kind === 'bar').map((i) => [i.id, Math.round(i.x), Math.round(i.w)]))

    // Save a change: immediately the status reads 'Recalculating…' and the previous results stay visible.
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 5d')
    await expect(app.chip).toHaveAttribute('data-state', 'recalculating')
    await expect(app.chip).toHaveText('↻ Recalculating…')
    await expect(page.getByTestId('recalculating-bar')).toBeVisible()
    await expect(page.getByTestId('gantt-pending')).toBeVisible()
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.00') // previous results meanwhile
    await expect(app.row('T-REWIRE')).toBeVisible()
    expect(JSON.stringify((await app.allItems()).filter((i) => i.kind === 'bar').map((i) => [i.id, Math.round(i.x), Math.round(i.w)]))).toBe(marks)
    // still usable meanwhile
    await app.row('T-PLUMB').click()
    await expect(app.row('T-PLUMB')).toHaveAttribute('aria-selected', 'true')
    await expect(page).toHaveScreenshot('recalculating.png', { mask: app.volatile })
    // ... until the new results are shown.
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('5.00')
    await expect(app.chip).toHaveAttribute('data-state', 'ready')
    await expect(page.getByTestId('recalculating-bar')).toHaveCount(0)
    await expect(app.row('T-PLUMB')).toHaveAttribute('aria-selected', 'true') // selection kept

    // A plan with unscheduled required tasks shows no completion date claimed as valid.
    const a13 = await startMore('calc/A13')
    await a13.app.open({ view: 'wbs-gantt' })
    await expect(a13.app.chip).toHaveAttribute('data-state', 'ready') // gaps are no complaint (#349)
    const snap = await a13.plan.snapshot()
    expect(snap.totals.finish_complete).toBe(false)
    await page.getByTestId('project-name').click()
    const finish = page.getByTestId('project-info-results')
    await expect(finish).toContainText('incomplete')
    await expect(finish.locator('.incomplete, [data-incomplete="true"]').first()).toBeVisible()
  })
})

test.describe('edits and branch switches', () => {
  test.use({ buildDelayMs: 1200 })

  test('edits and branch switches (TO #94)', async ({ app, page, plan }) => {
    plan.git('checkout', '-q', '-b', 'other')
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 4d')
    plan.edit('wbs/30-finishing.yaml', /name: Final cleaning/, 'name: Final cleaning (other branch)')
    plan.git('commit', '-qam', 'other branch')
    plan.git('checkout', '-q', 'main')

    await page.setViewportSize({ width: 1440, height: 420 })
    await app.open({ view: 'wbs-gantt' })
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: main')
    await page.evaluate(() => {
      ;(window as any).__e2eNoReload = true
    })
    // Selection, scroll and zoom to keep.
    await page.getByTestId('zoom-in').click()
    await app.row('T-REWIRE').click()
    // wait until the selection has settled everywhere (the Gantt may move to the selected bar) before scrolling ourselves
    await expect.poll(async () => (await app.ganttState()).selectedId).toBe('T-REWIRE')
    await expect.poll(async () => (await app.items()).filter((i) => i.kind === 'selection').length).toBe(1)
    await page.getByTestId('main-scroller').evaluate((el) => {
      el.scrollTop = 90
    })
    await page.getByTestId('gantt-hscroll').evaluate((el) => {
      el.scrollLeft = 250
    })
    await expect.poll(async () => (await app.ganttState()).scrollTop).toBe(90)
    await expect.poll(async () => (await app.ganttState()).scrollLeft).toBe(250)
    const before = await app.ganttState()
    const keep = async (): Promise<void> => {
      const st = await app.ganttState()
      expect(st.selectedId).toBe('T-REWIRE')
      expect(st.scrollTop).toBe(before.scrollTop)
      expect(st.scrollLeft).toBe(before.scrollLeft)
      expect(st.pxPerDay).toBe(before.pxPerDay)
    }

    // Edit a file: the views update without a page reload, with a pending indication meanwhile (B03).
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 3.5d')
    await expect(app.chip).toHaveAttribute('data-state', 'recalculating')
    await expect(page.getByTestId('recalculating-bar')).toBeVisible()
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.50')
    await expect(app.chip).toHaveAttribute('data-state', 'ready')
    expect(await page.evaluate(() => (window as any).__e2eNoReload === true)).toBe(true)
    await keep()

    // Checking out another branch shows its name and its plan, with a brief notice of the switch (B04).
    plan.git('checkout', '-q', '-f', 'main') // drop the working-tree edit
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.00')
    plan.git('checkout', '-q', 'other')
    await expect(app.chip).toHaveAttribute('data-state', 'recalculating')
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: other')
    const toast = page.getByTestId('toast')
    await expect(toast).toBeVisible()
    await expect(toast).toContainText('other')
    await expect(toast).toContainText('main')
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('4.00')
    await expect(app.cell('T-CLEAN', 'name')).toHaveText('Final cleaning (other branch)')
    await expect(app.chip).toHaveAttribute('data-state', 'ready')
    expect(await page.evaluate(() => (window as any).__e2eNoReload === true)).toBe(true)
    await keep()
    // The notice is brief: it goes away by itself.
    await expect(toast).toHaveCount(0, { timeout: 15_000 })
    await page.getByTestId('project-name').click()
    await expect(page.getByTestId('info-branch')).toContainText('other')
    await page.keyboard.press('Escape')

    // And back.
    plan.git('checkout', '-q', 'main')
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: main')
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.00')
    await keep()
  })
})

test('half-written file (TO #95)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  const events = await watchEvents(plan.url)
  try {
    const good = plan.read('wbs/20-works.yaml')
    await expect(app.wbsRows).toHaveCount(15)

    // A half-written file (truncated YAML): every other part of the plan stays visible, the problem is listed.
    plan.write('wbs/20-works.yaml', good.slice(0, 260).replace(/\r?\n[^\r\n]*$/, '') + '\n  - id: T-REWIRE\n    name: [Electrical rew')
    await expect(app.chip).toHaveAttribute('data-state', /not-shown|incomplete|error/)
    await expect(app.row('T-SURVEY')).toBeVisible()
    await expect(app.row('T-PAINT')).toBeVisible()
    await expect(app.row('M-HANDOVER')).toBeVisible()
    await expect(app.cell('T-SURVEY', 'finish')).toHaveText('Tue 2 Mar')
    await expect(page.getByTestId('body-state')).toHaveCount(0)
    await expect(page.getByTestId('empty-folder')).toHaveCount(0)
    await expect(app.cell('T-SURVEY', 'name')).toBeVisible()
    // the problem is listed, naming the file
    await app.chip.click().catch(() => undefined)
    await expect(page.getByTestId('not-shown-list')).toBeVisible()
    await expect(page.getByTestId('not-shown-list')).toContainText('20-works.yaml')
    // (screenshot of the body with the list closed: the list's width depends on the temporary folder's name)
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('not-shown')).toHaveCount(0)
    await expect(app.body).toHaveScreenshot('half-written.png')

    // Saving the corrected file restores the full plan without any action.
    plan.write('wbs/20-works.yaml', good)
    await expect(app.chip).toHaveAttribute('data-state', 'ready')
    await expect(app.wbsRows).toHaveCount(15)
    await expect(app.cell('T-REWIRE', 'finish')).toHaveText('Thu 15 Apr')
    await expect(page.getByTestId('not-shown-list')).toHaveCount(0)

    // Ten files written within one second are folded into very few recalculations.
    await sleep(1000) // quiet
    const before = events.events.filter((e) => e.name === 'ready').length
    for (let i = 0; i < 10; i++) {
      plan.write(`notes/note-${i}.yaml`, `# scratch ${i}\n`)
      plan.touch('plan.yaml')
      await sleep(40)
    }
    await events.waitFor('ready', performance.now() - 100_000)
    await expect(app.chip).toHaveAttribute('data-state', 'ready')
    await sleep(1500)
    const builds = events.events.filter((e) => e.name === 'ready').length - before
    console.log(`TO #95: 10 writes (20 file events) within ~1 s -> ${builds} recalculation(s)`)
    expect(builds).toBeGreaterThanOrEqual(1)
    expect(builds).toBeLessThanOrEqual(3)
    expect(plan.snapshot).toBeDefined()
    await expect(app.wbsRows).toHaveCount(15)
  } finally {
    events.stop()
  }
})
