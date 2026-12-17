<script setup lang="ts">
// Tracks are rows, sprints are columns in time order; the area scrolls sideways for later sprints.
import { computed } from 'vue'
import type { BacklogItem, SprintSeries } from '@/contract/snapshot'
import { useChangeAttrs } from '@/components/shell/changeMarks'
import SprintCell from './SprintCell.vue'
import { fmtDays, sprintsOfTrack, startYear, trackKey } from './board'

const props = defineProps<{
  series: SprintSeries
  itemsById: ReadonlyMap<string, BacklogItem>
  selectedId: string | null
}>()
const emit = defineEmits<{ select: [id: string]; open: [id: string] }>()
const changeAttrs = useChangeAttrs()

const rows = computed(() =>
  props.series.tracks.map((track) => ({
    track,
    key: trackKey(track, props.series.sprints),
    sprints: sprintsOfTrack(props.series, track),
  })),
)
const year = computed(() => startYear(props.series))
</script>

<template>
  <div class="grid" data-testid="sprint-grid">
    <p v-if="series.sprints.length === 0" class="none" data-testid="grid-empty">No sprints yet.</p>
    <section v-for="row in rows" :key="row.track.id" class="track" :data-testid="`track-${row.track.id}`" v-bind="changeAttrs(row.track.id)">
      <h3 class="label">
        {{ row.track.name }} ({{ fmtDays(row.track.team_fte) || '0' }})
        <span v-if="row.track.capacity_per_sprint === null" class="nocap" data-testid="track-no-capacity">no people, no capacity</span>
      </h3>
      <div class="cells">
        <SprintCell
          v-for="sprint in row.sprints"
          :key="sprint.id"
          :sprint="sprint"
          :items-by-id="itemsById"
          :selected-id="selectedId"
          :reference-year="year"
          @select="(id) => emit('select', id)"
          @open="(id) => emit('open', id)"
        />
      </div>
    </section>
  </div>
</template>

<style scoped>
.grid {
  flex: 1 1 0;
  min-width: 0;
  overflow: auto;
  padding: 12px 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  align-items: flex-start;
}
.track {
  /* every track row is as wide as the longest one, so labels can stick to the left edge */
  min-width: min-content;
}
.label {
  position: sticky;
  left: 0;
  margin: 0 0 6px;
  font-size: 12px;
  color: var(--pp-muted);
  width: max-content;
}
.nocap {
  font-weight: 400;
  font-style: italic;
  margin-left: 8px;
}
.cells {
  display: flex;
  gap: 8px;
  align-items: stretch;
}
.none {
  color: var(--pp-muted);
}
</style>
