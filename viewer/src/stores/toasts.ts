// Brief notices ("Now showing branch main (was agent/x)"). They disappear by themselves.
import { reactive } from 'vue'

export interface Toast {
  id: number
  text: string
  kind: 'info' | 'warning'
}

export type Scheduler = (fn: () => void, ms: number) => () => void

export const browserScheduler: Scheduler = (fn, ms) => {
  const handle = setTimeout(fn, ms)
  return () => clearTimeout(handle)
}

export interface ToastOptions {
  kind?: Toast['kind']
  /** Milliseconds on screen; default 5000. */
  ttl?: number
}

export function createToastStore(schedule: Scheduler = browserScheduler) {
  const toasts = reactive<Toast[]>([])
  const timers = new Map<number, () => void>()
  let nextId = 1

  function dismiss(id: number): void {
    timers.get(id)?.()
    timers.delete(id)
    const i = toasts.findIndex((t) => t.id === id)
    if (i >= 0) toasts.splice(i, 1)
  }

  function push(text: string, options: ToastOptions = {}): number {
    const id = nextId++
    toasts.push({ id, text, kind: options.kind ?? 'info' })
    timers.set(id, schedule(() => dismiss(id), options.ttl ?? 5000))
    return id
  }

  function clear(): void {
    for (const t of [...toasts]) dismiss(t.id)
  }

  return { toasts, push, dismiss, clear }
}

export type ToastStore = ReturnType<typeof createToastStore>
