// Esc closes the topmost open overlay only: with the details panel and a dialog both open, one Esc
// closes the dialog, the next the panel. Each overlay registers while it is open.
import { onBeforeUnmount, watch, type Ref } from 'vue'

const stack: Array<() => void> = []

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || event.defaultPrevented) return
  const top = stack[stack.length - 1]
  if (!top) return
  event.preventDefault()
  top()
}

/** Call `close` on Esc while `open` is true, if this overlay is the most recently opened one. */
export function useEscape(open: Ref<boolean>, close: () => void): void {
  const handler = () => close()
  const stop = watch(
    open,
    (isOpen) => {
      if (isOpen && !stack.includes(handler)) {
        stack.push(handler)
        window.addEventListener('keydown', onKeydown) // adding the same listener twice is a no-op
      } else if (!isOpen) {
        remove()
      }
    },
    { immediate: true },
  )
  function remove(): void {
    const i = stack.indexOf(handler)
    if (i >= 0) stack.splice(i, 1)
    if (stack.length === 0) window.removeEventListener('keydown', onKeydown)
  }
  onBeforeUnmount(() => {
    stop()
    remove()
  })
}
