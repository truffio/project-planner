// Resizable register columns (#356): the Text column starts at a quarter of the window, every column is
// resized by dragging its header's right edge, and the widths are there again after a reload.
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

test('the owner resizes the register columns, and the widths are kept (#356)', async ({ app, page }) => {
  const reg = new Register(app)
  await reg.open()
  const edge = (column: string) => page.locator(`[data-testid="column-resizer"][data-column="${column}"]`)
  /** The drawn width of a column's header cell (the edge's parent). */
  const width = async (column: string) => (await edge(column).locator('..').boundingBox())!.width

  // 1. Text starts at a quarter of the window.
  const window = page.viewportSize()!.width
  expect(Math.abs((await width('text')) - window / 4)).toBeLessThan(2)

  // Every edge is drawn as a divider that can be seen (#371): its line has a height and a colour.
  const line = (column: string) =>
    edge(column).evaluate((el) => {
      const after = getComputedStyle(el, '::after')
      return { height: parseFloat(after.height), width: parseFloat(after.width), color: after.backgroundColor }
    })
  for (const column of ['id', 'text']) {
    const drawn = await line(column)
    expect(drawn.height, column).toBeGreaterThanOrEqual(14)
    expect(drawn.width, column).toBeGreaterThanOrEqual(2)
    expect(drawn.color, column).not.toBe('rgba(0, 0, 0, 0)')
  }
  const resting = await line('text')
  await edge('text').hover()
  await expect.poll(async () => (await line('text')).width).toBeGreaterThan(resting.width) // the accent bar
  await page.mouse.move(5, 5)

  // 2. Drag the right edge of Text 120 px to the right, and of the first tag column 40 px to the left.
  const drag = async (column: string, dx: number) => {
    const box = (await edge(column).boundingBox())!
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width / 2 + dx / 2, box.y + box.height / 2)
    await page.mouse.move(box.x + box.width / 2 + dx, box.y + box.height / 2)
    await page.mouse.up()
  }
  const textBefore = await width('text')
  await drag('text', 120)
  await expect.poll(() => width('text')).toBeCloseTo(textBefore + 120, 0)
  const originBefore = await width('origin')
  await drag('origin', -40)
  await expect.poll(() => width('origin')).toBeCloseTo(originBefore - 40, 0)
  // The rows follow the header: a statement cell is as wide as the Text header.
  const firstText = page.getByTestId('register-row').first().locator('.cell').nth(2)
  expect(Math.abs((await firstText.boundingBox())!.width - (await width('text')))).toBeLessThan(2)
  const textAfter = await width('text')
  const originAfter = await width('origin')

  // 3. Reload: the widths are kept.
  await page.reload()
  await expect(reg.rows.first()).toBeVisible()
  await expect.poll(() => width('text')).toBeCloseTo(textAfter, 0)
  expect(await width('origin')).toBeCloseTo(originAfter, 0)
})
