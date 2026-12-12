<script setup lang="ts">
// "Delete PRJ-010?" (S8 wireframe state e): names the requirement, says what happens, Cancel changes
// nothing, Delete sends delete_requirement (one per ID, in order). Opened by deleteRequest.ts.
import { computed, nextTick, ref, watch } from 'vue'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import type { Requirement } from '@/contract/snapshot'
import type { EditDraft } from '@/stores/edits'
import { pendingDelete } from './deleteState'

const open = computed(() => pendingDelete.value !== null)
const dialog = ref<HTMLElement | null>(null)
const cancelButton = ref<HTMLButtonElement | null>(null)

/** The records the question is about, as the register shows them now. */
const records = computed<Requirement[]>(() => {
  const ask = pendingDelete.value
  if (!ask) return []
  const all = ask.edits.view.value?.requirements.records ?? []
  return ask.ids.map((id) => all.find((r) => r.id === id)).filter((r): r is Requirement => r !== undefined)
})
const single = computed(() => (records.value.length === 1 ? records.value[0]! : null))
const noun = computed(() => (records.value.every((r) => r.kind === 'assumption') ? 'assumption' : 'requirement'))

watch(open, (isOpen) => {
  if (isOpen) void nextTick(() => cancelButton.value?.focus())
})

function close(): void {
  pendingDelete.value = null
}
useEscape(open, close)

function removeFrom(draft: EditDraft, id: string): void {
  const at = draft.register.rows.findIndex((r) => r.kind === 'req' && r.id === id)
  if (at >= 0) {
    // the rows nested under it move up one level
    const level = draft.register.rows[at]!.indent
    for (let i = at + 1; i < draft.register.rows.length && draft.register.rows[i]!.indent > level; i++) draft.register.rows[i]!.indent -= 1
    draft.register.rows.splice(at, 1)
  }
  draft.requirements.records = draft.requirements.records.filter((r) => r.id !== id)
}

function confirm(): void {
  const ask = pendingDelete.value
  if (!ask) return
  const targets = records.value
  close()
  for (const record of targets) {
    void ask.edits.submit(
      { op: 'delete_requirement', id: record.id, fingerprint: record.fingerprint },
      { optimistic: (draft) => removeFrom(draft, record.id) },
    )
  }
}
</script>

<template>
  <div v-if="open && records.length" class="backdrop" data-testid="delete-backdrop" @mousedown.self="close">
    <div
      ref="dialog"
      class="dialog"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="delete-title"
      aria-describedby="delete-body"
      tabindex="-1"
      data-testid="delete-dialog"
      @keydown="trapTab(dialog, $event)"
    >
      <h2 id="delete-title" data-testid="delete-title">{{ single ? `Delete ${single.id}?` : `Delete ${records.length} requirements?` }}</h2>
      <div id="delete-body" class="body" data-testid="delete-body">
        <template v-if="single">
          <p class="quote">“{{ single.statement }}” is removed from the requirements file.</p>
          <p>Its ID will not be reused. Undo: revert the file in Git.</p>
        </template>
        <template v-else>
          <ul class="list">
            <li v-for="r in records" :key="r.id">
              <strong>{{ r.id }}</strong> {{ r.statement }}
            </li>
          </ul>
          <p>They are removed from the requirements file. Their IDs will not be reused. Undo: revert the file in Git.</p>
        </template>
      </div>
      <div class="buttons">
        <span class="spacer" />
        <button ref="cancelButton" type="button" data-testid="delete-cancel" @click="close">Cancel</button>
        <button type="button" class="primary" :aria-label="`Delete ${noun}`" data-testid="delete-confirm" @click="confirm">Delete</button>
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
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 32px);
  overflow: auto;
  padding: 20px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
  color: var(--pp-text);
  font-family: var(--pp-font);
}
.dialog:focus {
  outline: none;
}
h2 {
  margin: 0 0 10px;
  font-size: 16px;
}
.body {
  font-size: 13px;
}
.body p {
  margin: 0 0 8px;
}
.quote {
  overflow-wrap: anywhere;
}
.list {
  margin: 0 0 8px;
  padding-left: 18px;
  max-height: 180px;
  overflow: auto;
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
  border-color: var(--pp-danger);
  background: var(--pp-danger);
  color: var(--pp-on-accent);
  font-weight: 600;
}
.buttons button.primary:hover:not(:disabled) {
  border-color: var(--pp-danger-hover);
  background: var(--pp-danger-hover);
}
</style>
