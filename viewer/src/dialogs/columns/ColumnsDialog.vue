<script setup lang="ts">
// Columns dialog (S2, wireframe columns-dialog-pc.svg): tick the WBS columns to show, reorder them
// (drag or ▲▼), Apply, Reset to default. WBS number and Name are always shown and stay on top.
// The choice is kept per plan folder in the browser (prefs 'columns'), never in the plan files.
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '../shared/escape'
import { trapTab } from '../shared/focusTrap'
import {
  COLUMNS_PREF_KEY,
  FIXED_COLUMNS,
  choicesFor,
  chosenColumnIds,
  columnDef,
  defaultColumns,
  isDefaultColumns,
  moveChoice,
  moveChoiceTo,
  visibleOf,
  type ColumnChoice,
  type ColumnId,
} from './columns'

const { commands, prefs, view } = useAppContext()

const open = ref(false)
const draft = ref<ColumnChoice[]>([])
const dialog = ref<HTMLElement | null>(null)
const dragId = ref<ColumnId | null>(null)
const dropIndex = ref<number | null>(null)

// The layout the dialog was opened from: its default applies while nothing is stored (columns.ts).
const wbsOnly = computed(() => view.current.value === 'wbs-only')
const stored = computed(() => chosenColumnIds(prefs, wbsOnly.value))
const fixedCount = FIXED_COLUMNS.length

function show(): void {
  draft.value = choicesFor(stored.value)
  open.value = true
  void nextTick(() => dialog.value?.focus())
}
function close(): void {
  open.value = false
  dragId.value = null
  dropIndex.value = null
}

const off = commands.on('columns.open', show)
onBeforeUnmount(off)
useEscape(open, close)

function apply(): void {
  const ids = visibleOf(draft.value)
  if (isDefaultColumns(ids, wbsOnly.value)) prefs.reset(COLUMNS_PREF_KEY)
  else prefs.set(COLUMNS_PREF_KEY, ids)
  close()
}

/** Back to the layout's default set, at once (the dialog stays open and shows it). */
function resetToDefault(): void {
  prefs.reset(COLUMNS_PREF_KEY)
  draft.value = choicesFor([...defaultColumns(wbsOnly.value)])
}

function toggle(choice: ColumnChoice): void {
  if (columnDef(choice.id).fixed) return
  choice.checked = !choice.checked
}
function move(id: ColumnId, delta: -1 | 1): void {
  draft.value = moveChoice(draft.value, id, delta)
}
function canMove(index: number, delta: -1 | 1): boolean {
  const target = index + delta
  return index >= fixedCount && target >= fixedCount && target < draft.value.length
}

function onDragStart(event: DragEvent, id: ColumnId): void {
  dragId.value = id
  event.dataTransfer?.setData('text/plain', id)
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}
function onDragOver(event: DragEvent, index: number): void {
  if (dragId.value === null) return
  event.preventDefault()
  dropIndex.value = Math.max(index, fixedCount)
}
function onDrop(event: DragEvent, index: number): void {
  if (dragId.value === null) return
  event.preventDefault()
  draft.value = moveChoiceTo(draft.value, dragId.value, index)
  dragId.value = null
  dropIndex.value = null
}
function onDragEnd(): void {
  dragId.value = null
  dropIndex.value = null
}

defineExpose({ open, draft })
</script>

<template>
  <div v-if="open" class="backdrop" data-testid="columns-backdrop" @mousedown.self="close">
    <div
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="columns-title"
      tabindex="-1"
      data-testid="columns-dialog"
      @keydown="trapTab(dialog, $event)"
    >
      <h2 id="columns-title">Columns</h2>
      <p class="lead">Choose the WBS columns to show. Applies to this folder.</p>
      <ul class="list" data-testid="columns-list">
        <li
          v-for="(choice, i) in draft"
          :key="choice.id"
          class="item"
          :class="{ fixed: columnDef(choice.id).fixed, over: dropIndex === i && dragId !== choice.id, dragging: dragId === choice.id }"
          :draggable="!columnDef(choice.id).fixed"
          :data-testid="`column-${choice.id}`"
          :data-checked="choice.checked"
          @dragstart="onDragStart($event, choice.id)"
          @dragover="onDragOver($event, i)"
          @drop="onDrop($event, i)"
          @dragend="onDragEnd"
        >
          <label class="check">
            <input
              type="checkbox"
              :checked="choice.checked"
              :disabled="columnDef(choice.id).fixed"
              :data-testid="`column-${choice.id}-check`"
              @change="toggle(choice)"
            />
            <span class="label">{{ columnDef(choice.id).label }}</span>
          </label>
          <span class="grip" aria-hidden="true">{{ columnDef(choice.id).fixed ? '' : '⋮⋮' }}</span>
          <span class="arrows">
            <button
              type="button"
              :disabled="!canMove(i, -1)"
              :aria-label="`Move ${columnDef(choice.id).label} up`"
              :data-testid="`column-${choice.id}-up`"
              @click="move(choice.id, -1)"
            >
              ▲
            </button>
            <button
              type="button"
              :disabled="!canMove(i, 1)"
              :aria-label="`Move ${columnDef(choice.id).label} down`"
              :data-testid="`column-${choice.id}-down`"
              @click="move(choice.id, 1)"
            >
              ▼
            </button>
          </span>
        </li>
      </ul>
      <p class="hint">Drag ⋮⋮ or use ▲▼ to reorder. WBS number and Name are always shown.</p>
      <div class="buttons">
        <button type="button" data-testid="columns-reset" @click="resetToDefault">Reset to default</button>
        <span class="spacer" />
        <button type="button" data-testid="columns-cancel" @click="close">Cancel</button>
        <button type="button" class="primary" data-testid="columns-apply" @click="apply">Apply</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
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
  width: 420px;
  max-height: calc(100vh - 32px);
  overflow: auto;
  padding: 20px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
}
.dialog:focus {
  outline: none;
}
h2 {
  margin: 0 0 4px;
  font-size: 16px;
}
.lead {
  margin: 0 0 14px;
  font-size: 12px;
  color: var(--pp-muted);
}
.list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.item {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 4px;
  border-top: 2px solid transparent;
}
.item[draggable='true'] {
  cursor: grab;
}
.item.over {
  border-top-color: var(--pp-text);
}
.item.dragging {
  opacity: 0.5;
}
.check {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.item.fixed .label {
  color: var(--pp-muted);
}
.grip {
  width: 16px;
  color: var(--pp-muted);
  text-align: center;
  letter-spacing: -2px;
}
.arrows {
  display: flex;
  gap: 2px;
}
.arrows button {
  width: 24px;
  height: 22px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 3px;
  background: none;
  font-size: 10px;
  cursor: pointer;
}
.arrows button:hover:not(:disabled) {
  border-color: var(--pp-border);
  background: var(--pp-hover);
}
.arrows button:disabled {
  color: var(--pp-hairline);
  cursor: default;
}
.hint {
  margin: 10px 0 14px;
  font-size: 12px;
  color: var(--pp-muted);
}
.buttons {
  display: flex;
  align-items: center;
  gap: 10px;
}
.spacer {
  flex: 1;
}
.buttons button {
  height: 30px;
  padding: 0 16px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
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
