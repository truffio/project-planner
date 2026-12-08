<script setup lang="ts">
// Team loading (UI proposal S7, wireframe team-loading-pc.svg): the whole team's loading as one bar per
// period (a day, week, month or quarter, following the shared zoom), in people (FTE: two people at 50%
// count as one) or as a percentage of the team. Unnamed staffing needs are a separate dashed part of
// each bar that can be included or left out; the peak is labelled. No line is drawn over the bars.
import { computed, ref } from 'vue'
import { useAppContext } from '@/app/context'
import TimeFooter from '@/components/time/TimeFooter.vue'
import TimeScaleHeader from '@/components/time/TimeScaleHeader.vue'
import {
  bucketLabel,
  findPeak,
  formatMeasure,
  niceScale,
  peakPeriodLabel,
  teamBars,
  teamBuckets,
  toNumbers,
  type Measure,
  type TeamBar,
} from './model'
import { useTimeArea } from './useTimeArea'

defineProps<{ viewId?: string }>()

const { snapshot, prefs } = useAppContext()
const { axis, footerSpacer, width, height, scrollLeft, visibleRange, onFooterScroll } = useTimeArea()

const GUTTER = 76
const TOP_PAD = 34 // room for the peak label above the tallest bar
const BOTTOM_PAD = 2

const team = computed(() => snapshot.snapshot.value?.team ?? null)
const teamSize = computed(() => Number(team.value?.team_size ?? 0))

// --- choices (remembered per plan folder) ----------------------------------------------------

const storedMeasure = prefs.ref<Measure>('teamMeasure', 'fte')
const includeNamed = prefs.ref<boolean>('teamIncludeNamed', true)
const includeNeeds = prefs.ref<boolean>('teamIncludeNeeds', true)
/** % of team needs a team to be a percentage of. */
const percentAvailable = computed(() => teamSize.value > 0)
const measure = computed<Measure>(() => (storedMeasure.value === 'percent' && percentAvailable.value ? 'percent' : 'fte'))

// --- the bars, bucketed by the zoom ----------------------------------------------------------

const scale = computed(() => axis.value?.scale ?? 'week')
const startDay = computed(() => axis.value?.startDay ?? 0)
const endDay = computed(() => axis.value?.endDay ?? 0)

const buckets = computed(() => {
  if (!axis.value || !team.value) return []
  return teamBuckets(toNumbers(team.value.named), toNumbers(team.value.needs), startDay.value, endDay.value, scale.value)
})
const allBars = computed<TeamBar[]>(() =>
  teamBars(buckets.value, {
    measure: measure.value,
    teamSize: teamSize.value,
    includeNamed: includeNamed.value,
    includeNeeds: includeNeeds.value,
  }),
)
const hasNeeds = computed(() => (team.value ? toNumbers(team.value.needs).some((v) => v !== null && v > 0) : false))

const peak = computed(() => findPeak(allBars.value))
const peakText = computed(() => {
  const p = peak.value
  if (!p) return ''
  return `peak ${formatMeasure(p.total, measure.value)} (${peakPeriodLabel(p.bucket, scale.value)})`
})

// --- geometry --------------------------------------------------------------------------------

const axisScale = computed(() => niceScale(Math.max(0, ...allBars.value.map((b) => b.total)) * 1.0))
const plotHeight = computed(() => Math.max(40, height.value - TOP_PAD - BOTTOM_PAD))
const yOf = (value: number): number => TOP_PAD + plotHeight.value * (1 - value / axisScale.value.top)
const baseY = computed(() => TOP_PAD + plotHeight.value)

const ticks = computed(() => {
  const out: number[] = []
  const { top, step } = axisScale.value
  for (let v = 0; v <= top + 1e-9; v += step) out.push(Math.round(v * 1000) / 1000)
  return out
})
const tickLabel = (v: number): string => (measure.value === 'percent' ? `${v}%` : String(v))

interface Drawn {
  key: number
  bar: TeamBar
  x: number
  width: number
  yNamed: number
  hNamed: number
  yNeeds: number
  hNeeds: number
  isPeak: boolean
  title: string
}

function describe(bar: TeamBar): string {
  const name = bucketLabel(bar.bucket, scale.value)
  const parts: string[] = []
  if (includeNamed.value) parts.push(`named people ${formatMeasure(bar.named, measure.value)}`)
  if (includeNeeds.value) parts.push(`unnamed needs ${formatMeasure(bar.needs, measure.value)}`)
  return `${name}: ${parts.join(' + ')} = ${formatMeasure(bar.total, measure.value)}`
}

const drawn = computed<Drawn[]>(() => {
  const ax = axis.value
  const r = visibleRange.value
  if (!ax || !r) return []
  const out: Drawn[] = []
  for (const bar of allBars.value) {
    const b = bar.bucket
    if (b.endDay < r.firstDay || b.startDay > r.lastDay) continue
    if (bar.empty || bar.total <= 0) continue
    const fullW = (b.endDay - b.startDay + 1) * ax.pxPerDay
    const gap = fullW >= 12 ? Math.min(12, fullW * 0.15) : 0
    const x = ax.dayToX(b.startDay) - scrollLeft.value + gap / 2
    const w = Math.max(1, fullW - gap)
    const yNamed = yOf(bar.named)
    const yTotal = yOf(bar.total)
    out.push({
      key: b.startDay,
      bar,
      x,
      width: w,
      yNamed,
      hNamed: baseY.value - yNamed,
      yNeeds: yTotal,
      hNeeds: yNamed - yTotal,
      isPeak: peak.value === bar,
      title: describe(bar),
    })
  }
  return out
})

/** The peak label, kept inside the visible area; hidden while the peak bar is scrolled out of sight. */
const peakLabel = computed(() => {
  const d = drawn.value.find((x) => x.isPeak)
  if (!d) return null
  const text = peakText.value
  const w = text.length * 6.6 + 8
  const centre = d.x + d.width / 2
  const x = Math.min(Math.max(centre, w / 2 + 4), width.value - w / 2 - 4)
  return { x, y: yOf(d.bar.total) - 8, text }
})

const hovered = ref<TeamBar | null>(null)
const readout = computed(() => (hovered.value ? describe(hovered.value) : ''))
const nothingIncluded = computed(() => !includeNamed.value && !includeNeeds.value)

function setMeasure(m: Measure): void {
  storedMeasure.value = m
}
</script>

<template>
  <div class="team-loading" data-testid="team-loading" :data-scale="scale" :data-measure="measure">
    <div v-if="!axis || !team" class="nothing" data-testid="loading-empty">No team loading to show: the plan has no assignments yet.</div>
    <template v-else>
      <div class="toolbar">
        <h2>Team loading — whole project</h2>
        <div class="group" role="group" aria-label="Measure">
          <span class="lbl">Measure:</span>
          <button type="button" class="seg" :class="{ on: measure === 'fte' }" :aria-pressed="measure === 'fte'" data-testid="measure-fte" @click="setMeasure('fte')">
            People (FTE)
          </button>
          <button
            type="button"
            class="seg"
            :class="{ on: measure === 'percent' }"
            :aria-pressed="measure === 'percent'"
            :disabled="!percentAvailable"
            :title="percentAvailable ? '' : 'The plan has no named people to take a percentage of'"
            data-testid="measure-percent"
            @click="setMeasure('percent')"
          >
            % of team
          </button>
        </div>
        <div class="group" role="group" aria-label="Include">
          <span class="lbl">Include:</span>
          <label><input v-model="includeNamed" type="checkbox" data-testid="include-named" /> named people</label>
          <label>
            <input v-model="includeNeeds" type="checkbox" data-testid="include-needs" /> unnamed staffing needs
          </label>
        </div>
        <span class="peak-text" data-testid="team-peak" :data-value="peak ? peak.total : ''">{{ peakText }}</span>
      </div>

      <div class="grid" :style="{ '--gutter': `${GUTTER}px` }">
        <div class="scale-row"><TimeScaleHeader :axis="axis" :scroll-left="scrollLeft" :viewport-width="width" /></div>
        <svg class="yaxis" :width="GUTTER" :height="height" aria-hidden="true">
          <text x="6" :y="14" class="ytitle">{{ measure === 'percent' ? '% of team' : 'people (FTE)' }}</text>
          <text v-for="t in ticks" :key="t" :x="GUTTER - 6" :y="t === 0 ? yOf(t) - 3 : yOf(t) + 4" class="ylabel" text-anchor="end">{{ tickLabel(t) }}</text>
        </svg>
        <div ref="area" class="area" data-testid="team-chart">
          <svg :width="width" :height="height" role="img" aria-label="Team loading per period">
            <line v-for="t in ticks" :key="`g${t}`" x1="0" :x2="width" :y1="yOf(t)" :y2="yOf(t)" class="grid-line" />
            <g
              v-for="d in drawn"
              :key="d.key"
              class="bar"
              data-testid="team-bar"
              :data-start="d.bar.bucket.startDay"
              :data-named="d.bar.named"
              :data-needs="d.bar.needs"
              :data-total="d.bar.total"
              :data-peak="d.isPeak"
              @mouseenter="hovered = d.bar"
              @mouseleave="hovered = null"
            >
              <title>{{ d.title }}</title>
              <rect :x="d.x" :y="0" :width="d.width" :height="height" class="hit" />
              <rect v-if="d.bar.named > 0" :x="d.x" :y="d.yNamed" :width="d.width" :height="d.hNamed" class="named" data-testid="part-named" />
              <rect v-if="d.bar.needs > 0" :x="d.x" :y="d.yNeeds" :width="d.width" :height="d.hNeeds" class="needs" data-testid="part-needs" />
            </g>
            <text v-if="peakLabel" :x="peakLabel.x" :y="peakLabel.y" text-anchor="middle" class="peak-label" data-testid="peak-label">{{ peakLabel.text }}</text>
          </svg>
          <p v-if="nothingIncluded" class="overlay" data-testid="nothing-included">Include named people or unnamed needs to see bars.</p>
        </div>
        <div class="footer-row">
          <TimeFooter>
            <div ref="footerScroll" class="hscroll" data-testid="team-scrollbar" @scroll="onFooterScroll">
              <div :style="{ width: `${footerSpacer}px`, height: '1px' }" />
            </div>
          </TimeFooter>
        </div>
      </div>

      <div class="legend">
        <span class="swatch named-sw" /> named people
        <span class="swatch needs-sw" /> unnamed staffing needs<template v-if="!hasNeeds"> (none in this plan)</template>
        <span class="note">Each bar covers a {{ scale }}, following the zoom. FTE: two people at 50% count as one.</span>
        <span class="readout" data-testid="team-readout" aria-live="polite">{{ readout }}</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.team-loading {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: 8px 16px 8px 16px;
  background: var(--pp-bg);
}
.nothing {
  margin: auto;
  color: var(--pp-muted);
}
.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 28px;
  min-height: 36px;
  padding-bottom: 6px;
}
.toolbar h2 {
  margin: 0;
  font-size: 16px;
}
.group {
  display: flex;
  align-items: center;
  gap: 8px;
}
.lbl {
  color: var(--pp-muted);
  font-size: 12px;
}
.seg {
  height: 28px;
  padding: 0 12px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
  cursor: pointer;
}
.seg.on {
  background: var(--pp-selected);
  font-weight: 600;
}
.seg:disabled {
  opacity: 0.45;
  cursor: default;
}
label {
  font-size: 12px;
  white-space: nowrap;
}
.peak-text {
  margin-left: auto;
  font-weight: 700;
  font-size: 12px;
}
.grid {
  flex: 1;
  min-height: 160px;
  display: grid;
  grid-template-columns: var(--gutter) minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr) auto;
  border: 1px solid var(--pp-border);
}
.scale-row {
  grid-column: 2;
  grid-row: 1;
  min-width: 0;
}
.yaxis {
  grid-column: 1;
  grid-row: 2;
}
.area {
  grid-column: 2;
  grid-row: 2;
  position: relative;
  overflow: hidden;
  min-height: 0;
}
.area svg {
  position: absolute;
  inset: 0;
}
.footer-row {
  grid-column: 1 / span 2;
  grid-row: 3;
  min-width: 0;
}
.hscroll {
  height: 100%;
  overflow-x: scroll;
  overflow-y: hidden;
}
.ylabel {
  font-size: 11px;
  fill: var(--pp-muted);
}
.ytitle {
  font-size: 11px;
  fill: var(--pp-muted);
}
.grid-line {
  stroke: var(--pp-hairline);
  stroke-width: 1;
}
.hit {
  fill: transparent;
}
.named {
  fill: var(--pp-accent);
}
.needs {
  fill: var(--pp-needs);
  stroke: var(--pp-accent);
  stroke-width: 1;
  stroke-dasharray: 4 2;
}
.bar:hover .named {
  fill: var(--pp-accent-hover);
}
.peak-label {
  font-size: 12px;
  font-weight: 700;
  fill: var(--pp-text);
}
.overlay {
  position: absolute;
  inset: 40% 0 auto 0;
  margin: 0;
  text-align: center;
  color: var(--pp-muted);
}
.legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  margin-top: 8px;
  font-size: 12px;
}
.swatch {
  display: inline-block;
  width: 14px;
  height: 12px;
}
.named-sw {
  background: var(--pp-accent);
}
.needs-sw {
  background: var(--pp-needs);
  border: 1px dashed var(--pp-accent);
  margin-left: 14px;
}
.note {
  margin-left: 20px;
  color: var(--pp-muted);
}
.readout {
  margin-left: auto;
  min-height: 16px;
}
</style>
