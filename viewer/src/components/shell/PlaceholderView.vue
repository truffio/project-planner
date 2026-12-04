<script setup lang="ts">
// Shown for a view whose real component is not registered yet. T11-T15 replace it by contributing
// their own component for the view id (see app/registry.ts).
import { computed } from 'vue'
import { useAppContext } from '@/app/context'
import { viewInfo, type ViewId } from '@/app/views'

const props = defineProps<{ viewId: ViewId }>()
const { snapshot, selection } = useAppContext()
const info = computed(() => viewInfo(props.viewId))
</script>

<template>
  <section class="placeholder" data-testid="view-placeholder" :data-view="viewId">
    <h2>{{ info.label }}</h2>
    <p>This view is not available yet ({{ info.milestone }}).</p>
    <p class="meta">
      {{ snapshot.rows.value.length }} rows loaded<span v-if="selection.selectedId.value">
        · selected: <code>{{ selection.selectedId.value }}</code></span
      >
    </p>
  </section>
</template>

<style scoped>
.placeholder {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
h2 {
  margin: 0;
  font-size: 16px;
}
p {
  margin: 0;
}
.meta {
  color: var(--pp-muted);
  font-size: 12px;
}
</style>
