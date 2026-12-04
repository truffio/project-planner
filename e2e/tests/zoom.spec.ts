import { expect, test, type App, type ViewId } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

type Scale = 'day' | 'week' | 'month' | 'quarter'
const NAMES: Record<Scale, string> = { day: 'Day', week: 'Week', month: 'Month', quarter: 'Quarter' }
// Slider positions of the four scales (0..1000, logarithmic between 0.4 and 72 px per day).
const SLIDER: Record<Scale, number> = { quarter: 133, month: 345, week: 600, day: 867 }

const scale = (app: App) => app.page.getByTestId('zoom-scale')

async function layout(app: App): Promise<{ rows: number[][]; columns: number[] }> {
  return {
    rows: await app.wbsRows.evaluateAll((els) => els.map((e) => [e.getBoundingClientRect().top, e.getBoundingClientRect().height])),
    columns: await app.page.getByTestId('wbs-column').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().width)),
  }
}

test('time scale only (TO #103)', async ({ app, page, plan }) => {
  const snap = await plan.snapshot()
  const days = (Date.parse(snap.calendar.end) - Date.parse(snap.calendar.start)) / 86_400_000 + 1
  await app.open({ view: 'wbs-gantt' })
  const base = await layout(app)
  const timeScale = page.getByTestId('time-scale')
  const slider = page.getByTestId('zoom-slider')

  // Fit shows the whole project across the visible width (the first open fits, too).
  await page.getByTestId('zoom-fit').click()
  let st = await app.ganttState()
  expect(st.pxPerDay * days).toBeCloseTo(st.width, 0)
  expect(st.scrollLeft).toBe(0)
  const fitted = await timeScale.innerText()

  // - and + step the scale; the current scale is named.
  // (from the fitted zoom, in the Week range, one step in lands on the Day scale)
  await page.getByTestId('zoom-in').click()
  await expect(scale(app)).toHaveText('Day')
  expect((await app.ganttState()).pxPerDay).toBeCloseTo(36, 3)
  await page.getByTestId('zoom-out').click()
  await expect(scale(app)).toHaveText('Week')
  await page.getByTestId('zoom-out').click()
  await expect(scale(app)).toHaveText('Month')
  await page.getByTestId('zoom-out').click()
  await expect(scale(app)).toHaveText('Quarter')
  expect((await app.ganttState()).scale).toBe('quarter')
  await expect(page.getByTestId('zoom-out')).toBeEnabled() // one more step to the limit
  await page.getByTestId('zoom-out').click()
  await expect(page.getByTestId('zoom-out')).toBeDisabled()
  await expect(scale(app)).toHaveText('Quarter')

  // The slider moves through Day, Week, Month and Quarter.
  for (const s of ['day', 'week', 'month', 'quarter', 'week'] as Scale[]) {
    await slider.fill(String(SLIDER[s]))
    await expect(scale(app)).toHaveText(NAMES[s])
    expect((await app.ganttState()).scale).toBe(s)
    await expect(page.getByTestId('time-scale')).toBeVisible()
  }
  // A different scale shows a different visible range / labels.
  await slider.fill(String(SLIDER.day))
  const dayLabels = await timeScale.innerText()
  expect(dayLabels).not.toBe(fitted)
  await slider.fill(String(SLIDER.quarter))
  expect(await timeScale.innerText()).not.toBe(dayLabels)

  // Fit again: the whole project across the visible width.
  await page.getByTestId('zoom-fit').click()
  st = await app.ganttState()
  expect(st.pxPerDay * days).toBeCloseTo(st.width, 0)
  await expect(page).toHaveScreenshot('zoom-fit.png', { mask: app.volatile })

  // Ctrl + mouse wheel zooms (scrolling up zooms in, down out), around the pointer.
  const g = (await page.getByTestId('gantt').boundingBox())!
  await page.mouse.move(g.x + g.width / 2, g.y + 120)
  const px0 = (await app.ganttState()).pxPerDay
  await page.keyboard.down('Control')
  await page.mouse.wheel(0, -300)
  await page.keyboard.up('Control')
  await expect.poll(async () => (await app.ganttState()).pxPerDay).toBeGreaterThan(px0 * 1.2)
  const px1 = (await app.ganttState()).pxPerDay
  await page.keyboard.down('Control')
  await page.mouse.wheel(0, 300)
  await page.keyboard.up('Control')
  await expect.poll(async () => (await app.ganttState()).pxPerDay).toBeLessThan(px1 * 0.9)

  // The View menu offers the same, with shortcuts.
  await app.menu('view')
  await expect(page.getByTestId('menu-item-zoom-in')).toContainText('Ctrl+=')
  await expect(page.getByTestId('menu-item-zoom-out')).toContainText('Ctrl+−')
  await expect(page.getByTestId('menu-item-zoom-fit')).toContainText('Ctrl+0')
  await page.getByTestId('menu-item-zoom-fit').click()
  st = await app.ganttState()
  expect(st.pxPerDay * days).toBeCloseTo(st.width, 0)
  await app.menu('view', 'zoom-in')
  const afterMenuIn = (await app.ganttState()).pxPerDay
  expect(afterMenuIn).toBeGreaterThan(st.pxPerDay)
  await app.menu('view', 'zoom-out')
  expect((await app.ganttState()).pxPerDay).toBeLessThan(afterMenuIn)
  await page.keyboard.press('Control+=') // from the fitted zoom one step in is the Day scale
  await expect.poll(async () => (await app.ganttState()).scale).toBe('day')
  await page.keyboard.press('Control+-')
  await expect.poll(async () => (await app.ganttState()).scale).toBe('week')
  await page.keyboard.press('Control+-')
  await expect.poll(async () => (await app.ganttState()).scale).toBe('month')
  await page.keyboard.press('Control+0')
  await expect.poll(async () => (await app.ganttState()).pxPerDay * days).toBeCloseTo((await app.ganttState()).width, 0)

  // Rows and columns are unchanged by all that zooming.
  expect(await layout(app)).toEqual(base)
})

test('same control, scale visible (TO #104)', async ({ app, page }) => {
  const views: ViewId[] = ['wbs-gantt', 'loading-person', 'team-loading']
  const html: string[] = []
  await app.open({ view: 'wbs-gantt' })
  for (const view of views) {
    await app.showView(view)
    const control = page.getByTestId('zoom-control')
    await expect(control).toHaveCount(1)
    html.push(await control.evaluate((e) => e.outerHTML))

    // In the lower-right corner of the time area: in the footer strip below the drawing, at its right end.
    const footer = (await page.getByTestId('time-footer').boundingBox())!
    const drawing = (await page.getByTestId({ 'wbs-gantt': 'main-scroller', 'loading-person': 'loading-chart', 'team-loading': 'team-chart' }[view as string]!).boundingBox())!
    const box = (await control.boundingBox())!
    const body = (await page.getByTestId('app-body').boundingBox())!
    expect(box.y, `${view}: below the drawing`).toBeGreaterThanOrEqual(drawing.y + drawing.height - 1)
    expect(box.y + box.height, `${view}: inside the footer`).toBeLessThanOrEqual(footer.y + footer.height + 1)
    expect(box.x + box.width, `${view}: right end of the footer`).toBeGreaterThan(footer.x + footer.width - 40)
    expect(box.x + box.width, `${view}: right end of the footer`).toBeLessThanOrEqual(footer.x + footer.width + 1)
    expect(box.x, `${view}: right half`).toBeGreaterThan(body.x + body.width / 2)

    // At every zoom level the date labels of the time scale are fully visible: nothing covers them.
    for (const s of ['day', 'week', 'month', 'quarter'] as Scale[]) {
      await page.getByTestId('zoom-slider').fill(String(SLIDER[s]))
      await expect(scale(app)).toHaveText(NAMES[s])
      const labels = await page.getByTestId('time-scale-label').evaluateAll((els) =>
        els.map((e) => {
          const r = e.getBoundingClientRect()
          return { text: e.textContent ?? '', l: r.left, t: r.top, r: r.right, b: r.bottom }
        }),
      )
      expect(labels.length, `${view} ${s}: labels`).toBeGreaterThan(2)
      const c = (await control.boundingBox())!
      const scaleBox = (await page.getByTestId('time-scale').first().boundingBox())!
      for (const l of labels) {
        const overlaps = l.l < c.x + c.width && l.r > c.x && l.t < c.y + c.height && l.b > c.y
        expect(overlaps, `${view} ${s}: label "${l.text}" is covered by the zoom control`).toBe(false)
        // each label that belongs on screen lies inside the scale strip vertically
        expect(l.t).toBeGreaterThanOrEqual(scaleBox.y - 1)
        expect(l.b).toBeLessThanOrEqual(scaleBox.y + scaleBox.height + 1)
      }
      // The element on top at the labels' position is the scale itself, not the control.
      const hit = await page.evaluate(() => {
        const strip = (document.querySelector('[data-testid="time-scale"]') as HTMLElement).getBoundingClientRect()
        const all = [...document.querySelectorAll('[data-testid="time-scale-label"]')] as HTMLElement[]
        const onScreen = all.filter((l) => {
          const r = l.getBoundingClientRect()
          return r.left >= strip.left && r.right <= strip.right && r.width > 0
        })
        const covered = onScreen.filter((l) => {
          const r = l.getBoundingClientRect()
          const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
          return !top || top.closest('[data-testid="zoom-control"]') !== null
        })
        return { shown: onScreen.length, covered: covered.length }
      })
      expect(hit.shown, `${view} ${s}: labels on screen`).toBeGreaterThan(1)
      expect(hit.covered, `${view} ${s}: labels under the control`).toBe(0)
    }
    await expect(page.getByTestId('time-scale-label').first()).toBeVisible()
    await page.getByTestId('zoom-fit').click()
  }
  // The control is the same everywhere (same markup, same state).
  const norm = (h: string): string => h.replace(/ value="\d+"/g, '')
  expect(norm(html[1]!)).toBe(norm(html[0]!))
  expect(norm(html[2]!)).toBe(norm(html[0]!))
})
