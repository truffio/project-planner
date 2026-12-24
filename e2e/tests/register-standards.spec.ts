// Industry standards (#363): the View menu's second entry, a submenu that shows the view, imports a
// standard from a file (new STD- IDs, under a title naming it, tagged with it in the Standard column)
// and saves one standard back to a file.
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

const STANDARD = `columns:
  - {id: topic, name: Topic}
rows:
  - {title: Coaches}
  - {req: C-1, indent: 1, tags: {topic: Safety}}
  - {req: C-2, indent: 1}
requirements:
  - id: C-1
    statement: Every coach holds a first-aid certificate.
  - id: C-2
    statement: A team has at most eighteen players.
`

test('the owner imports a standard and saves it again (#363)', async ({ app, page, plan }) => {
  // The browser's own save dialog cannot be driven here: the page falls back to a download.
  await page.addInitScript(() => {
    delete (window as { showSaveFilePicker?: unknown }).showSaveFilePicker
  })
  const reg = new Register(app)
  const rowsBefore = reg.fileShape()

  // 1. View > Industry standards is the second entry; its submenu shows the empty view.
  await app.open({ view: 'wbs-gantt' })
  await app.openMenu('view')
  const list = page.getByTestId('menu-view-list')
  await expect(list.locator(':scope > li > button').nth(1)).toHaveAttribute('data-testid', 'menu-item-view-standards')
  await page.getByTestId('menu-item-view-standards').hover()
  const submenu = page.getByTestId('submenu-view-standards-list')
  await expect(submenu.locator('.label')).toHaveText(['Show', 'Import standard…', 'Save standard…'])
  await page.getByTestId('menu-item-standards-show').click()
  await expect(reg.view).toHaveAttribute('data-view', 'standards')
  await expect(page.getByTestId('register-empty')).toContainText('No industry standards yet.')

  // 2. Import standard… asks for a file; its name names the standard.
  await app.openMenu('view')
  await page.getByTestId('menu-item-view-standards').click()
  const chooser = page.waitForEvent('filechooser')
  await page.getByTestId('menu-item-standards-import').click()
  await (await chooser).setFiles({ name: 'Provincial regulation.yaml', mimeType: 'text/yaml', buffer: Buffer.from(STANDARD) })
  await expect(reg.row('STD-001')).toBeVisible()
  await expect(reg.row('STD-002')).toBeVisible()
  await expect(page.getByText('Imported the standard “Provincial regulation”.')).toBeVisible()
  await expect(reg.view).toContainText('Every coach holds a first-aid certificate.')
  await expect(reg.view).toContainText('Provincial regulation')

  // 3. Records of kind standard with new IDs, in the standards outline only.
  await expect.poll(() => plan.read('requirements.yaml')).toContain('kind: standard')
  expect(plan.read('requirements.yaml')).not.toContain('C-1')
  await expect.poll(() => plan.read('register.yaml')).toMatch(/std_rows:\r?\n {2}- \{title: Provincial regulation\}/)
  expect(reg.fileShape()).toEqual(rowsBefore) // the requirements register is untouched

  // 4. Save standard… asks which standard, then saves its file under the standard's name.
  await app.openMenu('view')
  await page.getByTestId('menu-item-view-standards').click()
  await page.getByTestId('menu-item-standards-save').click()
  const dialog = page.getByTestId('save-standard-dialog')
  await expect(dialog.getByTestId('save-standard-choices')).toContainText('Provincial regulation')
  const download = page.waitForEvent('download')
  await dialog.getByTestId('save-standard-confirm').click()
  const file = await download
  expect(file.suggestedFilename()).toBe('Provincial regulation.yaml')
  const saved = await (await file.createReadStream()).toArray()
  const text = Buffer.concat(saved).toString('utf8')
  expect(text).toContain('statement: Every coach holds a first-aid certificate.')
  expect(text).toContain('{title: Coaches}')
  expect(text).not.toContain('{title: Provincial regulation}')
  await expect(dialog).toHaveCount(0)

  // 5. The requirements register does not show them.
  await app.open({ view: 'requirements' })
  await expect(reg.rows.first()).toBeVisible()
  await expect(reg.row('STD-001')).toHaveCount(0)
})
