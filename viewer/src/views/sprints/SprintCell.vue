<script setup lang="ts">
import { computed } from 'vue'
import { originAttrs } from '@/components/provenance/origin'
import type { BacklogItem, Sprint } from '@/contract/snapshot'
import { fmtDays, fmtRange, loadView } from './board'

const props = defineProps<{
  sprint: Sprint
  itemsById: ReadonlyMap<string, BacklogItem>
  selectedId: string | null
  referenceYear: number | null
}>()
const emit = defineEmits<{ select: [id: string]; open: [id: string] }>()

const load = computed(() => loadView(props.sprint))
const dates = computed(() => fmtRange(props.sprint.start, props.sprint.finish, props.referenceYear))
const cards = computed(() =>
  props.sprint.cards.map((c) => {
    const item = props.itemsById.get(c.item)
    return {
      id: c.item,
      forecast: c.forecast,
      name: item?.name ?? '',
      days: item?.estimate_days != null ? fmtDays(item.estimate_days) : item?.total_days ? fmtDays(item.total_days) : '',
      // The origin of the estimate: only a leaf item with an estimate has one.
      origin: item?.estimate != null ? item.provenance : undefined,
    }
  }),
)
</script>

<template>
  <article
    class="cell"
    :class="[`state-${load.state}`, { forecast: sprint.forecast }]"
    :data-testid="`sprint-${sprint.id}`"
    :data-state="load.state"
    :data-forecast="sprint.forecast"
  >
    <h4 class="title">
      <span>Sprint {{ sprint.label }} · {{ dates }}</span>
      <span v-if="sprint.forecast" class="badge" data-testid="forecast-badge">forecast</span>
    </h4>
    <div
      class="bar"
      role="meter"
      :aria-valuenow="Number(sprint.load)"
      aria-valuemin="0"
      :aria-valuemax="sprint.capacity === null ? undefined : Number(sprint.capacity)"
      :aria-label="`Load of sprint ${sprint.label}`"
      :data-testid="`load-bar-${sprint.id}`"
    >
      <div class="fill" :style="{ width: `${load.fraction * 100}%` }" :data-testid="`load-fill-${sprint.id}`" />
    </div>
    <p class="load" :class="{ over: load.state === 'over' }" :data-testid="`load-text-${sprint.id}`">{{ load.text }}</p>
    <ul class="cards">
      <li
        v-for="card in cards"
        :key="card.id"
        class="card"
        :class="{ forecast: card.forecast, selected: selectedId === card.id }"
        role="button"
        tabindex="0"
        draggable="false"
        :data-testid="`card-${sprint.id}-${card.id}`"
        :data-forecast="card.forecast"
        :aria-pressed="selectedId === card.id"
        @click="emit('select', card.id)"
        @dblclick="emit('open', card.id)"
        @keydown.enter.prevent="emit('open', card.id)"
        @keydown.space.prevent="emit('select', card.id)"
        @dragstart.prevent
      >
        <span class="name">{{ card.id }} {{ card.name }}</span>
        <span class="days" v-bind="originAttrs(card.origin, true)" data-testid="estimate-days">{{ card.days ? `${card.days} pd` : '' }}</span>
      </li>
    </ul>
    <p v-if="cards.length === 0" class="empty">No items</p>
  </article>
</template>

<style scoped>
.cell {
  flex: none;
  width: 264px;
  min-height: 150px;
  padding: 10px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-border);
  border-radius: 6px;
}
.cell.forecast {
  border-style: dashed;
}
.title {
  margin: 0 0 8px;
  display: flex;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
}
.badge {
  flex: none;
  font-weight: 400;
  font-style: italic;
  color: var(--pp-muted);
}
.bar {
  height: 10px;
  border: 0;
  border-radius: 3px;
  background: var(--pp-accent-tint);
  overflow: hidden;
}
.fill {
  height: 100%;
  background: var(--pp-accent);
}
.state-over .fill {
  background: var(--pp-warn);
}
.cell.forecast .fill {
  background: repeating-linear-gradient(135deg, var(--pp-accent) 0 4px, #8fb5a3 4px 8px);
}
.cell.forecast.state-over .fill {
  background: repeating-linear-gradient(135deg, var(--pp-warn) 0 4px, var(--pp-warn-border) 4px 8px);
}
.load {
  margin: 6px 0 10px;
  font-size: 11px;
  color: var(--pp-muted);
  white-space: pre;
}
.load.over {
  color: var(--pp-warn);
  font-weight: 600;
}
.cards {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.card {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  min-height: 34px;
  padding: 7px 8px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}
.card .name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card .days {
  flex: none;
}
.card:hover {
  background: var(--pp-hover);
}
.card.forecast {
  background: var(--pp-bg);
  border-style: dashed;
  font-style: italic;
}
.card.selected {
  background: var(--pp-selected);
  border-color: var(--pp-accent);
}
.empty {
  margin: 0;
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
