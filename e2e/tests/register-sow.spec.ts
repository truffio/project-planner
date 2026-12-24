// The statement of work (#359): the View menu's first view, the requirements register on the customer's
// SOW items (kind sow), arranged in their own outline of register.yaml (sow_rows).
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

test('the owner adds a SOW item in the statement of work, apart from the requirements (#359)', async ({ app, page, plan }) => {
  const reg = new Register(app)
  const rowsBefore = reg.fileShape()

  // 1. View > Statement of work (SOW) is the first entry, with a separator under it.
  await app.open({ view: 'wbs-gantt' })
  await page.getByTestId('menu-view').click()
  const list = page.getByTestId('menu-view-list')
  await expect(list.locator('button').first()).toHaveAttribute('data-testid', 'menu-item-view-sow')
  await list.getByTestId('menu-item-view-sow').click()
  await expect(reg.view).toHaveAttribute('data-view', 'sow')
  await expect(page.getByTestId('register-empty')).toHaveText('No statement-of-work items yet.')

  // 2. + Element offers SOW items, titles and notes; add a SOW item.
  await expect(reg.addType.locator('option')).toHaveText(['SOW item', 'Title', 'Note'])
  await reg.addType.selectOption('sow')
  await reg.add.click()
  await expect(reg.newInput).toBeFocused()
  await reg.newInput.fill('The teams meet the provincial regulation for underage players.')
  await reg.newInput.press('Enter')
  await expect(reg.row('SOW-001')).toBeVisible()
  await reg.saved()

  // 3. It is written as a record of kind sow, with a row of the statement of work only.
  await expect.poll(() => plan.read('requirements.yaml')).toContain('kind: sow')
  await expect.poll(() => plan.read('register.yaml')).toMatch(/sow_rows:\r?\n {2}- \{req: SOW-001\}/)
  expect(reg.fileShape()).toEqual(rowsBefore) // the requirements register is untouched

  // 4. The row menu's "Show more info" opens its details panel (#365).
  await reg.openDetails('SOW-001')
  await expect(reg.panelField('statement')).toHaveValue('The teams meet the provincial regulation for underage players.')

  // 5. The requirements register does not show it.
  await app.open({ view: 'requirements' })
  await expect(reg.rows.first()).toBeVisible()
  await expect(reg.row('SOW-001')).toHaveCount(0)
})
