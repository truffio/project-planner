// What both loading views share besides the drawing: the time axis of the plan at the shared zoom,
// the measured size of the chart area (reported to the viewport store for Fit), Ctrl + wheel zoom,
// and horizontal scrolling kept in the shared viewport (scrollbar in the footer, wheel, trackpad).
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { createTimeAxis } from '@/components/time/timeAxis'
import { useCtrlWheelZoom } from '@/components/time/useCtrlWheelZoom'

/** Used for drawing until the area has been measured (and in tests, which have no layout). */
const FALLBACK_WIDTH = 900
const FALLBACK_HEIGHT = 320

export function useTimeArea() {
  const { snapshot, viewport } = useAppContext()
  /** The element the chart is drawn in (its width is the visible time area). */
  const area = useTemplateRef<HTMLElement>('area')
  /** The horizontal scrollbar in the footer. */
  const footerScroll = useTemplateRef<HTMLElement>('footerScroll')
  const measuredWidth = ref(0)
  const measuredHeight = ref(0)
  const footerWidth = ref(0)

  const width = computed(() => measuredWidth.value || FALLBACK_WIDTH)
  const height = computed(() => measuredHeight.value || FALLBACK_HEIGHT)

  const axis = computed(() => {
    const cal = snapshot.snapshot.value?.calendar
    if (!cal?.start || !cal.end) return null
    return createTimeAxis(cal.start, cal.end, viewport.pxPerDay.value)
  })

  const maxScroll = computed(() => Math.max(0, (axis.value?.width ?? 0) - width.value))
  /**
   * Width of the footer scrollbar's content: its own width plus what the chart can scroll. The footer
   * is narrower than the chart (the zoom control sits next to it), so sizing it to the axis width would
   * offer a scroll range the chart does not have (seen after Fit).
   */
  const footerSpacer = computed(() => maxScroll.value + (footerWidth.value || width.value))
  /** The scroll position in use: the shared one, kept inside the axis. */
  const scrollLeft = computed(() => Math.min(viewport.scrollLeft.value, maxScroll.value))
  const visibleRange = computed(() => axis.value?.visibleRange(scrollLeft.value, width.value) ?? null)

  function setScrollLeft(left: number): void {
    viewport.setScroll(Math.min(Math.max(0, left), maxScroll.value), viewport.scrollTop.value)
  }

  // Zooming out can leave the stored position beyond the new end: bring it back.
  watch(maxScroll, (max) => {
    if (viewport.scrollLeft.value > max) viewport.setScroll(max, viewport.scrollTop.value)
  })

  // The footer scrollbar follows the shared position, and drives it.
  function syncFooter(): void {
    const el = footerScroll.value
    if (el && Math.abs(el.scrollLeft - scrollLeft.value) > 0.5) el.scrollLeft = scrollLeft.value
  }
  watch([scrollLeft, () => axis.value?.width], () => syncFooter(), { flush: 'post' })
  function onFooterScroll(): void {
    const el = footerScroll.value
    if (el && Math.abs(el.scrollLeft - scrollLeft.value) > 0.5) setScrollLeft(el.scrollLeft)
  }

  // Sideways scrolling in the chart: a trackpad's horizontal swipe, or Shift + wheel.
  function onWheel(event: WheelEvent): void {
    if (event.ctrlKey) return // zoom, handled by useCtrlWheelZoom
    const dx = event.deltaX !== 0 ? event.deltaX : event.shiftKey ? event.deltaY : 0
    if (dx === 0) return
    event.preventDefault()
    setScrollLeft(scrollLeft.value + dx)
  }

  useCtrlWheelZoom(area)

  let observer: ResizeObserver | null = null
  function measure(): void {
    const el = area.value
    if (!el) return
    measuredWidth.value = el.clientWidth
    measuredHeight.value = el.clientHeight
    footerWidth.value = footerScroll.value?.clientWidth ?? 0
    if (el.clientWidth > 0) viewport.setVisibleWidth(el.clientWidth)
  }
  onMounted(() => {
    area.value?.addEventListener('wheel', onWheel, { passive: false })
    measure()
    syncFooter()
    if (typeof ResizeObserver !== 'undefined' && area.value) {
      observer = new ResizeObserver(measure)
      observer.observe(area.value)
      if (footerScroll.value) observer.observe(footerScroll.value)
    }
  })
  onBeforeUnmount(() => {
    area.value?.removeEventListener('wheel', onWheel)
    observer?.disconnect()
  })

  return { area, footerScroll, footerSpacer, axis, width, height, scrollLeft, visibleRange, onFooterScroll, setScrollLeft, viewport }
}
