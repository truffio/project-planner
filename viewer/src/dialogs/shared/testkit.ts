// Test helpers shared by the dialog and state tests (never imported by the app).
import { mount } from '@vue/test-utils'
import { afterEach } from 'vitest'
import { APP_CONTEXT, type AppContext } from '@/app/context'
import type { Component } from 'vue'

const mounted: Array<{ unmount(): void }> = []

/** Mount a component with the app context and unmount it after each test. */
export function mountOverlay(component: Component, ctx: AppContext, props: Record<string, unknown> = {}) {
  const wrapper = mount(component, { props, attachTo: document.body, global: { provide: { [APP_CONTEXT as symbol]: ctx } } })
  mounted.push(wrapper)
  return wrapper
}

export function cleanupOverlays(): void {
  afterEach(() => {
    mounted.splice(0).forEach((w) => w.unmount())
    document.body.innerHTML = ''
  })
}

/** The wrapper's text of one element by test id, whitespace collapsed. */
export function textOf(root: { get(selector: string): { text(): string } }, testid: string): string {
  return root.get(`[data-testid="${testid}"]`).text().replace(/\s+/g, ' ')
}
