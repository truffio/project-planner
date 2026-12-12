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
  <template v-if="snapshot.noProject.value" />
  <button
    v-else-if="model.clickable"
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
/* Green when the plan is up to date, amber when something needs attention, grey while waiting. */
.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 10px;
  border: 0;
  border-radius: 13px;
  background: var(--pp-chrome);
  color: var(--pp-muted);
  font-size: var(--pp-text-label);
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
}
.chip::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 3px;
  background: currentColor;
  flex: none;
}
button.chip {
  cursor: pointer;
}
button.chip:hover {
  filter: brightness(0.97);
}
.chip-ready {
  background: var(--pp-ok-tint);
  color: var(--pp-ok);
}
.chip-incomplete,
.chip-not-shown,
.chip-error,
.chip-unreachable {
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
}
.chip-recalculating::before,
.chip-connecting::before {
  animation: pp-pulse 1.2s ease-in-out infinite;
}
@keyframes pp-pulse {
  50% {
    opacity: 0.3;
  }
}
@media (prefers-reduced-motion: reduce) {
  .chip::before {
    animation: none;
  }
}
</style>
