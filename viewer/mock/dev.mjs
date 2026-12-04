// npm run dev:mock — the mock service and the Vite dev server in one process (Ctrl+C stops both).
// Vite proxies /api to the mock (see vite.config.ts). Same options as mock/server.mjs.
import { parseArgs, startMockServer } from './server.mjs'

const opts = parseArgs(process.argv.slice(2))
const mock = await startMockServer({ ...opts, port: opts.port })
process.env.VITE_API_TARGET = mock.url

const { createServer } = await import('vite')
const vite = await createServer()
await vite.listen()
vite.printUrls()
console.log(`[mock] controls: ${mock.url}/mock`)

async function shutdown() {
  await Promise.allSettled([vite.close(), mock.close()])
  process.exit(0)
}
process.on('SIGINT', shutdown)
process.on('SIGTERM', shutdown)
