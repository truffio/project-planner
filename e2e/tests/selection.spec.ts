import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

/** The row is selected in the WBS and its selection band is drawn in the Gantt. */
async function expectSelectedEverywhere(app: App, id: string): Promise<void> {
  await expect(app.selectedRows).toHaveCount(1)
  await expect(app.row(id)).toHaveAttribute('aria-selected', 'true')
  await expect.poll(async () => (await app.ganttState()).selectedId).toBe(id)
  await expect.poll(async () => (await app.items()).filter((i) => i.kind === 'selection').map((i) => i.id)).toEqual([id])
}

test('selecting a task selects it everywhere (TO #93)', async ({ app, page, startMore }) => {
  await app.open({ view: 'wbs-gantt' })

  // WBS -> Gantt (B07).
  await app.row('T-PLASTER').click()
  await expectSelectedEverywhere(app, 'T-PLASTER')
  // Gantt -> WBS: click on a bar.
  const demo = (await app.items()).find((i) => i.kind === 'bar' && i.id === 'T-DEMO')!
  await page.mouse.click(demo.x + demo.w / 2, demo.y + demo.h / 2)
  await expectSelectedEverywhere(app, 'T-DEMO')
  // The selection is the same in the other layouts.
  await app.showView('gantt-only')
  expect((await app.ganttState()).selectedId).toBe('T-DEMO')
  await app.showView('wbs-only')
  await expect(app.row('T-DEMO')).toHaveAttribute('aria-selected', 'true')
  await app.showView('wbs-gantt')

  // Loading per person: the overload detail of a person lists tasks; choosing one selects it.
  const over = await startMore('calc/A03')
  await over.app.open({ view: 'loading-person' })
  await page.getByTestId('overload-task-T-SHORT').click()
  await expect(page.getByTestId('overload-task-T-SHORT')).toHaveAttribute('aria-pressed', 'true')
  await over.app.showView('wbs-gantt')
  await expectSelectedEverywhere(over.app, 'T-SHORT')
  await over.app.showView('loading-person')
  await expect(page.getByTestId('overload-task-T-SHORT')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('overload-task-T-LONG').click()
  await over.app.showView('wbs-gantt')
  await expectSelectedEverywhere(over.app, 'T-LONG')
})
