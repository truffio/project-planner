import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'sprints' })

test('sprints appear in the Gantt as one row per track (TO #126)', async ({ app, page }) => {
  await app.open({ view: 'wbs-gantt' })

  // The series is a WBS group-like line; tracks A and B are its two rows.
  expect(await app.rowIds()).toEqual(['G-INCEPTION', 'T-WORKSHOP', 'M-BACKLOG', 'G-DEV', 'DEV', 'A', 'B', 'G-RELEASE', 'T-INTEGRATION', 'T-ACCEPT', 'M-GOLIVE'])
  await expect(app.row('DEV')).toHaveAttribute('data-kind', 'sprint_series')
  await expect(app.row('A')).toHaveAttribute('data-kind', 'track')
  await expect(app.row('B')).toHaveAttribute('data-kind', 'track')
  await expect(app.cell('A', 'name')).toContainText('Portal team')
  await expect(app.cell('B', 'name')).toContainText('Back-office team')

  const items = await app.allItems()
  const sprints = items.filter((i) => i.kind === 'sprint')
  const rowA = sprints.filter((i) => i.row === 'A')
  const rowB = sprints.filter((i) => i.row === 'B')
  // Row A holds bars A1 ... A7 side by side, on one line; row B holds B1 ... B7.
  expect(rowA.map((i) => i.id)).toEqual(['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'])
  expect(rowB.map((i) => i.id)).toEqual(['B1', 'B2', 'B3', 'B4', 'B5', 'B6', 'B7'])
  expect(new Set(rowA.map((i) => i.y)).size).toBe(1)
  expect(new Set(rowB.map((i) => i.y)).size).toBe(1)
  expect(rowB[0]!.y).toBeGreaterThan(rowA[0]!.y)
  for (let i = 1; i < rowA.length; i++) expect(rowA[i]!.x).toBeGreaterThanOrEqual(rowA[i - 1]!.x + rowA[i - 1]!.w) // side by side, no overlap
  // The sprint series bar spans the whole run, the two tracks start together.
  const series = items.find((i) => i.kind === 'series' && i.id === 'DEV')!
  expect(rowA[0]!.x).toBeCloseTo(series.x, 0)
  expect(rowB[0]!.x).toBeCloseTo(series.x, 0)
  expect(Math.abs(series.x + series.w - (rowA[6]!.x + rowA[6]!.w))).toBeLessThanOrEqual(3) // bars are drawn 2 px short of the day boundary

  // Each bar shows its load against capacity; overloaded sprints are marked.
  const bar = (id: string) => rowA.concat(rowB).find((i) => i.id === id)!
  expect([bar('A1').load, bar('A1').capacity, bar('A1').state]).toEqual(['22', '24', 'room'])
  expect([bar('A2').load, bar('A2').capacity, bar('A2').state]).toEqual(['24', '24', 'full'])
  expect([bar('A3').load, bar('A3').capacity, bar('A3').state]).toEqual(['26.5', '24', 'over'])
  expect([bar('A5').load, bar('A5').capacity]).toEqual(['20', '21.6'])
  expect(bar('A1').fill).toBeCloseTo(22 / 24, 3)
  expect(bar('A3').fill).toBe(1)
  expect(sprints.filter((i) => i.state === 'over').map((i) => i.id)).toEqual(['A3'])
  expect(rowA.filter((i) => !i.forecast).map((i) => i.id)).toEqual(['A1', 'A2', 'A3'])
  expect(rowA.slice(3).every((i) => i.forecast)).toBe(true)

  // Dependencies on the series start and end are drawn like other dependencies.
  const deps = items.filter((i) => i.kind === 'dependency').map((i) => i.id)
  expect(deps).toContain('M-BACKLOG->DEV')
  expect(deps).toContain('DEV->T-INTEGRATION')
  const ordinary = items.find((i) => i.kind === 'dependency' && i.id === 'T-INTEGRATION->T-ACCEPT')!
  for (const id of ['M-BACKLOG->DEV', 'DEV->T-INTEGRATION']) {
    const d = items.find((i) => i.kind === 'dependency' && i.id === id)!
    expect(d.type).toBe(ordinary.type)
    expect(d.points!.length).toBeGreaterThanOrEqual(6)
  }
  const end = items.find((i) => i.id === 'DEV->T-INTEGRATION')!
  expect(end.points![0]).toBeCloseTo(series.x + series.w, 0) // leaves the series end
  const integration = items.find((i) => i.kind === 'bar' && i.id === 'T-INTEGRATION')!
  expect(end.points![end.points!.length - 2]).toBeCloseTo(integration.x, 0) // arrives at its start

  await page.getByTestId('zoom-fit').click()
  await expect(page).toHaveScreenshot('sprints-gantt.png', { mask: app.volatile })
})
