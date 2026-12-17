<script setup lang="ts">
import { computed } from 'vue'
import { originAttrs } from '@/components/provenance/origin'
import { useChangeAttrs } from '@/components/shell/changeMarks'
import type { BacklogItem, SprintSeries } from '@/contract/snapshot'
import { backlogRows, fmtDays } from './board'

const props = defineProps<{
  series: SprintSeries
  backlog: readonly BacklogItem[]
  onlySeries: boolean
  selectedId: string | null
  collapsed: ReadonlySet<string>
}>()
const emit = defineEmits<{ select: [id: string]; open: [id: string]; toggle: [id: string] }>()
const changeAttrs = useChangeAttrs()

const rows = computed(() => backlogRows(props.backlog, props.series, props.onlySeries, props.collapsed))
const baseDepth = computed(() => Math.min(...rows.value.map((r) => r.item.depth), 0))
const unestimatedItems = computed(() => rows.value.filter((r) => r.unestimated))
</script>

<template>
  <aside class="backlog" data-testid="backlog-column" aria-label="Backlog, not in a sprint">
    <div class="head">
      <strong>Backlog — not in a sprint</strong>
      <span class="muted" data-testid="backlog-total">{{ fmtDays(series.unplaced_days) || '0' }} pd</span>
    </div>
    <p v-if="unestimatedItems.length" class="flag" data-testid="backlog-unestimated-note">
      <template v-if="unestimatedItems.length === 1">{{ unestimatedItems[0]!.item.id }} has no estimate</template>
      <template v-else>{{ unestimatedItems.length }} items have no estimate</template>
      → flagged, not counted
    </p>
    <p v-if="rows.length === 0" class="empty" data-testid="backlog-empty">Every item is placed in a sprint.</p>
    <ul class="list">
      <li
        v-for="row in rows"
        :key="row.item.id"
        :class="{ parent: row.hasChildren }"
        v-bind="changeAttrs(row.item.id)"
        :style="{ paddingLeft: `${(row.item.depth - baseDepth) * 20}px` }"
      >
        <div v-if="row.item.kind === 'epic' && row.hasChildren" class="epic" :data-testid="`backlog-epic-${row.item.id}`">
          <button
            type="button"
            class="twisty"
            :aria-expanded="!collapsed.has(row.item.id)"
            @click="emit('toggle', row.item.id)"
          >
            {{ collapsed.has(row.item.id) ? '▸' : '▾' }}
          </button>
          <span class="name" @click="emit('select', row.item.id)" @dblclick="emit('open', row.item.id)">{{ row.item.id }} {{ row.item.name }}</span>
          <span class="muted days" data-testid="epic-days">{{ row.days }} pd</span>
        </div>
        <div
          v-else
          class="item"
          :class="{
            selected: selectedId === row.item.id,
            forecast: row.forecastSprint !== null,
            group: row.hasChildren,
          }"
          role="button"
          tabindex="0"
          draggable="false"
          :data-testid="`backlog-item-${row.item.id}`"
          :data-forecast="row.forecastSprint !== null"
          :data-unestimated="row.unestimated"
          :aria-pressed="selectedId === row.item.id"
          @click="emit('select', row.item.id)"
          @dblclick="emit('open', row.item.id)"
          @keydown.enter.prevent="emit('open', row.item.id)"
          @keydown.space.prevent="emit('select', row.item.id)"
          @dragstart.prevent
        >
          <span class="name">{{ row.item.id }} {{ row.item.name }}</span>
          <span v-if="row.forecastSprint" class="tag" :data-testid="`forecast-tag-${row.item.id}`">→ {{ row.forecastSprint }}</span>
          <span
            v-if="row.unestimated"
            class="days none"
            :data-testid="`unestimated-flag-${row.item.id}`"
            title="No estimate: flagged, not counted"
            >—</span
          >
          <span v-else class="days" v-bind="row.hasChildren || row.item.estimate === null ? {} : originAttrs(row.item.provenance, true)" data-testid="estimate-days">{{ row.days }} pd</span>
        </div>
      </li>
    </ul>
  </aside>
</template>

<style scoped>
.backlog {
  flex: none;
  width: 330px;
  overflow-y: auto;
  background: var(--pp-shade);
  border-right: 1px solid var(--pp-border);
  padding: 12px;
}
.head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}
.muted {
  color: var(--pp-muted);
}
.flag {
  margin: 0 0 8px;
  font-size: 12px;
  font-style: italic;
  font-weight: 600;
}
.empty {
  color: var(--pp-muted);
  font-size: 12px;
}
.list {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  margin: 0 0 6px;
}
.epic {
  display: flex;
  align-items: baseline;
  gap: 4px;
  margin-top: 10px;
  font-size: 12px;
  font-weight: 700;
}
.epic .name {
  flex: 1;
  min-width: 0;
}
.epic .days {
  font-weight: 400;
}
.twisty {
  border: 0;
  background: none;
  padding: 0 2px;
  cursor: pointer;
  width: 16px;
}
.item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-height: 34px;
  padding: 7px 8px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}
.item .name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.item.group {
  font-weight: 600;
}
.item:hover {
  background: var(--pp-hover);
}
.item.selected {
  background: var(--pp-selected);
  border-color: var(--pp-accent);
}
.item.forecast {
  border-style: dashed;
  font-style: italic;
}
.tag {
  color: var(--pp-muted);
  font-size: 11px;
}
.days {
  flex: none;
}
.days.none {
  font-weight: 700;
}
</style>
