import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { example } from '@/app/testing'
import { tagSuggestions } from './submit'
import { blur, cleanupRegister, click, inBody, mountRegister, press, type, type Mounted, showMoreInfo } from './testkit'

cleanupRegister()

const statementOf = (m: Mounted, id: string) => m.row(id).get('[data-testid=register-statement]').text()

async function startStatement(m: Mounted, id: string): Promise<HTMLTextAreaElement> {
  await m.row(id).get('[data-testid=register-statement]').trigger('dblclick')
  await flushPromises()
  return m.row(id).get('[data-testid=statement-input]').element as HTMLTextAreaElement
}

describe('statement in the row (TO #205, #186)', () => {
  it('starts on double-click, not on a single click', async () => {
    const m = await mountRegister()
    await m.row('L1-LIB-010').get('[data-testid=register-statement]').trigger('click')
    expect(m.row('L1-LIB-010').find('[data-testid=statement-input]').exists()).toBe(false)
    const input = await startStatement(m, 'L1-LIB-010')
    expect(input.value).toBe('The reading room shall seat 80 patrons.')
  })

  it('Enter saves with set_field and the row shows the text at once', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, 'The reading room shall seat 90 patrons.')
    await press(input, 'Enter')
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({
      op: 'set_field',
      id: 'L1-LIB-010',
      field: 'statement',
      value: 'The reading room shall seat 90 patrons.',
      fingerprint: m.ctx.snapshot.snapshot.value!.requirements.records.find((r) => r.id === 'L1-LIB-010')!.fingerprint,
      token: 'tok',
    })
    expect(m.row('L1-LIB-010').find('[data-testid=statement-input]').exists()).toBe(false)
    expect(statementOf(m, 'L1-LIB-010')).toBe('The reading room shall seat 90 patrons.')
  })

  it('Esc cancels: nothing is sent and the text is as it was', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, 'Something else')
    await press(input, 'Escape')
    expect(m.sent).toHaveLength(0)
    expect(m.row('L1-LIB-010').find('[data-testid=statement-input]').exists()).toBe(false)
    expect(statementOf(m, 'L1-LIB-010')).toBe('The reading room shall seat 80 patrons.')
  })

  it('Tab leaves for the next field, saves, and does not reach the register (no indent)', async () => {
    const m = await mountRegister()
    const reached: string[] = []
    m.register.get('[data-testid=register-grid]').element.addEventListener('keydown', (e) => reached.push((e as KeyboardEvent).key))
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, 'Seat 85.')
    const event = await press(input, 'Tab')
    expect(event.defaultPrevented).toBe(false) // the browser moves on
    expect(reached).toEqual([])
    await blur(input) // the move away
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({ op: 'set_field', field: 'statement', value: 'Seat 85.' })
    // the keys that save or cancel do not reach the register either
    const again = await startStatement(m, 'L1-LIB-010')
    await press(again, 'Escape')
    expect(reached).toEqual([])
  })

  it('sends nothing when the text did not change', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'L1-LIB-010')
    await press(input, 'Enter')
    expect(m.sent).toHaveLength(0)
  })

  it('does not save an empty statement', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, '   ')
    await press(input, 'Enter')
    expect(m.sent).toHaveLength(0)
    expect(m.row('L1-LIB-010').find('[data-testid=statement-error]').exists()).toBe(true)
    await blur(input)
    expect(m.row('L1-LIB-010').find('[data-testid=statement-input]').exists()).toBe(false)
    expect(statementOf(m, 'L1-LIB-010')).toBe('The reading room shall seat 80 patrons.')
  })

  it('edits the statement of an assumption too', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'ASM-001')
    await type(input, 'Supply is reliable.')
    await press(input, 'Enter')
    expect(m.sent[0]).toMatchObject({ op: 'set_field', id: 'ASM-001', field: 'statement', value: 'Supply is reliable.' })
  })

  it('has no editor for titles, notes or IDs', async () => {
    const m = await mountRegister()
    await m.row('L1-LIB-010').get('[data-testid=register-id]').trigger('dblclick')
    expect(m.register.find('[data-testid=statement-input]').exists()).toBe(false)
    expect(m.row('L1-LIB-010').find('[data-testid=register-id] input').exists()).toBe(false)
  })
})

describe('a statement written over several lines (#230)', () => {
  const LINES = 'The reading room shall seat\n80 patrons.'

  /** The renovation example with L1-LIB-010 written as a folded block over two lines. */
  function folded() {
    const snap = structuredClone(example('renovation'))
    const rec = snap.requirements.records.find((r) => r.id === 'L1-LIB-010')!
    rec.statement = 'The reading room shall seat 80 patrons.'
    rec.as_written = { statement: LINES }
    return snap
  }

  it('shows its lines in the row and starts the editor with them', async () => {
    const m = await mountRegister({ snapshot: folded() })
    expect(m.row('L1-LIB-010').get('[data-testid=register-statement]').element.textContent).toBe(LINES)
    const input = await startStatement(m, 'L1-LIB-010')
    expect(input.value).toBe(LINES)
  })

  it('Enter starts a new line; Ctrl+Enter saves the lines', async () => {
    const m = await mountRegister({ snapshot: folded() })
    const input = await startStatement(m, 'L1-LIB-010')
    const enter = await press(input, 'Enter')
    expect(enter.defaultPrevented).toBe(false) // the text area adds the line break
    expect(m.sent).toHaveLength(0)
    await type(input, 'The reading room shall seat\n90 patrons.')
    await press(input, 'Enter', { ctrlKey: true })
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({ op: 'set_field', field: 'statement', value: 'The reading room shall seat\n90 patrons.' })
    expect(m.row('L1-LIB-010').get('[data-testid=register-statement]').element.textContent).toBe('The reading room shall seat\n90 patrons.')
  })

  it('leaving the field saves the lines too', async () => {
    const m = await mountRegister({ snapshot: folded() })
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, 'The reading room\nshall seat 90 patrons.')
    await blur(input)
    expect(m.sent[0]).toMatchObject({ field: 'statement', value: 'The reading room\nshall seat 90 patrons.' })
  })

  it('in a one-line statement, Shift+Enter adds a line instead of saving', async () => {
    const m = await mountRegister()
    const input = await startStatement(m, 'L1-LIB-010')
    const shifted = await press(input, 'Enter', { shiftKey: true })
    expect(shifted.defaultPrevented).toBe(false)
    expect(m.sent).toHaveLength(0)
  })

  it('the panel edits the same lines', async () => {
    const m = await mountRegister({ snapshot: folded() })
    await showMoreInfo(m.row('L1-LIB-010'))
    await flushPromises()
    const editor = m.panel.get('[data-testid="field-editor-statement"]').element as HTMLTextAreaElement
    expect(editor.value).toBe(LINES)
    await press(editor, 'Enter')
    expect(m.sent).toHaveLength(0) // a new line, not a save
    editor.dispatchEvent(new FocusEvent('focus'))
    await type(editor, 'The reading room shall seat\n90 patrons.')
    await press(editor, 'Enter', { ctrlKey: true })
    expect(m.sent[0]).toMatchObject({ field: 'statement', value: 'The reading room shall seat\n90 patrons.' })
  })
})

describe('tag cells (TO #183, #207)', () => {
  async function startTag(m: Mounted, key: string, column: string): Promise<HTMLInputElement> {
    const cell = m.row(key).get(`[data-testid=register-tag][data-column=${column}] [data-testid=tag-cell]`)
    await cell.trigger('dblclick')
    await flushPromises()
    return m.row(key).get(`[data-testid=register-tag][data-column=${column}] [data-testid=tag-input]`).element as HTMLInputElement
  }
  const rowOf = (m: Mounted, key: string) => m.ctx.snapshot.snapshot.value!.register.rows.find((r) => (r.kind === 'req' ? r.id === key : `r${r.index}` === key))!

  it('a single click only selects the row; a double-click or Enter on the focused cell starts the edit (#365)', async () => {
    const m = await mountRegister()
    const cell = () => m.row('L1-LIB-010').get('[data-testid=register-tag][data-column=origin] [data-testid=tag-cell]')
    await cell().trigger('click')
    await flushPromises()
    expect(m.row('L1-LIB-010').find('[data-testid=tag-input]').exists()).toBe(false)
    expect(m.row('L1-LIB-010').attributes('aria-selected')).toBe('true')
    await cell().trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.row('L1-LIB-010').find('[data-testid=tag-input]').exists()).toBe(true)
  })

  it('double-click and type, Enter saves with set_tag for the row, and the cell shows it', async () => {
    const m = await mountRegister()
    const input = await startTag(m, 'L1-LIB-010', 'origin')
    expect(input.value).toBe('Brief')
    await type(input, 'Owner review')
    await press(input, 'Enter')
    const row = rowOf(m, 'L1-LIB-010')
    expect(m.sent).toEqual([{ op: 'set_tag', row: { index: row.index, fingerprint: row.fingerprint }, column: 'origin', value: 'Owner review', token: 'tok' }])
    expect(m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]').text()).toBe('Owner review')
  })

  it('Esc cancels', async () => {
    const m = await mountRegister()
    const input = await startTag(m, 'L1-LIB-010', 'origin')
    await type(input, 'Nope')
    await press(input, 'Escape')
    expect(m.sent).toHaveLength(0)
    expect(m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]').text()).toBe('Brief')
  })

  it('an empty value clears the tag (null)', async () => {
    const m = await mountRegister()
    const input = await startTag(m, 'L1-LIB-010', 'origin')
    await type(input, '')
    await press(input, 'Enter')
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', column: 'origin', value: null })
    expect(m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]').text()).toBe('')
  })

  it('tags a title, a note and an unarranged requirement (addressed by its ID)', async () => {
    const m = await mountRegister()
    let input = await startTag(m, 'r0', 'category')
    await type(input, 'City')
    await press(input, 'Enter')
    input = await startTag(m, 'r4', 'origin')
    await type(input, 'x')
    await press(input, 'Enter')
    input = await startTag(m, 'L1-LIB-012', 'origin')
    await type(input, 'Ana')
    await press(input, 'Enter')
    const title = rowOf(m, 'r0')
    const note = rowOf(m, 'r4')
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', row: { index: title.index, fingerprint: title.fingerprint }, column: 'category', value: 'City' })
    expect(m.sent[1]).toMatchObject({ op: 'set_tag', row: { index: note.index, fingerprint: note.fingerprint }, column: 'origin', value: 'x' })
    expect(m.sent[2]).toMatchObject({ op: 'set_tag', row: { id: 'L1-LIB-012' }, column: 'origin', value: 'Ana' })
  })

  it('Tab moves on and saves; it does not reach the register', async () => {
    const m = await mountRegister()
    const reached: string[] = []
    m.register.get('[data-testid=register-grid]').element.addEventListener('keydown', (e) => reached.push((e as KeyboardEvent).key))
    const input = await startTag(m, 'L1-LIB-010', 'origin')
    await type(input, 'Agent')
    await press(input, 'Tab')
    await blur(input)
    expect(reached).toEqual([])
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', value: 'Agent' })
  })

  it('typing a character on the focused cell starts an edit with it', async () => {
    const m = await mountRegister()
    const cell = m.row('L1-LIB-011').get('[data-column=origin] [data-testid=tag-cell]')
    await cell.trigger('keydown', { key: 'Z' })
    await flushPromises()
    expect((m.row('L1-LIB-011').get('[data-testid=tag-input]').element as HTMLInputElement).value).toBe('Z')
  })

  describe('suggestions come from the same column only (TO #207)', () => {
    it('suggests the values used in the column as you type, and choosing one saves it', async () => {
      const m = await mountRegister()
      const input = await startTag(m, 'L1-ELC-020', 'origin')
      await type(input, 'A')
      const options = [...document.body.querySelectorAll('[data-testid=tag-suggestion]')].map((o) => o.textContent?.trim())
      expect(options).toEqual(['Agent'])
      await click(document.body.querySelector('[data-testid=tag-suggestion]'))
      expect(m.sent).toHaveLength(1)
      expect(m.sent[0]).toMatchObject({ op: 'set_tag', column: 'origin', value: 'Agent' })
    })

    it('suggests nothing from another column ("Co" matches Category\'s Code, not Origin)', async () => {
      const m = await mountRegister()
      const input = await startTag(m, 'L1-ELC-020', 'origin')
      await type(input, 'Co')
      expect(inBody('tag-suggestions')).toBeNull()
      // the same text in the Category column does suggest its own value
      await press(input, 'Escape')
      const category = await startTag(m, 'L1-LIB-010', 'category')
      await type(category, 'Co')
      expect([...document.body.querySelectorAll('[data-testid=tag-suggestion]')].map((o) => o.textContent?.trim())).toEqual(['Code'])
    })

    it('accepts any new value as typed', async () => {
      const m = await mountRegister()
      const input = await startTag(m, 'L1-ELC-020', 'origin')
      await type(input, 'Owner review')
      expect(inBody('tag-suggestions')).toBeNull()
      await press(input, 'Enter')
      expect(m.sent[0]).toMatchObject({ op: 'set_tag', value: 'Owner review' })
    })

    it('chooses with the arrow keys and Enter', async () => {
      const snap = example('renovation')
      snap.register.rows.find((r) => r.id === 'L1-ELC-021')!.tags.origin = 'Agent B'
      const m = await mountRegister({ snapshot: snap })
      const input = await startTag(m, 'L1-ELC-020', 'category')
      await press(input, 'Escape')
      const origin = await startTag(m, 'L1-ELC-020', 'origin')
      await type(origin, 'A')
      expect(document.body.querySelectorAll('[data-testid=tag-suggestion]')).toHaveLength(2)
      await press(origin, 'ArrowDown')
      await press(origin, 'ArrowDown')
      await press(origin, 'Enter')
      expect(m.sent[0]).toMatchObject({ op: 'set_tag', value: 'Agent B' })
    })

    it('tagSuggestions: only the given column, prefix, most used first, never the typed value', () => {
      const rows: Array<{ tags: Record<string, string> }> = [
        { tags: { a: 'Design', b: 'Commercial' } },
        { tags: { a: 'Design' } },
        { tags: { a: 'Dock' } },
        { tags: { a: 'RFT', b: 'Design' } },
        { tags: {} },
      ]
      expect(tagSuggestions(rows, 'a', 'd')).toEqual(['Design', 'Dock'])
      expect(tagSuggestions(rows, 'a', 'Co')).toEqual([])
      expect(tagSuggestions(rows, 'b', 'co')).toEqual(['Commercial'])
      expect(tagSuggestions(rows, 'a', 'Design')).toEqual([])
      expect(tagSuggestions(rows, 'a', '')).toEqual([])
    })
  })
})

describe('details panel fields (TO #186, #205, #206)', () => {
  async function openPanel(m: Mounted, id: string): Promise<void> {
    await showMoreInfo(m.row(id))
    await flushPromises()
  }
  const editor = (m: Mounted, field: string) => m.panel.get(`[data-testid="field-editor-${field}"]`)

  it('draws an editor for every field except the ID, which stays locked', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    for (const field of ['level', 'requirement_type', 'statement', 'provenance.ref', 'status', 'rationale']) expect(m.panel.find(`[data-testid="field-editor-${field}"]`).exists()).toBe(true)
    expect(m.panel.find('[data-testid="field-editor-id"]').exists()).toBe(false)
    expect(m.panel.get('[data-testid=details-field-id]').find('input, textarea').exists()).toBe(false)
    expect(m.panel.find('[data-testid=details-locked]').exists()).toBe(true)
  })

  it('saves a field when it is left, with the record fingerprint', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const status = editor(m, 'status').element as HTMLInputElement
    expect(status.value).toBe('Approved')
    await type(status, 'Done')
    expect(m.sent).toHaveLength(0) // not while typing
    await blur(status)
    expect(m.sent).toHaveLength(1)
    expect(m.sent[0]).toMatchObject({
      op: 'set_field',
      id: 'L1-LIB-010',
      field: 'status',
      value: 'Done',
      fingerprint: m.ctx.snapshot.snapshot.value!.requirements.records.find((r) => r.id === 'L1-LIB-010')!.fingerprint,
    })
  })

  it('sends nothing for a field left unchanged', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const status = editor(m, 'status').element as HTMLInputElement
    status.dispatchEvent(new FocusEvent('focus'))
    await blur(status)
    expect(m.sent).toHaveLength(0)
  })

  it('Enter saves a one-line field and Esc puts it back', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const level = editor(m, 'level').element as HTMLInputElement
    await type(level, 'L9')
    await press(level, 'Enter')
    expect(m.sent[0]).toMatchObject({ op: 'set_field', field: 'level', value: 'L9' })
    const type_ = editor(m, 'requirement_type').element as HTMLInputElement
    await type(type_, 'Constraint')
    const event = await press(type_, 'Escape')
    expect(event.defaultPrevented).toBe(true)
    expect(type_.value).toBe('Functional')
    expect(m.sent).toHaveLength(1)
    // the panel stayed open
    expect(m.panel.find('[data-testid=details-panel]').exists()).toBe(true)
  })

  it('an emptied field removes the key (null), the source sets provenance.ref, the statement is multi-line', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L0-LIB-001')
    await type(editor(m, 'rationale').element as HTMLTextAreaElement, '')
    await blur(editor(m, 'rationale').element)
    expect(m.sent[0]).toMatchObject({ op: 'set_field', field: 'rationale', value: null })
    expect(editor(m, 'statement').element.tagName).toBe('TEXTAREA')
    await type(editor(m, 'provenance.ref').element as HTMLInputElement, 'brief.md §2')
    await blur(editor(m, 'provenance.ref').element)
    expect(m.sent[1]).toMatchObject({ op: 'set_field', field: 'provenance.ref', value: 'brief.md §2' })
  })

  it('does not save an empty statement', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const statement = editor(m, 'statement').element as HTMLTextAreaElement
    await type(statement, '')
    await blur(statement)
    expect(m.sent).toHaveLength(0)
    expect(m.panel.find('[data-testid=field-error]').exists()).toBe(true)
    expect(statement.value).toBe('The reading room shall seat 80 patrons.')
  })

  it('the row and the panel agree after an edit in either (TO #206)', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const statement = editor(m, 'statement').element as HTMLTextAreaElement
    await type(statement, 'Seats 100.')
    await blur(statement)
    expect(statementOf(m, 'L1-LIB-010')).toBe('Seats 100.')
    const input = await startStatement(m, 'L1-LIB-010')
    await type(input, 'Seats 120.')
    await press(input, 'Enter')
    expect((editor(m, 'statement').element as HTMLTextAreaElement).value).toBe('Seats 120.')
  })

  it('follows a change an agent made on disk while the owner is not typing', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const next = structuredClone(m.ctx.snapshot.snapshot.value!)
    next.meta.snapshot_id += '-b2'
    next.requirements.records.find((r) => r.id === 'L1-LIB-010')!.fields.status = 'Rejected'
    m.service.serve(next)
    await m.ctx.snapshot.refresh()
    await flushPromises()
    expect((editor(m, 'status').element as HTMLInputElement).value).toBe('Rejected')
  })
})

describe('details panel tags (#357)', () => {
  async function openPanel(m: Mounted, id: string): Promise<void> {
    await showMoreInfo(m.row(id))
    await flushPromises()
  }
  const tagEditor = (m: Mounted, column: string) => m.panel.get(`[data-testid="tag-editor-${column}"]`).element as HTMLInputElement
  const rowOf = (m: Mounted, id: string) => m.ctx.snapshot.snapshot.value!.register.rows.find((r) => r.kind === 'req' && r.id === id)!

  it('draws a text box for every column, with the row\'s value', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const columns = m.ctx.snapshot.snapshot.value!.register.columns.map((c) => c.id)
    for (const column of columns) expect(m.panel.find(`[data-testid="tag-editor-${column}"]`).exists()).toBe(true)
    expect(tagEditor(m, 'origin').value).toBe('Brief')
  })

  it('saves a changed tag with set_tag when it is left, and the row shows it', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const input = tagEditor(m, 'origin')
    input.dispatchEvent(new FocusEvent('focus'))
    await type(input, 'Owner review')
    expect(m.sent).toHaveLength(0) // not while typing
    await blur(input)
    const row = rowOf(m, 'L1-LIB-010')
    expect(m.sent).toEqual([{ op: 'set_tag', row: { index: row.index, fingerprint: row.fingerprint }, column: 'origin', value: 'Owner review', token: 'tok' }])
    expect(m.row('L1-LIB-010').get('[data-column=origin] [data-testid=tag-cell]').text()).toBe('Owner review')
  })

  it('Enter saves, Esc puts the value back and keeps the panel open, an emptied box clears the tag', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const input = tagEditor(m, 'category')
    input.dispatchEvent(new FocusEvent('focus'))
    await type(input, 'Nope')
    const esc = await press(input, 'Escape')
    expect(esc.defaultPrevented).toBe(true)
    expect(input.value).toBe(rowOf(m, 'L1-LIB-010').tags.category ?? '')
    expect(m.panel.find('[data-testid=details-panel]').exists()).toBe(true)
    expect(m.sent).toHaveLength(0)
    const origin = tagEditor(m, 'origin')
    origin.dispatchEvent(new FocusEvent('focus'))
    await type(origin, '')
    await press(origin, 'Enter')
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', column: 'origin', value: null })
  })

  it('sends nothing for a tag left unchanged', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const input = tagEditor(m, 'origin')
    input.dispatchEvent(new FocusEvent('focus'))
    await blur(input)
    expect(m.sent).toHaveLength(0)
  })

  it('an unarranged requirement is tagged by its ID', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-012')
    const input = tagEditor(m, 'origin')
    input.dispatchEvent(new FocusEvent('focus'))
    await type(input, 'Ana')
    await blur(input)
    expect(m.sent[0]).toMatchObject({ op: 'set_tag', row: { id: 'L1-LIB-012' }, column: 'origin', value: 'Ana' })
  })

  it('follows an edit made in the row', async () => {
    const m = await mountRegister()
    await openPanel(m, 'L1-LIB-010')
    const cell = m.row('L1-LIB-010').get('[data-testid=register-tag][data-column=origin] [data-testid=tag-cell]')
    await cell.trigger('dblclick')
    await flushPromises()
    const input = m.row('L1-LIB-010').get('[data-testid=register-tag][data-column=origin] [data-testid=tag-input]').element as HTMLInputElement
    await type(input, 'Site visit')
    await press(input, 'Enter')
    expect(tagEditor(m, 'origin').value).toBe('Site visit')
  })
})
