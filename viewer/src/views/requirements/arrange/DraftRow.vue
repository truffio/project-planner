<script setup lang="ts">
// The cells of the row being typed (+ Element): drawn inside the row element the toolbar puts into the
// grid, so it lines up with the rows of the register. Enter sends it, Esc drops it, leaving the field
// sends it when it has text and drops it when it is empty.
import { onMounted, ref } from 'vue'
import type { Controller, Draft } from './controller'

const props = defineProps<{ draft: Draft; ctl: Controller; columns: number; onDone: () => void }>()

const input = ref<HTMLInputElement | null>(null)
onMounted(() => input.value?.focus())

function onKeydown(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    if (props.draft.text.trim() === '') return
    props.ctl.commitDraft()
    props.onDone()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    props.ctl.cancelDraft()
    props.onDone()
  }
}

function onBlur(): void {
  // only this draft: it may already have been sent or dropped
  if (props.ctl.draft.value?.id === props.draft.id) props.ctl.commitDraft()
}
</script>

<template>
  <span class="cell handle" />
  <span class="cell id" />
  <span class="cell text" :style="{ paddingLeft: draft.indent * 24 + 'px' }">
    <span class="spacer" />
    <span v-if="draft.type === 'note'" class="pencil" aria-hidden="true">✎</span>
    <input
      ref="input"
      v-model="draft.text"
      class="new-input"
      :class="`type-${draft.type}`"
      type="text"
      :aria-label="`New ${draft.type}`"
      :placeholder="draft.type === 'requirement' || draft.type === 'assumption' || draft.type === 'sow' ? 'Type the statement' : 'Type the text'"
      data-testid="register-new-input"
      @keydown="onKeydown"
      @blur="onBlur"
      @click.stop
      @dblclick.stop
    />
  </span>
  <span v-for="n in columns" :key="n" class="cell tag" />
  <span class="cell end" />
</template>

<style scoped>
.cell {
  min-width: 0;
  padding: 0 8px;
}
.cell.text {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-top: 3px;
  padding-bottom: 3px;
  padding-right: 12px;
}
.spacer {
  flex: none;
  width: 16px;
}
.pencil {
  flex: none;
  color: var(--pp-muted);
}
.new-input {
  flex: 1;
  min-width: 0;
  padding: 3px 6px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font: inherit;
}
.new-input.type-title {
  font-weight: 700;
}
.new-input.type-note {
  font-style: italic;
}
</style>
