<script setup lang="ts">
// The task details panel (S3, wireframe main-pc-details.svg). Opens on a double-click of a WBS row
// (`details.open` with the row id), or of a sprint backlog item on the sprint board (its id); ✕ or Esc closes it; hidden otherwise. A single click only selects.
// Read-only: it names the file to edit and changes nothing. It follows the snapshot, so a recalculation
// refreshes it, and it closes by itself when the row is gone.
import { computed, onBeforeUnmount, watch } from 'vue'
import { EMPTY_DETAILS, useAppContext } from '@/app/context'
import EditsScope from '@/app/EditsScope.vue'
import { useEscape } from '../shared/escape'
import type { OriginAttrs } from '@/components/provenance'
import { buildDetails, buildItemDetails, type DetailEntry } from './details'
import { requirementPanelParts } from './fieldEditor'
import { buildRequirementDetails } from './requirement'

/** The value's data-origin, as every view marks it (components/provenance): italic when proposed.
 *  The origin line under it already says it in words, so no tooltip. */
function valueOrigin(e: DetailEntry): OriginAttrs {
  const tone = e.source?.tone
  return tone && tone !== 'none' ? { 'data-origin': tone } : {}
}

const { snapshot, edits: mainEdits, sowEdits, stdEdits, detailsId, detailsEmpty } = useAppContext()

// The id shown is kept in the app context (details.open / details.close set it), so the views can tell
// whether the panel is open.
const rowId = detailsId
const open = computed(() => rowId.value !== null)

function close(): void {
  rowId.value = null
}
useEscape(open, close)

const model = computed(() => {
  const snap = snapshot.snapshot.value
  const id = rowId.value
  if (!snap || id === null || id === EMPTY_DETAILS) return null
  return buildDetails(snap, id, (rid) => snapshot.rowsById.value.get(rid)) ?? buildItemDetails(snap, id)
})

// A statement-of-work item (#359) or a requirement of a standard (#363) is shown and edited through
// the edit client of its outline, which reads that outline (sow_register, std_register) as the
// register; the panel's editing parts get it through EditsScope.
const edits = computed(() => {
  const id = rowId.value
  const kind = snapshot.snapshot.value?.requirements.records.find((r) => r.id === id)?.kind
  return kind === 'sow' ? sowEdits : kind === 'standard' ? stdEdits : mainEdits
})

// A requirement or assumption (the register's panel), shown with the edits not yet reflected.
const reqModel = computed(() => {
  const snap = snapshot.snapshot.value
  const id = rowId.value
  if (!snap || id === null || id === EMPTY_DETAILS || model.value) return null
  const shown = edits.value.view.value
  return buildRequirementDetails(shown?.requirements ?? snap.requirements, shown?.register ?? snap.register, id)
})
const parts = requirementPanelParts

// The panel of a requirement view open with nothing to show (#365): no row, several rows, or a title
// or note selected. It shows the headings and labels of a requirement's panel, with no values; the
// tags are the columns of the view's outline.
const EMPTY_LABELS = ['ID', 'Level', 'Requirement type', 'Statement', 'Source', 'Status', 'Rationale']
const empty = computed(() => {
  const e = detailsEmpty.value
  if (!e || rowId.value !== EMPTY_DETAILS) return null
  const client = e.outline === 'sow' ? sowEdits : e.outline === 'standards' ? stdEdits : mainEdits
  const columns = client.view.value?.register.columns ?? []
  return { several: e.several, labels: EMPTY_LABELS, tags: columns.map((c) => ({ id: c.id, name: c.name })) }
})

// The row vanished from a newer snapshot (or the folder changed): nothing to show any more.
watch([model, reqModel], ([m, r]) => {
  if (m === null && r === null && rowId.value !== null && rowId.value !== EMPTY_DETAILS) close()
})

// The register makes room for the panel instead of lying under it.
watch(
  open,
  (isOpen) => {
    if (isOpen) document.documentElement.style.setProperty('--pp-details-width', '400px')
    else document.documentElement.style.removeProperty('--pp-details-width')
  },
  { immediate: true },
)
onBeforeUnmount(() => document.documentElement.style.removeProperty('--pp-details-width'))

defineExpose({ rowId })
</script>

<template>
  <aside v-if="model" class="panel" role="complementary" :aria-label="`Details of ${model.wbs} ${model.name}`" data-testid="details-panel" :data-row="model.id">
    <header class="head">
      <h2 data-testid="details-title">
        <span class="wbs">{{ model.wbs }}</span> {{ model.name }}
      </h2>
      <button type="button" class="x" aria-label="Close details" data-testid="details-close" @click="close">✕</button>
    </header>
    <div class="scroll">
      <p class="ids" data-testid="details-ids">
        ID {{ model.id }} · <span class="file" data-testid="details-file">{{ model.file }}</span>
      </p>

      <div
        v-for="(b, i) in model.banners"
        :key="`${b.code}-${i}`"
        class="banner"
        :class="b.severity"
        role="note"
        data-testid="details-banner"
        :data-code="b.code"
      >
        <span class="icon" aria-hidden="true">{{ b.severity === 'info' ? 'ⓘ' : '⚠' }}</span>
        <span>{{ b.text }}</span>
      </div>

      <p v-if="model.objective" class="text" data-testid="details-objective">{{ model.objective }}</p>
      <p v-if="model.description" class="text" data-testid="details-description">{{ model.description }}</p>

      <template v-if="model.inputs.length">
        <h3>Inputs</h3>
        <dl data-testid="details-inputs">
          <template v-for="line in model.inputs" :key="line.id">
            <dt>{{ line.label }}</dt>
            <dd :data-testid="`details-input-${line.id}`">
              <div v-for="(e, i) in line.entries" :key="i" class="entry">
                <span class="v" v-bind="valueOrigin(e)">{{ e.text }}</span>
                <span v-if="e.source" class="source" :class="e.source.tone" data-testid="details-source">{{ e.source.text }}</span>
              </div>
            </dd>
          </template>
        </dl>
      </template>

      <h3>Results</h3>
      <dl data-testid="details-results">
        <template v-for="line in model.results" :key="line.id">
          <dt>{{ line.label }}</dt>
          <dd :data-testid="`details-result-${line.id}`">
            <div v-for="(e, i) in line.entries" :key="i" class="entry">
              <span class="v">{{ e.text }}</span>
              <span v-if="line.note" class="note">({{ line.note }})</span>
            </div>
          </dd>
        </template>
      </dl>

      <table v-if="model.people.length" class="people" data-testid="details-people">
        <caption>Work and cost per person</caption>
        <thead>
          <tr><th>Person</th><th class="num">{{ model.workHeader }}</th><th class="num">{{ model.rateHeader }}</th><th class="num">Cost</th></tr>
        </thead>
        <tbody>
          <tr v-for="p in model.people" :key="p.personId" data-testid="details-person">
            <td>{{ p.name }}<span v-if="p.percent" class="pct">{{ " " + p.percent }}</span></td>
            <td class="num">{{ p.work }}</td>
            <td class="num">{{ p.rate }}</td>
            <td class="num" data-testid="details-person-cost">{{ p.cost }}</td>
          </tr>
        </tbody>
        <tfoot>
          <tr>
            <th colspan="3">Task cost</th>
            <td class="num" data-testid="details-total">{{ model.total }}</td>
          </tr>
        </tfoot>
      </table>

      <template v-if="model.deliverables.length || model.structures.length">
        <h3>Links</h3>
        <dl data-testid="details-links">
          <template v-if="model.deliverables.length">
            <dt>Deliverables</dt>
            <dd data-testid="details-deliverables">
              <div v-for="d in model.deliverables" :key="d.id" class="entry" data-testid="details-deliverable">
                <span class="v key">{{ d.key }}</span> <span v-if="d.text" class="text-sm">{{ d.text }}</span>
              </div>
            </dd>
          </template>
          <template v-if="model.structures.length">
            <dt>Structures</dt>
            <dd data-testid="details-structures">
              <div v-for="s in model.structures" :key="s.structure" class="entry">
                <span class="v">{{ s.structure }}: {{ s.tag }}</span>
              </div>
            </dd>
          </template>
        </dl>
      </template>

      <p class="edit" data-testid="details-edit-note">Read-only. To change anything, edit <span class="file">{{ model.file }}</span>.</p>
    </div>
  </aside>

  <EditsScope v-else-if="reqModel" :edits="edits">
  <aside
    class="panel"
    role="complementary"
    :aria-label="`Details of ${reqModel.id}`"
    data-testid="details-panel"
    data-kind="requirement"
    :data-row="reqModel.id"
  >
    <header class="head">
      <h2 data-testid="details-title">
        <span class="wbs">{{ reqModel.id }}</span>
        <span v-if="reqModel.kind === 'assumption'" class="kind" data-testid="details-assumption"> · Assumption</span>
      </h2>
      <button type="button" class="x" aria-label="Close details" data-testid="details-close" @click="close">✕</button>
    </header>
    <div class="scroll">
      <dl data-testid="details-fields" class="fields">
        <template v-for="line in reqModel.lines" :key="line.id">
          <dt>{{ line.label }}</dt>
          <dd :data-testid="`details-field-${line.id}`" :class="{ block: line.multiline }">
            <component
              :is="parts.fieldEditor"
              v-if="parts.fieldEditor && line.field !== null"
              :id="reqModel.id"
              :field="line.field"
              :label="line.label"
              :value="line.value"
              :fingerprint="reqModel.fingerprint"
              :multiline="!!line.multiline"
            />
            <template v-else>
              <div v-for="(e, i) in line.entries" :key="i" class="entry">
                <span class="v" v-bind="valueOrigin(e)">{{ e.text }}</span>
                <span v-if="line.locked" class="lock" role="img" aria-label="locked" data-testid="details-locked">🔒</span>
                <span v-if="e.source" class="source" :class="e.source.tone" data-testid="details-source">{{ e.source.text }}</span>
              </div>
            </template>
          </dd>
        </template>
      </dl>

      <template v-if="reqModel.tags.length">
        <h3>Tags</h3>
        <dl data-testid="details-tags">
          <template v-for="t in reqModel.tags" :key="t.column">
            <dt>{{ t.name }}</dt>
            <dd :data-testid="`details-tag-${t.column}`">
              <component :is="parts.tagEditor" v-if="parts.tagEditor" :id="reqModel.id" :column="t.column" :label="t.name" :value="t.value" />
              <template v-else>{{ t.value || '—' }}</template>
            </dd>
          </template>
        </dl>
      </template>

      <component
        :is="parts.footer"
        v-if="parts.footer"
        :id="reqModel.id"
        :fingerprint="reqModel.fingerprint"
        :kind="reqModel.kind"
        :statement="reqModel.statement"
      />
      <p v-else class="edit" data-testid="details-edit-note">
        Read-only. To change anything, edit <span class="file">{{ reqModel.file }}</span> (line {{ reqModel.line }}).
      </p>
    </div>
  </aside>
  </EditsScope>

  <aside
    v-else-if="empty"
    class="panel"
    role="complementary"
    aria-label="Details: nothing to show"
    data-testid="details-panel"
    data-kind="empty"
    :data-several="empty.several"
  >
    <header class="head">
      <h2 class="none" data-testid="details-title">{{ empty.several ? 'Several rows selected' : 'No requirement selected' }}</h2>
      <button type="button" class="x" aria-label="Close details" data-testid="details-close" @click="close">✕</button>
    </header>
    <div class="scroll">
      <p class="hint" data-testid="details-empty-hint">Select one requirement to see its details here.</p>
      <dl data-testid="details-fields" class="fields">
        <template v-for="label in empty.labels" :key="label">
          <dt>{{ label }}</dt>
          <dd class="blank" />
        </template>
      </dl>
      <template v-if="empty.tags.length">
        <h3>Tags</h3>
        <dl data-testid="details-tags">
          <template v-for="t in empty.tags" :key="t.id">
            <dt>{{ t.name }}</dt>
            <dd class="blank" />
          </template>
        </dl>
      </template>
    </div>
  </aside>
</template>

<style scoped>
.panel {
  position: fixed;
  z-index: 40;
  top: calc(var(--pp-header-height) + var(--pp-menubar-height));
  bottom: var(--pp-statusbar-height);
  right: 0;
  width: 400px;
  max-width: 100vw;
  display: flex;
  flex-direction: column;
  background: var(--pp-bg);
  border-left: 1px solid var(--pp-hairline);
  box-shadow: -4px 0 12px rgb(23 32 28 / 6%);
}
.head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  flex: none;
  padding: 18px 12px 6px 20px;
  background: var(--pp-bg);
}
h2 {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-family: var(--pp-font-display);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 24px;
  overflow-wrap: anywhere;
}
/* The empty panel (#365): its title says why there is nothing to show. */
h2.none {
  color: var(--pp-muted);
  font-size: 17px;
}
.hint {
  margin: 0 0 12px;
  color: var(--pp-muted);
  font-size: 13px;
}
dd.blank {
  min-height: 20px;
}
.wbs {
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  font-weight: 400;
  letter-spacing: 0;
  color: var(--pp-muted);
}
.x {
  flex: none;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--pp-radius-sm);
  background: none;
  color: var(--pp-muted);
  font-size: 14px;
  cursor: pointer;
}
.x:hover {
  background: var(--pp-hover);
  color: var(--pp-text);
}
.scroll {
  flex: 1;
  min-height: 0;
  padding: 4px 20px 20px;
  overflow: auto;
}
.ids {
  margin: 0 0 14px;
  font-family: var(--pp-font-mono);
  font-size: 11px;
  color: var(--pp-muted);
}
.file {
  font-family: var(--pp-font-mono);
  font-size: 12px;
}
/* A gap or an overload of this item: the attention colour. */
.banner {
  display: flex;
  gap: 10px;
  margin-bottom: 8px;
  padding: 10px 12px;
  border-radius: var(--pp-radius-md);
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
  line-height: 18px;
}
.banner.info {
  background: var(--pp-shade);
  color: var(--pp-muted);
}
.text {
  margin: 8px 0;
}
h3 {
  margin: 18px 0 8px;
  padding-top: 14px;
  border-top: 1px solid var(--pp-hairline);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--pp-muted);
}
dl {
  display: grid;
  grid-template-columns: 110px 1fr;
  row-gap: 8px;
  margin: 0;
}
dt {
  color: var(--pp-muted);
}
dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
.entry + .entry {
  margin-top: 6px;
}
.source,
.note {
  display: block;
  font-size: 11.5px;
  font-style: italic;
  color: var(--pp-muted);
}
.source.proposed {
  color: var(--pp-warn);
}
.source.proposed::before {
  content: '◦ ';
}
.source.owner::before {
  content: '● ';
}
.source.source::before {
  content: '▪ ';
}
.source.confirmed {
  color: var(--pp-accent);
}
.source.confirmed::before {
  content: '✓ ';
}
.note {
  font-style: normal;
}
.kind {
  font-weight: 400;
  color: var(--pp-muted);
}
.lock {
  margin-left: 6px;
  font-size: 11px;
}
.fields dd.block .v {
  white-space: pre-wrap;
}
.key {
  font-family: var(--pp-font-mono);
  font-size: 12px;
}
.text-sm {
  font-size: 12px;
  color: var(--pp-muted);
}
.people {
  width: 100%;
  margin-top: 10px;
  border-collapse: collapse;
  font-size: 12px;
}
.people caption {
  margin-bottom: 4px;
  text-align: left;
  color: var(--pp-muted);
}
.people th,
.people td {
  padding: 3px 4px;
  text-align: left;
  border-bottom: 1px solid var(--pp-hairline);
}
.people thead th {
  font-weight: 600;
  color: var(--pp-muted);
}
.people .num {
  text-align: right;
}
.people tfoot th,
.people tfoot td {
  font-weight: 600;
  border-top: 1px solid var(--pp-border);
  border-bottom: none;
}
.pct {
  color: var(--pp-muted);
}
.edit {
  margin: 18px 0 0;
  font-size: 12px;
  font-style: italic;
  color: var(--pp-muted);
}
</style>
