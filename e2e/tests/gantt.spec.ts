import { expect, test, type GanttItem } from '../helpers/fixtures'
import { hashFolder } from '../helpers/planner'

test.use({ fixture: 'renovation' })

const DAY = 86_400_000
const days = (from: string, to: string): number => Math.round((Date.parse(to.slice(0, 10)) - Date.parse(from.slice(0, 10))) / DAY)

test('drawn items (TO #91)', async ({ app, page, plan }) => {
  const snap = await plan.snapshot()
  await app.open({ view: 'wbs-gantt' })
  const st = await app.ganttState()
  expect(st.showDependencyLines).toBe(true)
  const items = await app.allItems()
  const byKind = (k: string): GanttItem[] => items.filter((i) => i.kind === k)
  const px = st.pxPerDay
  const origin: string = snap.calendar.start

  // Each scheduled task has a bar from its start to its finish (day resolution: to the end of the finish day).
  const tasks = snap.rows.filter((r: any) => r.kind === 'task')
  expect(tasks).toHaveLength(10)
  expect(byKind('bar').map((b) => b.id).sort()).toEqual(tasks.map((t: any) => t.id).sort())
  for (const t of tasks) {
    const bar = byKind('bar').find((b) => b.id === t.id)!
    expect(bar.x, `${t.id} starts`).toBeCloseTo(days(origin, t.results.start) * px, 0)
    expect(bar.x + bar.w, `${t.id} finishes`).toBeCloseTo((days(origin, t.results.finish) + 1) * px, 0)
  }
  // Each milestone a diamond (centred on its day), each group a span from its start to its finish.
  const milestones = snap.rows.filter((r: any) => r.kind === 'milestone')
  expect(byKind('milestone').map((m) => m.id).sort()).toEqual(milestones.map((m: any) => m.id).sort())
  for (const m of milestones) {
    const d = byKind('milestone').find((i) => i.id === m.id)!
    expect(d.x + d.w / 2, `${m.id} diamond`).toBeCloseTo((days(origin, m.results.start) + 0.5) * px, 0)
    expect(d.w).toBe(d.h) // a diamond
  }
  const groups = snap.rows.filter((r: any) => r.kind === 'group')
  expect(byKind('group').map((g) => g.id).sort()).toEqual(groups.map((g: any) => g.id).sort())
  for (const g of groups) {
    const span = byKind('group').find((i) => i.id === g.id)!
    expect(span.x, `${g.id} span starts`).toBeCloseTo(days(origin, g.results.start) * px, 0)
    expect(span.x + span.w, `${g.id} span ends`).toBeCloseTo((days(origin, g.results.finish) + 1) * px, 0)
  }
  // Each mark is level with its WBS row.
  for (const it of await app.items()) {
    if (!['bar', 'milestone', 'group'].includes(it.kind)) continue
    const row = (await app.row(it.id).boundingBox())!
    expect(it.y + it.h / 2, `${it.id} level with its row`).toBeGreaterThan(row.y)
    expect(it.y + it.h / 2).toBeLessThan(row.y + row.height)
  }

  // Weekends and the holiday are shaded; the working Saturday is not.
  const shade = byKind('nonworking')
  expect(shade.some((s) => s.nonWorking === 'weekend')).toBe(true)
  const holiday = shade.filter((s) => s.nonWorking === 'holiday')
  expect(holiday).toHaveLength(1)
  expect(holiday[0]!.x).toBeCloseTo(days(origin, '2027-04-05') * px, 0)
  const sat = days(origin, '2027-04-10') * px
  expect(shade.some((s) => s.x <= sat + 1 && s.x + s.w >= sat + px - 1), 'working Saturday must not be shaded').toBe(false)
  const sun = days(origin, '2027-04-11') * px
  expect(shade.some((s) => s.x <= sun + 1 && s.x + s.w >= sun + px - 1), 'Sunday is shaded').toBe(true)

  // Dependency lines can be shown and hidden (one per dependency).
  expect(byKind('dependency')).toHaveLength(snap.dependencies.length)
  expect(snap.dependencies.length).toBeGreaterThan(10)
  await expect(page).toHaveScreenshot('gantt-with-dependencies.png', { mask: app.volatile })
  await app.menu('view', 'dependency-lines')
  await expect(app.page.getByTestId('menu-item-dependency-lines')).toHaveCount(0) // menu closed
  expect((await app.ganttState()).showDependencyLines).toBe(false)
  expect((await app.allItems()).filter((i) => i.kind === 'dependency')).toHaveLength(0)
  expect((await app.items()).filter((i) => i.kind === 'dependency')).toHaveLength(0)
  await expect(page).toHaveScreenshot('gantt-no-dependencies.png', { mask: app.volatile })
  await app.menu('view')
  await expect(page.getByTestId('menu-item-dependency-lines')).toHaveAttribute('data-checked', 'false')
  await page.getByTestId('menu-item-dependency-lines').click()
  expect((await app.allItems()).filter((i) => i.kind === 'dependency')).toHaveLength(snap.dependencies.length)
})

test('results not inputs (TO #92)', async ({ app, page, plan, startMore }) => {
  await app.open({ view: 'wbs-gantt' })
  const before = JSON.stringify((await app.allItems()).filter((i) => i.kind !== 'selection'))
  const datesBefore = await app.wbsRows.evaluateAll((els) =>
    els.map((e) => [e.getAttribute('data-row-id'), e.querySelector('[data-column="start"]')?.textContent, e.querySelector('[data-column="finish"]')?.textContent]),
  )
  const files = hashFolder(plan.dir)
  const snapBefore = (await plan.snapshot()).meta.snapshot_id

  // Drag a bar (and a milestone) far to the right and left.
  const { mouse } = page
  for (const id of ['T-REWIRE', 'T-PLUMB', 'M-PERMIT']) {
    const it = (await app.items()).find((i) => i.id === id)!
    const x = it.x + it.w / 2
    const y = it.y + it.h / 2
    await mouse.move(x, y)
    await mouse.down()
    await mouse.move(x + 60, y, { steps: 5 })
    await mouse.move(x + 150, y + 30, { steps: 5 })
    await mouse.up()
    await mouse.move(x, y)
    await mouse.down()
    await mouse.move(x - 150, y, { steps: 5 })
    await mouse.up()
  }
  // Dragging does nothing: the same marks, the same dates, the same files, and no new calculation.
  expect(JSON.stringify((await app.allItems()).filter((i) => i.kind !== 'selection'))).toBe(before)
  expect(
    await app.wbsRows.evaluateAll((els) =>
      els.map((e) => [e.getAttribute('data-row-id'), e.querySelector('[data-column="start"]')?.textContent, e.querySelector('[data-column="finish"]')?.textContent]),
    ),
  ).toEqual(datesBefore)
  expect(hashFolder(plan.dir)).toEqual(files)
  expect((await plan.snapshot()).meta.snapshot_id).toBe(snapBefore)

  // Gaps: the Gantt shows what is incomplete, not guessed dates.
  const gaps = await startMore('gaps', { buildDelayMs: 2500 })
  await gaps.app.open({ view: 'wbs-gantt' })
  const marks = await gaps.app.allItems()
  const unscheduled = marks.filter((i) => i.kind === 'unscheduled')
  expect(unscheduled.map((i) => [i.id, i.label])).toEqual([
    ['T-ORDER', 'Not scheduled — sizing missing'],
    ['T-FIT', 'Not scheduled — people missing'],
  ])
  expect(marks.find((i) => i.kind === 'group')!.incomplete).toBe(true)
  expect(marks.filter((i) => i.kind === 'bar').map((i) => i.id)).toEqual(['T-MEASURE', 'T-TILE'])
  await expect(page).toHaveScreenshot('gantt-gaps.png', { mask: gaps.app.volatile })

  // While a recalculation is under way the Gantt says so: results pending, previous marks dimmed and kept.
  expect((await gaps.app.ganttState()).pending).toBe(false)
  gaps.plan.touch('plan.yaml')
  await expect(page.getByTestId('gantt-pending')).toBeVisible()
  await expect(page.getByTestId('gantt-pending')).toContainText('Recalculating')
  await expect(gaps.app.chip).toHaveAttribute('data-state', 'recalculating')
  expect((await gaps.app.ganttState()).pending).toBe(true)
  const pending = (await gaps.app.items()).filter((i) => i.kind === 'bar')
  expect(pending.map((i) => i.id)).toEqual(['T-MEASURE', 'T-TILE'])
  expect(pending.every((i) => i.pending === true)).toBe(true)
  await expect(gaps.app.row('T-MEASURE')).toBeVisible()
  await expect(page).toHaveScreenshot('gantt-recalculating.png', { mask: gaps.app.volatile })
  await expect(page.getByTestId('gantt-pending')).toHaveCount(0)
  expect((await gaps.app.ganttState()).pending).toBe(false)
})
