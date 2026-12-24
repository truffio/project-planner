import { expect, test, type App } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

async function showSourceColumn(app: App): Promise<void> {
  await app.menu('view', 'columns')
  await app.page.getByTestId('column-source-check').check()
  await app.page.getByTestId('columns-apply').click()
  await expect(app.page.getByTestId('columns-dialog')).toHaveCount(0)
}

test('source column and details (TO #53)', async ({ app, page, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  await showSourceColumn(app)

  // Each sized task reads 'from brief', 'proposed' or 'confirmed' (renovation README).
  const expected: Record<string, string> = {
    'T-SURVEY': 'from brief',
    'T-PERMIT-WAIT': 'from brief',
    'T-INSPECT': 'from brief',
    'T-PERMIT-APP': 'proposed',
    'T-DEMO': 'proposed',
    'T-REWIRE': 'proposed',
    'T-PLASTER': 'proposed',
    'T-PAINT': 'proposed',
    'T-CLEAN': 'proposed',
    'T-PLUMB': 'confirmed',
  }
  for (const [id, text] of Object.entries(expected)) await expect(app.cell(id, 'source'), id).toHaveText(text)
  await expect(app.cell('G-WORKS', 'source')).toHaveText('') // groups carry none
  await expect(page).toHaveScreenshot('wbs-source-column.png', { mask: app.volatile })

  // Double-click a source-derived task: the document and section or quotation.
  await app.row('T-SURVEY').dblclick()
  const panel = page.getByTestId('details-panel')
  await expect(panel).toBeVisible()
  await expect(page.getByTestId('details-input-sizing')).toContainText('from the brief')
  await expect(page.getByTestId('details-input-sizing')).toContainText('brief.md §3')
  await expect(page.getByTestId('details-input-sizing')).toContainText('a two-day survey')
  await page.getByTestId('details-close').click()

  // A proposed task: the proposer.
  await app.row('T-DEMO').dblclick()
  await expect(page.getByTestId('details-input-sizing')).toContainText('proposed by estimator-agent')
  await expect(page.getByTestId('details-input-sizing')).toContainText('not from the brief')
  await page.keyboard.press('Escape')

  // A confirmed one: who confirmed and when.
  await app.row('T-PLUMB').dblclick()
  await expect(page.getByTestId('details-input-sizing')).toContainText('confirmed by owner')
  await expect(page.getByTestId('details-input-sizing')).toContainText('15 Feb 2027')
  // The dependency and the staffing carry their marks too.
  await expect(page.getByTestId('details-input-depends')).toContainText('proposed by planner-agent')
  await page.keyboard.press('Escape')
  await app.row('T-PAINT').dblclick()
  await expect(page.getByTestId('details-input-people')).toContainText('confirmed by owner')
  await page.keyboard.press('Escape')
  await app.row('T-PLASTER').dblclick()
  await expect(page.getByTestId('details-inputs')).toContainText('proposed by staffing-agent')
  await page.keyboard.press('Escape')

  // Assumptions and requirements carry the marking as well: it is in the snapshot (the register's own
  // marking is the next test).
  const snap = await plan.snapshot()
  const kinds = new Set(snap.requirements.records.map((r: any) => r.provenance?.kind))
  expect(kinds.has('proposed')).toBe(true)
})

// PRODUCT BUG (reported by R14): TO #53 says assumptions and requirements carry the "proposed" marking. The old
// requirements view showed it on each record; the register shows no provenance in its rows, and in the
// editable details panel the Source line is a text box for `provenance.ref` that replaces the marking
// (DetailsPanel draws the field editor instead of the entries, so "proposed by survey-agent" never shows;
// for a record with no ref the box is empty). So a proposed requirement cannot be told from a sourced one
// in the register. Steps: open View > Requirements on `renovation`, select L0-ASM-001 (proposed by survey-agent).
test.fail('assumptions and requirements carry the proposed marking in the register (BUG #227: the editable panel hides it)', async ({ app, page }) => {
  await app.open({ view: 'requirements' })
  await page.locator('[data-testid="register-row"][data-id="L0-ASM-001"]').click({ button: 'right', position: { x: 60, y: 12 } })
  await page.getByTestId('register-menu-details').click()
  await expect(page.getByTestId('details-panel')).toHaveAttribute('data-row', 'L0-ASM-001')
  await expect(page.getByTestId('details-field-source')).toContainText('proposed')
  await page.locator('[data-testid="register-row"][data-id="L1-ELEC-002"]').click({ position: { x: 60, y: 12 } })
  await expect(page.getByTestId('details-panel')).toHaveAttribute('data-row', 'L1-ELEC-002')
  await expect(page.getByTestId('details-field-source')).toContainText('proposed')
})

test('confirming a value (TO #54)', async ({ app, plan }) => {
  await app.open({ view: 'wbs-gantt' })
  await showSourceColumn(app)
  await expect(app.cell('T-PERMIT-APP', 'source')).toHaveText('proposed')

  // Mark the proposed estimate confirmed by the owner in the file; save. The viewer follows by itself.
  plan.edit(
    'wbs/10-preparation.yaml',
    /effort: \{kind: proposed, by: planner-agent\}/,
    'effort: {kind: confirmed, by: owner, date: 2027-02-20}',
  )
  await expect(app.cell('T-PERMIT-APP', 'source')).toHaveText('confirmed')
  await expect(app.cell('T-DEMO', 'source')).toHaveText('proposed') // nothing else changed
  const confirmed = (await plan.snapshot()).rows.find((r: any) => r.id === 'T-PERMIT-APP')
  expect(confirmed.inputs.sizing.provenance.kind).toBe('confirmed')

  // The toolkit never turns a proposed value into a source-derived one by itself: a proposed value that
  // is the same as the brief's ("a two-day survey") stays 'proposed'.
  plan.edit(
    'wbs/10-preparation.yaml',
    /duration: \{kind: source, ref: "brief.md §3", quote: "a two-day survey"\}/,
    'duration: {kind: proposed, by: planner-agent}',
  )
  await expect(app.cell('T-SURVEY', 'source')).toHaveText('proposed')
  const survey = (await plan.snapshot()).rows.find((r: any) => r.id === 'T-SURVEY')
  expect(survey.inputs.sizing.qty.value).toBe('2')
  expect(survey.inputs.sizing.provenance.kind).toBe('proposed')
  // and the other direction: a source claim stays as written
  await expect(app.cell('T-PERMIT-WAIT', 'source')).toHaveText('from brief')
})
