// Fields of the register: tag columns and tags, the requirement statement and the details panel, new and
// deleted requirements, tag suggestions. Procedures: docs/test-procedures-register.md (#162, #163, #164,
// #171, #172).
import { expect, test } from '../helpers/fixtures'
import { parseRegisterColumns, recordLines, recordText, Register } from '../helpers/register'

test.use({ fixture: 'register' })

/** The ids of the tag columns in the header, left to right. */
async function headerColumns(reg: Register): Promise<string[]> {
  return reg.page.getByTestId('register-column').evaluateAll((els) => els.map((e) => e.getAttribute('data-column') ?? ''))
}

/** Set a tag in a cell: click it, type, Enter. */
async function setTag(reg: Register, row: ReturnType<Register['row']>, column: string, value: string): Promise<void> {
  const cell = reg.tagCell(row, column)
  await cell.getByTestId('tag-cell').click()
  const input = cell.getByTestId('tag-input')
  await expect(input).toBeFocused()
  await input.fill(value)
  await input.press('Enter')
  await expect(input).toHaveCount(0)
}

test('the owner defines columns and tags any row (TO #183)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const requirementsBefore = plan.read('requirements.yaml')
  const header = (id: string) => page.locator(`[data-testid="register-column"][data-column="${id}"]`)

  // 1. Click + in the header and add "Responsible": the column is added last.
  await page.getByTestId('column-add').click()
  await expect(page.getByTestId('column-add-dialog')).toBeVisible()
  await page.getByTestId('column-add-name').fill('Responsible')
  await page.getByTestId('column-add-confirm').click()
  await expect(page.getByTestId('column-add-dialog')).toHaveCount(0)
  await expect.poll(() => headerColumns(reg)).toEqual(['origin', 'category', 'responsible'])
  await expect(header('responsible').getByTestId('column-name')).toHaveText('Responsible')
  await expect.poll(() => parseRegisterColumns(plan.read('register.yaml'))).toEqual([
    { id: 'origin', name: 'Origin' },
    { id: 'category', name: 'Category' },
    { id: 'responsible', name: 'Responsible' },
  ])

  // 2. Rename it "Owner" from the header menu, then move it left.
  await header('responsible').getByTestId('column-menu-button').click()
  await page.getByTestId('column-rename').click()
  const rename = page.getByTestId('column-rename-input')
  await expect(rename).toBeFocused()
  await rename.fill('Owner')
  await rename.press('Enter')
  await expect(header('responsible').getByTestId('column-name')).toHaveText('Owner')
  await header('responsible').getByTestId('column-menu-button').click()
  await page.getByTestId('column-move-left').click()
  await expect.poll(() => headerColumns(reg)).toEqual(['origin', 'responsible', 'category'])
  await expect.poll(() => parseRegisterColumns(plan.read('register.yaml'))).toEqual([
    { id: 'origin', name: 'Origin' },
    { id: 'responsible', name: 'Owner' },
    { id: 'category', name: 'Category' },
  ])
  // the first column cannot go further left, the last not right
  await header('origin').getByTestId('column-menu-button').click()
  await expect(page.getByTestId('column-move-left')).toBeDisabled()
  await page.keyboard.press('Escape')

  // 3. Type "Ana" on a requirement, "City" on a title and "x" on a note.
  const com001 = reg.row('COM-001')
  const commercial = reg.textRow('title', 'Commercial')
  const note = reg.textRow('note', 'Clarify the retention percentage with the city before bidding.')
  await setTag(reg, com001, 'responsible', 'Ana')
  await setTag(reg, commercial, 'responsible', 'City')
  await setTag(reg, note, 'responsible', 'x')
  await expect(reg.tagCell(com001, 'responsible')).toHaveText('Ana')
  await expect(reg.tagCell(commercial, 'responsible')).toHaveText('City')
  await expect(reg.tagCell(note, 'responsible')).toHaveText('x')
  await expect
    .poll(() =>
      reg
        .fileRows()
        .filter((r) => r.tags.responsible !== undefined)
        .map((r) => [r.value, r.tags.responsible]),
    )
    .toEqual([
      ['Commercial', 'City'],
      ['COM-001', 'Ana'],
      ['Clarify the retention percentage with the city before bidding.', 'x'],
    ])

  // Change one and clear one: the cleared cell is empty and its tag is gone from the file.
  await setTag(reg, com001, 'responsible', 'Ben')
  await setTag(reg, note, 'responsible', '')
  await expect(reg.tagCell(com001, 'responsible')).toHaveText('Ben')
  await expect(reg.tagCell(note, 'responsible')).toHaveText('')
  await expect(reg.tagCell(commercial, 'responsible')).toHaveText('City')
  await expect
    .poll(() =>
      reg
        .fileRows()
        .filter((r) => r.tags.responsible !== undefined)
        .map((r) => [r.value, r.tags.responsible]),
    )
    .toEqual([
      ['Commercial', 'City'],
      ['COM-001', 'Ben'],
    ])
  // the other tags are untouched, and requirements.yaml is unchanged
  expect(reg.fileRows().find((r) => r.value === 'COM-002')!.tags).toEqual({ origin: 'RFT', category: 'Commercial' })
  expect(plan.read('requirements.yaml')).toBe(requirementsBefore)
  expect(plan.diff('requirements.yaml').files).toEqual([])
})

test('removing a column removes only its tags (TO #184)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const original = plan.read('register.yaml')
  const category = page.locator('[data-testid="register-column"][data-column="category"]')

  // Cancel changes nothing.
  await category.getByTestId('column-menu-button').click()
  await page.getByTestId('column-remove').click()
  await expect(page.getByTestId('column-remove-dialog')).toBeVisible()
  await expect(page.getByTestId('column-remove-body')).toContainText('Its values are removed from')
  await page.getByTestId('column-remove-cancel').click()
  await expect(page.getByTestId('column-remove-dialog')).toHaveCount(0)
  await expect(category).toHaveCount(1)
  await page.waitForTimeout(300)
  expect(plan.read('register.yaml')).toBe(original)
  expect(plan.status()).toBe('')

  // Confirm removes the column and its tags.
  await category.getByTestId('column-menu-button').click()
  await page.getByTestId('column-remove').click()
  await page.getByTestId('column-remove-confirm').click()
  await expect(page.getByTestId('column-remove-dialog')).toHaveCount(0)
  await expect(category).toHaveCount(0)
  await expect.poll(() => headerColumns(reg)).toEqual(['origin'])
  await expect.poll(() => parseRegisterColumns(plan.read('register.yaml'))).toEqual([{ id: 'origin', name: 'Origin' }])

  // Every other line of register.yaml is unchanged: only the lines that named the column are rewritten.
  await expect.poll(() => plan.diff('register.yaml').removed.length).toBeGreaterThan(1)
  const diff = plan.diff('register.yaml')
  const named = original.split('\n').map((l) => l.replace(/\r$/, '')).filter((l) => /category/.test(l))
  expect(named.length).toBeGreaterThan(30)
  expect(diff.removed).toEqual(named)
  expect(diff.added.length).toBe(named.length - 1) // the column's own line has no successor
  expect(diff.added.some((l) => /category/.test(l))).toBe(false)
  expect(plan.diff('requirements.yaml').files).toEqual([])
  const rowsAfter = reg.fileRows()
  expect(rowsAfter.length).toBe(47)
  expect(rowsAfter.every((r) => r.tags.category === undefined)).toBe(true)
  expect(rowsAfter.find((r) => r.value === 'COM-001')!.tags).toEqual({ origin: 'RFT' })

  // Empty cells show nothing, with no warning icon.
  const empty = reg.tagCell(reg.row('ASM-001'), 'origin')
  await expect(empty).toHaveText('')
  await expect(empty.locator('svg, img, [role="img"], .warn, .warning')).toHaveCount(0)
  await expect(reg.view.locator('[role="img"], .warn, .warning, .alert')).toHaveCount(0)
})

test('the owner corrects a requirement in the register (TO #186)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const requirementsBefore = plan.read('requirements.yaml')
  const entry = recordLines(requirementsBefore, 'PRJ-004')
  const statement = 'Phase A shall be complete within five weeks of contract award.'

  // The statement in the row, then the status and the requirement type in the panel.
  await reg.editStatement('PRJ-004', statement)
  await expect(reg.statement('PRJ-004')).toHaveText(statement)
  await expect(reg.panelField('statement')).toHaveValue(statement)
  const status = reg.panelField('status')
  await status.fill('Draft')
  await status.press('Tab') // leaving the field saves it
  const type = reg.panelField('requirement_type')
  await type.fill('Performance')
  await type.press('Tab')
  await expect.poll(() => plan.diff('requirements.yaml').added.join('\n')).toMatch(/Performance/)
  await expect.poll(() => plan.diff('requirements.yaml').added.join('\n')).toMatch(/Draft/)

  // Reload: the values persist.
  await page.reload()
  await app.waitLoaded()
  await expect(reg.statement('PRJ-004')).toHaveText(statement)
  await reg.select('PRJ-004')
  await expect(reg.panelField('status')).toHaveValue('Draft')
  await expect(reg.panelField('requirement_type')).toHaveValue('Performance')
  await expect(reg.panelField('statement')).toHaveValue(statement)

  // git diff touches only the lines of PRJ-004's entry in requirements.yaml (and nothing else).
  const diff = plan.diff()
  expect(diff.files).toEqual(['requirements.yaml'])
  expect(diff.hunks.length).toBeGreaterThan(0)
  for (const h of diff.hunks) {
    expect(h.oldStart, 'a change before the entry').toBeGreaterThanOrEqual(entry.first)
    expect(h.oldStart + Math.max(h.oldCount, 1) - 1, 'a change after the entry').toBeLessThanOrEqual(entry.last)
  }
  expect(diff.added.join('\n')).toContain('five weeks')
  expect(diff.added.join('\n')).toContain('status: Draft')
  expect(diff.added.join('\n')).toContain('requirement_type: Performance')
  expect(diff.removed.join('\n')).toContain('status: Approved')
  expect(diff.removed.join('\n')).toContain('requirement_type: Constraint')
  expect(diff.removed.join('\n')).not.toContain('PRJ-005')
})

test('a requirement\'s ID cannot be changed (TO #187)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const before = plan.read('requirements.yaml')
  const registerBefore = plan.read('register.yaml')

  // 1. In the row: a double-click on the ID or the click-through to the tag cells never opens an editor on it.
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
  await reg.row('PRJ-004').getByTestId('register-id').dblclick()
  await expect(reg.row('PRJ-004').locator('input, textarea')).toHaveCount(0)
  await page.keyboard.type('X')
  await expect(reg.row('PRJ-004').locator('input, textarea')).toHaveCount(0)
  // ... nor in the panel: the ID is text with a lock, no field.
  const idField = page.getByTestId('details-field-id')
  await expect(idField).toContainText('PRJ-004')
  await expect(idField.locator('input, textarea, select, [contenteditable="true"]')).toHaveCount(0)
  await expect(idField.getByTestId('details-locked')).toBeVisible()

  // 2. Send set_field {field: id} to /api/edit from the page (it has the session token): 400, file unchanged.
  const answer = await page.evaluate(async () => {
    const token = document.querySelector('meta[name="planner-edit-token"]')?.getAttribute('content') ?? ''
    const snap = await (await fetch('/api/snapshot')).json()
    const record = snap.requirements.records.find((r: { id: string }) => r.id === 'PRJ-004')
    const res = await fetch('/api/edit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ token, op: 'set_field', id: 'PRJ-004', fingerprint: record.fingerprint, field: 'id', value: 'PRJ-099' }),
    })
    return { status: res.status, body: await res.json().catch(() => null) }
  })
  expect(answer.status).toBe(400)
  expect(JSON.stringify(answer.body)).toContain('FIELD_LOCKED')
  expect(plan.read('requirements.yaml')).toBe(before)
  expect(plan.read('register.yaml')).toBe(registerBefore)
  expect(plan.status()).toBe('')
})

test('the owner writes a new requirement where it belongs (TO #189)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()

  // Select TEC-013, choose Requirement, + Element, type a statement, Enter: TEC-033 (TEC-031 and TEC-032 exist).
  const statement = 'Bicycle parking shall be provided for twenty bicycles.'
  await reg.select('TEC-013')
  await reg.addElement('requirement', statement)
  const created = reg.rows.filter({ hasText: statement })
  await expect(created.getByTestId('register-id')).toHaveText('TEC-033')
  await expect(reg.row('TEC-013').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-id', 'TEC-033')
  await expect(reg.row('TEC-033')).toHaveAttribute('data-indent', '1')
  // The panel opens on it: set its level there.
  await expect(reg.panel).toHaveAttribute('data-row', 'TEC-033')
  const level = reg.panelField('level')
  await level.fill('L1')
  await level.press('Tab')
  await expect.poll(() => plan.read('requirements.yaml')).toMatch(/id: TEC-033[\s\S]*level: L1/)

  // Reload: still TEC-033, below TEC-013 at the same indent.
  await page.reload()
  await app.waitLoaded()
  await expect(reg.row('TEC-033')).toBeVisible()
  await expect(reg.row('TEC-013').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-id', 'TEC-033')
  await expect(reg.row('TEC-033')).toHaveAttribute('data-indent', '1')
  await expect(reg.statement('TEC-033')).toHaveText(statement)
  // It is in requirements.yaml and placed in register.yaml.
  const requirements = plan.read('requirements.yaml')
  expect(requirements).toContain('id: TEC-033')
  expect(requirements).toContain(statement)
  const record = requirements.slice(requirements.indexOf('id: TEC-033'))
  expect(record).toMatch(/level: L1/)
  const rows = reg.fileRows()
  const at = rows.findIndex((r) => r.value === 'TEC-033')
  expect(rows[at - 1]!.value).toBe('TEC-013')
  expect(rows[at]!.indent).toBe(1)

  // Choosing Assumption gives ASM-003, stored with kind: assumption and shown with the assumption marker.
  await reg.select('ASM-002')
  await reg.addElement('assumption', 'Planning permission is granted before the works start.')
  const assumption = reg.rows.filter({ hasText: 'Planning permission is granted before the works start.' })
  await expect(assumption.getByTestId('register-id')).toHaveText('ASM-003')
  await expect(assumption.getByTestId('register-assumption-marker')).toBeVisible()
  await expect.poll(() => plan.read('requirements.yaml')).toMatch(/id: ASM-003\s+kind: assumption/)
  await expect(reg.row('ASM-002').locator('xpath=following-sibling::*[1]')).toHaveAttribute('data-id', 'ASM-003')
})

test('the owner deletes a requirement after confirming (TO #190)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const dialog = page.getByTestId('delete-dialog')

  // Select PRJ-010 and click "Delete requirement…": the dialog names it; Cancel changes nothing.
  await reg.select('PRJ-010')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-010')
  await page.getByTestId('details-delete').click()
  await expect(dialog).toBeVisible()
  await expect(page.getByTestId('delete-title')).toHaveText('Delete PRJ-010?')
  await expect(page.getByTestId('delete-body')).toContainText('Weekly progress reports shall go to the city architect.')
  await page.getByTestId('delete-cancel').click()
  await expect(dialog).toHaveCount(0)
  await expect(reg.row('PRJ-010')).toHaveCount(1)
  await page.waitForTimeout(300)
  expect(plan.status()).toBe('')

  // Repeat and confirm: PRJ-010 is gone from both files and listed in retired_ids.
  await page.getByTestId('details-delete').click()
  await expect(page.getByTestId('delete-title')).toHaveText('Delete PRJ-010?')
  await page.getByTestId('delete-confirm').click()
  await expect(dialog).toHaveCount(0)
  await expect(reg.row('PRJ-010')).toHaveCount(0)
  await expect.poll(() => plan.read('requirements.yaml')).not.toContain('id: PRJ-010')
  await expect.poll(() => plan.read('register.yaml')).not.toContain('req: PRJ-010')
  expect(plan.read('register.yaml')).toMatch(/retired_ids:\s*\[[^\]]*PRJ-010[^\]]*\]/)
  expect(plan.read('requirements.yaml')).not.toContain('Weekly progress reports')

  // A new requirement under PRJ-005 is PRJ-011, not PRJ-010.
  await reg.select('PRJ-005')
  await reg.addElement('requirement', 'Progress shall be reported to the owner every month.')
  const created = reg.rows.filter({ hasText: 'Progress shall be reported to the owner every month.' })
  await expect(created.getByTestId('register-id')).toHaveText('PRJ-011')
  await expect.poll(() => plan.read('requirements.yaml')).toContain('id: PRJ-011')
  expect(plan.read('requirements.yaml')).not.toContain('id: PRJ-010')
})

test('the owner fixes wording in the row and other fields in the panel (TO #205)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const original = plan.read('requirements.yaml')
  const text = 'Phase A shall be complete within six weeks of contract award.'

  // 1. Double-click PRJ-004's text, type, then press Esc: the text is restored and nothing is saved.
  const first = await reg.openStatementEditor('PRJ-004')
  await first.fill('Something else entirely.')
  await first.press('Escape')
  await expect(first).toHaveCount(0)
  await expect(reg.statement('PRJ-004')).toHaveText(text)
  await expect(reg.panel).toBeVisible() // Esc ends the edit; the panel stays
  await page.waitForTimeout(300)
  expect(plan.read('requirements.yaml')).toBe(original)

  // 2. Do it again and press Enter: it is saved.
  await reg.editStatement('PRJ-004', 'Phase A shall be complete within five weeks of award.')
  await expect(reg.statement('PRJ-004')).toHaveText('Phase A shall be complete within five weeks of award.')
  await expect.poll(() => plan.read('requirements.yaml')).toContain('Phase A shall be complete within five weeks of award.')

  // 3. Select the row, change Status in the panel and Tab out: it is saved when the field is left.
  const status = reg.panelField('status')
  await expect(status).toHaveValue('Approved')
  await status.fill('Draft')
  await page.waitForTimeout(300)
  expect(recordText(plan.read('requirements.yaml'), 'PRJ-004')).not.toContain('status: Draft') // not yet: the field is still being edited
  await status.press('Tab')
  await expect.poll(() => recordText(plan.read('requirements.yaml'), 'PRJ-004')).toContain('status: Draft')

  // 4. Press ✕: the panel closes. (It offers Delete requirement… while open.)
  await expect(page.getByTestId('details-delete')).toHaveText('Delete requirement…')
  await page.getByTestId('details-close').click()
  await expect(reg.panel).toHaveCount(0)
})

test('tag cells suggest the values already used in their column (TO #207)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const suggestions = page.getByTestId('tag-suggestions')
  const cell = (id: string, column: string) => reg.tagCell(reg.row(id), column)
  const open = async (id: string, column: string) => {
    await cell(id, column).getByTestId('tag-cell').click()
    const input = cell(id, column).getByTestId('tag-input')
    await expect(input).toBeFocused()
    return input
  }

  // Origin has the values RFT and Design; Category includes "Commercial". ASM-001 has no Origin yet.
  await expect(cell('ASM-001', 'origin')).toHaveText('')

  // 1. Type "D" in the empty Origin cell: it suggests Design; choosing it fills the cell.
  const input = await open('ASM-001', 'origin')
  await input.pressSequentially('D')
  await expect(suggestions).toBeVisible()
  await expect(page.getByTestId('tag-suggestion')).toHaveText(['Design'])
  await page.getByTestId('tag-suggestion').first().click()
  await expect(cell('ASM-001', 'origin')).toHaveText('Design')
  await expect.poll(() => reg.fileRows().find((r) => r.value === 'ASM-001')!.tags.origin).toBe('Design')

  // 2. Type "Co" in Origin: nothing is suggested from Category ("Commercial" is another column's value).
  const second = await open('ASM-002', 'origin')
  await second.pressSequentially('Co')
  await expect(second).toHaveValue('Co')
  await expect(suggestions).toHaveCount(0)
  await second.fill('')
  await second.press('Escape') // no change
  await expect(cell('ASM-002', 'origin')).toHaveText('')

  // 3. Type "Owner review" in Origin and press Enter: accepted as typed.
  const third = await open('ASM-002', 'origin')
  await third.pressSequentially('Owner review')
  await expect(suggestions).toHaveCount(0)
  await third.press('Enter')
  await expect(cell('ASM-002', 'origin')).toHaveText('Owner review')
  await expect.poll(() => reg.fileRows().find((r) => r.value === 'ASM-002')!.tags.origin).toBe('Owner review')
  // and it is now one of the values the column suggests
  const fourth = await open('PRJ-001', 'origin')
  await fourth.fill('')
  await fourth.pressSequentially('Ow')
  await expect(page.getByTestId('tag-suggestion')).toHaveText(['Owner review'])
  await fourth.press('Escape')
})

// Found by R14 (a spurious 409): a panel field focused right after a save of the same record, and left
// after the next snapshot had arrived, was refused as a conflict with "someone else". The edit client
// forgot the owner's own fingerprint change once a snapshot arrived; it now keeps it (stores/edits.ts).
test('a panel field edited right after a save in the same record is not refused as a conflict', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  // 1. Save PRJ-004's statement in its row (Enter); do not wait for the snapshot.
  const input = await reg.openStatementEditor('PRJ-004')
  await input.fill('Phase A shall be complete within five weeks of award.')
  await input.press('Enter')
  await expect(input).toHaveCount(0)
  // 2. Straight away, focus Status in the panel and type; the snapshot of the first save arrives meanwhile.
  const status = reg.panelField('status')
  await status.fill('Draft')
  await page.waitForTimeout(1500)
  await status.press('Tab')
  // Expected: saved, no message. Actual: the conflict banner names PRJ-004 and the file keeps `status: Approved`.
  await expect(page.getByTestId('register-conflict')).toHaveCount(0)
  await expect.poll(() => recordText(plan.read('requirements.yaml'), 'PRJ-004')).toContain('status: Draft')
})

test('the owner edits a requirement\'s tags in the details panel (#357)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  // 1. Open PRJ-004's details: one text box per column, with the row's values.
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
  const category = page.getByTestId('tag-editor-category')
  await expect(category).toHaveValue('Project')
  await expect(page.getByTestId('tag-editor-origin')).toHaveValue('RFT')
  // 2. Change Category and leave the box: register.yaml has it and the row shows it.
  await category.fill('Schedule')
  await category.press('Tab')
  await expect.poll(() => plan.read('register.yaml')).toMatch(/req: PRJ-004.*category: Schedule/)
  await expect(reg.row('PRJ-004').locator('[data-testid="register-tag"][data-column="category"]')).toHaveText('Schedule')
  // 3. Empty Origin and press Enter: the tag is cleared.
  const origin = page.getByTestId('tag-editor-origin')
  await origin.fill('')
  await origin.press('Enter')
  await expect.poll(() => plan.read('register.yaml').split('\n').find((l) => l.includes('req: PRJ-004')) ?? '').not.toContain('origin:')
})
