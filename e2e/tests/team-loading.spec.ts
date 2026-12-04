import { expect, test, type App } from '../helpers/fixtures'

type Scale = 'day' | 'week' | 'month' | 'quarter'

async function zoomTo(app: App, scale: Scale): Promise<void> {
  const { page } = app
  const scales = ['quarter', 'month', 'week', 'day']
  for (let i = 0; i < 12; i++) {
    const current = (await page.getByTestId('zoom-scale').getAttribute('data-scale'))!
    if (current === scale) return
    await page.getByTestId(scales.indexOf(current) < scales.indexOf(scale) ? 'zoom-in' : 'zoom-out').click()
  }
  await expect(page.getByTestId('zoom-scale')).toHaveAttribute('data-scale', scale)
}

interface Bar {
  start: number
  named: number
  needs: number
  total: number
  height: number
}

async function bars(app: App): Promise<Bar[]> {
  return app.page.getByTestId('team-bar').evaluateAll((els) =>
    els.map((e) => ({
      start: Number(e.getAttribute('data-start')),
      named: Number(e.getAttribute('data-named')),
      needs: Number(e.getAttribute('data-needs')),
      total: Number(e.getAttribute('data-total')),
      height: e.querySelector('.named, .needs') ? [...e.querySelectorAll('.named, .needs')].reduce((h, r) => h + r.getBoundingClientRect().height, 0) : 0,
    })),
  )
}

test.describe('team', () => {
  test.use({ fixture: 'calc/team' })

  test('FTE and % of team (TO #112)', async ({ app, page }) => {
    await app.open({ view: 'team-loading' })
    await zoomTo(app, 'week')
    // A bar per period; Alice 50% + Bob 50% count as one person (week of 5 Oct = 1 FTE).
    const fte = await bars(app)
    expect(fte.map((b) => [b.named, b.needs, b.total])).toEqual([
      [1, 0, 1],
      [2.2, 0, 2.2],
    ])
    // The peak period and its value are labelled.
    await expect(page.getByTestId('peak-label')).toHaveText('peak 2.2 FTE (week of 12 Oct 2026)')
    await expect(page.getByTestId('team-peak')).toHaveText('peak 2.2 FTE (week of 12 Oct 2026)')
    await expect(page.getByTestId('measure-fte')).toHaveAttribute('aria-pressed', 'true')
    await expect(page).toHaveScreenshot('team-loading-fte.png', { mask: app.volatile })

    // Day by day the peak is 3 FTE (Alice 50% + Bob 50% + Carol 100% + Dan 100%).
    await zoomTo(app, 'day')
    const days = await bars(app)
    expect(Math.max(...days.map((b) => b.total))).toBe(3)
    expect(days.filter((b) => b.total === 3)).toHaveLength(3) // Mon 12 - Wed 14
    expect(days.filter((b) => b.total === 1).length).toBeGreaterThanOrEqual(5)
    await expect(page.getByTestId('peak-label')).toContainText('peak 3 FTE')
    await zoomTo(app, 'week')

    // '% of team' rescales the same bars: same shape, values as a share of the team of 4.
    await page.getByTestId('measure-percent').click()
    await expect(page.getByTestId('measure-percent')).toHaveAttribute('aria-pressed', 'true')
    const pct = await bars(app)
    expect(pct.map((b) => b.start)).toEqual(fte.map((b) => b.start))
    expect(pct[0]!.total).toBeCloseTo(25, 6)
    expect(pct[1]!.total).toBeCloseTo(55, 6)
    // the same relative heights: 25 : 55 = 1 : 2.2
    expect(pct[1]!.height / pct[0]!.height).toBeCloseTo(fte[1]!.height / fte[0]!.height, 1)
    await expect(page.getByTestId('peak-label')).toHaveText('peak 55% (week of 12 Oct 2026)')
    await expect(page).toHaveScreenshot('team-loading-percent.png', { mask: app.volatile })
    await page.getByTestId('measure-fte').click()
    expect((await bars(app)).map((b) => b.total)).toEqual([1, 2.2])
  })
})

test.describe('needs', () => {
  test.use({ fixture: 'calc/team-needs' })

  test('needs (TO #113)', async ({ app, page, startMore }) => {
    await app.open({ view: 'team-loading' })
    await zoomTo(app, 'week')
    // A need for 2 developers adds a separate part to the bar of its period.
    const before = await bars(app)
    expect(before.map((b) => [b.named, b.needs, b.total])).toEqual([
      [1, 0, 1],
      [0.5, 2, 2.5],
    ])
    await expect(page.getByTestId('part-needs')).toHaveCount(1)
    await expect(page.getByTestId('include-needs')).toBeChecked()
    await expect(page).toHaveScreenshot('team-loading-needs.png', { mask: app.volatile })

    // Excluding needs removes exactly that part.
    await page.getByTestId('include-needs').uncheck()
    const after = await bars(app)
    expect(after.map((b) => [b.named, b.needs, b.total])).toEqual([
      [1, 0, 1],
      [0.5, 0, 0.5],
    ])
    await expect(page.getByTestId('part-needs')).toHaveCount(0)
    await page.getByTestId('include-needs').check()
    expect((await bars(app)).map((b) => b.total)).toEqual([1, 2.5])

    // A sprint track's team counts during its sprints: tracks A (3 people) and B (2 people) at 100% give
    // 5 FTE of named people in the weeks the sprints run.
    const sprints = await startMore('sprints')
    await sprints.app.open({ view: 'team-loading' })
    await zoomTo(sprints.app, 'week')
    const weeks = await bars(sprints.app)
    const march15 = weeks.find((b) => b.start === Date.UTC(2027, 2, 15) / 86_400_000)!
    expect(march15.named).toBe(5)
    const june7 = weeks.find((b) => b.start === Date.UTC(2027, 5, 7) / 86_400_000)!
    expect(june7.named).toBe(5)
    // The analysis phase before the series (Priya alone) is 1 FTE.
    const march1 = weeks.find((b) => b.start === Date.UTC(2027, 2, 1) / 86_400_000)!
    expect(march1.named).toBe(1)
  })
})

test.describe('sprints plan', () => {
  test.use({ fixture: 'sprints' })

  test('zoom and scroll (TO #114)', async ({ app, page }) => {
    await app.open({ view: 'team-loading' })
    await zoomTo(app, 'month')
    const monthly = await bars(app)
    // Month: every bar is a calendar month (28-31 days apart).
    expect(monthly.length).toBeGreaterThanOrEqual(3)
    for (let i = 1; i < monthly.length; i++) expect(monthly[i]!.start - monthly[i - 1]!.start).toBeGreaterThanOrEqual(28)
    const first = monthly[0]!.start

    // Week: each bar turns into a week (7 days apart), so there are more of them.
    await zoomTo(app, 'week')
    await expect(page.getByTestId('zoom-scale')).toHaveText('Week')
    const weekly = await bars(app)
    for (let i = 1; i < weekly.length; i++) expect(weekly[i]!.start - weekly[i - 1]!.start).toBe(7)
    expect(await page.getByTestId('team-chart').evaluate((e) => e.getAttribute('data-scale') ?? '')).toBe('')
    await expect(page.getByTestId('team-loading')).toHaveAttribute('data-scale', 'week')

    // Scrolling moves through the project: at Day zoom the project is wider than the screen; the bars
    // slide and the time scale follows.
    await zoomTo(app, 'day')
    const scroller = page.getByTestId('team-scrollbar')
    const span = await scroller.evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(span, 'a day-by-day plan of a 4-month project is wider than the screen').toBeGreaterThan(200)
    const firstBar = page.getByTestId('team-bar').first()
    const peak = page.getByTestId('team-peak')
    await scroller.evaluate((el) => {
      el.scrollLeft = 0
    })
    await expect.poll(async () => (await firstBar.getAttribute('data-start'))).toBe(String(Date.UTC(2027, 2, 1) / 86_400_000))
    const labelsStart = await page.getByTestId('time-scale').innerText()
    const xStart = (await firstBar.boundingBox())!.x
    await scroller.evaluate((el) => {
      el.scrollLeft = el.scrollWidth
    })
    await expect.poll(async () => Number(await firstBar.getAttribute('data-start'))).toBeGreaterThan(Date.UTC(2027, 4, 1) / 86_400_000)
    expect(await page.getByTestId('time-scale').innerText()).not.toBe(labelsStart)
    // the end of the project (early July) is on screen now
    const area = (await page.getByTestId('team-chart').boundingBox())!
    const lastBox = (await page.getByTestId('team-bar').last().boundingBox())!
    expect(lastBox.x).toBeLessThan(area.x + area.width)
    expect(lastBox.x + lastBox.width).toBeGreaterThan(area.x + area.width - 200)
    expect(xStart).toBeGreaterThan(0)
    void peak
    await expect(page).toHaveScreenshot('team-loading-sprints-scrolled.png', { mask: app.volatile })
  })
})
