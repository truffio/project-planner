<script setup lang="ts">
// Resources (#239): the plan's people with their role, hourly rate (a missing rate is a gap, never
// filled in), where the rate came from, the tasks they are on and their peak loading; then the unnamed
// staffing needs, which are roles written on tasks and not people. The owner adds people, edits a cell
// (click, type, Enter; Escape cancels) and removes a person no task names. Each change is one edit of
// the file that holds the people. Read-only without an edit token.
import { computed, nextTick, ref } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import type { PersonField } from '@/contract/edit'
import PlanConflicts from '@/components/plan/PlanConflicts.vue'
import { originAttrs } from '@/components/provenance/origin'
import { useChangeAttrs } from '@/components/shell/changeMarks'
import { REPORT_UNIT_LABEL, formatMoney, reportUnitSingular } from '@/dialogs/shared/format'
import { fieldProblem, fieldText, needLines, resourceLines, summary, type ResourceLine } from './model'

defineProps<{ viewId?: ViewId }>()
const changeAttrs = useChangeAttrs()

const { snapshot, edits, selection } = useAppContext()
const snap = computed(() => snapshot.snapshot.value)
const hasPlan = computed(() => snap.value?.project != null)
const editable = computed(() => edits.canEdit() && hasPlan.value)
const currency = computed(() => snap.value?.project?.settings.currency.value ?? '')
const unit = computed(() => snap.value?.project?.settings.cost_report_unit.value ?? 'person_days')

const lines = computed(() => (snap.value ? resourceLines(snap.value.people, snap.value.loading, snap.value.rows) : []))
const needs = computed(() => (snap.value ? needLines(snap.value.loading, snap.value.rows) : []))
const names = computed(() => Object.fromEntries(lines.value.map((l) => [l.person.id, l.person.name])))
const status = computed(() => summary(lines.value))

const problem = ref<string | null>(null)

// --- editing one cell ------------------------------------------------------------------------------

/** The cell being edited, with what it showed and the person's fingerprint when the owner began. */
const editing = ref<{ id: string; field: PersonField; text: string; shown: string; fingerprint: string } | null>(null)

async function start(line: ResourceLine, field: PersonField): Promise<void> {
  if (!editable.value || !line.person.fingerprint) return
  const shown = fieldText(line.person, field)
  editing.value = { id: line.person.id, field, text: shown, shown, fingerprint: line.person.fingerprint }
  await nextTick()
  const input = document.querySelector<HTMLInputElement>('[data-testid="resources-editor"]')
  input?.focus()
  input?.select()
}

function isEditing(line: ResourceLine, field: PersonField): boolean {
  return editing.value?.id === line.person.id && editing.value.field === field
}

async function commit(): Promise<void> {
  const e = editing.value
  if (!e) return
  editing.value = null
  const line = lines.value.find((l) => l.person.id === e.id)
  if (!line?.person.fingerprint) return
  const text = e.text.trim()
  const now = fieldText(line.person, e.field)
  // Nothing typed: nothing to save, also when somebody else changed the value meanwhile.
  if (text === now.trim() || text === e.shown.trim()) return
  const bad = fieldProblem(e.field, text)
  if (bad) {
    problem.value = bad
    return
  }
  problem.value = null
  // Somebody changed this very value meanwhile: say what the owner started from, so that the planner answers
  // with a conflict instead of overwriting it (#389). Other changes to the person do not matter.
  const result = await edits.submit({
    op: 'set_person',
    id: e.id,
    fingerprint: now === e.shown ? line.person.fingerprint : e.fingerprint,
    field: e.field,
    value: text === '' ? null : e.field === 'description' ? e.text : text,
  })
  if (result.status === 'rejected') problem.value = result.problem.message
}

function cancel(): void {
  editing.value = null
}

// --- adding and removing ---------------------------------------------------------------------------

const adding = ref<{ name: string; role: string; hourly_rate: string; description: string } | null>(null)

async function openAdd(): Promise<void> {
  adding.value = { name: '', role: '', hourly_rate: '', description: '' }
  await nextTick()
  document.querySelector<HTMLInputElement>('[data-testid="resources-add-name"]')?.focus()
}

async function add(): Promise<void> {
  const a = adding.value
  if (!a) return
  const bad = fieldProblem('name', a.name) ?? fieldProblem('hourly_rate', a.hourly_rate)
  if (bad) {
    problem.value = bad
    return
  }
  problem.value = null
  const spec = {
    op: 'add_person' as const,
    name: a.name.trim(),
    ...(a.role.trim() ? { role: a.role.trim() } : {}),
    ...(a.hourly_rate.trim() ? { hourly_rate: a.hourly_rate.trim() } : {}),
    ...(a.description.trim() ? { description: a.description.trim() } : {}),
  }
  const result = await edits.submit(spec)
  if (result.status === 'ok') {
    adding.value = null
    if (result.created_id) selection.select(result.created_id)
  } else if (result.status === 'rejected') problem.value = result.problem.message
}

const removing = ref<string | null>(null)

async function remove(line: ResourceLine): Promise<void> {
  removing.value = null
  if (!line.person.fingerprint) return
  const result = await edits.submit({ op: 'delete_person', id: line.person.id, fingerprint: line.person.fingerprint })
  if (result.status === 'rejected') problem.value = result.problem.message
}

function tasksTitle(line: ResourceLine): string {
  return line.tasks.map((t) => `${t.id} ${t.name}`).join('\n')
}
</script>

<template>
  <section class="res" data-testid="resources-view" :data-view="viewId">
    <div v-if="!hasPlan" class="empty" data-testid="resources-empty">No plan to show.</div>
    <template v-else>
      <div v-if="editable" class="toolbar" role="toolbar" aria-label="Edit the people">
        <button type="button" class="primary" data-testid="resources-add" :disabled="adding !== null" @click="openAdd">+ Add person</button>
        <span class="hint">Click a cell to change it. A person on a task cannot be removed.</span>
      </div>
      <PlanConflicts :edits="edits" :kinds="['person']" :names="names" />
      <p v-if="problem" class="problem" role="alert" data-testid="resources-problem">
        {{ problem }} <button type="button" aria-label="Dismiss" @click="problem = null">✕</button>
      </p>
      <p v-if="!editable" class="readonly" role="note" data-testid="resources-readonly">Read-only: the people are edited in the plan files.</p>

      <div class="scroll">
        <table class="table" data-testid="resources-table">
          <thead>
            <tr>
              <th class="id">ID</th>
              <th>Name</th>
              <th>Role</th>
              <th class="num">Hourly rate</th>
              <th class="num">Per {{ reportUnitSingular(unit) }}</th>
              <th>Rate source</th>
              <th class="num">Tasks</th>
              <th class="num">Peak load</th>
              <th>Description</th>
              <th v-if="editable" class="end" aria-label="Remove" />
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="line in lines"
              :key="line.person.id"
              :class="{ selected: selection.selectedId.value === line.person.id }"
              data-testid="resources-row"
              :data-id="line.person.id"
              v-bind="changeAttrs(line.person.id)"
              @click="selection.select(line.person.id)"
            >
              <td class="id mono">{{ line.person.id }}</td>
              <td v-for="field in ['name', 'role'] as const" :key="field" :class="['cell', field]" :data-field="field" @dblclick="start(line, field)">
                <input
                  v-if="isEditing(line, field)"
                  v-model="editing!.text"
                  data-testid="resources-editor"
                  :aria-label="`${field} of ${line.person.id}`"
                  @keydown.enter.prevent="commit"
                  @keydown.escape.prevent="cancel"
                  @blur="commit"
                />
                <button v-else-if="editable" type="button" class="value" :data-testid="`resources-${field}`" @click.stop="start(line, field)">
                  {{ fieldText(line.person, field) || '—' }}
                </button>
                <span v-else :data-testid="`resources-${field}`">{{ fieldText(line.person, field) || '—' }}</span>
              </td>
              <td class="cell num" data-field="hourly_rate">
                <input
                  v-if="isEditing(line, 'hourly_rate')"
                  v-model="editing!.text"
                  class="num"
                  inputmode="decimal"
                  data-testid="resources-editor"
                  :aria-label="`hourly rate of ${line.person.id}`"
                  @keydown.enter.prevent="commit"
                  @keydown.escape.prevent="cancel"
                  @blur="commit"
                />
                <component
                  :is="editable ? 'button' : 'span'"
                  v-else
                  :type="editable ? 'button' : undefined"
                  class="value"
                  data-testid="resources-rate"
                  @click.stop="start(line, 'hourly_rate')"
                >
                  <span v-if="line.missingRate" class="gap" data-testid="resources-missing-rate" title="No rate: the cost of their work is unknown. No rate is assumed.">rate missing</span>
                  <span v-else v-bind="originAttrs(line.person.provenance)" data-testid="resources-rate-value">{{ formatMoney(line.person.hourly_rate, currency) }}</span>
                </component>
              </td>
              <td class="num muted" v-bind="line.person.rate === null ? {} : originAttrs(line.person.provenance)" data-testid="resources-rate-unit">{{ line.person.rate === null ? '—' : formatMoney(line.person.rate, currency) }}</td>
              <td class="source">
                <span v-if="line.source" :class="['tone', line.source.tone]" :title="line.source.text" v-bind="originAttrs(line.person.provenance, true)" data-testid="resources-source">{{ line.source.text }}</span>
              </td>
              <td class="num" :title="tasksTitle(line)" data-testid="resources-tasks">{{ line.tasks.length || '—' }}</td>
              <td class="num" :class="{ over: line.overloaded }" data-testid="resources-peak">{{ line.peak === null ? '—' : `${line.peak}%` }}</td>
              <td class="cell description" data-field="description">
                <input
                  v-if="isEditing(line, 'description')"
                  v-model="editing!.text"
                  data-testid="resources-editor"
                  :aria-label="`description of ${line.person.id}`"
                  @keydown.enter.prevent="commit"
                  @keydown.escape.prevent="cancel"
                  @blur="commit"
                />
                <button v-else-if="editable" type="button" class="value muted" data-testid="resources-description" @click.stop="start(line, 'description')">
                  {{ line.person.description || '—' }}
                </button>
                <span v-else class="muted">{{ line.person.description || '—' }}</span>
              </td>
              <td v-if="editable" class="end">
                <template v-if="removing === line.person.id">
                  <button type="button" class="danger" data-testid="resources-remove-confirm" @click.stop="remove(line)">Remove</button>
                  <button type="button" @click.stop="removing = null">Keep</button>
                </template>
                <button
                  v-else
                  type="button"
                  class="clear"
                  :disabled="!line.removable"
                  :title="line.removable ? `Remove ${line.person.name}` : `On ${line.tasks.length} task(s): take them off first`"
                  :aria-label="`Remove ${line.person.name}`"
                  data-testid="resources-remove"
                  @click.stop="removing = line.person.id"
                >
                  ×
                </button>
              </td>
            </tr>
            <tr v-if="adding" class="adding" data-testid="resources-add-row">
              <td class="id muted">new</td>
              <td><input v-model="adding.name" placeholder="Name (required)" aria-label="Name" data-testid="resources-add-name" @keydown.enter.prevent="add" @keydown.escape="adding = null" /></td>
              <td><input v-model="adding.role" placeholder="Role" aria-label="Role" @keydown.enter.prevent="add" @keydown.escape="adding = null" /></td>
              <td class="num">
                <input v-model="adding.hourly_rate" class="num" placeholder="Rate" aria-label="Hourly rate" inputmode="decimal" data-testid="resources-add-rate" @keydown.enter.prevent="add" @keydown.escape="adding = null" />
              </td>
              <td colspan="4" class="muted">Leave the rate empty if it is not known: it shows as a gap.</td>
              <td><input v-model="adding.description" placeholder="Description" aria-label="Description" @keydown.enter.prevent="add" @keydown.escape="adding = null" /></td>
              <td class="end">
                <button type="button" class="primary" data-testid="resources-add-save" @click="add">Add</button>
                <button type="button" @click="adding = null">Cancel</button>
              </td>
            </tr>
            <tr v-if="lines.length === 0 && !adding">
              <td :colspan="editable ? 10 : 9" class="none" data-testid="resources-none">No people yet.</td>
            </tr>
          </tbody>
        </table>

        <section class="needs" data-testid="resources-needs">
          <h2>Staffing needs <span class="muted">— roles written on tasks, not people; never counted as capacity</span></h2>
          <p v-if="needs.length === 0" class="muted">None.</p>
          <table v-else class="table">
            <thead>
              <tr>
                <th>Role</th>
                <th class="num">People</th>
                <th>Tasks</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="n in needs" :key="n.role" data-testid="resources-need">
                <td>{{ n.role }}</td>
                <td class="num">{{ n.count }}</td>
                <td class="muted">{{ n.tasks.map((t) => `${t.id} ${t.name}`).join(', ') }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <footer class="foot" data-testid="resources-status">
        <span data-testid="resources-summary">{{ status }}</span>
        <span class="sep" aria-hidden="true">|</span>
        <span>Rates per hour, in {{ currency }}; costs in {{ REPORT_UNIT_LABEL[unit] }}</span>
        <template v-if="edits.saving.value">
          <span class="sep" aria-hidden="true">|</span>
          <span role="status" data-testid="resources-saving">Saving…</span>
        </template>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.res {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--pp-bg);
  font-size: var(--pp-text-body);
  padding-right: var(--pp-details-width, 0px);
}
.empty {
  padding: 24px;
  color: var(--pp-muted);
}
.toolbar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 34px;
  padding: 0 12px;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-border);
}
.hint,
.muted {
  color: var(--pp-muted);
}
button {
  font: inherit;
}
.toolbar button,
.end button,
.adding button {
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  padding: 2px 10px;
  cursor: pointer;
}
button.primary {
  background: var(--pp-accent);
  border-color: var(--pp-accent);
  color: var(--pp-on-accent);
}
button.danger {
  background: var(--pp-danger);
  border-color: var(--pp-danger);
  color: var(--pp-on-accent);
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
.scroll {
  flex: 1;
  overflow: auto;
  min-height: 0;
}
.table {
  width: 100%;
  border-collapse: collapse;
}
th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--pp-chrome);
  font-size: var(--pp-text-label);
  font-weight: 600;
  color: var(--pp-muted);
  text-align: left;
  padding: 6px 10px;
  border-bottom: 1px solid var(--pp-border);
  white-space: nowrap;
}
td {
  height: var(--pp-row-height);
  padding: 0 10px;
  border-bottom: 1px solid var(--pp-hairline);
  white-space: nowrap;
}
tbody tr:hover {
  background: var(--pp-hover);
}
tr.selected {
  background: var(--pp-selected);
}
.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.mono,
.id {
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  width: 1%;
}
.value {
  border: 0;
  background: none;
  padding: 2px 4px;
  margin: 0 -4px;
  border-radius: var(--pp-radius-sm);
  text-align: inherit;
  cursor: text;
  color: inherit;
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.value:hover {
  box-shadow: inset 0 0 0 1px var(--pp-border);
  background: var(--pp-bg);
}
td input {
  font: inherit;
  width: 100%;
  min-width: 80px;
  padding: 2px 4px;
  border: 1px solid var(--pp-accent);
  border-radius: var(--pp-radius-sm);
}
input.num {
  text-align: right;
  width: 90px;
}
.gap {
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
  border: 1px solid var(--pp-warn-border);
  border-radius: var(--pp-radius-sm);
  padding: 0 6px;
  font-size: var(--pp-text-label);
}
.source {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--pp-text-label);
}
.tone.proposed {
  color: var(--pp-warn);
}
.tone.confirmed {
  color: var(--pp-accent);
}
.tone.none {
  color: var(--pp-muted);
}
.over {
  color: var(--pp-warn);
  font-weight: 600;
}
.description {
  max-width: 320px;
}
.end {
  width: 1%;
  text-align: right;
}
.clear {
  border: 0 !important;
  background: none !important;
  color: var(--pp-muted);
  font-size: 15px;
}
.clear:hover:not(:disabled) {
  color: var(--pp-danger);
}
.clear:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.none {
  color: var(--pp-muted);
  padding: 16px 10px;
}
.needs {
  padding: 16px 0 24px;
}
.needs h2 {
  font-family: var(--pp-font-display);
  font-size: var(--pp-text-body);
  font-weight: 600;
  margin: 0 10px 8px;
}
.needs h2 .muted {
  font-weight: 400;
}
.needs p {
  margin: 0 10px;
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
