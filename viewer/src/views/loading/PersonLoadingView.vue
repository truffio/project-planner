<script setup lang="ts">
// Loading per person (UI proposal S6, wireframe loading-pc.svg).
// Left: people and roles with their project peak (needs listed in italics, never counted). Right: the
// selected person's daily loading against a 100% line, drawn on the shared time axis and zoom. The
// bars follow the zoom: a day, week, month or quarter each, showing the average, with the peak above
// it where it is higher, so a brief overload is never averaged away. Below: the overload detail (the
// contributing tasks; a click selects the task in every view) and the summary of the period shown.
import { computed, nextTick, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import TimeFooter from '@/components/time/TimeFooter.vue'
import TimeScaleHeader from '@/components/time/TimeScaleHeader.vue'
import { toDay } from '@/components/time/timeAxis'
import type { Overload, Person, PersonLoading } from '@/contract/snapshot'
import {
  bucketLabel,
  formatDateRange,
  formatPercent,
  formatPersonDays,
  loadingChartMax,
  personBuckets,
  seriesMax,
  summarizePeriod,
  toNumbers,
  visibleBuckets,
  type PersonBucket,
  type PeriodSummary,
} from './model'
import { useTimeArea } from './useTimeArea'

defineProps<{ viewId?: string }>()

const { snapshot, selection, prefs } = useAppContext()
const { axis, footerSpacer, width, height, scrollLeft, visibleRange, onFooterScroll } = useTimeArea()

const GUTTER = 44 // y-axis labels
const TOP_PAD = 22 // room for the value labels above the tallest bar
const BOTTOM_PAD = 2

// --- the people ------------------------------------------------------------------------------

const peopleById = computed(() => new Map((snapshot.snapshot.value?.people ?? []).map((p) => [p.id, p] as const)))
const loadingPeople = computed<PersonLoading[]>(() => snapshot.snapshot.value?.loading.people ?? [])
const needs = computed(() => snapshot.snapshot.value?.loading.needs ?? [])

function personLabel(person: Person | undefined, id: string): string {
  if (!person) return id
  if (person.count > 1) return `${person.name} × ${person.count} (role)`
  return person.role ? `${person.name} · ${person.role}` : person.name
}

const chosenId = prefs.ref<string | null>('loadingPerson', null)
/** The person shown: the stored choice if still in the plan, else the first overloaded one, else the first. */
const currentId = computed(() => {
  const list = loadingPeople.value
  if (list.length === 0) return null
  const stored = chosenId.value
  if (stored && list.some((p) => p.person === stored)) return stored
  return (list.find((p) => p.overloaded) ?? list[0]!).person
})
const current = computed(() => loadingPeople.value.find((p) => p.person === currentId.value) ?? null)
const currentName = computed(() => (current.value ? personLabel(peopleById.value.get(current.value.person), current.value.person) : ''))
const headCount = computed(() => peopleById.value.get(current.value?.person ?? '')?.count ?? 1)

function choose(id: string): void {
  chosenId.value = id
  pinned.value = null
  activeOverload.value = 0
}

// --- the series, bucketed by the zoom --------------------------------------------------------

const startDay = computed(() => (axis.value ? axis.value.startDay : 0))
const endDay = computed(() => (axis.value ? axis.value.endDay : 0))
const scale = computed(() => axis.value?.scale ?? 'week')

const avgSeries = computed(() => toNumbers(current.value?.avg))
const peakSeries = computed(() => (current.value?.peak ? toNumbers(current.value.peak) : undefined))

const buckets = computed<PersonBucket[]>(() => {
  if (!axis.value || !current.value) return []
  return personBuckets(avgSeries.value, peakSeries.value, headCount.value, startDay.value, endDay.value, scale.value)
})

const shown = computed(() => {
  const r = visibleRange.value
  return r ? visibleBuckets(buckets.value, r.firstDay, r.lastDay) : []
})

// --- chart geometry --------------------------------------------------------------------------

const chartMax = computed(() => loadingChartMax(seriesMax(avgSeries.value, peakSeries.value)))
const plotHeight = computed(() => Math.max(40, height.value - TOP_PAD - BOTTOM_PAD))
const yOf = (value: number): number => TOP_PAD + plotHeight.value * (1 - value / chartMax.value)

const ticks = computed(() => {
  const step = chartMax.value > 300 ? 100 : 50
  const out: number[] = []
  for (let v = step; v <= chartMax.value + 1e-9; v += step) out.push(v)
  return out
})

const shading = computed(() => {
  if (!axis.value) return []
  return axis.value.nonWorking(snapshot.snapshot.value?.calendar.non_working ?? [], scrollLeft.value, width.value)
})

interface Bar {
  key: number
  bucket: PersonBucket
  x: number
  width: number
  yAvg: number
  yPeak: number
  hasPeakPart: boolean
  overAvg: boolean
  label: string
  /** Overloaded and too narrow for the flag beside the value: draw the flag above it. */
  flagAbove: boolean
  labelY: number
  labelBold: boolean
  title: string
}

function describe(b: PersonBucket): string {
  const name = axis.value ? bucketLabel(b, scale.value) : ''
  return (
    `${name}: average ${formatPercent(b.average)}, peak ${formatPercent(b.peak)}, ` +
    `assigned work ${formatPersonDays(b.assigned)} person-days` +
    (b.overloaded ? ' (overloaded)' : '')
  )
}

const bars = computed<Bar[]>(() => {
  const ax = axis.value
  if (!ax) return []
  const out: Bar[] = []
  for (const b of shown.value) {
    if (b.average === null || b.peak === null) continue // no working day: no capacity, nothing to draw
    const fullW = (b.endDay - b.startDay + 1) * ax.pxPerDay
    const gap = fullW >= 12 ? Math.min(8, fullW * 0.2) : 0
    const x = ax.dayToX(b.startDay) - scrollLeft.value + gap / 2
    const w = Math.max(1, fullW - gap)
    const yAvg = yOf(b.average)
    const yPeak = yOf(b.peak)
    const hasPeakPart = b.peak > b.average + 0.5
    const top = hasPeakPart ? yPeak : yAvg
    // An overloaded bucket is labelled with its peak and flagged (the flag goes on its own line when
    // the bar is too narrow to hold both); others with their average when there is room.
    let label = ''
    let flagAbove = false
    if (b.overloaded) {
      const wide = fullW >= 52
      label = fullW >= 26 ? (wide ? `⚠ ${formatPercent(b.peak)}` : formatPercent(b.peak)) : ''
      flagAbove = !wide
    } else if (fullW >= 30 && b.average > 0) label = formatPercent(b.average)
    out.push({
      key: b.startDay,
      bucket: b,
      x,
      width: w,
      yAvg,
      yPeak,
      hasPeakPart,
      overAvg: b.average > 100,
      label,
      flagAbove,
      labelY: top - 5,
      labelBold: b.overloaded,
      title: describe(b),
    })
  }
  return out
})

// --- overload detail -------------------------------------------------------------------------

const overloads = computed<Overload[]>(() => current.value?.overloads ?? [])
const activeOverload = ref(0)
const detailEl = ref<HTMLElement | null>(null)

function overloadHeading(o: Overload): string {
  return `Overload: ${formatPercent(Number(o.peak))} on ${formatDateRange(o.start, o.finish)}`
}

function taskLabel(id: string): string {
  const row = snapshot.rowsById.value.get(id)
  return row ? `${row.wbs} ${row.name}` : id
}

/** The overload (index) whose span contains a day of the bucket, or -1. */
function overloadOf(b: PersonBucket): number {
  return overloads.value.findIndex((o) => toDay(o.start) <= b.endDay && toDay(o.finish) >= b.startDay)
}

async function onBarClick(b: PersonBucket): Promise<void> {
  pinned.value = pinned.value?.startDay === b.startDay ? null : b
  const i = overloadOf(b)
  if (i >= 0) {
    activeOverload.value = i
    await nextTick()
    detailEl.value?.querySelector<HTMLElement>(`[data-overload-index="${i}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }
}

function pickTask(id: string): void {
  selection.reveal(id)
}

// --- summary ---------------------------------------------------------------------------------

const pinned = ref<PersonBucket | null>(null)
watch(scale, () => (pinned.value = null))

const summary = computed<PeriodSummary | null>(() => {
  if (!current.value || !axis.value) return null
  if (pinned.value) return pinned.value
  const r = visibleRange.value
  if (!r) return null
  return summarizePeriod(avgSeries.value, peakSeries.value, headCount.value, startDay.value, r.firstDay, r.lastDay)
})
const summaryTitle = computed(() => (pinned.value ? bucketLabel(pinned.value, scale.value) : 'Summary of the period shown'))
</script>

<template>
  <div class="loading-person" data-testid="loading-person" :data-scale="scale">
    <div v-if="!axis || loadingPeople.length === 0" class="nothing" data-testid="loading-empty">
      No one is assigned to any task yet, so there is no loading to show.
    </div>
    <template v-else>
      <aside class="people" data-testid="person-list" aria-label="People and roles">
        <div class="people-head"><span>People and roles</span><span>Peak</span></div>
        <button
          v-for="p in loadingPeople"
          :key="p.person"
          type="button"
          class="person"
          :class="{ current: p.person === currentId, over: p.overloaded }"
          :data-testid="`person-${p.person}`"
          :data-overloaded="p.overloaded"
          :aria-pressed="p.person === currentId"
          @click="choose(p.person)"
        >
          <span class="name">{{ personLabel(peopleById.get(p.person), p.person) }}</span>
          <span class="peak" data-testid="person-peak">{{ formatPercent(Number(p.peak_percent)) }}<template v-if="p.overloaded"> ⚠</template></span>
        </button>
        <div v-for="n in needs" :key="`need-${n.role}`" class="person need" data-testid="need-row">
          <span class="name">{{ n.role }} × {{ n.count }} (need, unnamed)</span>
          <span class="peak">—</span>
        </div>
        <p class="note" v-if="needs.length">Unnamed needs are listed but never added to anyone's loading.</p>
      </aside>

      <section class="main">
        <h2 class="title" data-testid="person-title">{{ currentName }}</h2>
        <div class="grid" :style="{ '--gutter': `${GUTTER}px` }">
          <div class="scale-row"><TimeScaleHeader :axis="axis" :scroll-left="scrollLeft" :viewport-width="width" /></div>
          <svg class="yaxis" :width="GUTTER" :height="height" aria-hidden="true">
            <text v-for="t in ticks" :key="t" :x="GUTTER - 6" :y="yOf(t) + 4" class="ylabel" text-anchor="end" :class="{ hundred: t === 100 }">{{ t }}%</text>
          </svg>
          <div ref="area" class="area" data-testid="loading-chart">
            <svg :width="width" :height="height" role="img" :aria-label="`Daily loading of ${currentName}`">
              <rect
                v-for="(s, i) in shading"
                :key="`n${i}`"
                :x="s.x - scrollLeft"
                y="0"
                :width="s.width"
                :height="height"
                class="shade"
                data-testid="non-working"
                :data-kind="s.kind"
              >
                <title>{{ s.name ?? (s.kind === 'weekend' ? 'Weekend' : s.kind) }}: no capacity</title>
              </rect>
              <line v-for="t in ticks" :key="`g${t}`" x1="0" :x2="width" :y1="yOf(t)" :y2="yOf(t)" class="grid-line" :class="{ hundred: t === 100 }" />
              <g
                v-for="b in bars"
                :key="b.key"
                class="bar"
                :class="{ over: b.bucket.overloaded, clickable: true }"
                data-testid="load-bar"
                :data-start="b.bucket.startDay"
                :data-average="b.bucket.average"
                :data-peak="b.bucket.peak"
                :data-assigned="b.bucket.assigned"
                :data-overloaded="b.bucket.overloaded"
                @click="onBarClick(b.bucket)"
              >
                <title>{{ b.title }}</title>
                <rect :x="b.x" :y="0" :width="b.width" :height="height" class="hit" />
                <rect :x="b.x" :y="b.yAvg" :width="b.width" :height="Math.max(0, TOP_PAD + plotHeight - b.yAvg)" class="avg" :class="{ dark: b.overAvg }" />
                <rect v-if="b.hasPeakPart" :x="b.x" :y="b.yPeak" :width="b.width" :height="Math.max(0, b.yAvg - b.yPeak)" class="peak-part" />
                <text v-if="b.bucket.overloaded && (b.flagAbove || !b.label)" :x="b.x + b.width / 2" :y="b.labelY - (b.label ? 13 : 0)" text-anchor="middle" class="value bold" data-testid="bar-flag">⚠</text>
                <text v-if="b.label" :x="b.x + b.width / 2" :y="b.labelY" text-anchor="middle" class="value" :class="{ bold: b.labelBold }" data-testid="bar-label">{{ b.label }}</text>
              </g>
              <line :x1="0" :x2="width" :y1="yOf(100)" :y2="yOf(100)" class="cap-line" data-testid="line-100" />
              <rect :x="4" :y="yOf(100) - 17" width="86" height="14" class="cap-back" />
              <text :x="8" :y="yOf(100) - 6" class="cap-label">100% capacity</text>
            </svg>
          </div>
          <div class="footer-row">
            <TimeFooter>
              <div ref="footerScroll" class="hscroll" data-testid="loading-scrollbar" @scroll="onFooterScroll">
                <div :style="{ width: `${footerSpacer}px`, height: '1px' }" />
              </div>
            </TimeFooter>
          </div>
        </div>
        <p class="hint">
          Non-working days are shaded (no capacity). Scroll sideways; zoom with the control, or Ctrl + wheel. Bars follow the zoom: a day, week, month or quarter.
        </p>

        <div class="lower">
          <div ref="detailEl" class="detail" data-testid="overload-detail">
            <p v-if="!overloads.length" class="none" data-testid="no-overload">No overload: {{ currentName }} stays at or below 100%.</p>
            <section
              v-for="(o, i) in overloads"
              :key="`${o.start}-${i}`"
              class="overload"
              :class="{ active: i === activeOverload }"
              :data-overload-index="i"
              data-testid="overload"
            >
              <h3 data-testid="overload-heading">{{ overloadHeading(o) }}</h3>
              <table>
                <thead>
                  <tr><th>Task</th><th>Allocation</th><th>Dates</th></tr>
                </thead>
                <tbody>
                  <tr
                    v-for="t in o.tasks"
                    :key="t.task"
                    class="task"
                    :class="{ selected: selection.selectedId.value === t.task }"
                    tabindex="0"
                    role="button"
                    :data-testid="`overload-task-${t.task}`"
                    :aria-pressed="selection.selectedId.value === t.task"
                    @click="pickTask(t.task)"
                    @keydown.enter.prevent="pickTask(t.task)"
                    @keydown.space.prevent="pickTask(t.task)"
                  >
                    <td>{{ taskLabel(t.task) }}</td>
                    <td data-testid="task-percent">{{ formatPercent(Number(t.percent)) }}</td>
                    <td data-testid="task-dates">{{ formatDateRange(t.start, t.finish) }}</td>
                  </tr>
                </tbody>
              </table>
            </section>
          </div>
          <div v-if="summary" class="summary" data-testid="period-summary">
            <h3 data-testid="summary-title">{{ summaryTitle }}</h3>
            <p>
              average <b data-testid="summary-average">{{ formatPercent(summary.average) }}</b>
              &nbsp;·&nbsp; peak <b data-testid="summary-peak">{{ formatPercent(summary.peak) }}</b>
            </p>
            <p>assigned work <b data-testid="summary-assigned">{{ formatPersonDays(summary.assigned) }}</b> person-days</p>
            <button v-if="pinned" type="button" class="link" data-testid="summary-clear" @click="pinned = null">Show the whole period shown</button>
            <p v-else class="small">Click a bar for its own period.</p>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.loading-person {
  display: flex;
  height: 100%;
  min-height: 0;
  background: var(--pp-bg);
}
.nothing {
  margin: auto;
  color: var(--pp-muted);
}
.people {
  flex: none;
  width: 300px;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--pp-border);
  overflow-y: auto;
}
.people-head,
.person {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 0 12px;
}
.people-head {
  height: 30px;
  align-items: center;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-border);
  color: var(--pp-muted);
  font-weight: 700;
  font-size: 12px;
}
.person {
  align-items: center;
  height: 34px;
  border: 0;
  border-bottom: 1px solid var(--pp-hairline);
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.person:hover {
  background: var(--pp-hover);
}
.person.current {
  background: var(--pp-selected);
  font-weight: 700;
}
.person.need {
  font-style: italic;
  cursor: default;
}
.person.need:hover {
  background: transparent;
}
.person .peak {
  flex: none;
  white-space: nowrap;
}
.person.over .peak {
  font-weight: 700;
}
.note {
  margin: 12px;
  font-size: 11px;
  font-style: italic;
  color: var(--pp-muted);
}
.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  padding: 8px 16px 0 16px;
}
.title {
  margin: 4px 0 8px 0;
  font-size: 15px;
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
  background: var(--pp-bg);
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
.ylabel.hundred {
  fill: var(--pp-warn);
}
.shade {
  fill: var(--pp-hairline);
  opacity: 0.7;
}
.grid-line {
  stroke: var(--pp-hairline);
  stroke-width: 1;
}
.grid-line.hundred {
  stroke: none;
}
.cap-line {
  stroke: var(--pp-warn);
  stroke-width: 1.5;
  stroke-dasharray: 6 4;
}
.cap-label {
  font-size: 11px;
  fill: var(--pp-warn);
}
.hit {
  fill: transparent;
}
.cap-back {
  fill: var(--pp-bg);
  fill-opacity: 0.85;
}
.bar.clickable {
  cursor: pointer;
}
/* Load within capacity in the plan colour, over capacity in the attention colour. */
.avg {
  fill: var(--pp-accent);
}
.avg.dark {
  fill: var(--pp-warn);
}
.peak-part {
  fill: var(--pp-needs);
  stroke: var(--pp-accent);
  stroke-width: 1;
}
.value {
  font-size: 11px;
  fill: var(--pp-text);
}
.value.bold {
  font-weight: 700;
}
.hint {
  margin: 6px 0 0 0;
  font-size: 11px;
  color: var(--pp-muted);
}
.lower {
  display: flex;
  gap: 24px;
  height: 190px;
  min-height: 0;
  margin-top: 8px;
  padding-bottom: 8px;
}
.detail {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
}
.none {
  margin: 8px 0;
  color: var(--pp-muted);
}
.overload h3,
.summary h3 {
  margin: 0 0 6px 0;
  font-size: 14px;
}
.overload {
  margin-bottom: 10px;
}
.overload.active h3 {
  text-decoration: underline;
}
table {
  width: 100%;
  border-collapse: collapse;
}
th {
  height: 26px;
  padding: 0 12px;
  background: var(--pp-chrome);
  border: 1px solid var(--pp-border);
  color: var(--pp-muted);
  font-size: 12px;
  text-align: left;
}
td {
  height: 28px;
  padding: 0 12px;
  border-bottom: 1px solid var(--pp-hairline);
}
tr.task {
  cursor: pointer;
}
tr.task:hover {
  background: var(--pp-hover);
}
tr.task.selected {
  background: var(--pp-selected);
  font-weight: 700;
}
.summary {
  flex: none;
  width: 260px;
}
.summary p {
  margin: 0 0 4px 0;
}
.summary .small {
  font-size: 11px;
  color: var(--pp-muted);
}
.link {
  padding: 0;
  border: 0;
  background: none;
  text-decoration: underline;
  cursor: pointer;
  color: var(--pp-text);
  font-size: 12px;
}
</style>
