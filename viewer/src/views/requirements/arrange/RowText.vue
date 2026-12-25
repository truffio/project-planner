<script setup lang="ts">
// The text of a title or a note, edited in place: double-click, type, Enter saves (set_row_text), Esc cancels.
import { nextTick, ref } from 'vue'
import { useAppContext } from '@/app/context'
import type { RegisterView } from '../context'
import type { RegisterLine } from '../model'
import { arrangeFor } from './controller'

const props = defineProps<{ line: RegisterLine; view: RegisterView }>()
const ctl = arrangeFor(props.view, useAppContext())

const editing = ref(false)
const text = ref('')
/** The line as it was when editing started: the save is checked against its fingerprint (TO #193). */
let base: RegisterLine | null = null
const input = ref<HTMLInputElement | null>(null)

async function start(): Promise<void> {
  base = props.line
  text.value = props.line.row.text ?? ''
  editing.value = true
  await nextTick()
  input.value?.focus()
  input.value?.select()
}

function finish(save: boolean): void {
  if (!editing.value) return
  editing.value = false
  if (save) void ctl.setRowText(base ?? props.line, text.value, props.line)
  // the keys (Arrow, Tab, Alt+Arrow) work again from the register
  input.value?.closest<HTMLElement>('[data-testid="register-grid"]')?.focus()
}

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    finish(true)
  } else if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    finish(false)
  }
}
</script>

<template>
  <input
    v-if="editing"
    ref="input"
    v-model="text"
    class="edit"
    :class="`kind-${line.kind}`"
    type="text"
    :aria-label="line.kind === 'title' ? 'Title text' : 'Note text'"
    data-testid="register-row-input"
    @keydown="onKeydown"
    @blur="finish(true)"
    @click.stop
    @dblclick.stop
  />
  <strong v-else-if="line.kind === 'title'" class="title-text" data-testid="register-title" @dblclick.stop="start">{{ line.row.text }}</strong>
  <span v-else class="note-text" data-testid="register-note" @dblclick.stop="start"><span class="pencil" aria-hidden="true">✎</span> {{ line.row.text }}</span>
</template>

<style scoped>
.title-text {
  font-size: 14px;
}
.note-text {
  font-style: italic;
  color: var(--pp-muted);
}
.edit {
  flex: 1;
  min-width: 0;
  padding: 2px 6px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font: inherit;
}
.edit.kind-title {
  font-weight: 700;
}
.edit.kind-note {
  font-style: italic;
}
</style>
