<script setup lang="ts">
// The right-click menu of a row in the requirement views (#365). For now its only entry is
// "Show more info", which opens the details panel on the row; more entries will come. Arrow keys move,
// Enter chooses, Esc or a click elsewhere closes it.
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useEscape } from '@/dialogs/shared/escape'

const props = defineProps<{ x: number; y: number; canShow: boolean }>()
const emit = defineEmits<{ show: []; close: [] }>()

const menu = ref<HTMLElement | null>(null)
const open = ref(true)
useEscape(open, () => emit('close'))

function items(): HTMLElement[] {
  return [...(menu.value?.querySelectorAll<HTMLElement>('[role=menuitem]:not([disabled])') ?? [])]
}

function onKey(event: KeyboardEvent): void {
  const list = items()
  const at = list.indexOf(document.activeElement as HTMLElement)
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const step = event.key === 'ArrowDown' ? 1 : list.length - 1
    list[(at + step) % list.length]?.focus()
  } else if (event.key === 'Tab') {
    event.preventDefault()
    emit('close')
  }
}

function onDocumentMouseDown(event: MouseEvent): void {
  if (menu.value && !menu.value.contains(event.target as Node)) emit('close')
}
// A scroll closes the menu, but not one that was already on its way when it opened: the browser sends a
// scroll event a frame after the scroll, so bringing the row into view just before the right-click would
// close it at once.
let armed = false
let arming = 0
function onScroll(): void {
  if (armed) emit('close')
}

// Kept inside the window: a menu opened near the right or bottom edge moves left or up.
const place = ref({ left: `${props.x}px`, top: `${props.y}px` })
onMounted(async () => {
  document.addEventListener('mousedown', onDocumentMouseDown, true)
  window.addEventListener('scroll', onScroll, true)
  window.addEventListener('resize', onScroll)
  arming = window.setTimeout(() => (armed = true), 200)
  await nextTick()
  const box = menu.value?.getBoundingClientRect()
  if (box) {
    const left = Math.max(4, Math.min(props.x, window.innerWidth - box.width - 4))
    const top = Math.max(4, Math.min(props.y, window.innerHeight - box.height - 4))
    place.value = { left: `${left}px`, top: `${top}px` }
  }
  ;(items()[0] ?? menu.value)?.focus()
})
onBeforeUnmount(() => {
  window.clearTimeout(arming)
  open.value = false
  document.removeEventListener('mousedown', onDocumentMouseDown, true)
  window.removeEventListener('scroll', onScroll, true)
  window.removeEventListener('resize', onScroll)
})
</script>

<template>
  <div ref="menu" class="menu" role="menu" aria-label="Row" tabindex="-1" :style="place" data-testid="register-row-menu" @keydown="onKey" @contextmenu.prevent>
    <button
      type="button"
      role="menuitem"
      :disabled="!canShow"
      :title="canShow ? undefined : 'A title or a note has no details'"
      data-testid="register-menu-details"
      @click="emit('show')"
    >
      Show more info
    </button>
  </div>
</template>

<style scoped>
.menu {
  position: fixed;
  z-index: 60;
  min-width: 180px;
  display: flex;
  flex-direction: column;
  padding: 4px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-popover);
  font-size: 13px;
  color: var(--pp-text);
  outline: none;
}
.menu button {
  height: 30px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.menu button:hover:not(:disabled),
.menu button:focus-visible {
  background: var(--pp-hover);
  outline: none;
}
.menu button:disabled {
  color: var(--pp-muted);
  cursor: default;
}
</style>
