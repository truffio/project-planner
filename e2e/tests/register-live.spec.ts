// The register follows the plan files: columns, tags and statements written by an agent show within
// seconds, and an owner's edit that clashes with an agent's change is not lost. Procedures:
// docs/test-procedures-register.md (#162, #163, #165, #171).
import { expect, test } from '../helpers/fixtures'
import { recordText, Register } from '../helpers/register'

test.use({ fixture: 'register' })

const WITHIN = 5000

test('columns and tags written by an agent appear in the register (TO #185)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  await expect(page.getByTestId('register-column')).toHaveCount(2)

  // An agent writes a new column and a tag into register.yaml, on disk.
  const original = plan.read('register.yaml')
  const withColumn = original
    .replace(/(  - \{id: category, name: Category\})(\r?\n)/, '$1$2  - {id: phase, name: Phase}$2')
    .replace('- {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}', '- {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial, phase: A}}')
  expect(withColumn).not.toBe(original)
  const started = Date.now()
  await plan.agentWrite('register.yaml', withColumn)

  // Within 5 s the column appears in the declared order, with the value.
  const headers = page.getByTestId('register-column')
  await expect(headers).toHaveCount(3, { timeout: WITHIN })
  await expect(headers.evaluateAll((els) => els.map((e) => e.getAttribute('data-column')))).resolves.toEqual(['origin', 'category', 'phase'])
  await expect(headers.nth(2).getByTestId('column-name')).toHaveText('Phase')
  await expect(reg.tagCell(reg.row('COM-001'), 'phase')).toHaveText('A', { timeout: WITHIN })
  expect(Date.now() - started).toBeLessThan(WITHIN)
  await expect(reg.tagCell(reg.row('COM-002'), 'phase')).toHaveText('')

  // The value can then be edited in the viewer.
  const cell = reg.tagCell(reg.row('COM-001'), 'phase')
  await reg.settled(async () => {
    await cell.getByTestId('tag-cell').click()
    const input = cell.getByTestId('tag-input')
    await expect(input).toBeFocused()
    await input.fill('B')
    await input.press('Enter')
    await expect(input).toHaveCount(0)
  })
  await expect(cell).toHaveText('B')
  expect(reg.fileRows().find((r) => r.value === 'COM-001')!.tags).toEqual({ origin: 'RFT', category: 'Commercial', phase: 'B' })
  // The agent's column is kept, and the viewer wrote only the one changed row (against the committed file:
  // the column line and the row are the only differences).
  const diff = plan.diff('register.yaml')
  expect(diff.removed).toEqual(['  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial}}'])
  expect(diff.added).toEqual(['  - {id: phase, name: Phase}', '  - {req: COM-001, indent: 1, tags: {origin: RFT, category: Commercial, phase: B}}'])
})

test('a change by an agent shows in the register (TO #188)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()

  // PRJ-004 selected: its panel is open.
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
  await expect(reg.panelField('statement')).toHaveValue('Phase A shall be complete within six weeks of contract award.')

  // An agent rewrites PRJ-004's statement on disk: the row and the panel show it within 5 s.
  const started = Date.now()
  await plan.agentEdit('requirements.yaml', 'Phase A shall be complete within six weeks of contract award.', 'Phase A shall be complete within eight weeks of contract award.')
  await expect(reg.statement('PRJ-004')).toHaveText('Phase A shall be complete within eight weeks of contract award.', { timeout: WITHIN })
  await expect(reg.panelField('statement')).toHaveValue('Phase A shall be complete within eight weeks of contract award.', { timeout: WITHIN })
  expect(Date.now() - started).toBeLessThan(WITHIN)

  // The same for TEC-012 while it is not selected: its row changes, and its panel shows the text when it is opened.
  const started2 = Date.now()
  await plan.agentEdit('requirements.yaml', 'The entrance shall be step-free.', 'The main entrance shall be step-free and have automatic doors.')
  await expect(reg.statement('TEC-012')).toHaveText('The main entrance shall be step-free and have automatic doors.', { timeout: WITHIN })
  expect(Date.now() - started2).toBeLessThan(WITHIN)
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004') // the selection did not move
  await reg.select('TEC-012')
  await expect(reg.panelField('statement')).toHaveValue('The main entrance shall be step-free and have automatic doors.')
  // and the first change is still there
  await expect(reg.statement('PRJ-004')).toHaveText('Phase A shall be complete within eight weeks of contract award.')
})

test('an edit that clashes with an agent\'s change is not lost (TO #193)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const agentText = 'Phase A shall be complete within eight weeks of contract award.'
  const ownerText = 'Phase A shall be complete within four weeks of contract award.'

  // PRJ-004 is being edited in its row ...
  const input = await reg.openStatementEditor('PRJ-004')
  await input.fill(ownerText)
  // ... the agent changes its statement on disk ...
  await plan.agentEdit('requirements.yaml', 'Phase A shall be complete within six weeks of contract award.', agentText)
  await expect(input).toHaveValue(ownerText) // the text being typed is not overwritten
  // ... and the owner then saves their own statement.
  const answer = page.waitForResponse((r) => r.url().endsWith('/api/edit') && r.request().method() === 'POST')
  await input.press('Enter')
  const response = await answer
  expect(response.status()).toBe(409)
  const body = JSON.stringify(await response.json())
  expect(body).toContain(ownerText) // yours
  expect(body).toContain(agentText) // theirs

  // The file and the view hold the agent's text; the viewer says so, naming PRJ-004, with the owner's text and Copy.
  expect(recordText(plan.read('requirements.yaml'), 'PRJ-004')).toContain(agentText)
  expect(recordText(plan.read('requirements.yaml'), 'PRJ-004')).not.toContain(ownerText)
  await expect(reg.statement('PRJ-004')).toHaveText(agentText)
  const banner = page.getByTestId('register-conflict')
  await expect(banner).toHaveCount(1)
  await expect(banner).toContainText('PRJ-004')
  await expect(banner).toContainText('was changed by someone else')
  await expect(page.getByTestId('register-conflict-yours')).toHaveText(ownerText)
  await expect(page.getByTestId('register-conflict-copy')).toBeVisible()
  await expect(reg.panelField('statement')).toHaveValue(agentText)

  // Copy puts the owner's text on the clipboard; dismissing removes the message.
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.getByTestId('register-conflict-copy').click()
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(ownerText)
  await page.getByTestId('register-conflict-dismiss').click()
  await expect(banner).toHaveCount(0)
})

test('the row and the details panel always agree (TO #206)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  await reg.open()
  const same = async (text: string): Promise<void> => {
    await expect(reg.statement('PRJ-004')).toHaveText(text)
    await expect(reg.panelField('statement')).toHaveValue(text)
  }
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
  await same('Phase A shall be complete within six weeks of contract award.')

  // Edit the statement in the row ...
  await reg.editStatement('PRJ-004', 'Phase A shall be complete within five weeks of contract award.')
  await same('Phase A shall be complete within five weeks of contract award.')

  // ... then in the panel ...
  await reg.settled(async () => {
    const statement = reg.panelField('statement')
    await statement.fill('Phase A shall be complete within four weeks of contract award.')
    await statement.press('Tab')
  })
  await same('Phase A shall be complete within four weeks of contract award.')
  expect(recordText(plan.read('requirements.yaml'), 'PRJ-004')).toContain('four weeks')

  // ... then as an agent, on disk.
  await plan.agentEdit('requirements.yaml', 'Phase A shall be complete within four weeks of contract award.', 'Phase A shall be complete within eight weeks of contract award.')
  await same('Phase A shall be complete within eight weeks of contract award.')

  // The ID is not editable in the panel.
  const id = page.getByTestId('details-field-id')
  await expect(id).toContainText('PRJ-004')
  await expect(id.locator('input, textarea, select')).toHaveCount(0)
})
