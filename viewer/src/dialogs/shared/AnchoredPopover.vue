<script setup lang="ts">
// A small non-modal popover next to the element that opened it (project name, status chip), or under
// the menu bar when opened from a menu. Closes on Esc, on a click outside and with ✕. Never blocks the
// view: the panes behind it stay visible (S4).
import { computed, onBeforeUnmount, ref, toRef, watch } from 'vue'
import { useEscape } from './escape'

const props = withDefaults(
  defineProps<{
    open: boolean
    anchor?: HTMLElement | null
    title: string
    width?: number
    testid: string
    closable?: boolean
    /** Start below the menu bar even when the anchor is higher (the header). */
    belowMenuBar?: boolean
  }>(),
  { anchor: null, width: 460, closable: true, belowMenuBar: false },
)
const emit = defineEmits<{ close: [] }>()

const BELOW_MENU_BAR = 'calc(var(--pp-header-height) + var(--pp-menubar-height) + 8px)'
const el = ref<HTMLElement | null>(null)
useEscape(toRef(props, 'open'), () => emit('close'))

const style = computed(() => {
  void props.open // measured again each time it opens
  const width = `${props.width}px`
  if (props.anchor) {
    const r = props.anchor.getBoundingClientRect()
    const max = Math.max(8, (typeof window === 'undefined' ? 1440 : window.innerWidth) - props.width - 8)
    const top = `${Math.round(r.bottom + 6)}px`
    return { width, top: props.belowMenuBar ? `max(${top}, ${BELOW_MENU_BAR})` : top, left: `${Math.round(Math.min(Math.max(8, r.left), max))}px` }
  }
  return { width, top: BELOW_MENU_BAR, left: '20px' }
})

function onPointerDown(event: MouseEvent): void {
  const target = event.target as Node | null
  if (!target || el.value?.contains(target) || props.anchor?.contains(target)) return
  emit('close')
}
watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) document.addEventListener('mousedown', onPointerDown, true)
    else document.removeEventListener('mousedown', onPointerDown, true)
  },
  { immediate: true },
)
onBeforeUnmount(() => document.removeEventListener('mousedown', onPointerDown, true))
</script>

<template>
  <section
    v-if="open"
    ref="el"
    class="popover"
    role="dialog"
    :aria-label="title"
    :style="style"
    :data-testid="testid"
  >
    <header>
      <h2>{{ title }}</h2>
      <button v-if="closable" type="button" class="x" aria-label="Close" :data-testid="`${testid}-close`" @click="emit('close')">✕</button>
    </header>
    <div class="content"><slot /></div>
    <footer v-if="$slots.footer"><slot name="footer" /></footer>
  </section>
</template>

<style scoped>
.popover {
  position: fixed;
  z-index: 120; /* above the menu bar (100), below notices (1000) */
  max-width: calc(100vw - 16px);
  max-height: calc(100vh - var(--pp-header-height) - var(--pp-statusbar-height) - 24px);
  display: flex;
  flex-direction: column;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
}
header {
  display: flex;
  align-items: center;
  padding: 12px 16px 4px;
}
h2 {
  flex: 1;
  margin: 0;
  font-size: 15px;
}
.x {
  width: 24px;
  height: 24px;
  border: none;
  background: none;
  cursor: pointer;
  font-size: 14px;
}
.x:hover {
  background: var(--pp-hover);
}
.content {
  padding: 8px 16px;
  overflow: auto;
}
footer {
  padding: 4px 16px 12px;
  font-size: 12px;
  font-style: italic;
  color: var(--pp-muted);
}
</style>
