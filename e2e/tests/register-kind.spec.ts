// Changing the kind of a register row in place (#344): the row menu's "Change to" turns a note into
// a requirement (a new ID, its text as statement), a requirement into an assumption (same ID) and a
// requirement into a title (its ID retired). The row keeps its place, indent and tags.
import { expect, test } from '../helpers/fixtures'
import { Register } from '../helpers/register'

test.use({ fixture: 'register' })

const NOTE = 'Clarify the retention percentage with the city before bidding.'

test('the owner changes the kind of a row from its menu (#344)', async ({ app, page }) => {
  const reg = new Register(app)
  await reg.open()
  const menu = page.getByTestId('register-row-menu')
  const kind = (k: string) => page.locator(`[data-testid="register-menu-kind"][data-kind="${k}"]`)
  const at = reg.fileRows().findIndex((r) => r.kind === 'note' && r.value === NOTE)
  expect(at).toBeGreaterThan(0)

  // 1. A note's menu lists the kinds, the note's own checked and disabled.
  await reg.textRow('note', NOTE).click({ button: 'right', position: { x: 60, y: 12 } })
  await expect(menu).toBeVisible()
  await expect(kind('note')).toHaveAttribute('aria-checked', 'true')
  await expect(kind('note')).toBeDisabled()
  await expect(page.getByTestId('register-menu-kind')).toHaveText(['Title', '✓Note', 'Requirement', 'Assumption'])

  // 2. Requirement: the note becomes a requirement with a new ID, at the same place and indent.
  await kind('requirement').click()
  await expect(menu).toHaveCount(0)
  await reg.saved()
  await expect.poll(() => reg.fileRows()[at]?.kind).toBe('req')
  const row = reg.fileRows()[at]!
  expect(row.indent).toBe(1)
  const id = row.value
  await expect(reg.statement(id)).toHaveText(NOTE)
  expect(reg.plan.read('requirements.yaml')).toContain(`id: ${id}`)

  // 3. Assumption: the same record, now an assumption.
  await reg.row(id).click({ button: 'right', position: { x: 60, y: 12 } })
  await kind('assumption').click()
  await reg.saved()
  await expect(reg.row(id)).toHaveAttribute('data-kind', 'assumption')
  await expect.poll(() => reg.plan.read('requirements.yaml')).toMatch(new RegExp(`id: ${id}\\r?\\n\\s+kind: assumption`))

  // 4. Title: the record is gone, its ID retired, its statement the title's text.
  await reg.row(id).click({ button: 'right', position: { x: 60, y: 12 } })
  await kind('title').click()
  await reg.saved()
  await expect(reg.textRow('title', NOTE)).toBeVisible()
  await expect.poll(() => reg.fileRows()[at]).toMatchObject({ kind: 'title', value: NOTE, indent: 1 })
  expect(reg.plan.read('requirements.yaml')).not.toContain(`id: ${id}`)
  expect(reg.plan.read('register.yaml')).toMatch(new RegExp(`retired_ids: \\[[^\\]]*${id}`))
})

test('with several rows selected the kinds are disabled (#344)', async ({ app, page }) => {
  const reg = new Register(app)
  await reg.open()
  await reg.select('PRJ-001')
  await reg.select('PRJ-002', ['Shift'])
  await reg.row('PRJ-002').click({ button: 'right', position: { x: 60, y: 12 } })
  const kinds = page.getByTestId('register-menu-kind')
  await expect(kinds).toHaveCount(4)
  for (const b of await kinds.all()) await expect(b).toBeDisabled()
})
