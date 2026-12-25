// Proposed values in the viewer (#251, #261): TO #295-#298, #315-#317. The assistant's part goes through
// the planner's tools (helpers/mcp.ts). Procedures: docs/test-procedures-assistant.md (M18, #340).
import type { Locator, Page } from '@playwright/test'
import { expect, test, type App, type ViewId } from '../helpers/fixtures'
import { Assistant } from '../helpers/mcp'

test.use({ fixture: 'assistant' })

/** The values proposed in the fixture (its README), per view: the item and the text shown. */
const WBS = ['T-DEMO', 'T-REWIRE', 'T-PLASTER']

interface Shown {
  origin: string
  italic: boolean
  text: string
}

/** Every value with an origin on the page: its origin, and whether it is drawn in italics. */
async function values(scope: Page | Locator): Promise<Shown[]> {
  return scope.locator('[data-origin]').evaluateAll((els) =>
    els.map((e) => ({
      origin: e.getAttribute('data-origin')!,
      italic: getComputedStyle(e).fontStyle === 'italic',
      text: e.textContent!.trim(),
    })),
  )
}

/** Proposed values are in italics and no other value is; gives the proposed texts. */
async function onlyProposedInItalics(scope: Page | Locator): Promise<string[]> {
  const shown = await values(scope)
  expect(shown.filter((v) => v.italic !== (v.origin === 'proposed'))).toEqual([])
  expect(new Set(shown.map((v) => v.origin)).size).toBeGreaterThan(1) // there is something to tell apart
  return shown.filter((v) => v.origin === 'proposed').map((v) => v.text)
}

const estimate = (app: App, id: string): Locator => app.row(id).locator('[data-origin]').first()
const statement = (page: Page, id: string): Locator =>
  page.locator(`[data-testid="register-row"][data-id="${id}"]`).getByTestId('register-statement')
const person = (page: Page, id: string): Locator => page.locator(`[data-testid="resources-row"][data-id="${id}"]`)

test('proposed values are in italics in every view, and no others (TO #295)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  await onlyProposedInItalics(page)
  for (const id of WBS) await expect(estimate(app, id), id).toHaveAttribute('data-origin', 'proposed')
  await expect(estimate(app, 'T-PAINT')).toHaveAttribute('data-origin', 'owner')
  await expect(estimate(app, 'T-SURVEY')).toHaveAttribute('data-origin', 'source')
  await expect(estimate(app, 'T-PLUMB')).toHaveAttribute('data-origin', 'confirmed')

  await app.row('T-REWIRE').dblclick()
  expect(await onlyProposedInItalics(page.getByTestId('details-panel'))).toEqual(['12 d effort'])
  await page.getByTestId('details-close').click()

  await app.showView('requirements')
  await expect(statement(page, 'REQ-008')).toBeVisible()
  expect(await onlyProposedInItalics(page)).toEqual(['The rooms shall be pleasant to live in.', 'The load-bearing walls need no reinforcement.'])

  await app.showView('resources')
  await expect(person(page, 'P-CARA')).toBeVisible()
  expect(await onlyProposedInItalics(page)).toContain('$45.00')
  await expect(person(page, 'P-CARA').getByTestId('resources-rate-value')).toHaveAttribute('data-origin', 'proposed')

  await app.showView('sprint-board')
  await expect(page.getByTestId('backlog-item-F-SHELVES')).toBeVisible()
  // F-SHELVES, in the backlog and in the sprint it is forecast for.
  expect(await onlyProposedInItalics(page)).toEqual(['2 pd', '2 pd'])
  await expect(page.getByTestId('backlog-item-F-SHELVES').getByTestId('estimate-days')).toHaveCSS('font-style', 'italic')
})

// BUG #387: the sprint board draws every forecast card in italics, estimate included, so
// the owner's own estimate of an item not yet placed looks proposed.
test.fail("the owner's estimate of a forecast item is not in italics (TO #295, BUG #387)", async ({ app, page, plan }) => {
  await app.open({ view: 'sprint-board' })
  const days = page.getByTestId('backlog-item-F-DOORS').getByTestId('estimate-days')
  await new Assistant(plan.dir).change('change_sprints', { op: 'unplace_item', item: 'F-DOORS' })
  await expect(days).toHaveAttribute('data-origin', 'owner')
  expect(await days.evaluate((e) => getComputedStyle(e).fontStyle)).toBe('normal')
})

test('proposed values stand out in greyscale too (TO #296)', async ({ app, page }) => {
  // The pictures are for the owner's eye (M19); the check without colour is the font style.
  const views: ViewId[] = ['wbs-gantt', 'requirements', 'resources', 'sprint-board']
  await app.open({ view: 'wbs-gantt' })
  await page.addStyleTag({ content: 'html { filter: grayscale(1) }' })
  for (const view of views) {
    if (view !== 'wbs-gantt') await app.showView(view)
    await expect(page.locator('[data-origin="proposed"]').first()).toBeVisible()
    await onlyProposedInItalics(page)
    await expect(page).toHaveScreenshot(`grey-${view}.png`, { mask: app.volatile })
  }
})

test('confirmed values lose their italics at once, in every open view (TO #297)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await app.open({ view: 'wbs-gantt' })
  // A second window on the register: both follow, without a reload.
  const other = await page.context().newPage()
  await other.goto(`${plan.url}/?view=requirements`)
  await expect(statement(other, 'REQ-008')).toHaveCSS('font-style', 'italic')
  await expect(estimate(app, 'T-DEMO')).toHaveCSS('font-style', 'italic')
  await page.evaluate(() => ((window as any).sameLoad = true))

  await assistant.change('confirm_values', { item: 'T-DEMO', field: 'duration' }, { item: 'REQ-008', field: 'item' })
  await expect(estimate(app, 'T-DEMO')).toHaveCSS('font-style', 'normal', { timeout: 5000 })
  await expect(estimate(app, 'T-DEMO')).toHaveAttribute('data-origin', 'confirmed')
  await expect(statement(other, 'REQ-008')).toHaveCSS('font-style', 'normal', { timeout: 5000 })
  await expect(estimate(app, 'T-REWIRE')).toHaveCSS('font-style', 'italic') // not confirmed
  await expect(statement(other, 'ASM-001')).toHaveCSS('font-style', 'italic')
  expect(await page.evaluate(() => (window as any).sameLoad)).toBe(true)
})

test('the details of a task say where each value came from (TO #298)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  await app.row('T-REWIRE').dblclick()
  const input = (id: string): Locator => page.getByTestId(`details-input-${id}`)
  await expect(input('sizing')).toContainText('proposed by the assistant')
  await expect(input('sizing')).toContainText('about 1.5 days per room, 8 rooms')
  await expect(input('depends')).toContainText('from the brief: brief.md §5')
  await expect(input('depends')).toContainText('the rewiring starts once the strip-out is done')
  await expect(input('people')).toContainText('confirmed by owner')
  await app.row('T-PAINT').dblclick()
  await expect(page.getByTestId('details-panel')).toHaveAttribute('data-row', 'T-PAINT')
  await expect(input('sizing')).toContainText('yours')
})

// BUG #227: the register's details panel shows a text box for the source, not who proposed the text and why.
test.fail('the details of a proposed assumption say so (TO #298, BUG #227)', async ({ app, page }) => {
  await app.open({ view: 'requirements' })
  await page.locator('[data-testid="register-row"][data-id="ASM-001"]').click({ button: 'right', position: { x: 60, y: 12 } })
  await page.getByTestId('register-menu-details').click()
  await expect(page.getByTestId('details-panel')).toHaveAttribute('data-row', 'ASM-001')
  await expect(page.getByTestId('details-panel')).toContainText('the brief mentions no structural work', { timeout: 2000 })
})

test('the "n proposed" chip counts and lists the proposed values (TO #315)', async ({ app, page, plan, startMore }) => {
  await app.open({ view: 'wbs-gantt' })
  const proposed = (await plan.snapshot()).proposed
  expect(proposed).toHaveLength(7)
  await expect(page.getByTestId('proposed-chip')).toHaveText('7 proposed')
  await page.getByTestId('proposed-chip').click()
  const lines = page.getByTestId('proposed-line')
  await expect(lines).toHaveCount(7)
  expect(await lines.evaluateAll((els) => els.map((e) => e.getAttribute('data-item')))).toEqual(proposed.map((p: any) => p.item))
  // Item, field and value.
  await expect(lines.filter({ hasText: 'Strip-out and demolition' })).toHaveText(/2\.1.*duration.*3d/)
  await expect(lines.filter({ hasText: 'Cara' })).toHaveText(/P-CARA.*rate.*45/)
  await expect(lines.filter({ hasText: 'Build the shelves' })).toHaveText(/F-SHELVES.*estimate.*2pd/)
  await expect(page.getByTestId('proposed-list-hint')).toContainText('tell the assistant')

  const none = await startMore('calc/A01')
  expect((await none.plan.snapshot()).proposed).toEqual([])
  await none.app.open({ view: 'wbs-gantt' })
  await expect(none.app.wbsRows.first()).toBeVisible()
  await expect(page.getByTestId('proposed-chip')).toHaveCount(0)
})

test('clicking a proposed value selects it and opens its details (TO #316)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })
  await page.getByTestId('proposed-chip').click()
  await page.getByTestId('proposed-line').filter({ hasText: 'Plastering' }).click()
  const panel = page.getByTestId('details-panel')
  await expect(panel).toHaveAttribute('data-row', 'T-PLASTER')
  await expect(panel).toContainText('half a day per room with two plasterers')
  await expect(app.row('T-PLASTER')).toHaveAttribute('aria-selected', 'true')
  await expect(app.selectedRows).toHaveCount(1)
  expect((await app.ganttState()).selectedId).toBe('T-PLASTER')
  await app.showView('wbs-only') // still selected in another view
  await expect(app.row('T-PLASTER')).toHaveAttribute('aria-selected', 'true')
})

test('the list follows confirmations and corrections (TO #317)', async ({ app, page, plan }) => {
  const assistant = new Assistant(plan.dir)
  await app.open({ view: 'resources' })
  const chip = page.getByTestId('proposed-chip')
  const lines = page.getByTestId('proposed-line')
  await chip.click()
  await expect(lines).toHaveCount(7)

  await assistant.change('confirm_values', { item: 'T-DEMO', field: 'duration' }, { item: 'T-REWIRE', field: 'effort' }, { item: 'T-PLASTER', field: 'duration' })
  await expect(chip).toHaveText('4 proposed')
  await expect(lines).toHaveCount(4) // the open list follows by itself
  for (const id of WBS) await expect(page.locator(`[data-testid="proposed-line"][data-item="${id}"]`)).toHaveCount(0)

  // The owner corrects Cara's rate in the viewer: it is no longer the assistant's proposal.
  await person(page, 'P-CARA').getByTestId('resources-rate').click()
  const editor = person(page, 'P-CARA').getByTestId('resources-editor')
  await editor.fill('48')
  await editor.press('Enter')
  await expect(chip).toHaveText('3 proposed')
  await expect(person(page, 'P-CARA').getByTestId('resources-rate')).toHaveCSS('font-style', 'normal')
  await chip.click()
  await expect(lines).toHaveCount(3)
  await expect(lines.filter({ hasText: 'Cara' })).toHaveCount(0)
})
