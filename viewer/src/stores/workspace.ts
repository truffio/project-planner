// The File menu's endpoints (contract/events.md): which project is open and the recent ones
// (GET api/workspace), open or create a project, and the system's folder dialog (POST
// api/project/open | new | pick, with the page's session token, like api/edit).
import { readEditToken } from './edits'

export interface RecentProject {
  folder: string
  name: string
}

export interface WorkspaceInfo {
  /** The open project's folder; null on the start screen. */
  folder: string | null
  recent: RecentProject[]
  /** Git can be run (New project offers to start a repository). */
  git: boolean
  /** The system's folder dialog can be shown (Browse…). */
  picker: boolean
  /** Where a new project's folder goes by default. */
  suggested_parent: string
  /** The path separator of the computer the service runs on. */
  separator: string
  /** The command that connects an assistant on that computer: `planner mcp`, or with the full path (#402). */
  mcp_command?: string
}

export interface NewProjectRequest {
  /** Full path of the new folder (it may exist only if empty). */
  folder: string
  name: string
  /** Empty: proposed by the service from the name. */
  id: string
  /** YYYY-MM-DD */
  start: string
  git: boolean
}

export type ProjectAnswer = { ok: true; folder: string } | { ok: false; code: string; message: string }

export interface WorkspaceApi {
  info(): Promise<WorkspaceInfo>
  open(folder: string): Promise<ProjectAnswer>
  create(request: NewProjectRequest): Promise<ProjectAnswer>
  /** The folder chosen in the system's dialog; null when cancelled. */
  pick(title: string, initial?: string): Promise<string | null>
}

export interface WorkspaceApiOptions {
  fetchImpl?: typeof fetch
  token?: () => string | null
}

export function createWorkspaceApi(options: WorkspaceApiOptions = {}): WorkspaceApi {
  const doFetch = options.fetchImpl ?? ((...args: Parameters<typeof fetch>) => fetch(...args))
  const readToken = options.token ?? readEditToken

  async function post(url: string, body: object): Promise<{ status: number; data: Record<string, unknown> }> {
    const token = readToken()
    if (token === null) return { status: 403, data: { problem: { code: 'FORBIDDEN', message: 'This page has no session token. Reload the page.' } } }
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

  function answer({ status, data }: { status: number; data: Record<string, unknown> }): ProjectAnswer {
    if (status === 200 && data.ok === true) return { ok: true, folder: String(data.folder) }
    const problem = (data.problem ?? {}) as { code?: string; message?: string }
    return {
      ok: false,
      code: problem.code ?? `HTTP_${status}`,
      message: problem.message ?? `The service answered ${status}.`,
    }
  }

  return {
    async info() {
      const response = await doFetch('api/workspace', { headers: { Accept: 'application/json' }, cache: 'no-store' })
      if (!response.ok) throw new Error(`The service answered ${response.status} for api/workspace`)
      return (await response.json()) as WorkspaceInfo
    },
    async open(folder) {
      return answer(await post('api/project/open', { folder }))
    },
    async create(request) {
      return answer(await post('api/project/new', request))
    },
    async pick(title, initial) {
      const { status, data } = await post('api/project/pick', { title, initial: initial ?? '' })
      return status === 200 && typeof data.folder === 'string' ? data.folder : null
    },
  }
}
