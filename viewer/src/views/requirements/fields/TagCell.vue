<script setup lang="ts">
// One tag cell of a row (S8 wireframe state b): double-click (or Enter, F2, or type on the focused cell)
// to edit, as every cell of the requirement views (#365; a click only selects the row); Enter saves (set_tag), Esc cancels, an
// empty value clears the tag. Values already used in this column are suggested while typing; any
// other text is accepted as typed. Tab leaves the cell to the next field and saves.
import { computed, nextTick, ref } from 'vue'
import type { RegisterColumn } from '@/contract/snapshot'
import type { RegisterView } from '../context'
import type { RegisterLine } from '../model'
import { rowRefOf, submitSetTag, tagSuggestions } from './submit'

const props = defineProps<{ line: RegisterLine; column: RegisterColumn; value: string; view: RegisterView }>()

const editing = ref(false)
const draft = ref('')
const original = ref('')
/** The owner typed something: suggestions show only then. */
const typed = ref(false)
/** The highlighted suggestion (arrow keys); -1 for none. */
const active = ref(-1)
const place = ref<Record<string, string>>({})
const input = ref<HTMLInputElement | null>(null)
const button = ref<HTMLButtonElement | null>(null)
let finished = true

const row = computed(() => rowRefOf(props.line))
const label = computed(() => `${props.column.name} of ${props.line.record?.id ?? props.line.row.text ?? 'row'}`)

/** Only this column's values: the rows are filtered by the column's id. */
const suggestions = computed(() => (editing.value && typed.value ? tagSuggestions(props.view.register.value.rows, props.column.id, draft.value) : []))

function position(): void {
  const rect = input.value?.getBoundingClientRect()
  if (!rect) return
  place.value = { left: `${rect.left}px`, top: `${rect.bottom}px`, minWidth: `${rect.width}px` }
}

/** The row as it was when editing started: the save is checked against its fingerprint (TO #193). */
let base: typeof row.value = null

function start(initial?: string): void {
  if (editing.value || !row.value) return
  base = row.value
  original.value = props.value
  draft.value = initial ?? props.value
  typed.value = initial !== undefined
  active.value = -1
  finished = false
  editing.value = true
  void nextTick(() => {
    const el = input.value
    if (!el) return
    el.focus()
    if (initial === undefined) el.select()
    else el.setSelectionRange(el.value.length, el.value.length)
    position()
  })
}

function cancel(): void {
  finished = true
  editing.value = false
}

function commit(value = draft.value): void {
  if (finished) return
  const target = base
  const next = value.trim()
  cancel()
  if (!target || next === original.value.trim()) return
  void submitSetTag(props.view.edits, target, props.column.id, next === '' ? null : next)
}

/** After Enter or Esc the keyboard stays on the cell. */
function refocus(): void {
  void nextTick(() => button.value?.focus())
}

function choose(value: string): void {
  draft.value = value
  commit(value)
  refocus()
}

function onInput(): void {
  typed.value = true
  active.value = -1
  position()
}

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  const n = suggestions.value.length
  if (event.key === 'Enter') {
    event.stopPropagation()
    event.preventDefault()
    if (active.value >= 0 && active.value < n) choose(suggestions.value[active.value]!)
    else {
      commit()
      refocus()
    }
  } else if (event.key === 'Escape') {
    event.stopPropagation()
    event.preventDefault()
    cancel()
    refocus()
  } else if (event.key === 'Tab') {
    event.stopPropagation()
  } else if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && n > 0) {
    event.preventDefault()
    active.value = event.key === 'ArrowDown' ? (active.value + 1) % n : (active.value - 1 + n) % n
  }
}

/** On the cell's button: Tab moves on (it does not indent the row); a character starts typing. */
function onButtonKey(event: KeyboardEvent): void {
  if (event.key === 'Tab') event.stopPropagation()
  else if (event.key === 'Enter' || event.key === 'F2') {
    event.preventDefault()
    event.stopPropagation()
    start()
  }
  else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey && event.key !== ' ') {
    event.preventDefault()
    start(event.key)
  }
}
</script>

<template>
  <span v-if="!row" class="static">{{ value }}</span>
  <button v-else-if="!editing" ref="button" type="button" class="cell-btn" :aria-label="`Edit ${label}`" title="Double-click to edit" data-testid="tag-cell" @dblclick.stop="start()" @keydown="onButtonKey">
    {{ value }}
  </button>
  <span v-else class="editor" @click.stop @dblclick.stop>
    <input
      ref="input"
      v-model="draft"
      type="text"
      class="input"
      role="combobox"
      autocomplete="off"
      aria-autocomplete="list"
      :aria-expanded="suggestions.length > 0"
      :aria-label="label"
      data-testid="tag-input"
      @keydown="onKeydown"
      @input="onInput"
      @blur="commit()"
    />
    <Teleport to="body">
      <ul v-if="suggestions.length" class="suggest" role="listbox" :style="place" :aria-label="`Values used in ${column.name}`" data-testid="tag-suggestions">
        <li
          v-for="(s, i) in suggestions"
          :key="s"
          role="option"
          :aria-selected="i === active"
          :class="{ active: i === active }"
          data-testid="tag-suggestion"
          @mousedown.prevent
          @click="choose(s)"
        >
          {{ s }}
        </li>
      </ul>
    </Teleport>
  </span>
</template>

<style scoped>
.cell-btn {
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-height: 24px;
  margin: 0;
  padding: 0 2px;
  border: 1px solid transparent;
  border-radius: 3px;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: text;
}
.cell-btn:hover {
  border-color: var(--pp-hairline);
}
.cell-btn:focus-visible {
  border-color: var(--pp-border);
  outline: none;
}
.editor {
  display: block;
}
.input {
  box-sizing: border-box;
  width: 100%;
  height: 24px;
  margin: 0;
  padding: 0 4px;
  border: 1px solid var(--pp-accent);
  border-radius: 3px;
  background: var(--pp-bg);
  color: inherit;
  font: inherit;
}
.suggest {
  position: fixed;
  z-index: 60;
  margin: 0;
  padding: 2px 0;
  list-style: none;
  background: var(--pp-bg);
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  box-shadow: var(--pp-shadow-popover);
  font-size: 13px;
}
.suggest li {
  padding: 3px 10px;
  cursor: pointer;
  white-space: nowrap;
}
.suggest li:hover,
.suggest li.active {
  background: var(--pp-selected);
}
</style>
