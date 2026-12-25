<script setup lang="ts">
// Working calendar (#238): the plan's calendar settings, holidays and exceptions, and a year of months
// showing how each day counts. The owner edits them here; each change is one edit of plan.yaml (only
// that setting's lines change). Settings left out of plan.yaml show their default and say so; clearing
// a setting removes it from the file. Read-only without an edit token.
import { computed, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import type { CalendarKey } from '@/contract/edit'
import type { CalendarExceptionEntry, Holiday, ProjectSettings, Weekday } from '@/contract/snapshot'
import PlanConflicts from '@/components/plan/PlanConflicts.vue'
import { usePending } from '@/components/plan/pending'
import { formatDate } from '@/dialogs/shared/format'
import {
  WEEKDAYS,
  dayProblem,
  daysPerYearProblem,
  hoursProblem,
  minutesOf,
  startProblem,
  toggleWeekday,
  workingDaysIn,
  yearGrid,
  type CalendarDay,
  type CalendarRules,
} from './model'

defineProps<{ viewId?: ViewId }>()

const { snapshot, edits } = useAppContext()
const project = computed(() => snapshot.snapshot.value?.project ?? null)
const settings = computed<ProjectSettings | null>(() => project.value?.settings ?? null)
const editable = computed(() => edits.canEdit() && project.value !== null)

// --- shown values: the snapshot's, or what the owner just changed -------------------------------------

const weekdays = usePending<Weekday[]>(() => settings.value?.working_weekdays.value ?? [])
const holidays = usePending<Holiday[]>(() => settings.value?.holidays.value ?? [])
const exceptions = usePending<CalendarExceptionEntry[]>(() => settings.value?.exceptions.value ?? [])
const rules = computed<CalendarRules>(() => ({ weekdays: weekdays.value.value, holidays: holidays.value.value, exceptions: exceptions.value.value }))

const startYear = computed(() => Number((settings.value?.start.value ?? '').slice(0, 4)) || new Date().getFullYear())
const year = ref<number | null>(null)
const shownYear = computed(() => year.value ?? startYear.value)
const months = computed(() => yearGrid(shownYear.value, rules.value))
const yearWorking = computed(() => workingDaysIn(shownYear.value, rules.value))

// --- sending ------------------------------------------------------------------------------------------

const problem = ref<string | null>(null)

async function send(spec: Parameters<typeof edits.submit>[0], onFail?: () => void): Promise<boolean> {
  problem.value = null
  const result = await edits.submit(spec)
  if (result.status === 'ok') return true
  onFail?.()
  if (result.status === 'rejected') problem.value = result.problem.message
  return false
}

function fingerprint(): string | null {
  return project.value?.calendar_fingerprint ?? null
}

function setSetting(key: CalendarKey, value: string | null, onFail?: () => void, base = fingerprint()): Promise<boolean> {
  return send({ op: 'set_calendar', key, value, fingerprint: base }, onFail)
}

// --- the settings with one value -------------------------------------------------------------------

interface Field {
  key: Exclude<CalendarKey, 'working_weekdays'>
  label: string
  hint: string
  shown: string
  isDefault: boolean
  unit?: string
}

const fields = computed<Field[]>(() => {
  const s = settings.value
  if (!s) return []
  return [
    { key: 'workday_start', label: 'Workday starts at', hint: 'HH:MM', shown: s.workday_start.value, isDefault: s.workday_start.default },
    { key: 'hours_per_day', label: 'Hours per day', hint: 'e.g. 7.5', shown: s.hours_per_day.value, isDefault: s.hours_per_day.default, unit: 'h' },
    {
      key: 'working_days_per_year',
      label: 'Working days per year',
      hint: '1 to 366',
      shown: String(s.working_days_per_year.value),
      isDefault: s.working_days_per_year.default,
      unit: 'days',
    },
  ]
})

/** What the owner typed in a field, and what the plan held when they began. */
interface Draft {
  text: string
  shown: string
  fingerprint: string | null
  /** Sent to the planner: the next snapshot shows the saved value instead. */
  sent: boolean
}

const drafts = ref<Partial<Record<Field['key'], Draft>>>({})

function setDraft(key: Field['key'], draft: Draft | undefined): void {
  drafts.value = { ...drafts.value, [key]: draft }
}

// A new snapshot replaces what was sent, never what is still being typed: the plan also changes when the
// assistant works (#386). Another plan has other settings, so there nothing typed is kept.
watch(settings, () => {
  drafts.value = Object.fromEntries(Object.entries(drafts.value).filter(([, d]) => d && !d.sent))
})
watch(
  () => snapshot.snapshot.value?.meta.folder,
  () => {
    drafts.value = {}
  },
)

function draftOf(f: Field): string {
  return drafts.value[f.key]?.text ?? f.shown
}

function type(f: Field, text: string): void {
  const d = drafts.value[f.key]
  setDraft(f.key, d && !d.sent ? { ...d, text } : { text, shown: f.shown, fingerprint: fingerprint(), sent: false })
}

function check(f: Field, text: string): string | null {
  const s = settings.value!
  if (f.key === 'hours_per_day') return hoursProblem(text, minutesOf(s.workday_start.value))
  if (f.key === 'workday_start') return startProblem(text, Number(s.hours_per_day.value))
  return daysPerYearProblem(text)
}

async function commit(f: Field): Promise<void> {
  const d = drafts.value[f.key]
  if (!d || d.sent) return
  const text = d.text.trim()
  if (text === f.shown) {
    setDraft(f.key, undefined)
    return
  }
  const bad = check(f, text)
  if (bad) {
    problem.value = bad
    return
  }
  setDraft(f.key, { ...d, sent: true })
  // Somebody changed this very setting meanwhile: say what the owner started from, so that the planner
  // answers with a conflict instead of overwriting it. Other changes to the calendar do not matter.
  const base = f.shown === d.shown ? fingerprint() : d.fingerprint
  await setSetting(f.key, text, () => setDraft(f.key, undefined), base)
}

function cancel(f: Field, event: KeyboardEvent): void {
  setDraft(f.key, undefined)
  ;(event.target as HTMLInputElement).blur()
}

function reset(key: CalendarKey): void {
  if (key !== 'working_weekdays') setDraft(key, undefined)
  void setSetting(key, null)
}

function toggle(day: Weekday): void {
  const next = toggleWeekday(weekdays.value.value, day)
  if (next.length === weekdays.value.value.length && next.every((d, i) => d === weekdays.value.value[i])) {
    problem.value = 'At least one working weekday is needed.'
    return
  }
  weekdays.set(next)
  void setSetting('working_weekdays', next.join(', '), () => weekdays.clear())
}

// --- holidays and exceptions ---------------------------------------------------------------------------

const newHoliday = ref({ date: '', name: '' })
const newException = ref<{ date: string; name: string; kind: 'working' | 'nonworking' }>({ date: '', name: '', kind: 'working' })

function sendHolidays(next: Holiday[]): void {
  holidays.set([...next].sort((a, b) => a.date.localeCompare(b.date)))
  void send({ op: 'set_calendar_days', key: 'holidays', days: next.map((h) => ({ date: h.date, name: h.name })), fingerprint: fingerprint() }, () => holidays.clear())
}

function sendExceptions(next: CalendarExceptionEntry[]): void {
  exceptions.set([...next].sort((a, b) => a.date.localeCompare(b.date)))
  void send(
    { op: 'set_calendar_days', key: 'exceptions', days: next.map((e) => ({ date: e.date, kind: e.kind, name: e.name })), fingerprint: fingerprint() },
    () => exceptions.clear(),
  )
}

function addHoliday(): void {
  const { date, name } = newHoliday.value
  const bad = dayProblem(date, 'holidays', rules.value)
  if (bad) {
    problem.value = bad
    return
  }
  sendHolidays([...holidays.value.value, { date, name: name.trim() }])
  newHoliday.value = { date: '', name: '' }
}

function addException(): void {
  const { date, name, kind } = newException.value
  const bad = dayProblem(date, 'exceptions', rules.value)
  if (bad) {
    problem.value = bad
    return
  }
  sendExceptions([...exceptions.value.value, { date, kind, name: name.trim() }])
  newException.value = { date: '', name: '', kind: 'working' }
}

const KIND_TEXT: Record<CalendarDay['kind'], string> = {
  working: 'Working day',
  weekend: 'Not a working weekday',
  holiday: 'Holiday',
  nonworking: 'Non-working exception',
  extra: 'Working exception',
}

function dayTitle(d: CalendarDay): string {
  return `${formatDate(d.date, true)}: ${KIND_TEXT[d.kind]}${d.name ? ` — ${d.name}` : ''}`
}
</script>

<template>
  <section class="cal" data-testid="calendar-view" :data-view="viewId">
    <div v-if="!project" class="empty" data-testid="calendar-empty">No plan to show.</div>
    <template v-else>
      <PlanConflicts :edits="edits" :kinds="['calendar']" />
      <p v-if="problem" class="problem" role="alert" data-testid="calendar-problem">
        {{ problem }} <button type="button" aria-label="Dismiss" @click="problem = null">✕</button>
      </p>
      <p v-if="!editable" class="readonly" role="note" data-testid="calendar-readonly">
        Read-only: the calendar is edited in <code>plan.yaml</code>.
      </p>

      <div class="body">
        <aside class="side" aria-label="Calendar settings">
          <h2>Working week</h2>
          <div class="weekdays" role="group" aria-label="Working weekdays" data-testid="calendar-weekdays">
            <button
              v-for="d in WEEKDAYS"
              :key="d"
              type="button"
              class="wd"
              :class="{ on: weekdays.value.value.includes(d) }"
              :aria-pressed="weekdays.value.value.includes(d)"
              :disabled="!editable"
              :data-day="d"
              @click="toggle(d)"
            >
              {{ d }}
            </button>
          </div>
          <p class="meta">
            <span v-if="settings!.working_weekdays.default" class="default" data-testid="calendar-default">default</span>
            <button v-else-if="editable" type="button" class="link" data-testid="calendar-reset-working_weekdays" @click="reset('working_weekdays')">
              Use the default (Mon–Fri)
            </button>
          </p>

          <div v-for="f in fields" :key="f.key" class="field" :data-testid="`calendar-field-${f.key}`">
            <label :for="`cal-${f.key}`">{{ f.label }}</label>
            <div class="control">
              <input
                :id="`cal-${f.key}`"
                :value="draftOf(f)"
                :placeholder="f.hint"
                :readonly="!editable"
                inputmode="decimal"
                autocomplete="off"
                @input="type(f, ($event.target as HTMLInputElement).value)"
                @keydown.enter="($event.target as HTMLInputElement).blur()"
                @keydown.escape="cancel(f, $event)"
                @blur="commit(f)"
              />
              <span v-if="f.unit" class="unit">{{ f.unit }}</span>
              <span v-if="f.isDefault" class="default" data-testid="calendar-default">default</span>
              <button
                v-else-if="editable"
                type="button"
                class="clear"
                :aria-label="`Use the default ${f.label.toLowerCase()}`"
                title="Remove from plan.yaml: the default applies"
                :data-testid="`calendar-reset-${f.key}`"
                @click="reset(f.key)"
              >
                ×
              </button>
            </div>
          </div>

          <h2>Holidays <span class="count">{{ holidays.value.value.length }}</span></h2>
          <ul class="days" data-testid="calendar-holidays">
            <li v-for="h in holidays.value.value" :key="h.date" data-testid="calendar-holiday">
              <span class="date">{{ formatDate(h.date, true) }}</span>
              <span class="name">{{ h.name || '—' }}</span>
              <button
                v-if="editable"
                type="button"
                class="clear"
                :aria-label="`Remove the holiday on ${h.date}`"
                @click="sendHolidays(holidays.value.value.filter((x) => x.date !== h.date))"
              >
                ×
              </button>
            </li>
            <li v-if="holidays.value.value.length === 0" class="none">No holidays.</li>
          </ul>
          <form v-if="editable" class="add" data-testid="calendar-add-holiday" @submit.prevent="addHoliday">
            <input v-model="newHoliday.date" type="date" aria-label="Holiday date" required />
            <input v-model="newHoliday.name" placeholder="Name" aria-label="Holiday name" />
            <button type="submit">Add</button>
          </form>

          <h2>Exceptions <span class="count">{{ exceptions.value.value.length }}</span></h2>
          <ul class="days" data-testid="calendar-exceptions">
            <li v-for="e in exceptions.value.value" :key="e.date" data-testid="calendar-exception">
              <span class="date">{{ formatDate(e.date, true) }}</span>
              <span class="kind" :class="e.kind">{{ e.kind === 'working' ? 'working' : 'off' }}</span>
              <span class="name">{{ e.name || '—' }}</span>
              <button
                v-if="editable"
                type="button"
                class="clear"
                :aria-label="`Remove the exception on ${e.date}`"
                @click="sendExceptions(exceptions.value.value.filter((x) => x.date !== e.date))"
              >
                ×
              </button>
            </li>
            <li v-if="exceptions.value.value.length === 0" class="none">No exceptions.</li>
          </ul>
          <form v-if="editable" class="add" data-testid="calendar-add-exception" @submit.prevent="addException">
            <input v-model="newException.date" type="date" aria-label="Exception date" required />
            <select v-model="newException.kind" aria-label="Exception kind">
              <option value="working">Working</option>
              <option value="nonworking">Off</option>
            </select>
            <input v-model="newException.name" placeholder="Name" aria-label="Exception name" />
            <button type="submit">Add</button>
          </form>
        </aside>

        <div class="year" data-testid="calendar-year">
          <header class="year-head">
            <button type="button" aria-label="Previous year" data-testid="calendar-prev" @click="year = shownYear - 1">‹</button>
            <h2 data-testid="calendar-year-label">{{ shownYear }}</h2>
            <button type="button" aria-label="Next year" data-testid="calendar-next" @click="year = shownYear + 1">›</button>
            <span class="total" data-testid="calendar-year-total">{{ yearWorking }} working days</span>
            <span class="legend" aria-hidden="true">
              <i class="k working" /> working <i class="k weekend" /> weekly rest <i class="k holiday" /> holiday <i class="k nonworking" /> off
              (exception) <i class="k extra" /> working (exception)
            </span>
          </header>
          <div class="months">
            <section v-for="m in months" :key="m.month" class="month" :data-testid="`calendar-month-${m.month + 1}`">
              <h3>
                {{ m.label }} <span class="wd-count">{{ m.workingDays }} d</span>
              </h3>
              <div class="grid" role="grid" :aria-label="`${m.label} ${shownYear}`">
                <span v-for="d in WEEKDAYS" :key="d" class="dow" role="columnheader">{{ d.slice(0, 2) }}</span>
                <template v-for="(week, w) in m.weeks" :key="w">
                  <span
                    v-for="(day, i) in week"
                    :key="`${w}-${i}`"
                    class="day"
                    :class="[day?.kind ?? 'blank', { start: day?.date === settings!.start.value }]"
                    role="gridcell"
                    :title="day ? dayTitle(day) : undefined"
                    :data-date="day?.date"
                    :data-kind="day?.kind"
                  >
                    {{ day?.day ?? '' }}
                  </span>
                </template>
              </div>
            </section>
          </div>
        </div>
      </div>

      <footer class="foot" data-testid="calendar-status">
        <span>Calendar in <code>plan.yaml</code></span>
        <template v-if="edits.saving.value">
          <span class="sep" aria-hidden="true">|</span>
          <span role="status" data-testid="calendar-saving">Saving…</span>
        </template>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.cal {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--pp-bg);
  font-size: var(--pp-text-body);
}
.empty {
  padding: 24px;
  color: var(--pp-muted);
}
.problem,
.readonly {
  flex: none;
  margin: 0;
  padding: 6px 16px;
  border-bottom: 1px solid var(--pp-hairline);
}
.problem {
  background: var(--pp-warn-tint);
  color: var(--pp-text);
}
.problem button {
  border: 0;
  background: none;
  cursor: pointer;
}
.readonly {
  background: var(--pp-hover);
  color: var(--pp-muted);
}
.body {
  flex: 1;
  display: flex;
  min-height: 0;
}
.side {
  flex: none;
  width: 320px;
  overflow: auto;
  padding: 12px 16px 24px;
  border-right: 1px solid var(--pp-hairline);
  background: var(--pp-chrome);
}
h2 {
  font-family: var(--pp-font-display);
  font-size: var(--pp-text-body);
  font-weight: 600;
  margin: 16px 0 8px;
}
h2:first-child {
  margin-top: 4px;
}
.count {
  color: var(--pp-muted);
  font-weight: 400;
}
.weekdays {
  display: flex;
  gap: 4px;
}
.wd {
  flex: 1;
  font: inherit;
  font-size: var(--pp-text-label);
  padding: 4px 0;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  color: var(--pp-muted);
  cursor: pointer;
}
.wd.on {
  background: var(--pp-accent);
  border-color: var(--pp-accent);
  color: var(--pp-on-accent);
}
.wd:disabled {
  cursor: default;
}
.meta {
  margin: 4px 0 8px;
  min-height: 18px;
}
.default {
  font-size: var(--pp-text-label);
  color: var(--pp-muted);
  border: 1px dashed var(--pp-border);
  border-radius: var(--pp-radius-sm);
  padding: 0 5px;
}
.link {
  font: inherit;
  font-size: var(--pp-text-label);
  border: 0;
  background: none;
  padding: 0;
  color: var(--pp-accent);
  cursor: pointer;
  text-decoration: underline;
}
.field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 6px 0;
}
.field label {
  color: var(--pp-text);
}
.control {
  display: flex;
  align-items: center;
  gap: 6px;
}
.control input {
  width: 64px;
  font: inherit;
  font-family: var(--pp-font-mono);
  padding: 3px 6px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  text-align: right;
}
.control input:read-only {
  border-color: transparent;
  background: transparent;
}
.unit {
  color: var(--pp-muted);
  width: 28px;
}
.clear {
  border: 0;
  background: none;
  color: var(--pp-muted);
  cursor: pointer;
  font-size: 15px;
  line-height: 1;
  padding: 0 4px;
}
.clear:hover {
  color: var(--pp-danger);
}
.days {
  list-style: none;
  margin: 0;
  padding: 0;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-sm);
}
.days li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-bottom: 1px solid var(--pp-hairline);
}
.days li:last-child {
  border-bottom: 0;
}
.days .none {
  color: var(--pp-muted);
}
.date {
  width: 104px;
  flex: none;
  font-variant-numeric: tabular-nums;
}
.name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kind {
  font-size: var(--pp-text-label);
  border-radius: var(--pp-radius-sm);
  padding: 0 5px;
}
.kind.working {
  background: var(--pp-accent-tint);
  color: var(--pp-accent);
}
.kind.nonworking {
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
}
.add {
  display: flex;
  gap: 4px;
  margin-top: 6px;
}
.add input,
.add select {
  font: inherit;
  font-size: var(--pp-text-label);
  min-width: 0;
  padding: 3px 4px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
}
.add input[type='date'] {
  width: 118px;
  flex: none;
}
.add input:not([type='date']) {
  flex: 1;
}
.add button,
.year-head button {
  font: inherit;
  font-size: var(--pp-text-label);
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  padding: 2px 10px;
  cursor: pointer;
}
.year {
  flex: 1;
  min-width: 0;
  overflow: auto;
  padding: 12px 20px 24px;
}
.year-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.year-head h2 {
  margin: 0;
  font-size: var(--pp-text-title);
  min-width: 52px;
  text-align: center;
}
.total {
  color: var(--pp-muted);
  margin-left: 8px;
}
.legend {
  margin-left: auto;
  color: var(--pp-muted);
  font-size: var(--pp-text-label);
  display: flex;
  align-items: center;
  gap: 4px;
}
.k {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
  margin-left: 8px;
  border: 1px solid var(--pp-hairline);
}
.months {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 16px 20px;
}
.month h3 {
  font-size: var(--pp-text-body);
  font-weight: 600;
  margin: 0 0 4px;
  display: flex;
  justify-content: space-between;
}
.wd-count {
  color: var(--pp-muted);
  font-weight: 400;
  font-size: var(--pp-text-label);
}
.grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 2px;
}
.dow {
  font-size: 11px;
  color: var(--pp-muted);
  text-align: center;
}
.day {
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--pp-text-label);
  font-variant-numeric: tabular-nums;
  border-radius: 3px;
}
.day.working,
.k.working {
  background: var(--pp-bg);
  box-shadow: inset 0 0 0 1px var(--pp-hairline);
}
.day.weekend,
.k.weekend {
  background: var(--pp-shade);
  color: var(--pp-muted);
}
.day.holiday,
.k.holiday {
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
  font-weight: 600;
}
.day.nonworking,
.k.nonworking {
  background: repeating-linear-gradient(135deg, var(--pp-warn-tint) 0 3px, var(--pp-bg) 3px 6px);
  color: var(--pp-warn);
}
.day.extra,
.k.extra {
  background: var(--pp-accent-tint);
  color: var(--pp-accent);
  font-weight: 600;
}
.day.start {
  outline: 2px solid var(--pp-accent);
  outline-offset: -2px;
}
.foot {
  flex: none;
  display: flex;
  gap: 8px;
  align-items: center;
  height: 26px;
  padding: 0 16px;
  border-top: 1px solid var(--pp-hairline);
  color: var(--pp-muted);
  font-size: var(--pp-text-label);
}
</style>
