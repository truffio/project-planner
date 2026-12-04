import path from 'node:path'
import { expect, test } from '../helpers/fixtures'

test.use({ fixture: 'renovation', branch: 'feature/x' })

test('opens folder and names branch (TO #86)', async ({ app, page, plan, context }) => {
  // Nothing may leave this PC: external requests are refused (the "network disconnected" condition)
  // and every request the page makes is recorded.
  const requests: string[] = []
  const blocked: string[] = []
  await context.route('**/*', (route) => {
    const url = route.request().url()
    if (url.startsWith(plan.url)) return route.continue()
    blocked.push(url)
    return route.abort()
  })
  page.on('request', (r) => requests.push(r.url()))

  await app.open()
  await expect(page.getByTestId('project-name')).toContainText('House renovation')
  // The header names the folder and the checked-out branch.
  await expect(page.getByTestId('folder')).toContainText(path.basename(plan.dir))
  await expect(page.getByTestId('branch-chip')).toHaveText('Branch: feature/x')
  // The plan is shown (rows of the WBS).
  await expect(app.row('T-REWIRE')).toBeVisible()
  await expect(app.chip).toHaveAttribute('data-state', 'ready')

  // It works with the network disconnected: no request went anywhere but this PC.
  expect(blocked, `requests to other hosts: ${blocked.join(', ')}`).toEqual([])
  const hosts = new Set(requests.map((u) => new URL(u).host))
  expect([...hosts]).toEqual([new URL(plan.url).host])
  await expect(page).toHaveScreenshot('opens.png', { mask: app.volatile })
})
