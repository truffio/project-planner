// Ctrl + mouse wheel zooms the time axis (a trackpad pinch arrives as the same event). A view calls
// this once with the element of its time area; the date under the pointer stays under it.
import { onBeforeUnmount, onMounted, type Ref } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewportStore } from '@/stores/viewport'
import { wheelFactor } from './timeAxis'

/** Apply one wheel event; returns true when it was a zoom (Ctrl held) and was taken. */
export function applyWheelZoom(event: WheelEvent, area: HTMLElement, viewport: ViewportStore): boolean {
  if (!event.ctrlKey) return false
  event.preventDefault() // not the browser's page zoom
  const anchorX = event.clientX - area.getBoundingClientRect().left
  viewport.zoomBy(wheelFactor(event.deltaY, event.deltaMode), anchorX)
  return true
}

export function useCtrlWheelZoom(area: Ref<HTMLElement | null>): void {
  const { viewport } = useAppContext()
  const listener = (event: WheelEvent): void => {
    if (area.value) applyWheelZoom(event, area.value, viewport)
  }
  let attached: HTMLElement | null = null
  onMounted(() => {
    attached = area.value
    attached?.addEventListener('wheel', listener, { passive: false })
  })
  onBeforeUnmount(() => attached?.removeEventListener('wheel', listener))
}
