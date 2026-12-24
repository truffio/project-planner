<script setup lang="ts">
// The register's toolbar (S8): + Element with its type, Outdent / Indent, move up / down, Delete and
// "n selected". It also holds what has no row of its own to live in: the keyboard (Tab, Shift+Tab,
// Alt+Up, Alt+Down), the row being typed after + Element, and the drop indicator of a drag.
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { RegisterView } from '../context'
import { arrangeFor, disposeArrange, elementTypesFor, type Draft, type NewElementType } from './controller'
import DraftRow from './DraftRow.vue'

const props = defineProps<{ view: RegisterView }>()
const ctl = arrangeFor(props.view, useAppContext())
const { selection } = props.view

const root = ref<HTMLElement | null>(null)
const regionOf = (): HTMLElement | null => root.value?.closest<HTMLElement>('[data-testid="requirements-view"]') ?? null
const gridOf = (): HTMLElement | null => regionOf()?.querySelector<HTMLElement>('[data-testid="register-grid"]') ?? null

function focusGrid(): void {
  gridOf()?.focus()
}

// --- + Element ---------------------------------------------------------------------------------------

function onType(event: Event): void {
  ctl.lastType.value = (event.target as HTMLSelectElement).value as NewElementType
}

// The row being typed is drawn in the grid, directly below the row it will follow: an element of its
// own, put there by hand, whose cells this component fills in (Teleport).
const host = shallowRef<HTMLElement | null>(null)

function placeDraft(d: Draft): HTMLElement | null {
  const grid = gridOf()
  if (!grid) return null
  ctl.gridEl.value = grid
  const el = document.createElement('div')
  el.setAttribute('role', 'row')
  el.setAttribute('aria-level', String(d.indent + 1))
  el.setAttribute('data-testid', 'register-new-row')
  el.setAttribute('data-indent', String(d.indent))
  const head = grid.querySelector<HTMLElement>('[data-testid="register-header"]')
  el.style.cssText = `display:grid;align-items:center;min-height:30px;border-bottom:1px solid var(--pp-hairline);background:var(--pp-hover);grid-template-columns:${head?.style.gridTemplateColumns ?? ''}`
  const rows = [...grid.querySelectorAll<HTMLElement>('[data-testid="register-row"]')]
  const anchor = d.domKey === null ? undefined : rows.find((r) => r.dataset.key === d.domKey)
  const last = anchor ?? rows[rows.length - 1]
  if (last) last.after(el)
  else grid.append(el)
  return el
}

watch(
  () => ctl.draft.value?.id,
  () => {
    host.value?.remove()
    host.value = null
    const d = ctl.draft.value
    if (!d) return
    host.value = placeDraft(d)
    if (!host.value) ctl.cancelDraft()
    else host.value.scrollIntoView?.({ block: 'nearest' })
  },
  { flush: 'sync' },
)

function add(): void {
  ctl.openDraft()
}

// --- keyboard ----------------------------------------------------------------------------------------

const editingTarget = 'input, textarea, select, [contenteditable="true"]'

function onKeydown(event: KeyboardEvent): void {
  const target = event.target
  if (!(target instanceof HTMLElement) || event.defaultPrevented) return
  if (target.closest(editingTarget)) return
  const region = regionOf()
  if (!region || !region.contains(target)) return
  // Tab keeps its job in the toolbar (moving between its buttons); only the register uses it to indent.
  if (event.key === 'Tab' && !target.closest('[data-testid="register-grid"]')) return
  if (ctl.onKey(event)) {
    event.preventDefault()
    // the register's own handler (Alt+Arrow would move the selection) must not see the key
    event.stopImmediatePropagation()
  }
}

onMounted(() => {
  ctl.gridEl.value = gridOf()
  document.addEventListener('keydown', onKeydown, true)
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown, true)
  host.value?.remove()
  disposeArrange(props.view)
})

function onDone(): void {
  focusGrid()
}
</script>

<template>
  <div ref="root" class="bar">
    <button type="button" class="btn add" data-testid="register-add" @mousedown.prevent @click="add">+ Element</button>
    <select class="btn type" :value="ctl.lastType.value" aria-label="Type of the new element" data-testid="register-add-type" @change="onType">
      <option v-for="t in elementTypesFor(ctl.view.outline ?? 'requirements')" :key="t.value" :value="t.value">{{ t.label }}</option>
    </select>
    <span class="sep" aria-hidden="true" />
    <button type="button" class="btn" :disabled="selection.count.value === 0" data-testid="register-outdent" @mousedown.prevent @click="ctl.indent(-1)">⇤ Outdent</button>
    <button type="button" class="btn" :disabled="selection.count.value === 0" data-testid="register-indent" @mousedown.prevent @click="ctl.indent(1)">⇥ Indent</button>
    <button type="button" class="btn icon" aria-label="Move up" title="Move up (Alt+↑)" :disabled="!ctl.canMove('up')" data-testid="register-move-up" @mousedown.prevent @click="ctl.move('up')">↑</button>
    <button type="button" class="btn icon" aria-label="Move down" title="Move down (Alt+↓)" :disabled="!ctl.canMove('down')" data-testid="register-move-down" @mousedown.prevent @click="ctl.move('down')">↓</button>
    <span class="sep" aria-hidden="true" />
    <button type="button" class="btn" :disabled="selection.count.value === 0" data-testid="register-delete" @mousedown.prevent @click="ctl.deleteSelected()">Delete</button>
    <span class="count" role="status" data-testid="register-selected-count">{{ selection.count.value }} selected</span>
  </div>

  <Teleport v-if="host && ctl.draft.value" :to="host">
    <DraftRow :draft="ctl.draft.value" :ctl="ctl" :columns="view.columns.value.length" :on-done="onDone" />
  </Teleport>

  <Teleport to="body">
    <div
      v-if="ctl.drag.value?.indicator"
      class="drop"
      :class="{ refused: ctl.drag.value.refused !== null }"
      :style="{ top: ctl.drag.value.indicator.top - 1 + 'px', left: ctl.drag.value.indicator.left + 'px', width: ctl.drag.value.indicator.width + 'px' }"
      :title="ctl.drag.value.refused ?? undefined"
      data-testid="register-drop-indicator"
      :data-refused="ctl.drag.value.refused !== null"
    />
  </Teleport>
</template>

<style scoped>
.bar {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.btn {
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.btn:disabled {
  color: var(--pp-muted);
  cursor: default;
  opacity: 0.6;
}
.btn:not(:disabled):hover {
  background: var(--pp-hover);
}
.btn.icon {
  padding: 0;
  width: 29px;
}
.btn.type {
  padding: 0 4px;
}
.sep {
  align-self: stretch;
  width: 1px;
  margin: 6px 6px;
  background: var(--pp-border);
}
.count {
  margin-left: auto;
  font-size: 12px;
  color: var(--pp-muted);
}
.drop {
  position: fixed;
  z-index: 1000;
  height: 2px;
  background: var(--pp-accent);
  pointer-events: none;
}
.drop.refused {
  height: 3px;
  background: repeating-linear-gradient(90deg, var(--pp-danger) 0 6px, transparent 6px 10px);
}
</style>
