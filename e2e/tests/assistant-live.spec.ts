// The assistant and the open viewer at the same time (#242, #252, #258, #263): TO #265, #266, #301, #314,
// #321. Procedures: docs/test-procedures-assistant.md (M18, #340).
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, test } from '../helpers/fixtures'
import { Assistant, OWNER, addTask, size } from '../helpers/mcp'
import { copyDir, fixturesDir, pythonExe } from '../helpers/planner'
import { Register } from '../helpers/register'

test.use({ fixture: 'assistant' })

test('a change by the assistant appears by itself (TO #265)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await app.open({ view: 'wbs-gantt' })
  await expect(app.row('T-DEMO')).toBeVisible()
  await page.evaluate(() => ((window as any).sameLoad = true))
  const finish = (await plan.snapshot()).totals.finish

  const [created] = (await assistant.change('change_wbs', addTask('Skip hire', 'G-WORKS'))).created!
  await expect(app.row(created.id)).toContainText('Skip hire', { timeout: 5000 })
  await assistant.change('set_sizing', size('T-PLASTER', { duration: '6d' }))
  await expect(app.row('T-PLASTER')).toContainText('6 d', { timeout: 5000 })
  // Recalculated: the end moved, on the page as in the snapshot.
  await expect.poll(async () => (await plan.snapshot()).totals.finish).not.toBe(finish)
  await expect(app.row('T-PLASTER')).toContainText('28 Apr')
  expect(await page.evaluate(() => (window as any).sameLoad)).toBe(true)
})

test('on 10,000 tasks it appears within 5 seconds (TO #265) @perf', async ({ startMore }) => {
  test.setTimeout(180_000)
  const folder = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'pp-e2e-large-')), 'plan')
  try {
    const made = spawnSync(pythonExe(), [path.join(fixturesDir, 'assistant', 'make_large.py'), folder], { encoding: 'utf8' })
    expect(made.status, made.stderr).toBe(0)
    const { app, plan } = await startMore(folder)
    await app.open({ view: 'wbs-gantt' })
    await expect(app.row('T-SURVEY')).toBeVisible()
    const [created] = (await new Assistant(plan.dir).change('change_wbs', addTask('Skip hire', 'G-PREP'))).created!
    await expect(app.row(created.id)).toBeVisible({ timeout: 5000 })
  } finally {
    fs.rmSync(path.dirname(folder), { recursive: true, force: true })
  }
})

test('the owner keeps editing while the assistant works (TO #266)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  const reg = new Register(app)
  await reg.open()

  // The assistant adds tasks without a pause until the owner has finished.
  let editing = true
  const names: string[] = []
  const work = (async () => {
    while (editing) {
      const name = `Extra ${names.length}`
      await assistant.change('change_wbs', addTask(name, 'G-WORKS'))
      names.push(name)
    }
  })()
  try {
    await expect.poll(() => names.length).toBeGreaterThan(0)
    const title = page.getByTestId('register-title').filter({ hasText: 'From the brief' })
    await title.dblclick()
    await page.keyboard.press('Control+A')
    await page.keyboard.type('From our brief')
    await page.keyboard.press('Enter')
    await expect.poll(() => plan.read('register.yaml')).toContain('title: From our brief')
    // The procedure's second edit is the hours per day; see the next test for why it is a rate here.
    await app.showView('resources')
    const eva = page.locator('[data-testid="resources-row"][data-id="P-EVA"]')
    await eva.getByTestId('resources-rate').click()
    await eva.getByTestId('resources-editor').fill('41')
    await eva.getByTestId('resources-editor').press('Enter')
    await expect.poll(() => plan.read('plan.yaml')).toContain('hourly_rate: 41')
  } finally {
    editing = false
    await work
  }
  expect(names.length).toBeGreaterThan(2)
  for (const name of names) expect(plan.read('wbs/20-works.yaml')).toContain(`name: ${name}`)
  expect(plan.read('register.yaml')).toContain('title: From our brief')
  expect(plan.read('plan.yaml')).toContain('hourly_rate: 41')
  await expect(page.locator('[data-testid$="-conflict"]')).toHaveCount(0)
})

test('what the owner is typing in the calendar survives a change by the assistant (TO #266, #386)', async ({ app, page, plan }) => {
  await app.open({ view: 'calendar' })
  const hours = page.locator('#cal-hours_per_day')
  await hours.fill('7')
  await new Assistant(plan.dir).change('change_wbs', addTask('Skip hire', 'G-WORKS'))
  await expect.poll(async () => (await plan.snapshot()).rows.some((r: any) => r.name === 'Skip hire')).toBe(true)
  await expect(app.statusbar).toContainText('added, by you (chat)')
  await expect(app.chip).toHaveAttribute('data-state', 'ready')
  await page.waitForTimeout(500) // the page has drawn the new snapshot
  expect(await hours.inputValue()).toBe('7')
})

test('renaming a title goes on while the assistant adds rows above it (TO #266, #392)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await new Register(app).open()
  const titles = page.getByTestId('register-title')
  await titles.filter({ hasText: 'From the request for tender' }).dblclick()
  const input = page.getByTestId('register-row-input')
  await input.fill('From the')
  for (const text of ['First note', 'Second note']) {
    await assistant.change('arrange_register', { op: 'add_row', kind: 'note', text, indent: 1, place_after: { id: 'REQ-005' } })
    await expect(page.getByTestId('register-note').filter({ hasText: text })).toBeVisible()
  }
  await expect(input).toBeFocused()
  await page.keyboard.type(' RFP')
  await expect(input).toHaveValue('From the RFP')
  expect(plan.read('register.yaml')).toContain('title: From the request for tender')
  await page.keyboard.press('Enter')
  await expect(titles.filter({ hasText: 'From the RFP' })).toHaveCount(1)
  await expect.poll(() => plan.read('register.yaml')).toContain('title: From the RFP')
  // The other title and the notes are as they were.
  expect(plan.read('register.yaml')).toContain('title: From the brief')
  for (const text of ['First note', 'Second note']) expect(plan.read('register.yaml')).toContain(text)
  await expect(page.locator('[data-testid$="-conflict"]')).toHaveCount(0)
})

// The viewer has no field for a task's duration: a person's rate is a value both can change.
const setRate = (id: string, value: string, more = {}) => ({ op: 'set_person', id, field: 'hourly_rate', value, origin: OWNER, ...more })

test('an owner saving over a change by the assistant gets a conflict, and keeps what they typed (TO #301, #389)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await app.open({ view: 'resources' })
  const person = (id: string) => page.locator(`[data-testid="resources-row"][data-id="${id}"]`)
  await person('P-BEN').getByTestId('resources-rate').click()
  const editor = person('P-BEN').getByTestId('resources-editor')
  await editor.fill('58')
  // Eva's rate changes in the same call: once it shows, the page has Ben's new rate too.
  await assistant.change('change_people', setRate('P-BEN', '52'), setRate('P-EVA', '43'))
  await expect(person('P-EVA').getByTestId('resources-rate')).toContainText('43')
  await expect(editor).toHaveValue('58')
  await editor.press('Enter')

  await expect(page.getByTestId('plan-conflict')).toContainText('was changed by the assistant while you were editing it', { timeout: 3000 })
  await expect(page.getByTestId('plan-conflict-yours')).toHaveText('58')
  await expect(person('P-BEN').getByTestId('resources-rate')).toContainText('52')
  expect(plan.read('plan.yaml')).toContain('hourly_rate: 52')
  await page.getByTestId('plan-conflict-copy').click()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('58')
})

test('the same for a setting of the calendar (TO #301, #386)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await app.open({ view: 'calendar' })
  const hours = page.locator('#cal-hours_per_day')
  await hours.fill('7')
  await assistant.change('change_calendar', { op: 'set_calendar', key: 'hours_per_day', value: '6' })
  await expect.poll(async () => (await plan.snapshot()).project.settings.hours_per_day.value).toBe('6')
  await expect(app.chip).toHaveAttribute('data-state', 'ready')
  await expect(hours).toHaveValue('7')
  await hours.press('Enter')
  await expect(page.getByTestId('plan-conflict-yours')).toContainText('7')
  await expect(hours).toHaveValue('6')
  expect(plan.read('plan.yaml')).toContain('hours_per_day: 6')
})

test('the assistant changing what the owner just changed is refused (TO #301)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await app.open({ view: 'resources' })
  const ben = page.locator('[data-testid="resources-row"][data-id="P-BEN"]')
  const read = (await assistant.call('get_item', { id: 'P-BEN' })).item as { fingerprint: string }
  await ben.getByTestId('resources-rate').click()
  await ben.getByTestId('resources-editor').fill('60')
  await ben.getByTestId('resources-editor').press('Enter')
  await expect(ben.getByTestId('resources-rate')).toContainText('60')
  await expect.poll(async () => (await assistant.call('get_item', { id: 'P-BEN' })).item).not.toMatchObject({ fingerprint: read.fingerprint })
  const late = await assistant.call('change_people', { changes: [setRate('P-BEN', '54', { fingerprint: read.fingerprint })] })
  expect(late.ok).toBe(false)
  expect((late.conflict as { reason: string }).reason).toContain('changed')
  await expect(ben.getByTestId('resources-rate')).toContainText('60')
})

test('when the assistant opens another plan, every window follows (TO #314)', async ({ app, page, plan }) => {
  const second = `${plan.dir}-second`
  copyDir(path.join(fixturesDir, 'register'), second)
  const assistant = new Assistant(plan.dir)
  try {
    await app.open({ view: 'wbs-gantt' })
    const other = await page.context().newPage()
    await other.goto(plan.url)
    const windows = [page, other]
    for (const w of windows) await expect(w.getByTestId('project-name')).toContainText('House renovation')
    const opened = await assistant.call('plans', { action: 'open', folder: second })
    expect(opened.ok).toBe(true)
    for (const w of windows) {
      await expect(w.getByTestId('project-name')).toContainText(opened.name as string)
      await expect(w.getByTestId('project-name')).not.toContainText('House renovation')
      await expect(w.getByTestId('toast')).toContainText(`The assistant opened the plan ${opened.name}`)
    }
  } finally {
    await assistant.call('plans', { action: 'open', folder: plan.dir }).catch(() => undefined)
    fs.rmSync(second, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
  }
})

test('the header mentions Git only for a plan that is in Git (TO #321)', async ({ app, page, plan, startMore }) => {
  const parts = ['project-name', 'folder', 'status-chip']
  const places = async () => Promise.all(parts.map(async (id) => {
    const box = (await page.getByTestId(id).boundingBox())!
    return id === 'status-chip' ? [id, Math.round(box.x + box.width), Math.round(box.y)] : [id, Math.round(box.x), Math.round(box.y)]
  }))
  await app.open({ view: 'wbs-gantt' })
  expect((await plan.snapshot()).project.in_git).toBe(true)
  await expect(page.getByTestId('branch-chip')).toHaveText('Branch: main')
  await expect(page.locator('header').first()).toHaveScreenshot('header-git.png', { mask: app.volatile })
  const inGit = await places()

  const plain = await startMore('assistant', { git: false })
  expect((await plain.plan.snapshot()).project.in_git).toBe(false)
  await plain.app.open({ view: 'wbs-gantt' })
  await expect(page.getByTestId('project-name')).toContainText('House renovation')
  await expect(page.getByTestId('branch-chip')).toHaveCount(0)
  expect(await page.locator('body').innerText()).not.toMatch(/\b(git|branch|commit)\b/i)
  expect(await places()).toEqual(inGit)
  await expect(page.locator('header').first()).toHaveScreenshot('header-plain.png', { mask: plain.app.volatile })
})
