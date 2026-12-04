import fs from 'node:fs'
import path from 'node:path'
import { fixturesDir } from '../helpers/planner'
import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'empty' })

test('an empty folder explains what to do and waits (TO #88)', async ({ app, page, plan }) => {
  await app.open()
  // 'No plan found' with a link to the format guide.
  await expect(app.chip).toHaveAttribute('data-state', 'empty')
  await expect(app.chip).toHaveText('No plan found')
  const empty = page.getByTestId('empty-folder')
  await expect(empty).toContainText('No plan found')
  const link = page.getByTestId('open-format-guide')
  await expect(link).toBeVisible()
  await expect(link).toHaveAttribute('href', /format\/guide/)
  await expect(page.getByTestId('empty-folder-watching')).toContainText('keeps watching')
  await expect(page).toHaveScreenshot('empty-folder.png', { mask: app.volatile.concat(page.getByTestId('empty-folder-path')) })

  // Copy a valid plan into the folder: it appears without restarting the viewer or reloading the page.
  const marker = await page.evaluate(() => {
    ;(window as any).__e2eNoReload = true
    return true
  })
  expect(marker).toBe(true)
  const src = path.join(fixturesDir, 'renovation')
  for (const e of fs.readdirSync(src, { recursive: true, withFileTypes: true })) {
    const rel = path.relative(src, path.join(e.parentPath, e.name))
    if (e.isFile()) plan.write(rel.split(path.sep).join('/'), fs.readFileSync(path.join(src, rel), 'utf8'))
  }
  await expect(page.getByTestId('empty-folder')).toHaveCount(0)
  await expect(app.row('T-REWIRE')).toBeVisible()
  await expect(page.getByTestId('project-name')).toContainText('House renovation')
  expect(await page.evaluate(() => (window as any).__e2eNoReload === true)).toBe(true)
})
