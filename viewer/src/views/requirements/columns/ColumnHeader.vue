<script setup lang="ts">
// A tag column's header with its menu (S8 wireframe state c): Rename, Move left, Move right, Remove
// column…. The menu opens with the ▾ button or a right-click. Remove asks first, Cancel changes nothing.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import type { RegisterColumn } from '@/contract/snapshot'
import type { RegisterView } from '../context'
import { positionOf } from './columns'

const props = defineProps<{ column: RegisterColumn; view: RegisterView }>()

const menuOpen = ref(false)
const renaming = ref(false)
const confirming = ref(false)
const draft = ref('')
const place = ref<Record<string, string>>({})
const button = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const renameInput = ref<HTMLInputElement | null>(null)
const dialog = ref<HTMLElement | null>(null)
const cancelButton = ref<HTMLButtonElement | null>(null)
let finished = true

const position = computed(() => positionOf(props.view.columns.value, props.column.id))
const last = computed(() => props.view.columns.value.length - 1)
const withValues = computed(() => props.view.register.value.rows.filter((r) => (r.tags[props.column.id] ?? '') !== '').length)

// --- menu --------------------------------------------------------------------------------------------

function openMenu(): void {
  const rect = button.value?.getBoundingClientRect()
  place.value = rect ? { left: `${rect.left}px`, top: `${rect.bottom}px` } : {}
  menuOpen.value = true
  void nextTick(() => enabledItems()[0]?.focus())
}
function closeMenu(): void {
  menuOpen.value = false
}
function toggleMenu(): void {
  if (menuOpen.value) closeMenu()
  else openMenu()
}
function onContextMenu(event: MouseEvent): void {
  event.preventDefault()
  const at = { left: `${event.clientX}px`, top: `${event.clientY}px` }
  menuOpen.value = true
  place.value = at
  void nextTick(() => enabledItems()[0]?.focus())
}
useEscape(menuOpen, closeMenu)

function enabledItems(): HTMLElement[] {
  return [...(menu.value?.querySelectorAll<HTMLElement>('[role=menuitem]:not([disabled])') ?? [])]
}
function onMenuKey(event: KeyboardEvent): void {
  const items = enabledItems()
  const at = items.indexOf(document.activeElement as HTMLElement)
  if (event.key === 'ArrowDown') items[(at + 1) % items.length]?.focus()
  else if (event.key === 'ArrowUp') items[(at - 1 + items.length) % items.length]?.focus()
  else if (event.key === 'Home') items[0]?.focus()
  else if (event.key === 'End') items[items.length - 1]?.focus()
  else if (event.key === 'Tab') closeMenu()
  else return
  if (event.key !== 'Tab') event.preventDefault()
}

// A click outside the menu closes it.
function onDocumentMouseDown(event: MouseEvent): void {
  const target = event.target as Node | null
  if (menu.value?.contains(target) || button.value?.contains(target)) return
  closeMenu()
}
watch(menuOpen, (isOpen) => {
  if (isOpen) document.addEventListener('mousedown', onDocumentMouseDown, true)
  else document.removeEventListener('mousedown', onDocumentMouseDown, true)
})
onBeforeUnmount(() => document.removeEventListener('mousedown', onDocumentMouseDown, true))

// --- rename ---------------------------------------------------------------------------------------------

function startRename(): void {
  closeMenu()
  draft.value = props.column.name
  finished = false
  renaming.value = true
  void nextTick(() => {
    renameInput.value?.focus()
    renameInput.value?.select()
  })
}
function cancelRename(): void {
  finished = true
  renaming.value = false
}
function commitRename(): void {
  if (finished) return
  const name = draft.value.trim()
  const taken = props.view.columns.value.some((c) => c.id !== props.column.id && c.name === name)
  if (name === '' || name === props.column.name || taken) {
    cancelRename()
    return
  }
  const id = props.column.id
  cancelRename()
  void props.view.edits.submit(
    { op: 'rename_column', id, name },
    {
      optimistic: (d) => {
        const col = d.register.columns.find((c) => c.id === id)
        if (col) col.name = name
      },
    },
  )
}
function onRenameKey(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.stopPropagation()
    event.preventDefault()
    commitRename()
  } else if (event.key === 'Escape') {
    event.stopPropagation()
    event.preventDefault()
    cancelRename()
  } else if (event.key === 'Tab') {
    event.stopPropagation()
  }
}

// --- move -----------------------------------------------------------------------------------------------

function move(delta: -1 | 1): void {
  closeMenu()
  const id = props.column.id
  const to = position.value + delta
  if (position.value < 0 || to < 0 || to > last.value) return
  void props.view.edits.submit(
    { op: 'move_column', id, to },
    {
      optimistic: (d) => {
        const from = positionOf(d.register.columns, id)
        if (from < 0) return
        const [col] = d.register.columns.splice(from, 1)
        d.register.columns.splice(Math.min(to, d.register.columns.length), 0, col!)
      },
    },
  )
}

// --- remove ---------------------------------------------------------------------------------------------

function askRemove(): void {
  closeMenu()
  confirming.value = true
  void nextTick(() => cancelButton.value?.focus())
}
function cancelRemove(): void {
  confirming.value = false
}
useEscape(confirming, cancelRemove)
function remove(): void {
  const id = props.column.id
  confirming.value = false
  void props.view.edits.submit(
    { op: 'remove_column', id },
    {
      optimistic: (d) => {
        d.register.columns = d.register.columns.filter((c) => c.id !== id)
        for (const row of d.register.rows) delete row.tags[id]
      },
    },
  )
}
</script>

<template>
  <span v-if="!renaming" class="head" @contextmenu="onContextMenu">
    <span class="name" data-testid="column-name">{{ column.name }}</span>
    <button
      ref="button"
      type="button"
      class="more"
      aria-haspopup="menu"
      :aria-expanded="menuOpen"
      :aria-label="`Column ${column.name} menu`"
      data-testid="column-menu-button"
      @click.stop="toggleMenu"
    >
      ▾
    </button>
  </span>
  <input
    v-else
    ref="renameInput"
    v-model="draft"
    type="text"
    class="rename"
    autocomplete="off"
    :aria-label="`New name of column ${column.name}`"
    data-testid="column-rename-input"
    @click.stop
    @keydown="onRenameKey"
    @blur="commitRename"
  />

  <Teleport to="body">
    <div v-if="menuOpen" ref="menu" class="menu" role="menu" :style="place" :aria-label="`Column ${column.name}`" data-testid="column-menu" @keydown="onMenuKey">
      <button type="button" role="menuitem" data-testid="column-rename" @click="startRename">Rename</button>
      <button type="button" role="menuitem" :disabled="position <= 0" data-testid="column-move-left" @click="move(-1)">Move left</button>
      <button type="button" role="menuitem" :disabled="position < 0 || position >= last" data-testid="column-move-right" @click="move(1)">Move right</button>
      <button type="button" role="menuitem" data-testid="column-remove" @click="askRemove">Remove column…</button>
    </div>

    <div v-if="confirming" class="backdrop" data-testid="column-remove-backdrop" @mousedown.self="cancelRemove">
      <div
        ref="dialog"
        class="dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="column-remove-title"
        tabindex="-1"
        data-testid="column-remove-dialog"
        @keydown="trapTab(dialog, $event)"
      >
        <h2 id="column-remove-title">Remove column “{{ column.name }}”?</h2>
        <p v-if="withValues > 0" data-testid="column-remove-body">
          Its values are removed from {{ withValues === 1 ? '1 row' : `${withValues} rows` }}. Undo: revert the file in Git.
        </p>
        <p v-else data-testid="column-remove-body">No row has a value in it. Undo: revert the file in Git.</p>
        <div class="buttons">
          <span class="spacer" />
          <button ref="cancelButton" type="button" data-testid="column-remove-cancel" @click="cancelRemove">Cancel</button>
          <button type="button" class="primary" data-testid="column-remove-confirm" @click="remove">Remove column</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.head {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.more {
  flex: none;
  width: 20px;
  height: 20px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 3px;
  background: none;
  color: inherit;
  font-size: 10px;
  cursor: pointer;
}
.more:hover,
.more[aria-expanded='true'] {
  border-color: var(--pp-border);
  background: var(--pp-hover);
}
.rename {
  box-sizing: border-box;
  width: 100%;
  height: 22px;
  padding: 0 4px;
  border: 1px solid var(--pp-accent);
  border-radius: 3px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font: inherit;
}
.menu {
  position: fixed;
  z-index: 60;
  min-width: 160px;
  display: flex;
  flex-direction: column;
  padding: 3px 0;
  background: var(--pp-bg);
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  box-shadow: var(--pp-shadow-popover);
  font-family: var(--pp-font);
  font-size: 13px;
  font-weight: 400;
  color: var(--pp-text);
}
.menu button {
  padding: 5px 14px;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.menu button:hover:not(:disabled),
.menu button:focus-visible {
  background: var(--pp-selected);
  outline: none;
}
.menu button:disabled {
  color: var(--pp-muted);
  cursor: default;
}
.backdrop {
  position: fixed;
  inset: 0;
  z-index: 200;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--pp-scrim);
}
.dialog {
  width: 380px;
  max-width: calc(100vw - 32px);
  padding: 20px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
  color: var(--pp-text);
  font-family: var(--pp-font);
  font-weight: 400;
}
.dialog:focus {
  outline: none;
}
h2 {
  margin: 0 0 10px;
  font-size: 16px;
}
.dialog p {
  margin: 0 0 8px;
  font-size: 13px;
}
.buttons {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
}
.spacer {
  flex: 1;
}
.buttons button {
  height: 30px;
  padding: 0 16px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-md);
  background: var(--pp-bg);
  color: inherit;
  cursor: pointer;
}
.buttons button.primary {
  border-color: var(--pp-accent);
  background: var(--pp-accent);
  color: var(--pp-on-accent);
  font-weight: 600;
}
.buttons button.primary:hover:not(:disabled) {
  border-color: var(--pp-accent-hover);
  background: var(--pp-accent-hover);
}
</style>
