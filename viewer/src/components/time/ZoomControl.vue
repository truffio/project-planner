<script setup lang="ts">
// The compact time-zoom control (S1 element 10): [ − ] slider [ + ] scale name [ Fit ].
// The same component sits in the lower-right corner of the Gantt and of both loading views, inside
// <TimeFooter> (next to the horizontal scrollbar), so it can never cover the time scale at the top.
// It changes the time axis only: rows and columns are not touched. State is the shared viewport store.
import { computed } from 'vue'
import { useAppContext } from '@/app/context'
import { pxToSlider, sliderToPx } from './timeAxis'

const SLIDER_STEPS = 1000
const { viewport } = useAppContext()

const sliderValue = computed(() => Math.round(pxToSlider(viewport.pxPerDay.value) * SLIDER_STEPS))

function onSlider(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  viewport.setPxPerDay(sliderToPx(value / SLIDER_STEPS))
}
</script>

<template>
  <div class="zoom-control" role="group" aria-label="Time zoom" data-testid="zoom-control">
    <button
      type="button"
      class="step"
      aria-label="Zoom out"
      title="Zoom out (Ctrl+−)"
      data-testid="zoom-out"
      :disabled="!viewport.canZoomOut.value"
      @click="viewport.zoomOut()"
    >
      −
    </button>
    <input
      class="slider"
      type="range"
      min="0"
      :max="SLIDER_STEPS"
      step="1"
      aria-label="Time scale"
      :aria-valuetext="viewport.scaleLabel.value"
      :value="sliderValue"
      data-testid="zoom-slider"
      @input="onSlider"
    />
    <button
      type="button"
      class="step"
      aria-label="Zoom in"
      title="Zoom in (Ctrl+=)"
      data-testid="zoom-in"
      :disabled="!viewport.canZoomIn.value"
      @click="viewport.zoomIn()"
    >
      +
    </button>
    <span class="scale" data-testid="zoom-scale" :data-scale="viewport.scale.value">{{ viewport.scaleLabel.value }}</span>
    <button type="button" class="fit" title="Fit the whole project (Ctrl+0)" data-testid="zoom-fit" @click="viewport.fit()">Fit</button>
  </div>
</template>

<style scoped>
.zoom-control {
  display: flex;
  align-items: center;
  gap: 4px;
  width: var(--pp-zoom-control-width);
  height: var(--pp-zoom-control-height);
  padding: 0 6px;
  background: var(--pp-chrome);
  font-size: var(--pp-text-label);
  flex: none;
}
.step,
.fit {
  height: 18px;
  padding: 0;
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  color: var(--pp-muted);
  line-height: 1;
  cursor: pointer;
}
.step {
  width: 16px;
}
.fit {
  width: 30px;
  font-weight: 500;
  color: var(--pp-text);
}
.step:disabled {
  opacity: 0.4;
  cursor: default;
}
.slider {
  flex: 1;
  min-width: 0;
  height: 14px;
  margin: 0;
  accent-color: var(--pp-accent);
}
.scale {
  width: 50px;
  color: var(--pp-muted);
  text-align: left;
  white-space: nowrap;
}
</style>
