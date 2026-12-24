<script setup lang="ts">
// One tag of a requirement in the details panel (#357): a text box that saves with set_tag when it is
// left (Tab, a click elsewhere, Enter), like the tag cell in the row. Esc puts the value back. An
// emptied box clears the tag. The values already used in this column are offered while typing; any
// other text is accepted as typed.
import { computed, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { RowRef } from '@/contract/edit'
import type { TagEditorProps } from '@/dialogs/details/fieldEditor'
import { submitSetTag } from './submit'

const props = defineProps<TagEditorProps>()
const { edits } = useAppContext()

const draft = ref(props.value)
/** What the tag held when the owner started: only a change from this is saved. */
const started = ref(props.value)
const dirty = ref(false)
/** The row as it was when the owner started: the save is checked against its fingerprint (TO #193). */
let base: RowRef | null = null

/** How an edit addresses the requirement's row: its position in register.yaml, or its ID when unarranged. */
function rowRef(): RowRef | null {
  const row = edits.view.value?.register.rows.find((r) => r.kind === 'req' && r.id === props.id)
  if (!row) return null
  if (row.arranged && row.index !== null && row.fingerprint !== null) return { index: row.index, fingerprint: row.fingerprint }
  return { id: props.id }
}

// The text follows the plan (an agent's change, an edit in the row) except while the owner is typing.
watch(
  () => props.value,
  (value) => {
    if (!dirty.value) {
      draft.value = value
      started.value = value
    }
  },
)
// Another requirement was selected: start over.
watch(
  () => props.id,
  () => {
    draft.value = props.value
    started.value = props.value
    dirty.value = false
    base = null
  },
)

/** Only this column's values, most used first. */
const choices = computed(() => {
  const counts = new Map<string, number>()
  for (const row of edits.view.value?.register.rows ?? []) {
    const v = row.tags[props.column]
    if (v) counts.set(v, (counts.get(v) ?? 0) + 1)
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([v]) => v)
})
const listId = computed(() => `req-tag-choices-${props.column.replace(/[^a-z0-9]/gi, '-')}`)

function onFocus(): void {
  started.value = props.value
  dirty.value = false
  base = rowRef()
}

function onInput(): void {
  dirty.value = true
}

function save(): void {
  const wasDirty = dirty.value
  dirty.value = false
  if (!wasDirty) return
  const value = draft.value.trim()
  const target = base ?? rowRef()
  base = null
  if (value === started.value.trim() || !target) {
    draft.value = props.value
    return
  }
  // Refused or in conflict: the display goes back to the plan's value and the watch above shows it.
  void submitSetTag(edits, target, props.column, value === '' ? null : value)
}

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Escape' && dirty.value) {
    event.stopPropagation() // the panel stays open: Esc puts the tag back first
    event.preventDefault()
    draft.value = started.value
    dirty.value = false
  } else if (event.key === 'Enter') {
    event.preventDefault()
    save()
    base = rowRef()
  }
}
</script>

<template>
  <div class="field" :data-column="column">
    <input
      v-model="draft"
      type="text"
      class="input"
      autocomplete="off"
      :list="choices.length ? listId : undefined"
      :aria-label="`${label} tag`"
      :data-testid="`tag-editor-${column}`"
      @focus="onFocus"
      @input="onInput"
      @keydown="onKeydown"
      @blur="save"
    />
    <datalist v-if="choices.length" :id="listId">
      <option v-for="c in choices" :key="c" :value="c" />
    </datalist>
  </div>
</template>

<style scoped>
.field {
  display: flex;
  flex-direction: column;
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
}
.input:focus {
  border-color: var(--pp-accent);
  outline: none;
}
</style>
