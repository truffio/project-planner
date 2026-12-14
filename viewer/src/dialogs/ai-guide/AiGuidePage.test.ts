// The Work with AI page (S12): setup line, examples, wording; and that it agrees with docs/assistant.md.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import App from '@/app/App.vue'
import { example, mountWithContext, startedContext } from '@/app/testing'
import { EXAMPLES, SETUP_COMMAND } from './setup'

const mounted: Array<{ unmount(): void }> = []
afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
})

async function openPage() {
  const t = await startedContext(example('renovation'))
  const wrapper = mountWithContext(App, t.ctx)
  mounted.push(wrapper)
  await flushPromises()
  await wrapper.get('[data-testid="ai-guide-button"]').trigger('click')
  await flushPromises()
  return wrapper.get('[data-testid="ai-guide"]')
}

describe('Work with AI page', () => {
  it('shows the setup line and the examples', async () => {
    const page = await openPage()
    expect(page.get('[data-testid="ai-guide-command"]').text()).toBe(SETUP_COMMAND)
    const shown = page.findAll('[data-testid="ai-guide-examples"] li').map((li) => li.text())
    expect(shown).toHaveLength(EXAMPLES.length)
    for (const e of EXAMPLES) expect(page.text()).toContain(e)
  })

  it('tells about italics, accepting in the chat and no undo; no Git, diff or commit', async () => {
    const text = (await openPage()).text()
    expect(text).toContain('italics')
    expect(text).toContain('keep those')
    expect(text).toContain('There is no undo yet')
    expect(text).toContain('Any AI assistant that can use MCP servers')
    expect(text).not.toMatch(/\bgit\b|\bdiff\b|\bcommit/i)
  })
})

const plain = (t: string): string => t.replace(/[‘’]/g, "'")

describe('docs/assistant.md', () => {
  const doc = readFileSync(resolve(__dirname, '../../../../docs/assistant.md'), 'utf8')

  it('has the same setup command as the page', () => {
    const fenced = [...doc.matchAll(/```\r?\n([^`]*?)\r?\n```/g)].map((m) => (m[1] ?? "").trim())
    expect(fenced).toContain(SETUP_COMMAND)
  })

  it('has the page examples and no Git, diff or commit text', () => {
    for (const e of EXAMPLES) expect(plain(doc)).toContain(plain(e))
    expect(doc).not.toMatch(/\bgit\b|\bdiff\b|\bcommit/i)
  })
})
