<script setup lang="ts">
// A read-only strip showing the selected backlog item. (The full details panel of the main view is T12's;
// backlog items are not WBS rows, so the board shows its own.)
import { computed } from 'vue'
import type { BacklogItem, Provenance, SprintSeries } from '@/contract/snapshot'
import { fmtDays, placementText } from './board'

const props = defineProps<{
  item: BacklogItem
  series: SprintSeries | undefined
  itemsById: ReadonlyMap<string, BacklogItem>
}>()

const KINDS = { epic: 'Epic', feature: 'Feature', sub_feature: 'Sub-feature' } as const

const parentName = computed(() => {
  const p = props.item.parent ? props.itemsById.get(props.item.parent) : null
  return p ? `${p.id} ${p.name}` : null
})
const estimate = computed(() => {
  const i = props.item
  if (i.estimate === null) return i.total_days && Number(i.total_days) > 0 ? `${fmtDays(i.total_days)} pd in its items` : 'none (flagged, not counted)'
  const written = `${fmtDays(i.estimate.value)} ${i.estimate.unit}`
  return i.estimate_days !== null && i.estimate.unit !== 'd' ? `${written} = ${fmtDays(i.estimate_days)} pd` : `${fmtDays(i.estimate_days)} pd`
})
function source(p: Provenance | undefined): string | null {
  if (!p) return null
  const who = [p.by, p.on].filter(Boolean).join(' ')
  const bits = [p.kind, p.ref, who].filter(Boolean)
  return bits.join(' · ')
}
</script>

<template>
  <section class="details" data-testid="item-details" :data-item="item.id" aria-label="Selected item">
    <h3 class="title" data-testid="details-title">{{ item.id }} {{ item.name }}</h3>
    <dl>
      <div class="pair"><dt>Kind</dt><dd data-testid="details-kind">{{ KINDS[item.kind] }}<template v-if="parentName"> in {{ parentName }}</template></dd></div>
      <div class="pair"><dt>Estimate</dt><dd data-testid="details-estimate">{{ estimate }}</dd></div>
      <div class="pair"><dt>Sprint</dt><dd data-testid="details-placement">{{ placementText(item, series) }}</dd></div>
      <div class="pair"><dt>File</dt><dd>{{ item.file }}</dd></div>
      <template v-if="source(item.provenance)">
        <div class="pair"><dt>Source</dt><dd data-testid="details-source">{{ source(item.provenance) }}</dd></div>
      </template>
    </dl>
    <ul v-if="item.flags?.length" class="flags">
      <li v-for="f in item.flags" :key="f.code">{{ f.severity === 'info' ? '' : '⚠ ' }}{{ f.text }}</li>
    </ul>
  </section>
</template>

<style scoped>
.details {
  flex: none;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 28px;
  padding: 8px 16px;
  border-top: 1px solid var(--pp-border);
  background: var(--pp-chrome);
  font-size: 12px;
}
.title {
  margin: 0;
  font-size: 13px;
}
dl {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 20px;
  margin: 0;
}
dt {
  color: var(--pp-muted);
  display: inline;
}
dd {
  display: inline;
  margin: 0 0 0 6px;
}
.flags {
  margin: 0;
  padding: 0;
  list-style: none;
  font-weight: 600;
}
</style>
