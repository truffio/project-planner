// Playwright fixtures: a running `planner view` on a fresh copy of a plan fixture (per test), and an
// `app` helper that knows the viewer's test ids.
import { test as base, expect, type Locator, type Page } from '@playwright/test'
import { startPlanner, type Plan, type StartOptions } from './planner'

export type ViewId =
  | 'wbs-gantt'
  | 'wbs-only'
  | 'loading-person'
  | 'team-loading'
  | 'sow'
  | 'requirements'
  | 'sprint-board'
  | 'calendar'
  | 'resources'

export const VIEW_SHORTCUT: Record<ViewId, string> = {
  'sow': '1',
  'requirements': '2',
  'wbs-only': '3',
  'wbs-gantt': '4',
  'sprint-board': '5',
  'calendar': '6',
  'resources': '7',
  'loading-person': '8',
  'team-loading': '9',
}

/** A drawn Gantt item as published by the test hook (`window.__planner.gantt`). */
export interface GanttItem {
  kind: string
  id: string
  x: number
  y: number
  w: number
  h: number
  row?: string
  label?: string
  flagLabel?: string
  fill?: number
  load?: string
  capacity?: string | null
  state?: string
  forecast?: boolean
  incomplete?: boolean
  pending?: boolean
  type?: string
  points?: number[]
  nonWorking?: string
}

export class App {
  constructor(
    readonly page: Page,
    readonly plan: Plan,
  ) {}

  /** Open the viewer (test hooks on). Waits until the first snapshot is shown. */
  async open(opts: { view?: ViewId; hooks?: boolean; wait?: boolean } = {}): Promise<void> {
    const q = new URLSearchParams()
    if (opts.hooks !== false) q.set('testhooks', '')
    if (opts.view) q.set('view', opts.view)
    await this.page.goto(`${this.plan.url}/?${q.toString().replace('testhooks=', 'testhooks')}`)
    if (opts.wait !== false) await this.waitLoaded()
  }

  async waitLoaded(): Promise<void> {
    await expect(this.chip).not.toHaveAttribute('data-state', /^(connecting|unreachable)$/)
  }

  get chip(): Locator {
    return this.page.getByTestId('status-chip')
  }
  get statusbar(): Locator {
    return this.page.getByTestId('statusbar')
  }
  get body(): Locator {
    return this.page.getByTestId('app-body')
  }
  get wbsRows(): Locator {
    return this.page.getByTestId('wbs-row')
  }
  row(id: string): Locator {
    return this.page.locator(`[data-testid="wbs-row"][data-row-id="${id}"]`)
  }
  cell(id: string, column: string): Locator {
    return this.row(id).locator(`[data-column="${column}"]`)
  }
  get selectedRows(): Locator {
    return this.page.locator('[data-testid="wbs-row"][aria-selected="true"]')
  }

  async rowIds(): Promise<string[]> {
    return this.wbsRows.evaluateAll((els) => els.map((e) => e.getAttribute('data-row-id') ?? ''))
  }

  /** Close whichever menu is open (a click on its title toggles it). */
  async closeMenus(): Promise<void> {
    for (const id of ['view', 'project', 'help']) {
      if (await this.page.getByTestId(`menu-${id}-list`).isVisible()) await this.page.getByTestId(`menu-${id}`).click()
    }
    await expect(this.page.locator('[data-testid$="-list"][role="menu"]')).toHaveCount(0)
  }

  /** Open a menu (closing any other one first). */
  async openMenu(menuId: 'view' | 'project' | 'help'): Promise<void> {
    await this.closeMenus()
    await this.page.getByTestId(`menu-${menuId}`).click()
    await expect(this.page.getByTestId(`menu-${menuId}-list`)).toBeVisible()
  }

  /** Open a menu and choose an entry (View > Requirements ...). */
  async menu(menuId: 'view' | 'project' | 'help', entryId?: string): Promise<void> {
    await this.openMenu(menuId)
    if (entryId) await this.page.getByTestId(`menu-item-${entryId}`).click()
  }

  async showView(view: ViewId): Promise<void> {
    await this.menu('view', `view-${view}`)
    await expect(this.body).toHaveAttribute('data-view', view)
  }

  // ---- Gantt test hook ----

  async gantt<T>(fn: 'items' | 'allItems' | 'state'): Promise<T> {
    return this.page.evaluate((name) => (window as any).__planner.gantt[name](), fn) as Promise<T>
  }
  items(): Promise<GanttItem[]> {
    return this.gantt<GanttItem[]>('items')
  }
  allItems(): Promise<GanttItem[]> {
    return this.gantt<GanttItem[]>('allItems')
  }
  ganttState(): Promise<{
    view: string
    rowCount: number
    firstRow: number
    scrollTop: number
    scrollLeft: number
    pxPerDay: number
    scale: string
    showDependencyLines: boolean
    selectedId: string | null
    pending: boolean
    width: number
    height: number
  }> {
    return this.gantt('state')
  }

  /** Text of the whole menu bar / header area that changes with time (clock, folder): mask it in screenshots. */
  get volatile(): Locator[] {
    return [this.page.getByTestId('folder'), this.page.getByTestId('status-chip'), this.page.getByTestId('statusbar')]
  }
}

export interface E2EOptions {
  /** Fixture below tests/fixtures/plans, e.g. 'renovation' or 'calc/A03'. */
  fixture: string
  buildDelayMs: number
  gitInit: boolean
  branch: string
}

export type StartMore = (fixture: string, opts?: Partial<StartOptions>) => Promise<{ plan: Plan; app: App }>

export const test = base.extend<E2EOptions & { plan: Plan; app: App; startMore: StartMore }>({
  fixture: ['renovation', { option: true }],
  buildDelayMs: [0, { option: true }],
  gitInit: [true, { option: true }],
  branch: ['main', { option: true }],
  plan: async ({ fixture, buildDelayMs, gitInit, branch }, use) => {
    const plan = await startPlanner({ fixture, buildDelayMs, git: gitInit, branch })
    try {
      await use(plan)
    } finally {
      await plan.stop()
    }
  },
  app: async ({ page, plan }, use) => {
    await use(new App(page, plan))
  },
  // A further plan folder in the same test (stopped when the test ends), opened in the same page.
  startMore: async ({ page }, use) => {
    const started: Plan[] = []
    try {
      await use(async (fixture, opts = {}) => {
        const plan = await startPlanner({ fixture, ...opts })
        started.push(plan)
        return { plan, app: new App(page, plan) }
      })
    } finally {
      for (const p of started) await p.stop()
    }
  },
})

export { expect }
