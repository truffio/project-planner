// Perf specs on the generated 10,000-task plan (tools/plan_to_yaml.py 10000). Tagged @perf: run with
// `npm run e2e:perf` (one worker, alone on the machine). Each prints its measured figures to the console and
// attaches them to the report; the bound is the proposed half second (5 s for save -> screen).
import type { Page } from '@playwright/test'
import { expect, test } from '../helpers/fixtures'
import { removeGeneratedFolders, watchEvents } from '../helpers/planner'

const BOUND_MS = 500
const SAVE_BOUND_MS = 5000

test.describe.configure({ mode: 'serial' })
test.setTimeout(240_000)
test.afterAll(() => removeGeneratedFolders())

/** Time (ms) from running `action` in the page to the second animation frame after it: what the user waits for. */
async function frameTime(page: Page, action: () => void | Promise<void>): Promise<number> {
  return page.evaluate(async (src: string) => {
    const run = new Function(`return (${src})()`) as () => unknown
    const t0 = performance.now()
    await run()
    await new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())))
    return performance.now() - t0
  }, action.toString())
}

const median = (xs: number[]): number => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)]!
const fmt = (xs: number[]): string => `n=${xs.length} median ${median(xs).toFixed(0)} ms, max ${Math.max(...xs).toFixed(0)} ms`

test.describe('generated 10k plan', () => {
  test.use({ fixture: 'generated:10000', gitInit: false })

  test('WBS 10k (TO #90) @perf', async ({ app, page }, info) => {
    await app.open({ view: 'wbs-gantt' })
    await expect(app.wbsRows.first()).toBeVisible() // the size of the plan is checked below
    const scroller = page.getByTestId('main-scroller')
    const content = await scroller.evaluate((el) => ({ height: el.scrollHeight, view: el.clientHeight }))
    const rowHeight = (await app.wbsRows.first().boundingBox())!.height
    expect(content.height).toBeGreaterThan(300_000) // all ~11,100 lines are in the scroll range
    const idsInView = () => app.wbsRows.evaluateAll((els) => els.map((e) => e.getAttribute('data-row-id')))

    // 1. Expand / collapse a group: the rows below move at once.
    const toggleTimes: number[] = []
    const before = (await app.wbsRows.count()) + (await app.rowIds()).join()
    for (let i = 0; i < 6; i++) {
      const prevHeight = await scroller.evaluate((el) => el.scrollHeight)
      toggleTimes.push(await frameTime(page, () => (document.querySelector('[data-row-id="w1"] [data-testid="wbs-toggle"]') as HTMLElement).click()))
      const nowHeight = await scroller.evaluate((el) => el.scrollHeight)
      expect(nowHeight, `toggle ${i} changed the content`).not.toBe(prevHeight)
    }
    expect((await app.wbsRows.count()) + (await app.rowIds()).join()).toBe(before) // 6 toggles: back to the start
    // the top-level group (thousands of lines) and the whole tree
    const bigToggles: number[] = []
    for (let i = 0; i < 4; i++) {
      const h = await scroller.evaluate((el) => el.scrollHeight)
      bigToggles.push(await frameTime(page, () => (document.querySelector('[data-row-id="g1"] [data-testid="wbs-toggle"]') as HTMLElement).click()))
      expect(await scroller.evaluate((el) => el.scrollHeight)).not.toBe(h)
    }
    const menuTimes: number[] = []
    for (const entry of ['collapse-all', 'expand-all', 'collapse-all', 'expand-all']) {
      await app.openMenu('view')
      const t = await page.evaluate(async (id) => {
        const el = document.querySelector(`[data-testid="menu-item-${id}"]`) as HTMLElement
        const t0 = performance.now()
        el.click()
        await new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())))
        return performance.now() - t0
      }, entry)
      menuTimes.push(t)
    }
    await expect(app.wbsRows.first()).toBeVisible()

    // 2. Scroll 1,000 rows: the new rows are in the DOM within a frame or two.
    const scrollTimes: number[] = []
    let top = 0
    for (let i = 0; i < 8; i++) {
      const first = (await idsInView())[0]
      top += 1000 * rowHeight
      scrollTimes.push(
        await frameTime(page, () => {
          const el = document.querySelector('[data-testid="main-scroller"]') as HTMLElement
          el.scrollTop += 30_000 // 1,000 rows of 30 px
        }),
      )
      expect(await idsInView(), `scroll ${i}`).not.toContain(first)
    }
    expect(await scroller.evaluate((el) => el.scrollTop)).toBeCloseTo(top, -1)
    for (let i = 0; i < 4; i++) {
      scrollTimes.push(
        await frameTime(page, () => {
          const el = document.querySelector('[data-testid="main-scroller"]') as HTMLElement
          el.scrollTop -= 30_000
        }),
      )
    }
    // the Gantt follows the WBS rows on screen
    const rowsNow = await idsInView()
    const bars = (await app.items()).filter((i) => i.row && rowsNow.includes(i.row))
    expect(bars.length).toBeGreaterThan(0)

    // The same through real input events (wheel), to include the browser's own scrolling work.
    await scroller.hover()
    const wheelStart = Date.now()
    for (let i = 0; i < 10; i++) await page.mouse.wheel(0, 3000)
    await expect.poll(() => scroller.evaluate((el) => el.scrollTop)).toBeGreaterThan(20_000)
    const wheelMs = Date.now() - wheelStart

    const lines = [
      `TO #90 expand/collapse a work package: ${fmt(toggleTimes)}`,
      `TO #90 collapse/expand the top group (${Math.round(content.height / rowHeight)} lines): ${fmt(bigToggles)}`,
      `TO #90 collapse all / expand all (menu): ${fmt(menuTimes)}`,
      `TO #90 scroll 1,000 rows: ${fmt(scrollTimes)}`,
      `TO #90 10 wheel steps of 3,000 px incl. polling: ${wheelMs} ms`,
    ]
    for (const l of lines) console.log(l)
    await info.attach('perf-wbs-10k.txt', { body: lines.join('\n') })
    expect.soft(Math.max(...toggleTimes), 'expand/collapse a group').toBeLessThan(BOUND_MS)
    expect.soft(Math.max(...bigToggles), 'collapse/expand the top group').toBeLessThan(BOUND_MS)
    expect.soft(Math.max(...menuTimes), 'collapse all / expand all').toBeLessThan(BOUND_MS)
    expect.soft(Math.max(...scrollTimes), 'scroll 1,000 rows').toBeLessThan(BOUND_MS)
  })

  test('find 10k (TO #109) @perf', async ({ app, page }, info) => {
    await app.open({ view: 'wbs-gantt' })
    const input = page.getByTestId('find-input')
    await input.click()
    // Hook: the time of each keystroke and the last change of the match list after it.
    await page.evaluate(() => {
      const w = window as any
      w.__find = { keys: [] as { t: number; last: number; text: string }[] }
      document.addEventListener(
        'keydown',
        () => w.__find.keys.push({ t: performance.now(), last: 0, text: '' }),
        true,
      )
      new MutationObserver(() => {
        const k = w.__find.keys[w.__find.keys.length - 1]
        if (k) {
          k.last = performance.now()
          k.text = (document.querySelector('[data-testid="find-results"]') as HTMLElement | null)?.innerText ?? ''
        }
      }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true })
    })
    const query = 'task 123'
    const perKey: { key: string; ms: number; matches: number }[] = []
    for (const ch of query) {
      await page.keyboard.press(ch === ' ' ? 'Space' : ch)
      // settled = the list's text no longer changes for 200 ms after the key (not counted in the figure)
      await expect
        .poll(async () => {
          const s = await page.evaluate(() => {
            const k = (window as any).__find.keys.at(-1)
            return { quiet: performance.now() - k.last, last: k.last }
          })
          return s.quiet > 200 && s.last > 0
        })
        .toBe(true)
      const k = await page.evaluate(() => (window as any).__find.keys.at(-1))
      perKey.push({ key: ch, ms: k.last - k.t, matches: await page.getByTestId('find-result').count() })
    }
    const times = perKey.map((p) => p.ms)
    // Wall clock as the test sees it (includes the automation round trips): key press -> list shows the final matches.
    await input.fill('')
    await expect(page.getByTestId('find-result')).toHaveCount(0)
    for (const ch of 'task 12') await page.keyboard.press(ch === ' ' ? 'Space' : ch)
    const wall0 = performance.now()
    await page.keyboard.press('3')
    await expect(page.getByTestId('find-result')).toHaveCount(11)
    const wall = performance.now() - wall0
    // The last typed query finds the task, and a query with no match answers fast too.
    await expect(page.getByTestId('find-result').first()).toContainText('Task 123')
    await input.fill('')
    await page.keyboard.type('zzz')
    await expect(page.getByTestId('find-empty')).toBeVisible()
    const none = await page.evaluate(() => {
      const k = (window as any).__find.keys.at(-1)
      return k.last - k.t
    })
    const lines = [
      `TO #109 find 'task 123' letter by letter: ${perKey.map((p) => `${JSON.stringify(p.key)} ${p.ms.toFixed(0)} ms (${p.matches})`).join(', ')}`,
      `TO #109 ${fmt(times)}; query with no match (last key): ${none.toFixed(0)} ms; wall clock key press -> final list ${wall.toFixed(0)} ms`,
    ]
    for (const l of lines) console.log(l)
    await info.attach('perf-find-10k.txt', { body: lines.join('\n') })
    expect.soft(Math.max(...times), 'match list update after a keystroke').toBeLessThan(BOUND_MS)
    expect.soft(none, 'no-match answer').toBeLessThan(BOUND_MS)
    expect.soft(wall, 'wall clock key press -> list').toBeLessThan(BOUND_MS)
  })

})

test.describe('generated 10k plan in Git', () => {
  test.use({ fixture: 'generated:10000', gitInit: true })

  test('save updates results 10k (TO #75) @perf', async ({ app, plan }, info) => {
    await app.open({ view: 'wbs-gantt' })
    await expect(app.cell('t1', 'duration')).toHaveText('7.00')
    const events = await watchEvents(plan.url)
    try {
      await events.waitFor('ready') // the status the service sends on connect: not the answer to our save
      const home = 'wbs/0001-g1.yaml'
      const times: { ready: number; screen: number }[] = []
      for (const [from, to, shown] of [
        [/duration: 7d/, 'duration: 9d', '9.00'],
        [/duration: 9d/, 'duration: 7d', '7.00'],
      ] as const) {
        const saved = performance.now()
        plan.edit(home, from, to)
        const ready = await events.waitFor('ready', saved, 60_000)
        await expect(app.cell('t1', 'duration')).toHaveText(shown, { timeout: 30_000 })
        times.push({ ready: ready.t - saved, screen: performance.now() - saved })
      }
      const lines = times.map((t, i) => `TO #75 (10k) save ${i + 1}: ${t.ready.toFixed(0)} ms to the ready push, ${t.screen.toFixed(0)} ms to the new dates on screen`)
      for (const l of lines) console.log(l)
      await info.attach('perf-save-10k.txt', { body: lines.join('\n') })
      for (const t of times) expect.soft(t.screen, 'save -> new dates on screen').toBeLessThan(SAVE_BOUND_MS)
    } finally {
      events.stop()
    }
  })
})
