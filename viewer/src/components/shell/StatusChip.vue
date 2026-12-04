<script setup lang="ts">
// The status chip (header): up to date / recalculating / incomplete / N items not shown (S1, S4).
import { computed, ref } from 'vue'
import { useAppContext } from '@/app/context'
import { chipModel } from './status'

const ctx = useAppContext()
const { snapshot } = ctx
const el = ref<HTMLElement | null>(null)

const model = computed(() =>
  chipModel({
    snapshot: snapshot.snapshot.value,
    pending: snapshot.pending.value,
    buildError: snapshot.buildError.value,
    loadError: snapshot.loadError.value,
    connection: snapshot.connection.value,
  }),
)

function open(): void {
  ctx.run('notShown.open', { anchor: el.value }, 'The list of items not shown')
}
</script>

<template>
  <button
    v-if="model.clickable"
    ref="el"
    type="button"
    class="chip status-chip"
    :class="`chip-${model.kind}`"
    data-testid="status-chip"
    :data-state="model.kind"
    :title="model.title"
    @click="open"
  >
    {{ model.label }}
  </button>
  <span
    v-else
    class="chip status-chip"
    :class="`chip-${model.kind}`"
    role="status"
    data-testid="status-chip"
    :data-state="model.kind"
    :title="model.title"
  >
    {{ model.label }}
  </span>
</template>

<style scoped>
.chip {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 12px;
  border: 1px solid var(--pp-border);
  border-radius: 12px;
  background: var(--pp-bg);
  font-size: 12px;
  white-space: nowrap;
}
button.chip {
  cursor: pointer;
}
.chip-recalculating,
.chip-connecting,
.chip-unreachable {
  background: var(--pp-hover);
}
.chip-not-shown,
.chip-error {
  background: var(--pp-selected);
}
</style>
