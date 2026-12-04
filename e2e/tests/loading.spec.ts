import { expect, test, type App } from '../helpers/fixtures'

/** Zoom with the on-screen + button until the named scale is current. */
async function zoomTo(app: App, scale: 'day' | 'week' | 'month' | 'quarter'): Promise<void> {
  const { page } = app
  const scales = ['quarter', 'month', 'week', 'day']
  for (let i = 0; i < 12; i++) {
    const current = (await page.getByTestId('zoom-scale').getAttribute('data-scale'))!
    if (current === scale) return
    const target = scales.indexOf(scale)
    await page.getByTestId(scales.indexOf(current) < target ? 'zoom-in' : 'zoom-out').click()
  }
  await expect(page.getByTestId('zoom-scale')).toHaveAttribute('data-scale', scale)
}

test.describe('overload', () => {
  test.use({ fixture: 'calc/A03' })

  test('overload at true value (TO #80)', async ({ app, page }) => {
    await app.open({ view: 'loading-person' })
    // The person at 80% + 50% on overlapping tasks: opens on the overloaded person, flagged in the list.
    await expect(page.getByTestId('person-title')).toHaveText('Alice')
    await expect(page.getByTestId('person-P-ALICE')).toHaveAttribute('data-overloaded', 'true')
    await expect(page.getByTestId('person-peak')).toHaveText('130% ⚠')

    // Day by day: 130% on the overlap days (Mon 5 - Wed 7 Oct), 80% on the rest of the longer task.
    await zoomTo(app, 'day')
    const bars = page.getByTestId('load-bar')
    const avg = await bars.evaluateAll((els) => els.map((e) => [e.getAttribute('data-start'), e.getAttribute('data-average'), e.getAttribute('data-overloaded')]))
    const values = avg.map(([, a]) => Number(a))
    expect(values.filter((v) => v === 130)).toHaveLength(3)
    expect(values.filter((v) => v === 80)).toHaveLength(2)
    expect(values.filter((v) => v > 100).length).toBe(3)
    expect(await bars.evaluateAll((els) => els.filter((e) => e.getAttribute('data-overloaded') === 'true').length)).toBe(3)
    // The overload is flagged on the chart, and the 100% line is visible.
    await expect(page.getByTestId('bar-flag').first()).toBeVisible()
    await expect(page.getByTestId('bar-label').filter({ hasText: '130%' }).first()).toBeVisible()
    const line = page.getByTestId('line-100')
    await expect(line).toBeAttached() // a zero-height SVG line: its label is what is visible
    const chart = (await page.getByTestId('loading-chart').boundingBox())!
    const lineBox = (await line.boundingBox())!
    expect(lineBox.y).toBeGreaterThan(chart.y)
    expect(lineBox.y).toBeLessThan(chart.y + chart.height)
    await expect(page.locator('.cap-label')).toHaveText('100% capacity')
    // A 130% bar reaches above the 100% line; an 80% bar stays below it.
    const tops = await bars.evaluateAll((els) =>
      els.map((e) => [e.getAttribute('data-average'), e.querySelector('rect.avg')!.getBoundingClientRect().top] as const),
    )
    const lineY = lineBox.y
    for (const [a, top] of tops) {
      if (Number(a) > 100) expect(top, `${a}% bar top`).toBeLessThan(lineY - 1)
      else expect(top, `${a}% bar top`).toBeGreaterThan(lineY - 1)
    }

    // Weekends are shaded, never shown as available capacity: no bar on them.
    const weekend = page.getByTestId('non-working').filter({ has: page.locator('title', { hasText: 'Weekend' }) })
    expect(await weekend.count()).toBeGreaterThan(0)
    const shaded = await page.getByTestId('non-working').evaluateAll((els) => els.map((e) => e.getBoundingClientRect()))
    const barBoxes = await bars.evaluateAll((els) => els.map((e) => e.querySelector('rect.avg')!.getBoundingClientRect()))
    for (const b of barBoxes) {
      const mid = b.left + b.width / 2
      expect(shaded.some((s) => mid >= s.left && mid <= s.right), 'a bar sits on a non-working day').toBe(false)
    }
    await expect(page).toHaveScreenshot('loading-person-overload.png', { mask: app.volatile })

    // The overload detail lists both tasks with their percentages and dates.
    const heading = page.getByTestId('overload-heading')
    await expect(heading).toHaveText('Overload: 130% on Mon 5 – Wed 7 Oct')
    await expect(page.getByTestId('overload-task-T-LONG')).toContainText('Long task')
    await expect(page.getByTestId('overload-task-T-LONG').getByTestId('task-percent')).toHaveText('80%')
    await expect(page.getByTestId('overload-task-T-LONG').getByTestId('task-dates')).toHaveText('Mon 5 – Fri 9 Oct')
    await expect(page.getByTestId('overload-task-T-SHORT')).toContainText('Short task')
    await expect(page.getByTestId('overload-task-T-SHORT').getByTestId('task-percent')).toHaveText('50%')
    await expect(page.getByTestId('overload-task-T-SHORT').getByTestId('task-dates')).toHaveText('Mon 5 – Wed 7 Oct')
    await expect(page.getByTestId('overload-detail')).toHaveScreenshot('loading-person-overload-detail.png')
  })
})

test.describe('week summary', () => {
  test.use({ fixture: 'calc/week-summary' })

  test('zoom and scroll (TO #81)', async ({ app, page, startMore }) => {
    await app.open({ view: 'loading-person' })
    const scale = page.getByTestId('zoom-scale')
    const xs = async (): Promise<number[]> => page.getByTestId('load-bar').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().left))
    const bar50 = async (): Promise<(string | null)[]> => page.getByTestId('load-bar').evaluateAll((els) => els.map((e) => e.getAttribute('data-average')))

    // The period summary keeps average, peak and assigned work apart (a week with one 130% day and four 50% days).
    await zoomTo(app, 'week')
    await expect(scale).toHaveText('Week')
    const firstWeek = page.getByTestId('load-bar').first()
    await firstWeek.click()
    await expect(page.getByTestId('summary-average')).toHaveText('66%')
    await expect(page.getByTestId('summary-peak')).toHaveText('130%')
    await expect(page.getByTestId('summary-assigned')).toHaveText('3.3')

    // Zooming the time axis with the on-screen control changes the bars: one per week, one per day (and Month).
    expect(await page.getByTestId('load-bar').count()).toBe(1)
    await zoomTo(app, 'day')
    await expect(scale).toHaveText('Day')
    expect(await page.getByTestId('load-bar').count()).toBe(5)
    expect(await bar50()).toEqual(['130', '50', '50', '50', '50'])
    await zoomTo(app, 'month')
    await expect(scale).toHaveText('Month')
    expect(await page.getByTestId('load-bar').count()).toBe(1)
    await page.getByTestId('zoom-fit').click()
    expect(await page.getByTestId('load-bar').count()).toBeGreaterThan(0)

    // Zooming and scrolling work as in the Gantt: on a plan longer than the screen, at Day zoom,
    // the footer scrollbar and Shift + wheel move the chart and its time scale together; Ctrl + wheel zooms.
    const reno = await startMore('renovation')
    await reno.app.open({ view: 'loading-person' })
    await zoomTo(reno.app, 'day')
    const labels = async (): Promise<string> => page.getByTestId('time-scale').innerText()
    // Position of one fixed bar (a day that has work), by its data-start, so scrolling cannot change which bar is meant.
    const start = (await page.getByTestId('load-bar').first().getAttribute('data-start'))!
    const firstBar = async (): Promise<number> =>
      page.locator(`[data-testid="load-bar"][data-start="${start}"]`).evaluate((e) => e.getBoundingClientRect().left)
    const left0 = await firstBar()
    const labels0 = await labels()
    const scroller = page.getByTestId('loading-scrollbar')
    expect(await scroller.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeGreaterThan(200)
    const moved = await scroller.evaluate((el) => {
      const before = el.scrollLeft
      el.scrollLeft = before > 300 ? before - 300 : before + 300
      return el.scrollLeft - before
    })
    expect(Math.abs(moved)).toBeGreaterThan(250)
    // The chart follows the scrollbar (bars move the opposite way), and so does the time scale.
    await expect.poll(async () => Math.round((await firstBar()) - left0)).toBeCloseTo(-moved, -1)
    expect(await labels()).not.toBe(labels0)
    const area = page.getByTestId('loading-chart')
    const box = (await area.boundingBox())!
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
    const left1 = await firstBar()
    await page.mouse.wheel(moved > 0 ? -150 : 150, 0) // sideways, away from the scrollbar's end
    await expect.poll(async () => Math.abs((await firstBar()) - left1)).toBeGreaterThan(100)
    const bar = page.locator(`[data-testid="load-bar"][data-start="${start}"] rect.avg`)
    const widthBefore = (await bar.boundingBox())!.width
    await page.keyboard.down('Control')
    await page.mouse.wheel(0, 400)
    await page.keyboard.up('Control')
    await expect.poll(async () => (await bar.boundingBox())!.width).toBeLessThan(widthBefore - 2)
  })
})
