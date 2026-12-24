// View > Industry standards (#363): Import standard… posts a standard file's text (POST
// api/standards/import, an edit of the viewer done as one batch); Save standard… asks the service
// for the file of one standard (POST api/standards/export) and the page saves it where the owner
// chooses. Both carry the page's session token, like api/edit.
import { readEditToken } from './edits'

export type StandardAnswer = { ok: true } | { ok: false; message: string }
export type StandardFile = { ok: true; fileName: string; text: string } | { ok: false; message: string }

export interface StandardsApi {
  /** Add the standard `name` (its file's name) from the text of its file. */
  importStandard(name: string, text: string): Promise<StandardAnswer>
  /** The standard file of the standard `name`. */
  exportStandard(name: string): Promise<StandardFile>
}

export interface StandardsApiOptions {
  fetchImpl?: typeof fetch
  token?: () => string | null
}

export function createStandardsApi(options: StandardsApiOptions = {}): StandardsApi {
  const doFetch = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const readToken = options.token ?? readEditToken

  async function post(url: string, body: object): Promise<{ status: number; data: Record<string, unknown> }> {
    const token = readToken()
    if (token === null) return { status: 403, data: { problem: { message: 'This page has no session token. Reload the page.' } } }
    const response = await doFetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, ...body }),
    })
    let data: Record<string, unknown> = {}
    try {
      data = (await response.json()) as Record<string, unknown>
    } catch {
      // not JSON: the status says enough
    }
    return { status: response.status, data }
  }

  const problem = (status: number, data: Record<string, unknown>): string =>
    ((data.problem ?? {}) as { message?: string }).message ?? `The service answered ${status}.`

  return {
    async importStandard(name, text) {
      const { status, data } = await post('api/standards/import', { name, text })
      return status === 200 && data.ok === true ? { ok: true } : { ok: false, message: problem(status, data) }
    },
    async exportStandard(name) {
      const { status, data } = await post('api/standards/export', { name })
      if (status === 200 && data.ok === true) return { ok: true, fileName: String(data.file_name), text: String(data.text) }
      return { ok: false, message: problem(status, data) }
    },
  }
}

/** A standard's name from its file's: the name without its extension. */
export function standardName(fileName: string): string {
  const base = fileName.replace(/^.*[\\/]/, '')
  const dot = base.lastIndexOf('.')
  return (dot > 0 ? base.slice(0, dot) : base).trim()
}

/** The standards of the plan: the values of the Standard column of the industry standards, in order. */
export function standardNames(register: { columns: Array<{ id: string; name: string }>; rows: Array<{ tags: Record<string, string> }> } | undefined): string[] {
  const column = register?.columns.find((c) => c.name.trim().toLowerCase() === 'standard')
  if (!register || !column) return []
  const names: string[] = []
  for (const row of register.rows) {
    const value = row.tags[column.id]
    if (value && !names.includes(value)) names.push(value)
  }
  return names
}
