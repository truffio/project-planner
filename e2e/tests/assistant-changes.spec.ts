// What the assistant just changed (#262), and the Work with AI page (#253): TO #304, #318-#320.
// Procedures: docs/test-procedures-assistant.md (M18, #340).
import fs from 'node:fs'
import path from 'node:path'
import { expect, test } from '../helpers/fixtures'
import { Assistant, OWNER, addTask, proposed, size } from '../helpers/mcp'
import { copyDir, fixturesDir } from '../helpers/planner'

test.use({ fixture: 'assistant' })

test('rows the assistant changed are marked, for a minute or until a click (TO #318)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  const marked = page.locator('[data-change]')
  const mark = (id: string) => page.locator(`[data-row-id="${id}"], [data-id="${id}"]`).first()
  await page.clock.install()
  await app.open({ view: 'wbs-gantt' })
  await expect(app.row('T-DEMO')).toBeVisible()
  await expect(marked).toHaveCount(0)

  const work = async (hours: number): Promise<string[]> => {
    const answer = await assistant.change('change_wbs', addTask('Skip hire', 'G-WORKS'), addTask('Dust sheets', 'G-WORKS'))
    await assistant.change('set_sizing', size('T-DEMO', { duration: `${hours}h` }))
    await assistant.change('change_requirements', { op: 'set_field', id: 'REQ-005', field: 'status', value: hours === 8 ? 'Approved' : 'Draft' })
    await assistant.change('change_people', { op: 'set_person', id: 'P-EVA', field: 'hourly_rate', value: String(40 + hours), origin: OWNER })
    return answer.created!.map((c) => c.id)
  }

  const added = await work(8)
  for (const id of added) await expect(app.row(id)).toHaveAttribute('data-change', 'added')
  await expect(app.row('T-DEMO')).toHaveAttribute('data-change', 'changed')
  await expect(app.wbsRows.and(marked)).toHaveCount(3) // and no other row
  // Drawn as a bar, so not told by the attribute alone; the WBS row is also the Gantt's row.
  await expect(app.row('T-DEMO').locator('> :first-child')).toHaveCSS('box-shadow', /inset/)

  // Half a minute later they are still there; after the minute they go by themselves.
  await page.clock.runFor(30_000)
  await expect(app.wbsRows.and(marked)).toHaveCount(3)
  await page.clock.runFor(31_000)
  await expect(marked).toHaveCount(0)

  // Again, seen in the register and in Resources; a click clears them.
  await page.goto(`${plan.url}/?view=requirements`)
  await expect(mark('REQ-005')).toBeVisible()
  await work(16)
  await expect(mark('REQ-005')).toHaveAttribute('data-change', 'changed')
  await expect(marked).toHaveCount(1)
  await page.goto(`${plan.url}/?view=resources`)
  await expect(mark('P-EVA')).toBeVisible()
  await work(8)
  await expect(mark('P-EVA')).toHaveAttribute('data-change', 'changed')
  await page.getByTestId('resources-status').click()
  await expect(marked).toHaveCount(0)
})

test('each change by the assistant is summed up in a short notice (TO #319)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  const second = `${plan.dir}-second`
  copyDir(path.join(fixturesDir, 'renovation'), second)
  try {
    await page.clock.install()
    await app.open({ view: 'wbs-gantt' })
    const notice = page.getByTestId('change-notice')
    const text = page.getByTestId('change-notice-text')
    await expect(app.row('T-DEMO')).toBeVisible()

    // The assistant's own idea.
    const idea = proposed('the design needs both')
    await assistant.change('change_wbs', { ...addTask('Bathroom plan', 'G-DESIGN'), origin: idea }, { ...addTask('Socket plan', 'G-DESIGN'), origin: idea })
    await expect(text).toHaveText('2 tasks added under 1.2 Design')
    await expect(page.getByTestId('change-notice-title')).toHaveText('The assistant changed the plan')
    await expect(app.statusbar).toContainText(/Last change: 1\.2\.2, 1\.2\.3 added, by the assistant/)
    await assistant.change('set_sizing', size('T-DEMO', { duration: '2d' }, proposed('two people')))
    await expect(text).toHaveText('1 sizing changed')
    await page.clock.runFor(10_500)
    await expect(notice).toHaveCount(0)

    // What the owner asked for in the chat.
    await assistant.change('set_sizing', size('T-DEMO', { duration: '4d' }))
    await expect(page.getByTestId('change-notice-title')).toHaveText('The assistant changed the plan as you asked')
    await expect(app.statusbar).toContainText(/Last change: 2\.1 changed, by you \(chat\)/)

    // What the owner does in the viewer.
    await app.showView('resources')
    const eva = page.locator('[data-testid="resources-row"][data-id="P-EVA"]')
    await eva.getByTestId('resources-rate').click()
    await eva.getByTestId('resources-editor').fill('41')
    await eva.getByTestId('resources-editor').press('Enter')
    await expect(app.statusbar).toContainText(/Last change: P-EVA changed, by you \(viewer\)/)

    // Another plan.
    await assistant.call('plans', { action: 'open', folder: second })
    await expect(page.getByTestId('toast')).toContainText('The assistant opened the plan')
  } finally {
    // The service has this folder open: leave it to the temp-folder cleanup if Windows still holds it.
    await assistant.call('plans', { action: 'open', folder: plan.dir }).catch(() => undefined)
    fs.rmSync(second, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
  }
})

test("the owner's own edits raise no mark and no notice (TO #320)", async ({ app, page }) => {
  // The viewer has no field for a task's duration: a person's rate is an edit it does have.
  await app.open({ view: 'resources' })
  const eva = page.locator('[data-testid="resources-row"][data-id="P-EVA"]')
  // Catch a notice or a mark however briefly it shows.
  await page.evaluate(() => {
    const w = window as any
    w.seen = []
    new MutationObserver(() => {
      for (const s of ['[data-testid="change-notice"]', '[data-change]']) if (document.querySelector(s)) w.seen.push(s)
    }).observe(document.body, { subtree: true, childList: true, attributes: true })
  })
  await eva.getByTestId('resources-rate').click()
  await eva.getByTestId('resources-editor').fill('41')
  await eva.getByTestId('resources-editor').press('Enter')
  await expect(app.statusbar).toContainText(/Last change: P-EVA changed, by you \(viewer\)/)
  await expect(eva.getByTestId('resources-rate')).toContainText('41')
  expect(await page.evaluate(() => (window as any).seen)).toEqual([])
})

test('the Work with AI page describes the agreed way of working, without Git (TO #304)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  await app.menu('help', 'ai-guide')
  const guide = page.getByTestId('ai-guide')
  await expect(guide).toBeVisible()
  // The line of this computer: the word planner, or its full path when it is not on the PATH (#402).
  await expect(guide.getByTestId('ai-guide-command')).toHaveText(/^claude mcp add planner -- (planner|"[^"]+"|\/\S+)( -m project_planner)? mcp$/)
  await guide.getByTestId('ai-guide-command').evaluate((e) => e.remove()) // a path may hold any word
  const text = await guide.innerText()
  expect(text).not.toMatch(/\b(git|diff|commit|branch)\b/i)
  expect(text).toContain('Any AI assistant that can use MCP servers')
  expect(text).toMatch(/estimated itself is in italics/)
  expect(text).toContain('“keep those”')
  expect(text).toContain('the assistant asks you')
  await expect(guide.locator('em')).toHaveCSS('font-style', 'italic')
})
