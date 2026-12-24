<script setup lang="ts">
// The statement of a requirement or assumption, edited in its row (S8 wireframe alternative A):
// double-click, type, Enter saves (set_field), Esc cancels. Tab leaves the field to the next one and
// saves; it never indents the row. Leaving the field any other way also saves.
// A statement written over several lines is shown and edited over several lines (#230): Enter starts a
// new line and Ctrl+Enter saves. In a one-line statement, Shift+Enter adds a line break.
import { computed, nextTick, ref } from 'vue'
import { originAttrs } from '@/components/provenance/origin'
import type { RegisterView } from '../context'
import { writtenText } from '@/dialogs/details/requirement'
import type { RegisterLine } from '../model'
import { submitSetField } from './submit'

const props = defineProps<{ line: RegisterLine; view: RegisterView }>()

const editing = ref(false)
const draft = ref('')
const original = ref('')
const empty = ref(false)
const input = ref<HTMLTextAreaElement | null>(null)
/** The edit ended (saved or cancelled): a blur that follows must not save again. */
let finished = true

const text = computed(() => (props.line.record ? (writtenText(props.line.record, 'statement') ?? '') : ''))
/** Enter starts a new line instead of saving: the statement is written over several lines. */
const multiline = computed(() => draft.value.includes('\n') || original.value.includes('\n'))

function grow(): void {
  const el = input.value
  if (!el) return
  el.style.height = 'auto'
  if (el.scrollHeight > 0) el.style.height = `${el.scrollHeight}px`
}

/** The record as it was when editing started: the save is checked against its fingerprint (TO #193). */
let base: { id: string; fingerprint: string } | null = null

function start(): void {
  if (editing.value || !props.line.record) return
  base = { id: props.line.record.id, fingerprint: props.line.record.fingerprint }
  original.value = text.value
  draft.value = text.value
  empty.value = false
  finished = false
  editing.value = true
  void nextTick(() => {
    const el = input.value
    if (!el) return
    el.focus()
    el.setSelectionRange(el.value.length, el.value.length)
    grow()
  })
}

function cancel(): void {
  finished = true
  editing.value = false
}

/** Save; `leaving` is a blur: an empty statement is dropped then, instead of keeping the field open. */
function commit(leaving: boolean): void {
  if (finished) return
  const value = draft.value.trim()
  if (value === '') {
    if (leaving) cancel()
    else empty.value = true
    return
  }
  const record = base
  cancel()
  if (!record || value === original.value) return
  void submitSetField(props.view.edits, record, 'statement', value)
}

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.stopPropagation()
    const save = multiline.value ? event.ctrlKey || event.metaKey : !event.shiftKey
    if (!save) return // the text area adds the line break
    event.preventDefault()
    commit(false)
  } else if (event.key === 'Escape') {
    event.stopPropagation()
    event.preventDefault()
    cancel()
  } else if (event.key === 'Tab') {
    // The browser moves to the next field, and the blur saves; the register must not indent the row.
    event.stopPropagation()
  }
}

function onInput(): void {
  empty.value = false
  grow()
}
</script>

<template>
  <span
    v-if="!editing"
    class="statement"
    v-bind="originAttrs(line.record?.provenance, true)"
    title="Double-click to edit"
    data-testid="register-statement"
    @dblclick.stop="start"
  >{{ text }}</span>
  <span v-else class="editor" @click.stop @dblclick.stop>
    <textarea
      ref="input"
      v-model="draft"
      rows="1"
      class="input"
      :class="{ invalid: empty }"
      :title="multiline ? 'Enter starts a new line · Ctrl+Enter saves · Esc cancels' : 'Enter saves · Shift+Enter adds a line · Esc cancels'"
      :aria-label="`Statement of ${line.record?.id}`"
      :aria-invalid="empty"
      data-testid="statement-input"
      @keydown="onKeydown"
      @input="onInput"
      @blur="commit(true)"
    />
    <span v-if="empty" class="error" role="alert" data-testid="statement-error">A statement cannot be empty. Esc cancels.</span>
  </span>
</template>

<style scoped>
.statement {
  min-width: 0;
  white-space: pre-line;
}
.editor {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.input {
  box-sizing: border-box;
  width: 100%;
  margin: 0;
  padding: 2px 4px;
  border: 1px solid var(--pp-accent);
  border-radius: 3px;
  background: var(--pp-bg);
  color: inherit;
  font: inherit;
  line-height: inherit;
  resize: none;
  overflow: hidden;
}
.input.invalid {
  border-style: dashed;
}
.error {
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
