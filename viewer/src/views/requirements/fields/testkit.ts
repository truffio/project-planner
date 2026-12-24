// Helpers for the R10 tests (fields/ and columns/), never imported by the app: the whole editable
// register (EditableRegister) and the details panel on a fake service, with a fetch that records the edits.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach } from 'vitest'
import { example, mountWithContext, startedContext } from '@/app/testing'
import type { Snapshot } from '@/contract/snapshot'
import DetailsPanel from '@/dialogs/details/DetailsPanel.vue'
import { registerRequirementPanelParts } from '@/dialogs/details/fieldEditor'
import { onRequirementDeleteRequest } from '../deleteRequest'
import EditableRegister from '../EditableRegister.vue'
import * as columns from '../columns'
import * as fields from '.'
import { disposeDeleteDialog } from './deleteRequest'

/** The JSON body of an edit as the service would receive it. */
export type Sent = Record<string, unknown> & { op: string }

export interface Answer {
  status?: number
  body?: unknown
}

export interface MountOptions {
  snapshot?: Snapshot
  /** What the service answers to the n-th request (0-based); default 200 `{ok: true}`. */
  answer?: (sent: Sent, n: number) => Answer
}

export async function mountRegister(options: MountOptions = {}) {
  fields.install()
  columns.install()
  const sent: Sent[] = []
  const fetchImpl = (async (_url: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body)) as Sent
    sent.push(body)
    const answer = options.answer?.(body, sent.length - 1) ?? {}
    return new Response(JSON.stringify(answer.body ?? { ok: true }), { status: answer.status ?? 200 })
  }) as unknown as typeof fetch
  const env = await startedContext(options.snapshot ?? example('renovation'), { edits: { token: () => 'tok', fetchImpl } })
  const register = mountWithContext(EditableRegister, env.ctx, { viewId: 'requirements' })
  const panel = mountWithContext(DetailsPanel, env.ctx)
  await flushPromises()
  mounted.push(register, panel)
  const row = (key: string) => register.get(`[data-testid=register-row][data-key="${key}"]`)
  return { ...env, register, panel, sent, row }
}
export type Mounted = Awaited<ReturnType<typeof mountRegister>>

const mounted: VueWrapper[] = []

/** Unmount what the tests mounted and take down the dialogs; call once at the top of a test file. */
export function cleanupRegister(): void {
  afterEach(() => {
    mounted.splice(0).forEach((w) => w.unmount())
    disposeDeleteDialog()
    registerRequirementPanelParts({ fieldEditor: null, tagEditor: null, footer: null })
    onRequirementDeleteRequest(null)
    document.body.innerHTML = ''
  })
}

/** The first element in the document (dialogs and menus are drawn on <body>). */
export function inBody<T extends HTMLElement = HTMLElement>(testid: string): T | null {
  return document.body.querySelector<T>(`[data-testid="${testid}"]`)
}

/** Open the details panel on a row the way the owner does (#365): right-click, then "Show more info". */
export async function showMoreInfo(row: { trigger(event: string): Promise<void> }): Promise<void> {
  await row.trigger('contextmenu')
  await flushPromises()
  inBody('register-menu-details')!.click()
  await flushPromises()
}

/** Type into an input or text area and tell Vue. */
export async function type(el: HTMLInputElement | HTMLTextAreaElement, text: string): Promise<void> {
  el.value = text
  el.dispatchEvent(new Event('input', { bubbles: true }))
  await flushPromises()
}

export async function press(el: Element, key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  el.dispatchEvent(event)
  await flushPromises()
  return event
}

export async function click(el: Element | null): Promise<void> {
  if (!el) throw new Error('nothing to click')
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
  await flushPromises()
}

export async function blur(el: Element): Promise<void> {
  el.dispatchEvent(new FocusEvent('blur'))
  el.dispatchEvent(new FocusEvent('focusout', { bubbles: true }))
  await flushPromises()
}
