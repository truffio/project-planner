<script setup lang="ts">
// The status bar (S1 element 14): counts, plan format version, last change (file, time, author); at the
// right end the "n proposed" chip (S10), present only while values are proposed.
import { computed } from 'vue'
import { useAppContext } from '@/app/context'
import ProposedChip from '@/components/provenance/ProposedChip.vue'
import { statusBarSegments } from './status'

const { snapshot } = useAppContext()
const segments = computed(() => statusBarSegments(snapshot.snapshot.value))
</script>

<template>
  <footer class="statusbar" data-testid="statusbar">
    <template v-for="(segment, i) in segments" :key="i">
      <span v-if="i > 0" class="sep" aria-hidden="true">|</span>
      <span class="segment" :data-testid="`statusbar-segment-${i}`">{{ segment }}</span>
    </template>
    <ProposedChip />
  </footer>
</template>

<style scoped>
.statusbar {
  display: flex;
  align-items: center;
  gap: 12px;
  height: var(--pp-statusbar-height);
  padding: 0 16px;
  background: var(--pp-chrome);
  border-top: 1px solid var(--pp-hairline);
  color: var(--pp-muted);
  font-size: var(--pp-text-label);
  flex: none;
  white-space: pre;
}
.sep {
  color: var(--pp-border);
}
</style>
