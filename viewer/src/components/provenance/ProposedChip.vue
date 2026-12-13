<script setup lang="ts">
// "n proposed" at the right end of the status bar (S10, #261): the number of values the assistant (or
// another author) proposed and the owner has not confirmed. Clicking it opens the list; it disappears
// when nothing is proposed, with its list.
import { onBeforeUnmount, ref, watch } from 'vue'
import { useEscape } from '@/dialogs/shared/escape'
import { useProposed } from '@/stores/proposed'
import ProposedList from './ProposedList.vue'

const proposed = useProposed()
const open = ref(false)
const chip = ref<HTMLElement | null>(null)
const list = ref<InstanceType<typeof ProposedList> | null>(null)

useEscape(open, () => (open.value = false))
watch(proposed.count, (n) => {
  if (n === 0) open.value = false
})

function onPointerDown(event: MouseEvent): void {
  const target = event.target as Node | null
  if (!target || chip.value?.contains(target) || list.value?.$el?.contains(target)) return
  open.value = false
}
watch(
  open,
  (isOpen) => {
    if (isOpen) document.addEventListener('mousedown', onPointerDown, true)
    else document.removeEventListener('mousedown', onPointerDown, true)
  },
  { immediate: true },
)
onBeforeUnmount(() => document.removeEventListener('mousedown', onPointerDown, true))

function choose(entry: (typeof proposed.entries.value)[number]): void {
  proposed.select(entry)
}

defineExpose({ open })
</script>

<template>
  <template v-if="proposed.count.value > 0">
    <button
      ref="chip"
      type="button"
      class="proposed-chip"
      :class="{ open }"
      aria-haspopup="dialog"
      :aria-expanded="open"
      :title="`${proposed.count.value} proposed ${proposed.count.value === 1 ? 'value' : 'values'} to review`"
      data-testid="proposed-chip"
      @click="open = !open"
    >
      <em>{{ proposed.count.value }} proposed</em>
    </button>
    <ProposedList v-if="open" ref="list" :entries="proposed.entries.value" @choose="choose" @close="open = false" />
  </template>
</template>

<style scoped>
/* Italic like the values it counts; a plain word on a chip, so it needs no colour to be read. */
.proposed-chip {
  margin-left: auto;
  height: 20px;
  padding: 0 10px;
  border: 1px solid var(--pp-border);
  border-radius: 10px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font-size: var(--pp-text-label);
  line-height: 18px;
  cursor: pointer;
}
.proposed-chip:hover,
.proposed-chip.open {
  background: var(--pp-hover);
}
.proposed-chip:focus-visible {
  outline: 2px solid var(--pp-accent);
  outline-offset: 1px;
}
</style>
