<script setup lang="ts">
// The list behind the "n proposed" chip (S10, wireframe proposed-pc.svg): one line per proposed value
// (item, field, value). Clicking a line selects the item in every view and opens its details (with the
// reasoning). Non-modal; it sits above the status bar and follows the snapshot.
import type { ProposedEntry } from '@/stores/proposed'

const props = defineProps<{ entries: readonly ProposedEntry[] }>()
const emit = defineEmits<{ choose: [entry: ProposedEntry]; close: [] }>()

const n = (): number => props.entries.length
</script>

<template>
  <section class="list" role="dialog" aria-label="Proposed values to review" data-testid="proposed-list">
    <header>
      <h2 data-testid="proposed-list-title">{{ n() }} proposed {{ n() === 1 ? 'value' : 'values' }} to review</h2>
      <button type="button" class="x" aria-label="Close" data-testid="proposed-list-close" @click="emit('close')">✕</button>
    </header>
    <ul class="lines" data-testid="proposed-lines">
      <li v-for="e in entries" :key="e.key">
        <button
          type="button"
          class="line"
          :title="e.note ? `${e.note}${e.by ? ` (${e.by}${e.on ? `, ${e.on}` : ''})` : ''}` : undefined"
          data-testid="proposed-line"
          :data-item="e.item"
          :data-field="e.field"
          @click="emit('choose', e)"
        >
          <span class="what"><span class="id">{{ e.label }}</span>{{ e.name !== e.label ? ` ${e.name}` : '' }}</span>
          {{ ' ' }}
          <span class="how"><span class="field">{{ e.field }}</span> <em data-origin="proposed" class="value">{{ e.value }}</em></span>
        </button>
      </li>
    </ul>
    <footer data-testid="proposed-list-hint">Click one to select it. To accept, tell the assistant: “keep those”.</footer>
  </section>
</template>

<style scoped>
.list {
  position: fixed;
  z-index: 120; /* with the other popovers: above the menu bar, below notices */
  right: 16px;
  bottom: calc(var(--pp-statusbar-height) + 8px);
  width: 420px;
  max-width: calc(100vw - 16px);
  max-height: calc(100vh - var(--pp-header-height) - var(--pp-statusbar-height) - 24px);
  display: flex;
  flex-direction: column;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
  white-space: normal;
}
header {
  display: flex;
  align-items: center;
  padding: 12px 16px 4px;
}
h2 {
  flex: 1;
  margin: 0;
  font-size: 15px;
}
.x {
  width: 24px;
  height: 24px;
  border: none;
  background: none;
  cursor: pointer;
  font-size: 14px;
}
.x:hover {
  background: var(--pp-hover);
}
.lines {
  margin: 0;
  padding: 4px 8px;
  list-style: none;
  overflow: auto;
}
.line {
  display: flex;
  flex-direction: column;
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  color: var(--pp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.line:hover,
.line:focus-visible {
  background: var(--pp-hover);
}
.id {
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  color: var(--pp-muted);
}
.how {
  font-size: 12px;
  color: var(--pp-muted);
}
.value {
  color: var(--pp-text);
}
footer {
  padding: 8px 16px 12px;
  border-top: 1px solid var(--pp-hairline);
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
