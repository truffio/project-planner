// Working calendar (#238) and Resources (#239): the owner sees and changes the plan's calendar and
// people in the viewer; each change is a short edit of plan.yaml and the views follow the new snapshot.
import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'renovation' })

/** plan.yaml with LF line endings (a Windows checkout has CRLF; the edits keep whichever it has). */
const planText = (plan: { read(rel: string): string }): string => plan.read('plan.yaml').split('\r\n').join('\n')

test('the owner sets the working calendar (#238)', async ({ app, page, plan }) => {
  await app.open({ view: 'calendar' })
  await expect(page.getByTestId('calendar-view')).toBeVisible()
  await expect(page.getByTestId('calendar-year-label')).toHaveText('2027')
  await expect(page.locator('[data-date="2027-04-05"]')).toHaveAttribute('data-kind', 'holiday')

  // A setting: only its line changes in plan.yaml.
  const before = planText(plan)
  const hours = page.locator('#cal-hours_per_day')
  await hours.fill('7.5')
  await hours.press('Enter')
  await expect.poll(() => planText(plan)).toContain('  hours_per_day: 7.5\n')
  expect(planText(plan)).toBe(before.replace('  hours_per_day: 8\n', '  hours_per_day: 7.5\n'))

  // Saturday becomes a working weekday; the grid follows.
  await page.locator('[data-day="Sat"]').click()
  await expect.poll(() => planText(plan)).toContain('working_weekdays: [Mon, Tue, Wed, Thu, Fri, Sat]')
  await expect(page.locator('[data-date="2027-03-06"]')).toHaveAttribute('data-kind', 'working')

  // A holiday is added, one line in the list.
  const form = page.getByTestId('calendar-add-holiday')
  await form.locator('input[type="date"]').fill('2027-05-03')
  await form.getByLabel('Holiday name').fill('Early May bank holiday')
  await form.getByRole('button', { name: 'Add' }).click()
  await expect.poll(() => planText(plan)).toContain('    - {date: 2027-05-03, name: Early May bank holiday}\n')
  await expect(page.locator('[data-date="2027-05-03"]')).toHaveAttribute('data-kind', 'holiday')

  // Back to the default: the key leaves the file and the view says "default".
  await page.getByTestId('calendar-reset-hours_per_day').click()
  await expect.poll(() => planText(plan)).not.toContain('hours_per_day')
  await expect(page.getByTestId('calendar-field-hours_per_day').getByTestId('calendar-default')).toBeVisible()
  await expect(page.locator('#cal-hours_per_day')).toHaveValue('8')
})

test('the owner sets the team resources (#239)', async ({ app, page, plan }) => {
  await app.open({ view: 'resources' })
  const row = (id: string) => page.locator(`[data-testid="resources-row"][data-id="${id}"]`)
  await expect(row('P-ANA')).toBeVisible()
  await expect(page.getByTestId('resources-row')).toHaveCount(5)

  // A new rate: the line changes and the old rate's provenance goes (nothing is marked confirmed).
  await row('P-ANA').getByTestId('resources-rate').click()
  const editor = row('P-ANA').getByTestId('resources-editor')
  await editor.fill('58')
  await editor.press('Enter')
  await expect.poll(() => planText(plan)).toContain('    hourly_rate: 58\n')
  expect(planText(plan)).not.toContain('the electrician charges 55 an hour')
  await expect(row('P-ANA').getByTestId('resources-rate')).toContainText('58')

  // A new person without a rate: written with only what was typed, shown with the rate as a gap.
  await page.getByTestId('resources-add').click()
  await page.getByTestId('resources-add-name').fill('Grace Okafor')
  await page.getByTestId('resources-add-save').click()
  await expect.poll(() => planText(plan)).toContain('  - id: P-GRACE\n    name: Grace Okafor\n')
  await expect(row('P-GRACE').getByTestId('resources-missing-rate')).toBeVisible()

  // Remove: refused while on a task, done for the new person.
  await expect(row('P-ANA').getByTestId('resources-remove')).toBeDisabled()
  await row('P-GRACE').getByTestId('resources-remove').click()
  await row('P-GRACE').getByTestId('resources-remove-confirm').click()
  // The person goes; the ID is retired, never given again (M07).
  await expect.poll(() => planText(plan)).not.toContain('- id: P-GRACE')
  expect(planText(plan)).toMatch(/retired_ids: \[[^\]]*P-GRACE/)
  await expect(row('P-GRACE')).toHaveCount(0)
})
