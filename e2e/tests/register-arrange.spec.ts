// Arranging the register: + Element, titles and notes, indent and move, keyboard and drag, kept in the
// plan files. Procedures: docs/test-procedures-register.md (#160, #161, #169, #170).
import type { Locator } from '@playwright/test'
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

test('the owner adds, renames and deletes titles and notes (TO #178)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const requirementsBefore = plan.read('requirements.yaml')
  const before = await reg.outline()

  // 1. Select COM-002, choose Title, + Element, type "Payment terms", Enter: the title is inserted below COM-002.
  await reg.select('COM-002')
  await reg.addElement('title', 'Payment terms')
  // 2. A note in the same way.
  await reg.select('COM-002')
  await reg.addElement('note', 'Check the milestone dates')
  await expect.poll(() => reg.fileShape().slice(0, 7)).toEqual([
    ['title', 'Commercial', 0],
    ['req', 'COM-001', 1],
    ['req', 'COM-002', 1],
    ['note', 'Check the milestone dates', 1],
    ['title', 'Payment terms', 1],
    ['note', 'Clarify the retention percentage with the city before bidding.', 1],
    ['req', 'COM-003', 1],
  ])
  await expect.poll(async () => (await reg.outline()).slice(0, 7)).toEqual([
    ['title', 'Commercial', 0],
    ['requirement', 'COM-001', 1],
    ['requirement', 'COM-002', 1],
    ['note', 'Check the milestone dates', 1],
    ['title', 'Payment terms', 1],
    ['note', 'Clarify the retention percentage with the city before bidding.', 1],
    ['requirement', 'COM-003', 1],
  ])

  // 3. Double-click the new title and rename it "Payments".
  await reg.textRow('title', 'Payment terms').getByTestId('register-title').dblclick()
  const input = page.getByTestId('register-row-input')
  await expect(input).toBeFocused()
  await input.fill('Payments')
  await input.press('Enter')
  await expect(input).toHaveCount(0)
  await expect(reg.textRow('title', 'Payments')).toHaveCount(1)
  await expect(reg.textRow('title', 'Payment terms')).toHaveCount(0)
  await expect.poll(() => reg.fileShape()[4]).toEqual(['title', 'Payments', 1])

  // 4. Delete the "Commercial" title: the rows it held move one level up and stay.
  await reg.pick(reg.textRow('title', 'Commercial'))
  await page.getByTestId('register-delete').click()
  await expect(reg.textRow('title', 'Commercial')).toHaveCount(0)
  const expectedAfter: [string, string, number][] = [
    ['requirement', 'COM-001', 0],
    ['requirement', 'COM-002', 0],
    ['note', 'Check the milestone dates', 0],
    ['title', 'Payments', 0],
    ['note', 'Clarify the retention percentage with the city before bidding.', 0],
    ['requirement', 'COM-003', 0],
    ['title', 'Project', 0],
  ]
  await expect.poll(async () => (await reg.outline()).slice(0, 7)).toEqual(expectedAfter)
  await expect.poll(() => reg.fileShape().slice(0, 7)).toEqual(expectedAfter.map(([k, v, i]) => [k === 'requirement' ? 'req' : k, v, i]))

  // 5. Reload: everything is the same, and register.yaml holds the changes (requirements.yaml is untouched).
  await reg.page.reload()
  await app.waitLoaded()
  await expect(reg.rows.first()).toBeVisible()
  await expect.poll(async () => (await reg.outline()).slice(0, 7)).toEqual(expectedAfter)
  await expect.poll(async () => (await reg.outline()).length).toBe(before.length + 2 - 1)
  const file = plan.read('register.yaml')
  expect(file).toMatch(/- \{title: Payments\}/) // indent 0 is not written
  expect(file).toMatch(/- \{note: "?Check the milestone dates"?\}/)
  expect(file).not.toMatch(/title: Commercial/)
  expect(plan.read('requirements.yaml')).toBe(requirementsBefore)
  expect(plan.diff('requirements.yaml').files).toEqual([])
})

test('the owner moves rows and indents several at once (TO #180)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const before = await reg.outline()
  const fileBefore = plan.read('register.yaml')
  const three = ['PRJ-004', 'PRJ-005', 'PRJ-010']

  // 1. Shift-click PRJ-004 to PRJ-010 (PRJ-004 and PRJ-005 are under "Schedule", PRJ-010 is not), then Outdent.
  await reg.select('PRJ-004')
  await reg.select('PRJ-010', ['Shift'])
  await expect(reg.selectedCount).toHaveText('3 selected')
  await reg.outdent.click()
  await expect.poll(() => reg.outline()).toEqual(before.map(([k, v, i]) => [k, v, three.includes(v) ? i - 1 : i]))
  await expect
    .poll(() =>
      reg
        .fileShape()
        .filter(([, v]) => three.includes(v))
        .map(([, v, i]) => [v, i]),
    )
    .toEqual([
      ['PRJ-004', 1],
      ['PRJ-005', 1],
      ['PRJ-010', 0],
    ])

  // 2. Indent puts the three back. (A row indents with the rows nested under it: after the Outdent ASM-001
  //    is under PRJ-010, so it follows PRJ-010 one level in. Indent is not the exact undo of Outdent.)
  //    A second Indent is refused (PRJ-004 would be two levels under "Schedule"): nothing changes.
  await reg.indent.click()
  const indented = before.map(([k, v, i]): [string, string, number] => [k, v, v === 'ASM-001' ? i + 1 : i])
  await expect.poll(() => reg.outline()).toEqual(indented)
  await expect.poll(() => reg.fileRows().find((r) => r.value === 'ASM-001')?.indent).toBe(2)
  const fileIndented = plan.read('register.yaml')
  await reg.indent.click()
  await expect(reg.selectedCount).toHaveText('3 selected')
  await page.waitForTimeout(300) // a refused edit is not sent: nothing arrives later either
  expect(await reg.outline()).toEqual(indented)
  expect(plan.read('register.yaml')).toBe(fileIndented)

  // 3. Move the "Schedule" title down with Alt+Down: it goes past the next row at its level, with its nested
  //    rows (the next row, PRJ-010, with ASM-001 under it).
  await reg.pick(reg.textRow('title', 'Schedule'))
  await expect(reg.selectedCount).toHaveText('1 selected')
  await page.keyboard.press('Alt+ArrowDown')
  const moved = [...indented]
  const block = moved.splice(
    moved.findIndex(([, v]) => v === 'Schedule'),
    3,
  ) // Schedule, PRJ-004, PRJ-005
  moved.splice(moved.findIndex(([, v]) => v === 'ASM-001') + 1, 0, ...block)
  await expect.poll(() => reg.outline()).toEqual(moved)
  await expect.poll(() => reg.fileShape().map(([, v, i]) => [v, i])).toEqual(moved.slice(0, 47).map(([, v, i]) => [v, i]))

  // Only register.yaml changed: requirements.yaml has no diff at all.
  expect(plan.diff('requirements.yaml').files).toEqual([])
  expect(plan.diff('register.yaml').files).toEqual(['register.yaml'])
})

test('the arrangement is kept in the plan files (TO #182)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()

  // 1. In the viewer, indent two rows.
  await reg.select('TEC-014')
  await reg.select('TEC-015', ['Shift'])
  await expect(reg.selectedCount).toHaveText('2 selected')
  await reg.indent.click()
  await expect(reg.row('TEC-014')).toHaveAttribute('data-indent', '2')
  await expect(reg.row('TEC-015')).toHaveAttribute('data-indent', '2')
  const arrangement = await reg.outline()
  await expect.poll(() => plan.diff('register.yaml').added.length).toBe(2)

  // git diff register.yaml shows exactly the two changed lines.
  const diff = plan.diff('register.yaml')
  expect(diff.files).toEqual(['register.yaml'])
  expect(diff.removed).toEqual([
    '  - {req: TEC-014, indent: 1, tags: {origin: RFT, category: Technical}}',
    '  - {req: TEC-015, indent: 1, tags: {origin: RFT, category: Technical}}',
  ])
  expect(diff.added).toEqual([
    '  - {req: TEC-014, indent: 2, tags: {origin: RFT, category: Technical}}',
    '  - {req: TEC-015, indent: 2, tags: {origin: RFT, category: Technical}}',
  ])
  expect(plan.diff('requirements.yaml').files).toEqual([])

  // 2. Stop and restart the service: the same arrangement comes back from the files.
  await plan.restart()
  await page.reload()
  await app.waitLoaded()
  await expect(reg.rows.first()).toBeVisible()
  await expect.poll(() => reg.outline()).toEqual(arrangement)
  await expect(reg.row('TEC-014')).toHaveAttribute('aria-level', '3')
  await expect(reg.row('TEC-015')).toHaveAttribute('aria-level', '3')
  // (the clone of the repository and the snapshot built from it are checked by pytest, test_register_files.py)
})

test('one "+ Element" button adds a row of the chosen type (TO #201)', async ({ app, page }) => {
  const reg = new Register(app)
  await reg.open()

  // 1. The type is Requirement at first; the drop-down offers Requirement, Assumption, Title and Note.
  await expect(reg.addType).toHaveValue('requirement')
  await expect(reg.addType.locator('option')).toHaveText(['Requirement', 'Assumption', 'Title', 'Note'])

  // 2. + Element with PRJ-005 selected: a row to type in appears below it at its indent, with focus in its text.
  await reg.select('PRJ-005')
  await reg.add.click()
  const draft = page.getByTestId('register-new-row')
  await expect(draft).toHaveCount(1)
  await expect(draft).toHaveAttribute('data-indent', '2')
  await expect(reg.row('PRJ-005').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-testid', 'register-new-row')
  await expect(reg.newInput).toBeFocused()
  await reg.newInput.fill('Handover shall include the as-built drawings.')
  await reg.newInput.press('Enter')
  await expect(draft).toHaveCount(0)
  const created = reg.rows.filter({ hasText: 'Handover shall include the as-built drawings.' })
  await expect(created).toHaveCount(1)
  await expect(created).toHaveAttribute('data-kind', 'requirement')
  await expect(created).toHaveAttribute('data-indent', '2')
  await expect(created.getByTestId('register-id')).toHaveText('PRJ-011')
  await expect(reg.row('PRJ-005').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-id', 'PRJ-011')

  // 3. Choose Note and add again: the note goes below the selected new requirement; the type stays Note.
  await reg.addType.selectOption('note')
  await reg.add.click()
  await expect(reg.newInput).toBeFocused()
  await reg.newInput.fill('Ask the architect which drawings.')
  await reg.newInput.press('Enter')
  await expect(reg.textRow('note', 'Ask the architect which drawings.')).toHaveCount(1)
  await expect(reg.row('PRJ-011').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-kind', 'note')
  await expect(reg.addType).toHaveValue('note')

  // 4. Clear the selection (Ctrl-click the selected row) and add: the row goes at the end.
  await reg.pick(reg.textRow('note', 'Ask the architect which drawings.'), ['Control'])
  await expect(reg.selectedCount).toHaveText('0 selected')
  await reg.add.click()
  await expect(reg.newInput).toBeFocused()
  await reg.newInput.fill('Last note.')
  await reg.newInput.press('Enter')
  const last = reg.rows.last()
  await expect(last).toHaveAttribute('data-kind', 'note')
  await expect(last).toContainText('Last note.')
  await expect(last).toHaveAttribute('data-indent', '0')
  await expect(reg.rows.nth(-2)).toHaveAttribute('data-id', 'TEC-032')
  await expect.poll(() => reg.fileShape().slice(-1)[0]).toEqual(['note', 'Last note.', 0])
})

test('an empty new row can be dropped (TO #202)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  expect(plan.status()).toBe('')
  const before = await reg.outline()

  await reg.select('COM-001')
  await reg.add.click()
  await expect(page.getByTestId('register-new-row')).toHaveCount(1)
  await expect(reg.newInput).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('register-new-row')).toHaveCount(0)
  expect(await reg.outline()).toEqual(before)
  await page.waitForTimeout(300) // nothing is sent late either
  expect(plan.status()).toBe('')
  expect(await reg.outline()).toEqual(before)
  await expect(page.getByTestId('register-saved')).toHaveCount(0)
})

test('the owner selects and arranges rows from the keyboard (TO #203)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const file = (): string => plan.read('register.yaml')
  const original = file()
  /** Wait for the file to change from `from` (an edit was saved) and return the new text. */
  const changedFrom = async (from: string): Promise<string> => {
    await expect.poll(file).not.toBe(from)
    return file()
  }

  // 1. Shift-click to select three rows, then Ctrl-click one away.
  await reg.select('TEC-014')
  await reg.select('TEC-016', ['Shift'])
  await expect(reg.selectedCount).toHaveText('3 selected')
  await reg.select('TEC-016', ['Control'])
  await expect(reg.selectedCount).toHaveText('2 selected')
  await expect(reg.selected).toHaveCount(2)

  // 2. Each key gives the same register.yaml as the matching button.
  await page.keyboard.press('Tab')
  const indented = await changedFrom(original)
  expect(
    reg
      .fileRows()
      .filter((r) => ['TEC-014', 'TEC-015'].includes(r.value))
      .map((r) => r.indent),
  ).toEqual([2, 2])
  await page.keyboard.press('Shift+Tab')
  expect(await changedFrom(indented)).toBe(original)
  await reg.indent.click() // the button
  expect(await changedFrom(original)).toBe(indented)
  await reg.outdent.click()
  expect(await changedFrom(indented)).toBe(original)

  await page.keyboard.press('Alt+ArrowDown')
  const down = await changedFrom(original)
  await expect(reg.selected).toHaveCount(2)
  await page.keyboard.press('Alt+ArrowUp')
  expect(await changedFrom(down)).toBe(original)
  await page.getByTestId('register-move-down').click() // the button
  expect(await changedFrom(original)).toBe(down)
  await page.getByTestId('register-move-up').click()
  expect(await changedFrom(down)).toBe(original)
  await expect.poll(() => reg.fileShape().length).toBe(47)

  // 3. Edit a cell and press Tab: it moves to the next field and saves; it does not indent the row.
  const input = await reg.openStatementEditor('TEC-020')
  await input.fill('Tab keeps its job in a cell.')
  await input.press('Tab')
  await expect(input).toHaveCount(0)
  await expect.poll(() => plan.read('requirements.yaml')).toContain('Tab keeps its job in a cell.')
  await expect(reg.statement('TEC-020')).toHaveText('Tab keeps its job in a cell.')
  await expect(reg.row('TEC-020')).toHaveAttribute('data-indent', '1')
  expect(file()).toBe(original) // the arrangement is untouched
  // the focus went on to the next field of the row (its first tag cell)
  await expect(reg.tagCell(reg.row('TEC-020'), 'origin').getByTestId('tag-cell')).toBeFocused()
})

test('the owner drags rows by a handle that is easy to find (TO #204)', async ({ app, page, plan }) => {
  // The drags reach from the bottom of the register to the top: with the Text column a quarter of the
  // window wide (#356) the statements wrap, so the window is made tall enough to show every row.
  await page.setViewportSize({ width: 1440, height: 1600 })
  const reg = new Register(app)
  await reg.open()
  const original = plan.read('register.yaml')
  const before = await reg.outline()

  // 1. The handle is at least 14 px: 25% over the first proposal's 11 px.
  const handle = reg.row('COM-001').getByTestId('register-handle')
  const box = (await handle.boundingBox())!
  expect(box.width).toBeGreaterThanOrEqual(14)
  expect(box.height).toBeGreaterThanOrEqual(14)
  expect(await handle.evaluate((e) => parseFloat(getComputedStyle(e).fontSize))).toBeGreaterThanOrEqual(14)

  /** Press the handle of `row` and move the pointer to the gap just above `target`; the button stays down. */
  async function dragTo(row: Locator, target: Locator): Promise<void> {
    const from = (await row.getByTestId('register-handle').boundingBox())!
    await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
    await page.mouse.down()
    const to = (await target.boundingBox())!
    await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2 + 12, { steps: 3 })
    await page.mouse.move(to.x + 60, to.y + 3, { steps: 8 })
  }

  // 2. Drag "Schedule" below "Technical": a drop indicator shows during the drag, and Schedule moves with its nested rows.
  const indicator = page.getByTestId('register-drop-indicator')
  await dragTo(reg.textRow('title', 'Schedule'), reg.row('TEC-001'))
  await expect(indicator).toBeVisible()
  await expect(indicator).toHaveAttribute('data-refused', 'false')
  await page.mouse.up()
  await expect(indicator).toHaveCount(0)
  const moved = [...before]
  const block = moved.splice(
    moved.findIndex(([, v]) => v === 'Schedule'),
    3,
  )
  moved.splice(moved.findIndex(([, v]) => v === 'Technical') + 1, 0, ...block)
  await expect.poll(() => reg.outline()).toEqual(moved)
  await expect.poll(() => reg.fileShape().findIndex(([, v]) => v === 'Schedule')).toBe(moved.findIndex(([, v]) => v === 'Schedule'))
  expect(plan.diff('requirements.yaml').files).toEqual([])
  const afterMove = plan.read('register.yaml')
  expect(afterMove).not.toBe(original)

  // 3. Drag TEC-006 (two levels in) to just below the "Commercial" title: it would be two levels deeper than
  //    the row above, so the drop is refused and nothing changes.
  await dragTo(reg.row('TEC-006'), reg.row('COM-001'))
  await expect(indicator).toBeVisible()
  await expect(indicator).toHaveAttribute('data-refused', 'true')
  await page.mouse.up()
  await expect(indicator).toHaveCount(0)
  await page.waitForTimeout(300)
  expect(plan.read('register.yaml')).toBe(afterMove)
  expect(await reg.outline()).toEqual(moved)
})
