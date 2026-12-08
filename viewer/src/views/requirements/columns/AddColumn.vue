<script setup lang="ts">
// The + at the end of the column headers (S8 wireframe state c): asks for a name and sends add_column.
// The column is added last; its ID is formed by the service from the name.
import { computed, nextTick, ref } from 'vue'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import type { RegisterView } from '../context'
import { slugId } from './columns'

const props = defineProps<{ view: RegisterView }>()

const open = ref(false)
const name = ref('')
const dialog = ref<HTMLElement | null>(null)
const input = ref<HTMLInputElement | null>(null)

const trimmed = computed(() => name.value.trim())
const taken = computed(() => props.view.columns.value.some((c) => c.name === trimmed.value))
const problem = computed(() => (taken.value ? `There is already a column named “${trimmed.value}”.` : ''))
const canAdd = computed(() => trimmed.value !== '' && !taken.value)

function show(): void {
  name.value = ''
  open.value = true
  void nextTick(() => input.value?.focus())
}
function close(): void {
  open.value = false
}
useEscape(open, close)

function add(): void {
  if (!canAdd.value) return
  const value = trimmed.value
  close()
  void props.view.edits.submit(
    { op: 'add_column', name: value },
    {
      optimistic: (draft) => {
        // names are unique: a snapshot that arrived before the answer may already have the column
        if (draft.register.columns.some((c) => c.name === value)) return
        const id = slugId(value, draft.register.columns.map((c) => c.id))
        draft.register.columns.push({ id, name: value })
      },
    },
  )
}
</script>

<template>
  <button type="button" class="add" aria-label="Add column" title="Add a column" data-testid="column-add" @click.stop="show">+</button>
  <Teleport to="body">
    <div v-if="open" class="backdrop" data-testid="column-add-backdrop" @mousedown.self="close">
      <form
        ref="dialog"
        class="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="column-add-title"
        tabindex="-1"
        data-testid="column-add-dialog"
        @keydown="trapTab(dialog, $event)"
        @submit.prevent="add"
      >
        <h2 id="column-add-title">New column</h2>
        <label class="field">
          <span>Name</span>
          <input ref="input" v-model="name" type="text" autocomplete="off" :aria-invalid="taken" data-testid="column-add-name" />
        </label>
        <p v-if="problem" class="problem" role="alert" data-testid="column-add-problem">{{ problem }}</p>
        <div class="buttons">
          <span class="spacer" />
          <button type="button" data-testid="column-add-cancel" @click="close">Cancel</button>
          <button type="submit" class="primary" :disabled="!canAdd" data-testid="column-add-confirm">Add</button>
        </div>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.add {
  width: 24px;
  height: 22px;
  padding: 0;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  background: var(--pp-bg);
  color: inherit;
  font: inherit;
  font-weight: 700;
  line-height: 1;
  cursor: pointer;
}
.add:hover {
  background: var(--pp-hover);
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
  width: 340px;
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
  margin: 0 0 12px;
  font-size: 16px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
}
.field input {
  height: 28px;
  padding: 0 6px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  font: inherit;
}
.problem {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--pp-muted);
}
.buttons {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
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
.buttons button:disabled {
  color: var(--pp-muted);
  cursor: default;
}
.buttons button.primary:disabled {
  color: var(--pp-on-accent);
  opacity: 0.45;
}
</style>
