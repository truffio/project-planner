<script setup lang="ts">
// One field of a requirement in the details panel (S8 wireframe alternative B): a text box that saves
// with set_field when it is left (Tab, a click elsewhere; Enter in a one-line box). Esc puts the
// field back. The ID never gets an editor (the panel draws it locked). An emptied field removes the key;
// a statement cannot be emptied.
import { computed, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { FieldEditorProps } from '@/dialogs/details/fieldEditor'
import { submitSetField } from './submit'

const props = defineProps<FieldEditorProps>()
const { edits } = useAppContext()

const draft = ref(props.value)
/** What the field held when the owner started: only a change from this is saved. */
const started = ref(props.value)
/** The record's fingerprint when the owner started: a save is checked against it, so an agent's change
 * made meanwhile gives a conflict (409) instead of being overwritten (TO #193). */
const startedFingerprint = ref(props.fingerprint)
const dirty = ref(false)
const focused = ref(false)
const error = ref('')

// The text follows the plan (an agent's change, a snapshot) except while the owner is typing in it.
watch(
  () => props.value,
  (value) => {
    if (!dirty.value) {
      draft.value = value
      started.value = value
      startedFingerprint.value = props.fingerprint
    }
  },
)
// Another requirement was selected: start over.
watch(
  () => props.id,
  () => {
    draft.value = props.value
    started.value = props.value
    startedFingerprint.value = props.fingerprint
    dirty.value = false
    focused.value = false
    error.value = ''
  },
)

/** Values other records use for this field: offered while typing, never required. */
const choices = computed(() => {
  if (props.field === 'statement' || props.field.startsWith('provenance.')) return []
  const out = new Set<string>()
  for (const r of edits.view.value?.requirements.records ?? []) {
    const v = props.field === 'level' ? r.level : props.field === 'requirement_type' ? r.requirement_type : r.fields[props.field]
    if (v) out.add(v)
  }
  return [...out].sort((a, b) => a.localeCompare(b))
})
const listId = computed(() => `req-field-choices-${props.field.replace(/[^a-z0-9]/gi, '-')}`)

function onFocus(): void {
  focused.value = true
  started.value = props.value
  startedFingerprint.value = props.fingerprint
  dirty.value = false
  error.value = ''
}

function onInput(): void {
  dirty.value = true
  error.value = ''
}

function save(): void {
  const wasDirty = dirty.value
  dirty.value = false
  focused.value = false
  if (!wasDirty) return
  const value = draft.value.trim()
  if (value === started.value.trim()) {
    draft.value = props.value
    return
  }
  if (value === '' && props.field === 'statement') {
    error.value = 'A statement cannot be empty.'
    draft.value = props.value
    return
  }
  // Refused or in conflict: the display goes back to the plan's text and the watch above shows it.
  void submitSetField(edits, { id: props.id, fingerprint: startedFingerprint.value }, props.field, value === '' ? null : value)
}

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Escape' && dirty.value) {
    event.stopPropagation() // the panel stays open: Esc puts the field back first
    event.preventDefault()
    draft.value = started.value
    dirty.value = false
    error.value = ''
  } else if (event.key === 'Enter' && (!props.multiline || event.ctrlKey || event.metaKey)) {
    // A one-line box saves on Enter; a text area keeps Enter for a new line and saves on Ctrl+Enter (#230).
    event.preventDefault()
    save()
  }
}
</script>

<template>
  <div class="field" :data-field="field">
    <textarea
      v-if="multiline"
      v-model="draft"
      class="input"
      rows="3"
      :aria-label="label"
      :aria-invalid="error !== ''"
      :data-testid="`field-editor-${field}`"
      @focus="onFocus"
      @input="onInput"
      @keydown="onKeydown"
      @blur="save"
    />
    <input
      v-else
      v-model="draft"
      type="text"
      class="input"
      autocomplete="off"
      :list="choices.length ? listId : undefined"
      :aria-label="label"
      :aria-invalid="error !== ''"
      :data-testid="`field-editor-${field}`"
      @focus="onFocus"
      @input="onInput"
      @keydown="onKeydown"
      @blur="save"
    />
    <datalist v-if="choices.length" :id="listId">
      <option v-for="c in choices" :key="c" :value="c" />
    </datalist>
    <span v-if="error" class="error" role="alert" data-testid="field-error">{{ error }}</span>
  </div>
</template>

<style scoped>
.field {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.input {
  box-sizing: border-box;
  width: 100%;
  margin: 0;
  padding: 3px 6px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  background: var(--pp-bg);
  color: inherit;
  font: inherit;
  resize: vertical;
}
.input:focus {
  border-color: var(--pp-accent);
  outline: none;
}
.error {
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
