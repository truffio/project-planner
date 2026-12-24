// The register's column widths (#356): ID, Text and each tag column can be resized by dragging the right
// edge of its header. The Text column starts at a quarter of the window; the others have fixed defaults.
// Widths the owner sets are kept per plan folder and per register (Requirements, Statement of work) in
// the viewer's preferences (stores/prefs.ts), so they are there the next time the plan is opened.
import type { RegisterOutline } from '@/contract/edit'
import { computed, onBeforeUnmount, ref, type ComputedRef } from 'vue'
import type { RegisterColumn } from '@/contract/snapshot'
import type { PrefsStore } from '@/stores/prefs'

export const HANDLE_COL = 28
export const END_COL = 36
export const DEFAULT_ID = 104
export const DEFAULT_TAG = 150
/** The Text column's default is this share of the window's width (#356). */
export const TEXT_SHARE = 0.25
export const MIN_TEXT = 120
export const MIN_COL = 48
/** One arrow-key press on a column edge. */
export const KEY_STEP = 16

/** The width key of the ID and Text columns; a tag column's key is its id. */
export type WidthKey = 'id' | 'text' | string
export type Widths = Record<WidthKey, number>

export function prefsKey(outline: RegisterOutline): string {
  return outline === 'sow' ? 'sowRegisterWidths' : outline === 'standards' ? 'stdRegisterWidths' : 'registerWidths'
}

export function defaultWidth(key: WidthKey, screenWidth: number): number {
  if (key === 'id') return DEFAULT_ID
  if (key === 'text') return Math.max(MIN_TEXT, Math.round(screenWidth * TEXT_SHARE))
  return DEFAULT_TAG
}

export function clampWidth(key: WidthKey, px: number): number {
  return Math.round(Math.max(key === 'text' ? MIN_TEXT : MIN_COL, px))
}

/** The width of each column: the stored one, else the default. */
export function widthOf(stored: Widths, key: WidthKey, screenWidth: number): number {
  const w = stored[key]
  return typeof w === 'number' && Number.isFinite(w) ? clampWidth(key, w) : defaultWidth(key, screenWidth)
}

/** `grid-template-columns` of the register's rows. */
export function gridTemplate(stored: Widths, columns: readonly RegisterColumn[], editable: boolean, screenWidth: number): string {
  const px = (key: WidthKey) => `${widthOf(stored, key, screenWidth)}px`
  return [`${HANDLE_COL}px`, px('id'), px('text'), ...columns.map((c) => px(c.id)), ...(editable ? [`${END_COL}px`] : [])].join(' ')
}

export function gridWidth(stored: Widths, columns: readonly RegisterColumn[], editable: boolean, screenWidth: number): number {
  const keys: WidthKey[] = ['id', 'text', ...columns.map((c) => c.id)]
  return HANDLE_COL + keys.reduce((sum, k) => sum + widthOf(stored, k, screenWidth), 0) + (editable ? END_COL : 0)
}

/** The widths of one register, kept in the preferences, with the window width they default from. */
export function useColumnWidths(prefs: Pick<PrefsStore, 'ref'>, outline: RegisterOutline, columns: ComputedRef<RegisterColumn[]>, editable: ComputedRef<boolean>) {
  const stored = prefs.ref<Widths>(prefsKey(outline), {})
  const screenWidth = ref(typeof window === 'undefined' ? 1440 : window.innerWidth)
  const onResize = (): void => {
    screenWidth.value = window.innerWidth
  }
  if (typeof window !== 'undefined') window.addEventListener('resize', onResize)
  onBeforeUnmount(() => window.removeEventListener('resize', onResize))

  /** A width being dragged: shown at once, stored when the drag ends. */
  const live = ref<Widths>({})
  /** The column whose edge is being dragged (its handle stays highlighted, #371). */
  const dragging = ref<WidthKey | null>(null)
  const shown = computed<Widths>(() => ({ ...stored.value, ...live.value }))

  const template = computed(() => gridTemplate(shown.value, columns.value, editable.value, screenWidth.value))
  const minWidth = computed(() => gridWidth(shown.value, columns.value, editable.value, screenWidth.value))
  const width = (key: WidthKey): number => widthOf(shown.value, key, screenWidth.value)

  function store(key: WidthKey, px: number): void {
    stored.value = { ...stored.value, [key]: clampWidth(key, px) }
  }

  /** Drag the right edge of a column's header. */
  function startDrag(key: WidthKey, event: PointerEvent): void {
    event.preventDefault()
    event.stopPropagation()
    const startX = event.clientX
    const start = width(key)
    const target = event.currentTarget as HTMLElement | null
    target?.setPointerCapture?.(event.pointerId)
    dragging.value = key
    const move = (e: PointerEvent): void => {
      live.value = { [key]: clampWidth(key, start + e.clientX - startX) }
    }
    const up = (e: PointerEvent): void => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      store(key, start + e.clientX - startX)
      live.value = {}
      dragging.value = null
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  /** Arrow keys on a focused column edge: narrower or wider by one step. */
  function onKey(key: WidthKey, event: KeyboardEvent): void {
    const delta = event.key === 'ArrowLeft' ? -KEY_STEP : event.key === 'ArrowRight' ? KEY_STEP : 0
    if (delta === 0) return
    event.preventDefault()
    event.stopPropagation()
    store(key, width(key) + delta)
  }

  /** Back to the default width (double-click on the edge). */
  function reset(key: WidthKey): void {
    const next = { ...stored.value }
    delete next[key]
    stored.value = next
  }

  return { template, minWidth, width, startDrag, onKey, reset, dragging }
}
