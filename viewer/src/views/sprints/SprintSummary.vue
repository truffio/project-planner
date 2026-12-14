<script setup lang="ts">
import { computed } from 'vue'
import { useAppContext } from '@/app/context'
import { originAttrs } from '@/components/provenance/origin'
import type { SprintSeries } from '@/contract/snapshot'
import { fmtDays, fmtLongDate, lengthText, trackKey } from './board'

const props = defineProps<{ series: SprintSeries }>()
const { snapshot } = useAppContext()
/** The origin of the series' sprint length: the provenance of its row's `sprint_length` key. */
const lengthOrigin = computed(() => snapshot.rowsById.value.get(props.series.id)?.provenance?.sprint_length)

const tracks = computed(() =>
  props.series.tracks.map((t) => ({
    id: t.id,
    key: trackKey(t, props.series.sprints),
    capacity: t.capacity_per_sprint === null ? null : fmtDays(t.capacity_per_sprint),
    needed: t.sprints_needed,
  })),
)
const end = computed(() => (props.series.finish ? fmtLongDate(props.series.finish) : null))
</script>

<template>
  <header class="summary" data-testid="sprint-summary">
    <strong class="lead" data-testid="summary-lead">
      {{ series.name }} · <span v-bind="originAttrs(lengthOrigin)" data-testid="summary-length">{{ lengthText(series.sprint_length) }}</span> ·
      <span data-testid="summary-tracks">{{ series.tracks.length }} {{ series.tracks.length === 1 ? 'track' : 'tracks' }}</span>
    </strong>
    <span class="figures">
      Backlog <span data-testid="summary-backlog">{{ fmtDays(series.backlog_days) || '0' }} pd</span>
      <span v-if="series.unestimated > 0" class="warn" data-testid="summary-unestimated">
        ({{ series.unestimated }} without estimate, not counted)
      </span>
      · capacity per sprint:
      <span data-testid="summary-capacity">
        <template v-for="(t, i) in tracks" :key="t.id"
          ><template v-if="i > 0">, </template>{{ t.key }} {{ t.capacity === null ? 'no capacity' : `${t.capacity} pd` }}</template
        >
      </span>
      · needed:
      <span data-testid="summary-needed">
        <template v-for="(t, i) in tracks" :key="t.id"><template v-if="i > 0">, </template>{{ t.key }} {{ t.needed }}</template>
        sprints
      </span>
      <template v-if="end">
        → development ends <span data-testid="summary-end">{{ end }}</span>
        <span v-if="series.finish_forecast" class="muted forecast" data-testid="summary-end-forecast">(forecast)</span>
      </template>
      <template v-else> → no end date yet</template>
    </span>
  </header>
</template>

<style scoped>
.summary {
  flex: none;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 36px;
  padding: 12px 16px;
  min-height: 44px;
  border-bottom: 1px solid var(--pp-border);
  background: var(--pp-bg);
}
.lead {
  font-size: 14px;
}
.figures {
  font-size: 13px;
}
.muted {
  color: var(--pp-muted);
}
.forecast {
  margin-left: 4px;
}
.warn {
  font-weight: 600;
}
</style>
