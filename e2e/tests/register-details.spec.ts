// How the requirement views open the details panel (#365): a double-click edits the field in place,
// a right-click opens the row's menu ("Show more info"), and a toolbar button opens the panel on the
// selection, empty (labels, no values) when no row or several rows are selected.
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

test('the owner opens the details panel from the row menu or the toolbar button (#365)', async ({ app, page }) => {
  const reg = new Register(app)
  await reg.open()
  const menu = page.getByTestId('register-row-menu')
  const title = page.getByTestId('details-title')

  // 1. A double-click on a row's ID opens nothing; a double-click on its statement edits it in place.
  await reg.row('PRJ-004').getByTestId('register-id').dblclick()
  await expect(reg.panel).toHaveCount(0)
  await reg.statement('PRJ-004').dblclick()
  const input = reg.row('PRJ-004').getByTestId('statement-input')
  await expect(input).toBeFocused()
  await input.press('Escape')
  await expect(input).toHaveCount(0)
  await expect(reg.panel).toHaveCount(0)

  // 2. A single click on a tag only selects the row; a double-click edits the tag.
  const tag = reg.tagCell(reg.row('PRJ-004'), 'origin')
  await tag.getByTestId('tag-cell').click()
  await expect(reg.row('PRJ-004')).toHaveAttribute('aria-selected', 'true')
  await expect(tag.getByTestId('tag-input')).toHaveCount(0)
  await tag.getByTestId('tag-cell').dblclick()
  await expect(tag.getByTestId('tag-input')).toBeFocused()
  await tag.getByTestId('tag-input').press('Escape')
  await expect(reg.panel).toHaveCount(0)

  // 3. A right-click opens the row's menu; "Show more info" opens the panel on the row.
  await reg.row('PRJ-010').click({ button: 'right', position: { x: 60, y: 12 } })
  await expect(menu).toBeVisible()
  await expect(reg.row('PRJ-010')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('register-menu-details')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(menu).toHaveCount(0)
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-010')
  await expect(reg.detailsButton).toHaveAttribute('aria-pressed', 'true')

  // 4. Esc closes it; a title's menu cannot show more info.
  await page.keyboard.press('Escape')
  await expect(reg.panel).toHaveCount(0)
  await reg.textRow('title', 'Reading room').click({ button: 'right', position: { x: 60, y: 12 } })
  await expect(page.getByTestId('register-menu-details')).toBeDisabled()
  await page.keyboard.press('Escape')
  await expect(menu).toHaveCount(0)

  // 5. The toolbar button with a title selected opens the panel empty: its labels, no values.
  await reg.detailsButton.click()
  await expect(reg.panel).toHaveAttribute('data-kind', 'empty')
  await expect(title).toHaveText('No requirement selected')
  await expect(reg.panel.locator('dl[data-testid="details-fields"] > dt')).toHaveText(['ID', 'Level', 'Requirement type', 'Statement', 'Source', 'Status', 'Rationale'])

  // 6. While it is open it follows the selection: one requirement shows it, several rows show it empty.
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveAttribute('data-row', 'PRJ-004')
  await reg.select('PRJ-010', ['Control'])
  await expect(reg.panel).toHaveAttribute('data-kind', 'empty')
  await expect(title).toHaveText('Several rows selected')

  // 7. Pressed again, the button closes the panel; clicks then only select.
  await reg.detailsButton.click()
  await expect(reg.panel).toHaveCount(0)
  await reg.select('PRJ-004')
  await expect(reg.panel).toHaveCount(0)
})
