// Helpers for the requirements register specs (register-*.spec.ts): the rows on screen, the rows of
// register.yaml read from disk, and the usual clicks. Built on the `app` fixture; nothing here changes
// what the other specs see.
import { expect, type Locator, type Page } from '@playwright/test'
import type { App } from './fixtures'
import type { Plan } from './planner'

export type LineKind = 'requirement' | 'assumption' | 'title' | 'note'

/** One row of the register as shown. */
export interface Line {
  kind: LineKind
  /** The requirement ID; '' for titles and notes. */
  id: string
  /** The statement, the title or the note text. */
  text: string
  indent: number
  tags: Record<string, string>
}

/** One row of register.yaml as written. */
export interface FileRow {
  kind: 'req' | 'title' | 'note'
  /** The requirement ID, or the text of a title or note. */
  value: string
  indent: number
  tags: Record<string, string>
}

/** Split `a: 1, b: {c: 2, d: 3}` at the commas that are not inside quotes or braces. */
function splitTop(text: string): string[] {
  const parts: string[] = []
  let depth = 0
  let quote = ''
  let current = ''
  for (const ch of text) {
    if (quote) {
      if (ch === quote) quote = ''
    } else if (ch === '"' || ch === "'") quote = ch
    else if (ch === '{' || ch === '[') depth++
    else if (ch === '}' || ch === ']') depth--
    if (ch === ',' && depth === 0 && !quote) {
      parts.push(current)
      current = ''
    } else current += ch
  }
  if (current.trim() !== '') parts.push(current)
  return parts.map((p) => p.trim())
}

function scalar(text: string): string {
  const t = text.trim()
  if (t.length >= 2 && (t[0] === '"' || t[0] === "'") && t[t.length - 1] === t[0]) return t.slice(1, -1).replace(/\\"/g, '"')
  return t
}

function flowMap(text: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const part of splitTop(text)) {
    const at = part.indexOf(':')
    if (at < 0) continue
    out[part.slice(0, at).trim()] = part.slice(at + 1).trim()
  }
  return out
}

/** The rows of `register.yaml` text (one flow mapping per line, as D44 requires). */
export function parseRegisterRows(text: string): FileRow[] {
  const rows: FileRow[] = []
  let inRows = false
  for (const raw of text.split('\n')) {
    const line = raw.replace(/\r$/, '')
    if (/^rows:\s*$/.test(line)) {
      inRows = true
      continue
    }
    if (/^\S/.test(line) && !line.startsWith('#')) inRows = false
    if (!inRows) continue
    const m = /^\s*-\s*\{(.*)\}\s*$/.exec(line)
    if (!m) continue
    const map = flowMap(m[1]!)
    const kind = 'req' in map ? 'req' : 'title' in map ? 'title' : 'note'
    const tags = 'tags' in map ? Object.fromEntries(Object.entries(flowMap(map.tags!.replace(/^\{|\}$/g, ''))).map(([k, v]) => [k, scalar(v)])) : {}
    rows.push({ kind, value: scalar(map[kind]!), indent: map.indent ? Number(map.indent) : 0, tags })
  }
  return rows
}

/** The `columns:` entries of `register.yaml` text as `{id, name}`. */
export function parseRegisterColumns(text: string): { id: string; name: string }[] {
  const cols: { id: string; name: string }[] = []
  for (const raw of text.split('\n')) {
    const m = /^\s*-\s*\{id:\s*([^,}]+),\s*name:\s*(.+?)\}\s*$/.exec(raw.replace(/\r$/, ''))
    if (m) cols.push({ id: scalar(m[1]!), name: scalar(m[2]!) })
  }
  return cols
}

/**
 * The lines (1-based, first and last) of one record of `requirements.yaml` text: from its `- id:` line to the
 * last non-blank line before the next blank line, comment or record.
 */
export function recordLines(text: string, id: string): { first: number; last: number } {
  const lines = text.split('\n').map((l) => l.replace(/\r$/, ''))
  const first = lines.findIndex((l) => new RegExp(`^\\s*-\\s+id:\\s*${escapeRe(id)}\\s*$`).test(l))
  if (first < 0) throw new Error(`no record ${id}`)
  let last = first
  for (let i = first + 1; i < lines.length; i++) {
    if (lines[i]!.trim() === '' || /^\s*#/.test(lines[i]!) || /^\s*-\s+id:/.test(lines[i]!)) break
    last = i
  }
  return { first: first + 1, last: last + 1 }
}

/** The text of one record of `requirements.yaml` text (see `recordLines`). */
export function recordText(text: string, id: string): string {
  const { first, last } = recordLines(text, id)
  return text
    .split('\n')
    .slice(first - 1, last)
    .map((l) => l.replace(/\r$/, ''))
    .join('\n')
}

/** `[kind, value, indent]` per row: compact to compare. */
export const shape = (rows: FileRow[]): [string, string, number][] => rows.map((r) => [r.kind, r.value, r.indent])

export class Register {
  constructor(readonly app: App) {}

  get page(): Page {
    return this.app.page
  }
  get plan(): Plan {
    return this.app.plan
  }

  /** Open View > Requirements and wait for the rows. */
  async open(): Promise<void> {
    await this.app.open({ view: 'requirements' })
    await expect(this.grid).toBeVisible()
    await expect(this.rows.first()).toBeVisible()
  }

  get view(): Locator {
    return this.page.getByTestId('requirements-view')
  }
  get grid(): Locator {
    return this.page.getByTestId('register-grid')
  }
  get rows(): Locator {
    return this.page.getByTestId('register-row')
  }
  get toolbar(): Locator {
    return this.page.getByTestId('register-toolbar')
  }
  get counts(): Locator {
    return this.page.getByTestId('register-counts')
  }
  get panel(): Locator {
    return this.page.getByTestId('details-panel')
  }
  get selectedCount(): Locator {
    return this.page.getByTestId('register-selected-count')
  }
  get selected(): Locator {
    return this.page.locator('[data-testid="register-row"][aria-selected="true"]')
  }

  /** The row of a requirement or assumption. */
  row(id: string): Locator {
    return this.page.locator(`[data-testid="register-row"][data-id="${id}"]`)
  }
  /** The row of a title or note with exactly this text. */
  textRow(kind: 'title' | 'note', text: string): Locator {
    return this.page
      .locator(`[data-testid="register-row"][data-kind="${kind}"]`)
      .filter({ has: this.page.getByTestId(kind === 'title' ? 'register-title' : 'register-note').filter({ hasText: new RegExp(`^\\s*(✎\\s*)?${escapeRe(text)}\\s*$`) }) })
  }
  /** The tag cell of a column in a row. */
  tagCell(row: Locator, column: string): Locator {
    return row.locator(`[data-testid="register-tag"][data-column="${column}"]`)
  }
  /** The statement shown in a requirement's row. */
  statement(id: string): Locator {
    return this.row(id).getByTestId('register-statement')
  }

  /** Click a row where it selects (its ID cell), with optional modifiers. */
  async pick(row: Locator, modifiers: Array<'Shift' | 'Control' | 'Alt' | 'Meta'> = []): Promise<void> {
    await row.click({ position: { x: 60, y: 12 }, modifiers })
  }
  async select(id: string, modifiers: Array<'Shift' | 'Control' | 'Alt' | 'Meta'> = []): Promise<void> {
    await this.pick(this.row(id), modifiers)
  }
  /** Open the details panel on a requirement: right-click its ID cell, then "Show more info" (#365). */
  async openDetails(id: string): Promise<void> {
    await this.row(id).click({ button: 'right', position: { x: 60, y: 12 } })
    await this.page.getByTestId('register-menu-details').click()
    await expect(this.panel).toHaveAttribute('data-row', id)
  }
  /** The toolbar button that opens or closes the details panel (#365). */
  get detailsButton(): Locator {
    return this.page.getByTestId('register-details-button')
  }

  /** The visible rows as they are drawn, in order. */
  async lines(): Promise<Line[]> {
    return this.rows.evaluateAll((els) =>
      els.map((e) => {
        const kind = (e.getAttribute('data-kind') ?? 'requirement') as LineKind
        const cell = (testid: string): string => (e.querySelector(`[data-testid="${testid}"]`)?.textContent ?? '').replace(/^\s*✎\s*/, '').replace(/^\s*Assumption:\s*A\s*/, '').trim()
        const text = kind === 'title' ? cell('register-title') : kind === 'note' ? cell('register-note') : cell('register-statement')
        const tags: Record<string, string> = {}
        for (const t of e.querySelectorAll('[data-testid="register-tag"]')) tags[t.getAttribute('data-column') ?? ''] = (t.textContent ?? '').trim()
        return { kind, id: e.getAttribute('data-id') ?? '', text, indent: Number(e.getAttribute('data-indent') ?? 0), tags }
      }),
    )
  }
  /** `[kind, id or text, indent]` per visible row. */
  async outline(): Promise<[string, string, number][]> {
    return (await this.lines()).map((l) => [l.kind, l.id || l.text, l.indent])
  }

  /** Rows of register.yaml as written now. */
  fileRows(): FileRow[] {
    return parseRegisterRows(this.plan.read('register.yaml'))
  }
  /** `[kind, value, indent]` of register.yaml as written now. */
  fileShape(): [string, string, number][] {
    return shape(this.fileRows())
  }

  /** The aria-level of the visible rows, as the register draws it. */
  async levels(): Promise<number[]> {
    return this.rows.evaluateAll((els) => els.map((e) => Number(e.getAttribute('aria-level'))))
  }

  /** Wait until the status bar says `Saved` (the last edit is in the plan files). */
  async saved(): Promise<void> {
    await expect(this.page.getByTestId('register-saved')).toBeVisible()
    await expect(this.page.getByTestId('register-saving')).toHaveCount(0)
  }

  // ---- the toolbar ----

  get add(): Locator {
    return this.page.getByTestId('register-add')
  }
  get addType(): Locator {
    return this.page.getByTestId('register-add-type')
  }
  get newInput(): Locator {
    return this.page.getByTestId('register-new-input')
  }
  get outdent(): Locator {
    return this.page.getByTestId('register-outdent')
  }
  get indent(): Locator {
    return this.page.getByTestId('register-indent')
  }

  /** + Element with the given type: type the text and press Enter. Resolves once the row is drawn. */
  async addElement(type: 'requirement' | 'assumption' | 'title' | 'note', text: string): Promise<void> {
    await this.addType.selectOption(type)
    await this.add.click()
    await expect(this.newInput).toBeFocused()
    await this.newInput.fill(text)
    await this.newInput.press('Enter')
    await expect(this.newInput).toHaveCount(0)
  }

  /**
   * Double-click a statement in its row to edit it. The details panel is opened on the row first and waited
   * for: the panel narrows the register and re-wraps the rows, which would move the row between the two
   * clicks of a double-click (the browser then sends no dblclick).
   */
  async openStatementEditor(id: string): Promise<Locator> {
    const shown = (await this.panel.count()) > 0 ? await this.panel.getAttribute('data-row') : null
    if (shown !== id || (await this.selectedCount.innerText()) !== '1 selected') await this.openDetails(id)
    await this.statement(id).dblclick()
    const input = this.row(id).getByTestId('statement-input')
    await expect(input).toBeFocused()
    return input
  }

  /**
   * Run `action` (an edit by the owner) and wait until the service has built a snapshot after it and the
   * viewer has had time to show it.
   */
  async settled(action: () => Promise<void>): Promise<void> {
    const before = (await this.plan.snapshot()).meta.snapshot_id as string
    await action()
    await this.plan.waitForSnapshot(before)
    await this.page.waitForTimeout(250)
  }

  /**
   * Replace a statement in its row; Enter saves it. Waits until the service has built the snapshot after the
   * save and the viewer has had time to show it: a field edit started in between (and finished after the
   * snapshot arrives) is a different case, see the test.fail in register-fields.spec.ts.
   */
  async editStatement(id: string, text: string): Promise<void> {
    const input = await this.openStatementEditor(id)
    const before = (await this.plan.snapshot()).meta.snapshot_id as string
    await input.fill(text)
    await input.press('Enter')
    await expect(input).toHaveCount(0)
    await this.plan.waitForSnapshot(before)
    await this.page.waitForTimeout(250)
  }

  /** The editor of a panel field (the line id of `details-field-<id>`: `level`, `requirement_type`, `statement`, `source`, `status`, `rationale`). */
  panelField(field: string): Locator {
    return this.page.getByTestId(`details-field-${field}`).locator('input, textarea')
  }
}

function escapeRe(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
