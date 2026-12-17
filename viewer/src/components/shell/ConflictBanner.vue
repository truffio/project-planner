<script setup lang="ts">
// The conflict banner (S11 element 4, D51), the same in every editable view: somebody else changed the
// item since the snapshot the owner's edit was made from, so nothing was written; what the owner typed
// is shown with Copy so it is not lost. When the changes store knows the assistant changed the item,
// it says so. The testids are `<prefix>-conflict`, `-yours`, `-copy`, `-dismiss`.
import { computed } from 'vue'
import type { ConflictItem, ConflictItemKind } from '@/contract/edit'
import { authorWords } from '@/stores/changes'
import type { EditsStore } from '@/stores/edits'
import { useChanges } from './changeMarks'

const props = defineProps<{
  edits: EditsStore
  /** Show only the conflicts of these kinds of item (a view shows its own); all when absent. */
  kinds?: readonly ConflictItemKind[]
  /** Names for the items' IDs (people, ...), for the message. */
  names?: Readonly<Record<string, string>>
  /** Names the testids: `register`, `plan`, ... */
  prefix?: string
}>()

const changes = useChanges()
const prefix = computed(() => props.prefix ?? 'plan')
const shown = computed(() => props.edits.conflicts.value.filter((c) => !props.kinds || props.kinds.includes(c.item.kind)))

function label(item: ConflictItem): string {
  if (item.kind === 'calendar') return 'The calendar'
  if (item.id) {
    const name = props.names?.[item.id]
    return name ? `${name} (${item.id})` : item.id
  }
  return item.index !== undefined ? `Row ${item.index + 1}` : 'This item'
}

/** "the assistant" when the events said so, else "someone else". */
function who(item: ConflictItem): string {
  const author = changes?.authorOf(item.id)
  return author === 'assistant' || author === 'owner-chat' ? authorWords('assistant') : 'someone else'
}

function whose(item: ConflictItem): string {
  return who(item) === 'someone else' ? "the other author's" : "the assistant's"
}

async function copy(text: string): Promise<void> {
  try {
    await navigator.clipboard?.writeText(text)
  } catch {
    // no clipboard permission: the text stays selectable on screen
  }
}
</script>

<template>
  <div v-for="c in shown" :key="c.id" class="conflict" role="alert" :data-testid="`${prefix}-conflict`">
    <div class="msg">
      <p class="head">
        <span aria-hidden="true">⚠</span> <strong>{{ label(c.item) }}</strong> was changed by {{ who(c.item) }} while you were editing it.
      </p>
      <p v-if="c.yours !== null" class="line">
        Your value was not saved: <q class="yours" :data-testid="`${prefix}-conflict-yours`">{{ c.yours }}</q>
        <button type="button" class="copy" :data-testid="`${prefix}-conflict-copy`" @click="copy(c.yours)">Copy</button>
      </p>
      <p v-else class="line">Your change was not saved.</p>
      <p class="line muted">
        The plan shows {{ whose(c.item) }} <template v-if="c.theirs !== null">value (<span :data-testid="`${prefix}-conflict-theirs`">{{ c.theirs }}</span>)</template
        ><template v-else>version</template>. Make your change again to keep it.
      </p>
    </div>
    <button type="button" aria-label="Dismiss" :data-testid="`${prefix}-conflict-dismiss`" @click="edits.dismissConflict(c.id)">✕</button>
  </div>
</template>

<style scoped>
.conflict {
  flex: none;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 6px 16px;
  background: var(--pp-warn-tint);
  border-bottom: 1px solid var(--pp-warn-border);
}
.msg {
  flex: 1;
}
p {
  margin: 0;
}
.head {
  font-weight: 600;
}
.head strong {
  font-weight: 700;
}
.muted {
  color: var(--pp-muted);
}
button {
  font: inherit;
  border: 1px solid var(--pp-border);
  background: var(--pp-bg);
  border-radius: var(--pp-radius-sm);
  padding: 1px 8px;
  cursor: pointer;
}
.copy {
  margin-left: 8px;
}
</style>
