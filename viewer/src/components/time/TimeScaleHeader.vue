<script setup lang="ts">
// The two-row scale header (months over days, years over months, ...) for a TimeAxis, drawn the same
// way in every time view. Only the cells that intersect the visible window are rendered; labels that
// would not fit their cell are left out by the axis, never clipped or overlapped.
import { computed } from 'vue'
import type { TimeAxis } from './timeAxis'

const props = defineProps<{ axis: TimeAxis; scrollLeft: number; viewportWidth: number }>()
const header = computed(() => props.axis.header(props.scrollLeft, props.viewportWidth))
</script>

<template>
  <div class="time-scale" data-testid="time-scale" :data-scale="axis.scale">
    <div class="row top">
      <span
        v-for="cell in header.top"
        :key="`t${cell.startDay}`"
        class="cell"
        :style="{ left: `${cell.x - scrollLeft}px`, width: `${cell.width}px` }"
        :title="cell.title"
        data-testid="time-scale-top"
      >
        <span v-if="cell.label" class="label" data-testid="time-scale-label">{{ cell.label }}</span>
      </span>
    </div>
    <div class="row bottom">
      <span
        v-for="cell in header.bottom"
        :key="`b${cell.startDay}`"
        class="cell"
        :style="{ left: `${cell.x - scrollLeft}px`, width: `${cell.width}px` }"
        :title="cell.title"
        data-testid="time-scale-bottom"
      >
        <span v-if="cell.label" class="label" data-testid="time-scale-label">{{ cell.label }}<small v-if="cell.sub">{{ cell.sub }}</small></span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.time-scale {
  position: relative;
  height: 30px;
  overflow: hidden;
  background: var(--pp-bg);
  border-bottom: 1px solid var(--pp-hairline);
  color: var(--pp-muted);
  user-select: none;
}
.row {
  position: relative;
  height: 15px;
}
.cell {
  position: absolute;
  top: 0;
  height: 100%;
  border-left: 1px solid var(--pp-hairline);
  padding-left: 3px;
  line-height: 15px;
  white-space: nowrap;
}
.top .label {
  font-size: var(--pp-text-label);
  font-weight: 600;
  color: var(--pp-text);
}
.bottom .label {
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}
.bottom small {
  margin-left: 2px;
  font-size: 8px;
}
</style>
