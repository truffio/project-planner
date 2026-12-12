<script setup lang="ts">
// The bottom strip of every time view: the horizontal scrollbar on the left (default slot) and the
// zoom control in the lower-right corner. Using this one component keeps the control identical, in the
// same place, in the Gantt, loading per person and team loading, and out of the way of the scale labels.
import ZoomControl from './ZoomControl.vue'
</script>

<template>
  <div class="time-footer" data-testid="time-footer">
    <div class="scroll"><slot /></div>
    <ZoomControl />
  </div>
</template>

<style scoped>
.time-footer {
  display: flex;
  align-items: center;
  height: var(--pp-zoom-control-height);
  flex: none;
  background: var(--pp-chrome);
}
.scroll {
  flex: 1;
  min-width: 0;
  height: 100%;
  overflow: hidden;
}
</style>
