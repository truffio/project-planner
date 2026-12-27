// The assistant of the browser tests: calls the planner's tools on the running service's /mcp endpoint, as
// `planner mcp` relays them for a real assistant. The address and the token come from the plan folder's
// .planner/service.json, where the bridge finds them. The protocol itself is covered in Python with the
// MCP SDK's own client (tests/acceptance_v2/mcp_client.py); here one HTTP request per call is enough.
import fs from 'node:fs'
import path from 'node:path'

export interface Origin {
  kind: 'owner' | 'source' | 'proposed'
  ref?: string
  quote?: string
  note?: string
}
export const OWNER: Origin = { kind: 'owner' }
export const proposed = (note: string): Origin => ({ kind: 'proposed', note })

export interface Answer {
  ok: boolean
  summary?: string
  created?: { index: number; id: string; label?: string }[]
  [key: string]: unknown
}

export class Assistant {
  private id = 0
  private readonly mcp: string
  private readonly token: string

  /** Connect to the service that shows the plan folder `dir`. */
  constructor(dir: string) {
    const service = JSON.parse(fs.readFileSync(path.join(dir, '.planner', 'service.json'), 'utf8'))
    this.mcp = service.mcp
    this.token = service.token
  }

  /** Call a tool; its answer, accepted or not. */
  async call(tool: string, args: Record<string, unknown> = {}): Promise<Answer> {
    const res = await fetch(this.mcp, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${this.token}`,
        'content-type': 'application/json',
        accept: 'application/json, text/event-stream',
      },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++this.id, method: 'tools/call', params: { name: tool, arguments: args } }),
    })
    const text = await res.text()
    if (!res.ok) throw new Error(`${tool}: HTTP ${res.status}: ${text}`)
    // The answer is plain JSON, or the one `data:` line of an event stream.
    const message = JSON.parse(/^data: (.*)$/m.exec(text)?.[1] ?? text)
    if (message.error) throw new Error(`${tool}: ${JSON.stringify(message.error)}`)
    return message.result.structuredContent as Answer
  }

  /** Send changes in one call, which must be saved. */
  async change(tool: string, ...changes: Record<string, unknown>[]): Promise<Answer> {
    const answer = await this.call(tool, { changes })
    if (answer.ok !== true) throw new Error(`${tool} was not saved: ${JSON.stringify(answer)}`)
    return answer
  }
}

/** `change_wbs`: a new task, the owner's. */
export const addTask = (name: string, parent: string): Record<string, unknown> => ({ op: 'add_item', kind: 'task', name, parent, origin: OWNER })

/** `set_sizing`. */
export const size = (id: string, value: { effort: string } | { duration: string }, origin: Origin = OWNER): Record<string, unknown> => ({
  op: 'set_sizing',
  id,
  ...value,
  origin,
})
