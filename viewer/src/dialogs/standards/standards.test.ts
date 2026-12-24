// View > Industry standards > Import standard… and Save standard… (#363).
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import type { Snapshot } from '@/contract/snapshot'
import { createStandardsApi, standardName, standardNames, type StandardsApi } from '@/stores/standards'
import { withStandard } from '@/views/requirements/standardsFixture'
import SaveStandardDialog from './SaveStandardDialog.vue'
import StandardsCommands from './StandardsCommands.vue'
import { importFile, saveDialogOpen, saveText } from './standards'

afterEach(() => {
  saveDialogOpen.value = false
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

function fakeApi(over: Partial<StandardsApi> = {}) {
  const calls: unknown[][] = []
  const api: StandardsApi = {
    importStandard: async (...args) => (calls.push(['import', ...args]), { ok: true }),
    exportStandard: async (name) => (calls.push(['export', name]), { ok: true, fileName: `${name}.yaml`, text: 'requirements: []\n' }),
    ...over,
  }
  return { api, calls }
}

async function app(snap: Snapshot, api: StandardsApi) {
  const env = await startedContext(snap, { standards: api })
  return env
}

describe('the standard file names', () => {
  it.each([
    ['Provincial regulation.yaml', 'Provincial regulation'],
    ['C:\\fakepath\\ISO 9001.yml', 'ISO 9001'],
    ['notes', 'notes'],
    ['.hidden', '.hidden'],
  ])('names the standard of %s %s', (file, name) => {
    expect(standardName(file)).toBe(name)
  })

  it('lists the standards of the plan from the Standard column, once each, in order', () => {
    expect(standardNames(withStandard().std_register)).toEqual(['Provincial regulation'])
    expect(standardNames(undefined)).toEqual([])
    const register: { columns: Array<{ id: string; name: string }>; rows: Array<{ tags: Record<string, string> }> } = {
      columns: [{ id: 'x', name: 'Topic' }, { id: 's', name: 'Standard' }],
      rows: [{ tags: { s: 'B' } }, { tags: {} }, { tags: { s: 'A' } }, { tags: { s: 'B' } }],
    }
    expect(standardNames(register)).toEqual(['B', 'A'])
    expect(standardNames({ columns: [], rows: register.rows })).toEqual([])
  })
})

describe('the standards API', () => {
  it('posts the import and the save with the session token', async () => {
    const sent: Array<[string, Record<string, unknown>]> = []
    const fetchImpl = (async (url: string, init: RequestInit) => {
      sent.push([url, JSON.parse(String(init.body)) as Record<string, unknown>])
      const body = url.endsWith('export') ? { ok: true, name: 'R', file_name: 'R.yaml', text: 'x' } : { ok: true }
      return new Response(JSON.stringify(body), { status: 200 })
    }) as unknown as typeof fetch
    const api = createStandardsApi({ fetchImpl, token: () => 'tok' })
    expect(await api.importStandard('R', 'requirements: []')).toEqual({ ok: true })
    expect(await api.exportStandard('R')).toEqual({ ok: true, fileName: 'R.yaml', text: 'x' })
    expect(sent).toEqual([
      ['api/standards/import', { token: 'tok', name: 'R', text: 'requirements: []' }],
      ['api/standards/export', { token: 'tok', name: 'R' }],
    ])
  })

  it('passes the refusal on', async () => {
    const fetchImpl = (async () =>
      new Response(JSON.stringify({ problem: { code: 'INVALID_VALUE', message: 'The file has no requirements.' } }), { status: 400 })) as unknown as typeof fetch
    const api = createStandardsApi({ fetchImpl, token: () => 'tok' })
    expect(await api.importStandard('R', '')).toEqual({ ok: false, message: 'The file has no requirements.' })
    expect(await api.exportStandard('R')).toEqual({ ok: false, message: 'The file has no requirements.' })
    expect(await createStandardsApi({ fetchImpl, token: () => null }).importStandard('R', '')).toMatchObject({ ok: false })
  })
})

describe('Import standard…', () => {
  it('opens the file dialog and adds the chosen file under its name, then shows the standards', async () => {
    const { api, calls } = fakeApi()
    const { ctx } = await app(example('renovation'), api)
    const wrapper = mountWithContext(StandardsCommands, ctx)
    const input = wrapper.get<HTMLInputElement>('[data-testid=standards-import-input]')
    const click = vi.spyOn(input.element, 'click').mockImplementation(() => {})
    expect(ctx.run('standards.import')).toBe(true)
    expect(click).toHaveBeenCalledOnce()
    expect(input.attributes('accept')).toContain('.yaml')
    const file = new File(['requirements:\n  - {id: A, statement: X.}\n'], 'Provincial regulation.yaml')
    Object.defineProperty(input.element, 'files', { value: [file] })
    await input.trigger('change')
    await flushPromises()
    expect(calls).toEqual([['import', 'Provincial regulation', 'requirements:\n  - {id: A, statement: X.}\n']])
    expect(ctx.view.current.value).toBe('standards')
    expect(ctx.toasts.toasts.map((t) => t.text)).toEqual(['Imported the standard “Provincial regulation”.'])
  })

  it('says why a file was not imported, and stays where it was', async () => {
    const { api } = fakeApi({ importStandard: async () => ({ ok: false, message: 'Record A of the file has no statement.' }) })
    const { ctx } = await app(example('renovation'), api)
    expect(await importFile(ctx, new File(['x'], 'Bad.yaml'))).toBe(false)
    expect(ctx.view.current.value).toBe('wbs-gantt')
    expect(ctx.toasts.toasts.map((t) => [t.kind, t.text])).toEqual([['warning', 'The standard was not imported: Record A of the file has no statement.']])
  })
})

describe('Save standard…', () => {
  it('asks which standard, then saves its file under the standard name', async () => {
    const { api, calls } = fakeApi()
    const { ctx } = await app(withStandard(), api)
    const written: string[] = []
    const picker = vi.fn(async (options: { suggestedName: string }) => ({
      createWritable: async () => ({ write: async (data: string) => void written.push(options.suggestedName, data), close: async () => {} }),
    }))
    Object.assign(window, { showSaveFilePicker: picker })
    mountWithContext(StandardsCommands, ctx) // listens to standards.save
    const wrapper = mountWithContext(SaveStandardDialog, ctx)
    expect(ctx.run('standards.save')).toBe(true)
    await flushPromises()
    const choices = wrapper.findAll('[data-testid=save-standard-choices] label').map((l) => l.text())
    expect(choices).toEqual(['Provincial regulation'])
    await wrapper.get('[data-testid=save-standard-dialog]').trigger('submit')
    await flushPromises()
    expect(calls).toEqual([['export', 'Provincial regulation']])
    expect(written).toEqual(['Provincial regulation.yaml', 'requirements: []\n'])
    expect(saveDialogOpen.value).toBe(false)
    expect(ctx.toasts.toasts.map((t) => t.text)).toEqual(['Saved the standard “Provincial regulation”.'])
    delete (window as { showSaveFilePicker?: unknown }).showSaveFilePicker
    wrapper.unmount()
  })

  it('says there is nothing to save when no standard was imported', async () => {
    const { api, calls } = fakeApi()
    const { ctx } = await app(example('renovation'), api)
    mountWithContext(StandardsCommands, ctx) // listens to standards.save
    const wrapper = mountWithContext(SaveStandardDialog, ctx)
    expect(ctx.run('standards.save')).toBe(true)
    await flushPromises()
    expect(wrapper.find('[data-testid=save-standard-none]').exists()).toBe(true)
    expect(wrapper.find('[data-testid=save-standard-confirm]').exists()).toBe(false)
    await wrapper.get('[data-testid=save-standard-cancel]').trigger('click')
    expect(saveDialogOpen.value).toBe(false)
    expect(calls).toEqual([])
  })

  it('shows the refusal in the dialog', async () => {
    const { api } = fakeApi({ exportStandard: async () => ({ ok: false, message: 'No requirement is tagged with the standard.' }) })
    const { ctx } = await app(withStandard(), api)
    mountWithContext(StandardsCommands, ctx) // listens to standards.save
    const wrapper = mountWithContext(SaveStandardDialog, ctx)
    expect(ctx.run('standards.save')).toBe(true)
    await flushPromises()
    await wrapper.get('[data-testid=save-standard-dialog]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-testid=save-standard-error]').text()).toBe('No requirement is tagged with the standard.')
    expect(saveDialogOpen.value).toBe(true)
  })

  it('keeps the dialog open when the save dialog is cancelled', async () => {
    const abort = new DOMException('cancelled', 'AbortError')
    const win = { showSaveFilePicker: async () => Promise.reject(abort), document } as unknown as Window
    expect(await saveText('R.yaml', 'x', win)).toBe(false)
  })

  it('downloads the file where the browser has no save dialog', async () => {
    const clicked: string[] = []
    const link = { href: '', download: '', click: () => void clicked.push(link.download) }
    const win = { document: { createElement: () => link } } as unknown as Window
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:x')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    expect(await saveText('R.yaml', 'x', win)).toBe(true)
    expect(clicked).toEqual(['R.yaml'])
    expect(link.href).toBe('blob:x')
  })
})
