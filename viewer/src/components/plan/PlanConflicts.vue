<script setup lang="ts">
// Conflicts (409) of calendar or people edits: somebody else changed the item since the snapshot the
// edit was made from. Nothing was written; the next snapshot shows their version. What was typed is
// offered with Copy so it is not lost.
import { computed } from 'vue'
import type { ConflictItemKind } from '@/contract/edit'
import type { EditsStore } from '@/stores/edits'

const props = defineProps<{ edits: EditsStore; kinds: ConflictItemKind[]; names?: Record<string, string> }>()

const shown = computed(() => props.edits.conflicts.value.filter((c) => props.kinds.includes(c.item.kind)))

function label(kind: ConflictItemKind, id: string | undefined): string {
  if (kind === 'calendar') return 'The calendar'
  const name = id ? props.names?.[id] : undefined
  return name ? `${name} (${id})` : id ?? 'This person'
}

function copy(text: string): void {
  void navigator.clipboard?.writeText(text)
}
</script>

<template>
  <div v-for="c in shown" :key="c.id" class="conflict" role="alert" data-testid="plan-conflict">
    <span class="msg">
      <strong>{{ label(c.item.kind, c.item.id) }}</strong> was changed by someone else, so your change was not saved.
      <template v-if="c.yours !== null"> You typed: <q data-testid="plan-conflict-yours">{{ c.yours }}</q></template>
    </span>
    <button v-if="c.yours !== null" type="button" @click="copy(c.yours)">Copy</button>
    <button type="button" aria-label="Dismiss" data-testid="plan-conflict-dismiss" @click="edits.dismissConflict(c.id)">✕</button>
  </div>
</template>

<style scoped>
.conflict {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 16px;
  background: var(--pp-warn-tint);
  border-bottom: 1px solid var(--pp-warn-border);
}
.msg {
  flex: 1;
}
button {
  font: inherit;
  border: 1px solid var(--pp-border);
  background: var(--pp-bg);
  border-radius: var(--pp-radius-sm);
  padding: 1px 8px;
  cursor: pointer;
}
</style>
