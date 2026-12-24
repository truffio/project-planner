// The requirements register as a read: rows as arranged, titles and notes, the details panel, and what
// is no longer there (tasks, coverage, links). Procedures: docs/test-procedures-register.md (#159, #166,
// #167). Replaces requirements.spec.ts (the old tree of the ReqViewer, removed by D48 and D49).
import { expect, test } from '../helpers/fixtures'
import { Register, shape } from '../helpers/register'

test.describe('register fixture', () => {
  test.use({ fixture: 'register' })

  test('the register shows requirements, titles and notes as arranged (TO #174)', async ({ app, page, plan }) => {
    const reg = new Register(app)
    await reg.open()

    // The register as the owner reviews it against the S8 wireframe (nothing selected yet).
    await expect(page).toHaveScreenshot('register.png', { mask: app.volatile })

    // 1. The rows match register.yaml in order and indent (aria-level = indent + 1); TEC-031 and TEC-032
    //    have no row yet and come last, unindented.
    const fileRows = reg.fileRows()
    expect(fileRows.length).toBe(47)
    const shown = await reg.lines()
    const expected = [...shape(fileRows), ['req', 'TEC-031', 0], ['req', 'TEC-032', 0]]
    expect(shown.map((l) => [l.kind === 'requirement' || l.kind === 'assumption' ? 'req' : l.kind, l.id || l.text, l.indent])).toEqual(expected)
    expect(await reg.levels()).toEqual(shown.map((l) => l.indent + 1))
    await expect(reg.row('PRJ-004')).toHaveAttribute('aria-level', '3')
    await expect(reg.row('TEC-031')).toHaveAttribute('aria-level', '1')

    // Titles are bold and have a toggle; notes are marked; requirements show their ID.
    const reading = reg.textRow('title', 'Reading room')
    await expect(reading).toHaveCount(1)
    expect(await reading.getByTestId('register-title').evaluate((e) => Number(getComputedStyle(e).fontWeight))).toBeGreaterThanOrEqual(600)
    await expect(reading.getByTestId('register-toggle')).toBeVisible()
    await expect(page.getByTestId('register-toggle')).toHaveCount(5) // the five titles, no other row
    const note = reg.textRow('note', 'Clarify the retention percentage with the city before bidding.')
    await expect(note).toHaveCount(1)
    await expect(note.locator('.pencil')).toHaveText('✎')
    await expect(reg.row('COM-001').getByTestId('register-id')).toHaveText('COM-001')
    await expect(reg.row('ASM-001').getByTestId('register-assumption-marker')).toBeVisible()
    await expect(reg.row('COM-001').getByTestId('register-assumption-marker')).toHaveCount(0)

    // 2. Collapse "Reading room": it shows (6) and hides its six rows; expand brings them back.
    const before = await reg.rows.count()
    await reading.getByTestId('register-toggle').click()
    await expect(reading.getByTestId('register-hidden-count')).toHaveText('(6)')
    await expect(reading).toHaveAttribute('aria-expanded', 'false')
    await expect(reg.rows).toHaveCount(before - 6)
    for (const id of ['TEC-006', 'TEC-011']) await expect(reg.row(id)).toHaveCount(0)
    await expect(reg.row('TEC-012')).toBeVisible() // the next row at the title's own level stays
    await reading.getByTestId('register-toggle').click()
    await expect(reading.getByTestId('register-hidden-count')).toHaveCount(0)
    await expect(reg.rows).toHaveCount(before)
    await expect(reg.row('TEC-006')).toBeVisible()

    // 3. "Show more info" on PRJ-004 opens its details: ID, Level, Requirement type, Statement, Source, Status, Rationale.
    await reg.openDetails('PRJ-004')
    await expect(reg.row('PRJ-004')).toHaveAttribute('aria-selected', 'true')
    await expect(reg.panel).toBeVisible()
    await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
    await expect(reg.panel.locator('dl[data-testid="details-fields"] > dt')).toHaveText(['ID', 'Level', 'Requirement type', 'Statement', 'Source', 'Status', 'Rationale'])
    await expect(page.getByTestId('details-field-id')).toContainText('PRJ-004')
    await expect(reg.panelField('statement')).toHaveValue('Phase A shall be complete within six weeks of contract award.')
    await expect(reg.panelField('requirement_type')).toHaveValue('Constraint')
    await expect(reg.panelField('status')).toHaveValue('Approved')
    await expect(reg.panelField('source')).toHaveValue('RFT-2026-114 §4.2')
    // The register's own status bar counts what is in it.
    await expect(reg.counts).toHaveText('41 requirements · 2 assumptions · 5 titles · 1 note')
  })

  test('the requirement type has its own plain name (TO #195)', async ({ app, page, plan }) => {
    const reg = new Register(app)
    await reg.open()
    // A single click only selects (#358); the row menu opens the panel (#365).
    await reg.select('COM-001')
    await expect(reg.row('COM-001')).toHaveAttribute('aria-selected', 'true')
    await expect(reg.panel).toHaveCount(0)
    await reg.openDetails('COM-001')
    // The panel label reads "Requirement type", never "Type" (the field of a requirement is requirement_type).
    const labels = await reg.panel.locator('dl[data-testid="details-fields"] > dt').allInnerTexts()
    expect(labels).toContain('Requirement type')
    expect(labels).not.toContain('Type')
    await expect(page.getByTestId('details-field-requirement_type')).toBeVisible()
    await expect(reg.panelField('requirement_type')).toHaveValue('Constraint')
    // And the plan the viewer shows uses the same name in the file.
    expect(plan.read('requirements.yaml')).toMatch(/^\s+requirement_type: Constraint/m)
    expect(plan.read('requirements.yaml')).not.toMatch(/^\s+type: /m)
  })
})

test.describe('renovation plan', () => {
  test.use({ fixture: 'renovation' })

  test('the register shows no tasks or coverage (TO #177)', async ({ app, page, plan }) => {
    const reg = new Register(app)
    await reg.open()
    const view = reg.view

    // Only requirement, assumption, title and note rows: no task rows, no "no task" flags, no coverage.
    const kinds = new Set(await reg.rows.evaluateAll((els) => els.map((e) => e.getAttribute('data-kind'))))
    expect([...kinds].every((k) => ['requirement', 'assumption', 'title', 'note'].includes(k ?? ''))).toBe(true)
    expect(await reg.rows.count()).toBe(9)
    for (const gone of ['req-task', 'req-flag', 'req-without', 'req-filter', 'req-summary', 'req-detail', 'req-tree', 'req-record']) {
      await expect(page.getByTestId(gone), gone).toHaveCount(0)
    }
    const text = (await view.innerText()).toLowerCase()
    for (const word of ['no task', 'without task', 'coverage', 'tasks without requirement', 'uncovered']) expect(text, word).not.toContain(word)
    // Selecting a requirement does not list implementing tasks in the panel either.
    await reg.openDetails('L1-ELEC-001')
    const panel = (await reg.panel.innerText()).toLowerCase()
    for (const word of ['implemented by', 'tasks', 'parent', 'coverage']) expect(panel, word).not.toContain(word)

    // The register's status bar shows only requirement, assumption, title and note counts.
    await expect(reg.counts).toHaveText('8 requirements · 1 assumption · 0 titles · 0 notes')
    await expect(page.getByTestId('register-status')).not.toContainText(/task|coverage|gap/i)
    // The snapshot has no coverage fields.
    const snapshot = JSON.stringify(await plan.snapshot())
    expect(snapshot).not.toMatch(/uncovered|coverage|without_requirement|tasks_without/i)
  })

  test('task details have no requirements row (TO #197)', async ({ app, page }) => {
    await app.open({ view: 'wbs-gantt' })
    await app.row('T-REWIRE').dblclick()
    const panel = page.getByTestId('details-panel')
    await expect(panel).toHaveAttribute('data-row', 'T-REWIRE')
    // The links that remain are deliverables and structures; a task holds no link to a requirement (D48).
    await expect(page.getByTestId('details-requirements')).toHaveCount(0)
    await expect(page.getByTestId('details-requirement')).toHaveCount(0)
    await expect(panel.locator('dt')).not.toContainText(['Requirements'])
    expect(await panel.locator('dt').allInnerTexts()).not.toContain('Requirements')
    await expect(panel).not.toContainText('L1-ELEC-001')
    await expect(page.getByTestId('details-deliverables')).toContainText('D-ELEC-CERT')
  })
})
