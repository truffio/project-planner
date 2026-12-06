import { expect, test } from '../helpers/fixtures'

const money = (text: string): number => Number(text.replace(/[^0-9.]/g, ''))

test.describe('renovation', () => {
  test.use({ fixture: 'renovation' })

  test('double-clicking a task explains it in full (TO #98)', async ({ app, page, startMore }) => {
    await app.open({ view: 'wbs-gantt' })
    const panel = page.getByTestId('details-panel')

    // A single click only selects; a double-click opens the details; X or Esc closes them.
    await app.row('T-REWIRE').click()
    await expect(app.row('T-REWIRE')).toHaveAttribute('aria-selected', 'true')
    await expect(panel).toHaveCount(0)
    await app.row('T-REWIRE').dblclick()
    await expect(panel).toBeVisible()
    await expect(panel).toHaveAttribute('data-row', 'T-REWIRE')
    await expect(page.getByTestId('details-title')).toContainText('Electrical rewiring')
    await page.getByTestId('details-close').click()
    await expect(panel).toHaveCount(0)
    await app.row('T-REWIRE').dblclick()
    await expect(panel).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
    // double-click on a Gantt bar opens them too
    const bar = (await app.items()).find((i) => i.kind === 'bar' && i.id === 'T-REWIRE')!
    await page.mouse.dblclick(bar.x + bar.w / 2, bar.y + bar.h / 2)
    await expect(panel).toHaveAttribute('data-row', 'T-REWIRE')

    // A costed task: inputs as entered (with sources), results, links and the file.
    await expect(page.getByTestId('details-ids')).toContainText('T-REWIRE')
    await expect(page.getByTestId('details-file')).toHaveText('wbs/20-works.yaml')
    await expect(page.getByTestId('details-objective')).toContainText('Replace all wiring')
    const sizing = page.getByTestId('details-input-sizing')
    await expect(sizing).toContainText('12 d effort')
    await expect(sizing).toContainText('proposed by estimator-agent')
    await expect(page.getByTestId('details-input-depends')).toContainText('after 2.1 Strip-out and demolition')
    await expect(page.getByTestId('details-input-people')).toContainText('Ana 100%')
    await expect(page.getByTestId('details-result-dates')).toContainText('Wed 31 Mar 2027')
    await expect(page.getByTestId('details-result-dates')).toContainText('Thu 15 Apr 2027')
    await expect(page.getByTestId('details-result-duration')).toContainText('12.00 working days')
    await expect(page.getByTestId('details-result-effort')).toContainText('12.00 person-days')
    await expect(page.getByTestId('details-result-cost')).toContainText('€5,280.00')
    // links: deliverables (a task holds no requirement links any more, D48)
    await expect(page.getByTestId('details-requirements')).toHaveCount(0)
    await expect(page.getByTestId('details-deliverables')).toContainText('D-ELEC-CERT')
    await expect(page.getByTestId('details-edit-note')).toContainText('wbs/20-works.yaml')
    // NOTE (R14): this baseline still shows the "Requirements" link row that D48 removed, so it fails by exactly that
    // row (checked against the actual image). Its baseline is not updated here (R14 may not touch other specs'
    // screenshots): the owner reviews and updates it with `--update-snapshots`. Soft, so the rest of the test runs.
    await expect.soft(panel).toHaveScreenshot('details-costed-task.png')
    await page.keyboard.press('Escape')

    // Per-person work, rate and cost add up to the task cost.
    await app.row('T-PAINT').dblclick()
    const costs = (await page.getByTestId('details-person-cost').allInnerTexts()).map(money)
    expect(costs).toHaveLength(2)
    expect(costs.reduce((a, b) => a + b, 0)).toBeCloseTo(money(await page.getByTestId('details-total').innerText()), 2)
    expect(money(await page.getByTestId('details-total').innerText())).toBe(2000)
    await expect(page.getByTestId('details-person')).toHaveCount(2)
    await page.keyboard.press('Escape')

    // An effort task with no people: the banner says in plain words why it is not scheduled.
    const gaps = await startMore('gaps')
    await gaps.app.open({ view: 'wbs-gantt' })
    await gaps.app.row('T-FIT').dblclick()
    const banner = page.getByTestId('details-banner')
    await expect(banner).toHaveCount(1)
    await expect(banner).toContainText('Not scheduled: effort task with no named people, so its duration cannot be worked out.')
    await expect(page.getByTestId('details-input-people')).toContainText('none named')
    await expect(page.getByTestId('details-result-dates')).toContainText('Not scheduled')
    await expect(page.getByTestId('details-file')).toHaveText('plan.yaml')
    // NOTE (R14): stale for the same reason: with no "Requirements" label the label column is narrower (the text is
    // the same). Not updated here; see the note above.
    await expect.soft(page.getByTestId('details-panel')).toHaveScreenshot('details-gap-task.png')
    // and a task without sizing
    await page.keyboard.press('Escape')
    await gaps.app.row('T-ORDER').dblclick()
    await expect(page.getByTestId('details-banner')).toContainText('cannot be scheduled')
    await page.keyboard.press('Escape')
    // a rate missing: an information banner, the cost says why it is unknown
    await gaps.app.row('T-TILE').dblclick()
    await expect(page.getByTestId('details-banner')).toContainText('no hourly rate for Noor')
  })
})
