<script setup lang="ts">
// Sprint board (S9): read-only. Summary line, backlog column, grid of tracks x sprints. Nothing here
// can be dragged or edited (D30); the plan changes by editing its files, and the board follows.
import { computed, ref } from 'vue'
import { useAppContext } from '@/app/context'
import type { BacklogItem, SprintSeries } from '@/contract/snapshot'
import BacklogColumn from './BacklogColumn.vue'
import SprintGrid from './SprintGrid.vue'
import SprintSummary from './SprintSummary.vue'

defineProps<{ viewId?: string }>()
const ctx = useAppContext()
const { snapshot, selection } = ctx

const sprints = computed(() => snapshot.snapshot.value?.sprints ?? null)
const seriesList = computed<readonly SprintSeries[]>(() => sprints.value?.series ?? [])
const backlog = computed<readonly BacklogItem[]>(() => sprints.value?.backlog ?? [])
const itemsById = computed(() => new Map(backlog.value.map((i) => [i.id, i])))

function select(id: string): void {
  selection.select(id)
}

/** Double-click: the details panel (T12) shows the backlog item. */
function openDetails(id: string): void {
  selection.select(id)
  ctx.run('details.open', { id }, 'Item details')
}

const collapsed = ref<ReadonlySet<string>>(new Set())
function toggle(id: string): void {
  const next = new Set(collapsed.value)
  if (!next.delete(id)) next.add(id)
  collapsed.value = next
}
</script>

<template>
  <div class="board" data-testid="sprint-board" role="region" aria-label="Sprint board">
    <p v-if="seriesList.length === 0" class="none" data-testid="sprint-board-empty">
      This plan has no sprint series. Add one in <code>sprints.yaml</code> and it appears here.
    </p>
    <div v-else class="series-list">
      <section
        v-for="series in seriesList"
        :key="series.id"
        class="series"
        :data-testid="`series-${series.id}`"
      >
        <SprintSummary :series="series" />
        <div class="body">
          <BacklogColumn
            :series="series"
            :backlog="backlog"
            :only-series="seriesList.length === 1"
            :selected-id="selection.selectedId.value"
            :collapsed="collapsed"
            @select="select"
            @open="openDetails"
            @toggle="toggle"
          />
          <SprintGrid
            :series="series"
            :items-by-id="itemsById"
            :selected-id="selection.selectedId.value"
            @select="select"
            @open="openDetails"
          />
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.board {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--pp-bg);
}
.series-list {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}
.series {
  flex: 1 0 420px;
  min-height: 420px;
  display: flex;
  flex-direction: column;
}
.body {
  flex: 1 1 0;
  min-height: 0;
  display: flex;
}
.none {
  margin: 48px auto;
  color: var(--pp-muted);
}
</style>
