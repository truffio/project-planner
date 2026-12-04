import { expect, test } from '../helpers/fixtures'
import { hashFolder } from '../helpers/planner'

test.use({ fixture: 'calc/defaults' })

test('project info shows the settings behind the results (TO #107)', async ({ app, page, plan, startMore }) => {
  const files = hashFolder(plan.dir)
  await app.open({ view: 'wbs-gantt' })
  const info = page.getByTestId('project-info')
  const line = (id: string) => page.getByTestId(`info-${id}`)

  // From the Project menu.
  await app.menu('project', 'project-info')
  await expect(info).toBeVisible()
  await expect(page.getByTestId('project-info-list')).toBeVisible()
  await expect(line('start')).toContainText('Mon 5 Oct 2026')
  await expect(line('working_weekdays')).toContainText('Mon–Fri')
  await expect(line('workday_start')).toContainText('09:00')
  await expect(line('hours_per_day')).toContainText('8 h per day')
  await expect(line('working_days_per_year')).toContainText('220')
  await expect(line('holidays')).toContainText('none')
  await expect(line('exceptions')).toContainText('none')
  await expect(line('currency')).toContainText('USD')
  await expect(line('cost_report_unit')).toContainText('person-days')
  await expect(line('plan_format')).toContainText('v0.1')
  await expect(line('folder')).toContainText(plan.dir.split(/[\\/]/).pop()!)
  await expect(line('branch')).toContainText('main')

  // Settings that took their default are marked; the project start (set in the file) is not.
  for (const id of ['working_weekdays', 'workday_start', 'hours_per_day', 'working_days_per_year', 'currency', 'cost_report_unit']) {
    await expect(line(id), id).toHaveAttribute('data-default', 'true')
    await expect(line(id).locator('.mark')).toHaveText('default')
  }
  await expect(line('start')).toHaveAttribute('data-default', 'false')
  await expect(line('start').locator('.mark')).toHaveCount(0)
  await expect(info).toHaveScreenshot('project-info-defaults.png', { mask: [line('folder')] })

  // Nothing can be edited; the file to edit is named.
  await expect(info.locator('input, textarea, select, [contenteditable="true"]')).toHaveCount(0)
  await expect(page.getByTestId('info-edit-note')).toContainText('Read-only')
  await expect(page.getByTestId('info-edit-note')).toContainText('plan.yaml')
  await line('currency').dblclick()
  await line('currency').click()
  await page.keyboard.type('EUR')
  await expect(line('currency')).toContainText('USD')
  await page.keyboard.press('Escape')
  await expect(info).toHaveCount(0)

  // From the project name.
  await page.getByTestId('project-name').click()
  await expect(info).toBeVisible()
  await expect(line('currency')).toContainText('USD')
  await page.keyboard.press('Escape')
  await expect(info).toHaveCount(0)
  expect(hashFolder(plan.dir)).toEqual(files)

  // A plan that sets them shows them as set: holidays and exceptions are listed.
  const reno = await startMore('renovation')
  await reno.app.open({ view: 'wbs-gantt' })
  await page.getByTestId('project-name').click()
  await expect(line('start')).toContainText('Mon 1 Mar 2027')
  await expect(line('workday_start')).toContainText('08:00')
  await expect(line('workday_start')).toHaveAttribute('data-default', 'false')
  await expect(line('holidays')).toContainText('Mon 5 Apr 2027')
  await expect(line('holidays')).toContainText('Easter Monday')
  await expect(line('exceptions')).toContainText('Sat 10 Apr 2027')
  await expect(line('exceptions')).toContainText('working day')
  await expect(line('currency')).toContainText('EUR')
  await expect(line('currency')).toHaveAttribute('data-default', 'false')
  await expect(line('branch')).toContainText('main')
  await expect(page.getByTestId('info-edit-note')).toContainText('plan.yaml')
  await expect(info).toHaveScreenshot('project-info-renovation.png', { mask: [line('folder')] })
})
