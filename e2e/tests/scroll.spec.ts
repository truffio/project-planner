import { expect, test, type App } from '../helpers/fixtures'
import { generatedPlanFolder } from '../helpers/planner'

/**
 * Every mark is level with its WBS row (same vertical centre, within a pixel). Marks are the Gantt's own
 * layout (all rows, whole time axis, content pixels); a row's position in the page is measured against
 * the top of the Gantt pane, which sits in the same scrolling content as the rows.
 */
async function expectLevel(app: App): Promise<number> {
  const marks = (await app.allItems()).filter((i) => ['bar', 'milestone', 'group'].includes(i.kind))
  const byId = new Map(marks.map((m) => [m.id, m]))
  const gantt = (await app.page.getByTestId('gantt').boundingBox())!
  const rows = await app.wbsRows.evaluateAll((els) =>
    els.map((e) => [e.getAttribute('data-row-id')!, e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2] as const),
  )
  let checked = 0
  for (const [id, centre] of rows) {
    const m = byId.get(id)
    if (!m) continue
    expect(Math.abs(m.y + m.h / 2 - (centre - gantt.y)), `${id} is level with its row`).toBeLessThanOrEqual(1.5)
    checked++
  }
  expect(checked, 'rows with a mark checked').toBeGreaterThan(5)
  // What is drawn on screen (inside the time window) agrees too.
  for (const m of (await app.items()).filter((i) => ['bar', 'milestone', 'group'].includes(i.kind))) {
    const centre = rows.find(([id]) => id === m.id)?.[1]
    if (centre !== undefined) expect(Math.abs(m.y + m.h / 2 - centre), `${m.id} on screen`).toBeLessThanOrEqual(1.5)
  }
  return checked
}

/**
 * The first row at the top of the scroll area, as the WBS shows it and as the Gantt reports it. `wbs` is null
 * while the WBS has not drawn the rows for a new scroll position yet: a polling caller then reads again.
 */
async function topRows(app: App): Promise<{ wbs: string | null; gantt: number; scrollTop: number }> {
  const area = (await app.page.getByTestId('main-scroller').boundingBox())!
  const wbs = await app.wbsRows.evaluateAll(
    (els, top) => {
      const visible = els
        .map((e) => ({ id: e.getAttribute('data-row-id')!, y: e.getBoundingClientRect().top }))
        .filter((r) => r.y >= top - 1)
        .sort((a, b) => a.y - b.y)
      return visible[0]?.id ?? null
    },
    area.y,
  )
  const st = await app.ganttState()
  return { wbs, gantt: st.firstRow, scrollTop: st.scrollTop }
}

/** The same, once the WBS has drawn its rows. */
async function topRowsDrawn(app: App): Promise<{ wbs: string | null; gantt: number; scrollTop: number }> {
  await expect.poll(async () => (await topRows(app)).wbs).not.toBeNull()
  return topRows(app)
}

test.describe('1k plan', () => {
  test.use({ fixture: generatedPlanFolder(1000), gitInit: false })

  test('vertical sync (TO #101)', async ({ app, page, plan }) => {
    const snap = await plan.snapshot()
    const ids: string[] = snap.rows.map((r: any) => r.id)
    expect(ids.length).toBeGreaterThan(1000)
    await app.open({ view: 'wbs-gantt' })
    const area = (await page.getByTestId('main-scroller').boundingBox())!
    const wbs = (await page.getByTestId('wbs-pane').boundingBox())!
    const gantt = (await page.getByTestId('gantt').boundingBox())!

    // Scroll the WBS: both panes move by the same rows.
    await page.mouse.move(wbs.x + 100, area.y + 200)
    await page.mouse.wheel(0, 3000)
    await expect.poll(async () => (await topRows(app)).scrollTop).toBeGreaterThan(2500)
    let top = await topRowsDrawn(app)
    expect(top.gantt).toBe(Math.floor(top.scrollTop / 30))
    expect(top.wbs).toBe(ids[Math.ceil(top.scrollTop / 30)])
    await expectLevel(app)
    const afterWbs = top.scrollTop

    // Scroll the Gantt: the WBS follows.
    await page.mouse.move(gantt.x + 300, area.y + 200)
    await page.mouse.wheel(0, 1500)
    await expect.poll(async () => (await topRows(app)).scrollTop).toBeGreaterThan(afterWbs + 1200)
    top = await topRowsDrawn(app)
    expect(top.gantt).toBe(Math.floor(top.scrollTop / 30))
    expect(top.wbs).toBe(ids[Math.ceil(top.scrollTop / 30)])
    await expectLevel(app)
    // And back up, from the Gantt.
    await page.mouse.wheel(0, -6000)
    await expect.poll(async () => (await topRows(app)).scrollTop).toBe(0)
    top = await topRowsDrawn(app)
    expect(top.wbs).toBe(ids[0])

    // Collapse and expand a group: each bar is still level with its row.
    const groups = snap.rows.filter((r: any) => r.kind === 'group').map((r: any) => r.id as string)
    expect(groups.length).toBeGreaterThan(3)
    const first = groups[0]!
    await expectLevel(app)
    await app.row(first).getByTestId('wbs-toggle').click()
    await expect.poll(async () => (await app.ganttState()).rowCount).toBeLessThan(ids.length)
    await expectLevel(app)
    // a lower group in the middle of the list, also collapsed
    await page.mouse.move(wbs.x + 100, area.y + 200)
    await page.mouse.wheel(0, 900)
    await expect.poll(async () => (await app.ganttState()).scrollTop).toBeGreaterThan(800)
    await expectLevel(app)
    await app.menu('view', 'collapse-all')
    await expect.poll(async () => (await app.ganttState()).rowCount).toBeLessThan(40)
    await expectLevel(app)
    await app.menu('view', 'expand-all')
    await expect.poll(async () => (await app.ganttState()).rowCount).toBe(ids.length)
    await expectLevel(app)
    await page.mouse.wheel(0, 2500)
    await expect.poll(async () => (await app.ganttState()).scrollTop).toBeGreaterThan(2000)
    await expectLevel(app)
    await expect(page).toHaveScreenshot('wbs-gantt-scrolled-1k.png', { mask: app.volatile })
  })
})

test.describe('renovation in Git', () => {
  test.use({ fixture: 'renovation', branch: 'main' })

  test('horizontal (TO #102)', async ({ app, page, plan }) => {
    // A second branch with another duration, for the branch switch later.
    plan.git('checkout', '-q', '-b', 'other')
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 4d')
    plan.git('commit', '-qam', 'longer demolition')
    plan.git('checkout', '-q', 'main')

    await app.open({ view: 'wbs-gantt' })
    // Short window: the plan scrolls vertically too.
    await page.setViewportSize({ width: 1440, height: 420 })
    await app.menu('view', 'expand-all')
    const header = async (): Promise<number[]> => page.getByTestId('wbs-column').evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().left)))
    const cells = async (): Promise<number[]> =>
      app.row('T-SURVEY').locator('[data-column]').evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().left)))
    const headBefore = await header()
    const cellsBefore = await cells()

    // Zoom to Day so the timeline is wider than the window, then scroll the Gantt sideways.
    for (let i = 0; i < 3; i++) if (await page.getByTestId('zoom-in').isEnabled()) await page.getByTestId('zoom-in').click()
    const hscroll = page.getByTestId('gantt-hscroll')
    const range = await hscroll.evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(range).toBeGreaterThan(400)
    const timeBefore = await page.getByTestId('time-scale').innerText()
    await hscroll.evaluate((el) => {
      el.scrollLeft = 400
    })
    await expect.poll(async () => (await app.ganttState()).scrollLeft).toBeGreaterThan(300)
    // Scrolling the Gantt sideways leaves the WBS columns where they are, and the time scale moves.
    expect(await header()).toEqual(headBefore)
    expect(await cells()).toEqual(cellsBefore)
    await expect(page.getByTestId('time-scale')).not.toHaveText(timeBefore)
    // The wheel does it too (sideways swipe).
    const g = (await page.getByTestId('gantt').boundingBox())!
    await page.mouse.move(g.x + 200, g.y + 100)
    const l0 = (await app.ganttState()).scrollLeft
    await page.mouse.wheel(200, 0)
    await expect.poll(async () => (await app.ganttState()).scrollLeft).toBeGreaterThan(l0 + 100)
    expect(await header()).toEqual(headBefore)

    // A vertical position as well, and a selection.
    await page.getByTestId('main-scroller').evaluate((el) => {
      el.scrollTop = 120
    })
    await expect.poll(async () => (await app.ganttState()).scrollTop).toBe(120)
    await app.row('T-REWIRE').click()
    await expect(app.row('T-REWIRE')).toHaveAttribute('aria-selected', 'true')
    const pos = await app.ganttState()
    expect(pos.scrollLeft).toBeGreaterThan(300)

    // A file change: positions are kept.
    plan.edit('wbs/20-works.yaml', /duration: 3d/, 'duration: 3.5d')
    await expect.poll(async () => plan.snapshot().then((s) => s.rows.find((r: any) => r.id === 'T-DEMO').results.duration_days)).toBe('3.5')
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('3.50')
    let st = await app.ganttState()
    expect(st.scrollLeft).toBe(pos.scrollLeft)
    expect(st.scrollTop).toBe(pos.scrollTop)
    expect(st.pxPerDay).toBe(pos.pxPerDay)
    expect(st.selectedId).toBe('T-REWIRE')

    // A branch switch: positions are kept (the file edit is discarded by the checkout of the other branch's file).
    plan.git('checkout', '-q', '-f', 'main')
    plan.git('checkout', '-q', 'other')
    await expect(page.getByTestId('branch-chip')).toHaveText('Branch: other')
    await expect(app.cell('T-DEMO', 'duration')).toHaveText('4.00')
    st = await app.ganttState()
    expect(st.scrollLeft).toBe(pos.scrollLeft)
    expect(st.scrollTop).toBe(pos.scrollTop)
    expect(st.pxPerDay).toBe(pos.pxPerDay)
    expect(st.selectedId).toBe('T-REWIRE')
    expect(await header()).toEqual(headBefore)
  })
})
