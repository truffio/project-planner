<script setup lang="ts">
// The "items not shown" list (S4, wireframe not-shown-pc.svg), opened from the status chip
// (`notShown.open`). One entry per snapshot problem: file and line, the item, what is wrong, what was
// expected, and what was done instead (left out / default used). It reads the snapshot, so fixing a
// file removes its entry without any action here. Never blocks the view (D35).
import { computed, onBeforeUnmount, ref } from 'vue'
import { useAppContext } from '@/app/context'
import AnchoredPopover from '../shared/AnchoredPopover.vue'
import { pluralize } from '../shared/format'
import { describeProblem } from './problems'

const { commands, snapshot } = useAppContext()

const open = ref(false)
const anchor = ref<HTMLElement | null>(null)

const off = commands.on('notShown.open', (payload) => {
  const next = payload?.anchor ?? null
  if (open.value && next !== null && next === anchor.value) {
    open.value = false // the chip toggles it
    return
  }
  anchor.value = next
  open.value = true
})
onBeforeUnmount(off)

const entries = computed(() => (snapshot.snapshot.value?.problems ?? []).map(describeProblem))
// Entries with fallback `reported` are used as written (warnings); they are listed but not "not shown".
const title = computed(() => {
  const warnings = entries.value.filter((e) => e.fallback === 'reported').length
  const n = entries.value.length - warnings
  const w = warnings > 0 ? pluralize(warnings, 'warning') : ''
  if (n === 0) return w ? `Nothing is left out · ${w}` : 'Nothing is left out'
  return `${pluralize(n, 'item')} ${n === 1 ? 'is' : 'are'} not shown${w ? ` · ${w}` : ''}`
})

defineExpose({ open })
</script>

<template>
  <AnchoredPopover :open="open" :anchor="anchor" :title="title" :width="640" testid="not-shown" @close="open = false">
    <p v-if="entries.length === 0" class="none" data-testid="not-shown-empty">Every entry in the files is in use.</p>
    <ul v-else class="entries" data-testid="not-shown-list">
      <li v-for="(e, i) in entries" :key="`${e.file}:${e.line}:${e.code}:${i}`" class="entry" data-testid="not-shown-entry" :data-fallback="e.fallback">
        <div class="where" data-testid="not-shown-where">
          <span class="file" data-testid="not-shown-file">{{ e.where }}</span>
          <template v-if="e.item"> · <span data-testid="not-shown-item">{{ e.item }}</span></template>
          <template v-if="e.entry"> · <span class="entry-text" data-testid="not-shown-entry-text">{{ e.entry }}</span></template>
        </div>
        <div class="problem" data-testid="not-shown-problem">{{ e.message }}</div>
        <div v-if="e.expected" class="expected" data-testid="not-shown-expected">Expected: {{ e.expected }}</div>
        <div class="fallback" data-testid="not-shown-fallback">
          <span class="tag">{{ e.fallbackLabel }}</span> {{ e.fallbackText }}
        </div>
      </li>
    </ul>
    <template #footer>Non-blocking: both panes keep showing everything else.</template>
  </AnchoredPopover>
</template>

<style scoped>
.none {
  margin: 8px 0;
  color: var(--pp-muted);
}
.entries {
  margin: 0;
  padding: 0;
  list-style: none;
}
.entry {
  padding: 8px 0;
  border-top: 1px solid var(--pp-hairline);
}
.entry:first-child {
  border-top: none;
}
.where {
  font-weight: 600;
}
.file,
.entry-text {
  font-family: ui-monospace, Consolas, monospace;
  font-weight: 400;
  font-size: 12px;
}
.problem {
  margin-top: 2px;
}
.expected,
.fallback {
  font-size: 12px;
  color: var(--pp-muted);
}
.tag {
  display: inline-block;
  padding: 0 6px;
  border: 1px solid var(--pp-border);
  border-radius: 8px;
  font-size: 11px;
  color: var(--pp-text);
}
</style>
