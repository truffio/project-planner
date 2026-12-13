<script setup lang="ts">
// The requirements register (S8, D45): requirements, assumptions, titles and notes in the order the owner
// arranged them, with the owner's tag columns. This file draws it and handles the selection and the
// collapsing; everything that edits plugs in through slots (see README.md): the toolbar, the drag
// handle, the statement and tag cells, the column headers. Nothing here writes. With the old
// requirements/L*.md layout the register is shown read-only with a notice that `planner migrate`
// converts the plan.
import { computed, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import { originAttrs } from '@/components/provenance/origin'
import type { Register, Requirements } from '@/contract/snapshot'
import { REGISTER_VIEW, type RegisterView } from './context'
import { buildLines, collapsibleKeys, countLines, summaryText, type RegisterLine } from './model'
import { createRegisterSelection } from './selection'

defineProps<{ viewId?: ViewId }>()

const app = useAppContext()
const { snapshot, commands, edits } = app

const emptyRegister: Register = { columns: [], rows: [], counts: { requirements: 0, assumptions: 0, titles: 0, notes: 0 } }
const emptyRequirements: Requirements = { layout: 'none', files: [], records: [] }

// What is shown: the snapshot's data with the edits not yet reflected on top of it.
const register = computed(() => edits.view.value?.register ?? emptyRegister)
const requirements = computed(() => edits.view.value?.requirements ?? emptyRequirements)
const columns = computed(() => register.value.columns)
const layout = computed(() => requirements.value.layout)
const legacy = computed(() => layout.value === 'legacy')

const hasToken = edits.canEdit()
const editable = computed(() => hasToken && !legacy.value)

const collapsed = ref<ReadonlySet<string>>(new Set())
const lines = computed(() => buildLines(register.value, requirements.value, collapsed.value))
const counts = computed(() => countLines(lines.value))
const summary = computed(() => summaryText(counts.value))
const visible = computed(() => lines.value.visible)

function toggleCollapse(key: string): void {
  const next = new Set(collapsed.value)
  if (!next.delete(key)) next.add(key)
  collapsed.value = next
}

const selection = createRegisterSelection()

const view: RegisterView = {
  selection,
  edits,
  register,
  requirements,
  columns,
  lines,
  layout,
  editable,
  toggleCollapse,
  isCollapsed: (key) => collapsed.value.has(key),
}
provide(REGISTER_VIEW, view)

// --- selection and the details panel -------------------------------------------------------------

/** The panel follows the selection: one requirement or assumption selected shows it, else it closes. */
function syncDetails(): void {
  const key = selection.single.value
  const line = key === null ? undefined : lines.value.byKey.get(key)
  if (line?.record) commands.run('details.open', { id: line.record.id })
  else commands.run('details.close')
}

function onRowClick(line: RegisterLine, event: MouseEvent): void {
  if (event.shiftKey) selection.extend(line.key, visible.value)
  else if (event.ctrlKey || event.metaKey) selection.toggle(line.key)
  else selection.select(line.key)
  syncDetails()
}

watch(lines, (l) => selection.reconcile((key) => l.byKey.has(key)))

// Something revealed it elsewhere (the "n proposed" list, S10): a requirement or assumption chosen in the
// app's shared selection is selected here too, on mount and on each request (not on every snapshot, so
// the owner's own selection here is not taken back). The caller opens the details; nothing is sent back.
function followShared(id: string | null): void {
  const line = id === null ? undefined : lines.value.byKey.get(id)
  if (!line?.record) return
  selection.select(line.key)
  void scrollTo(line.key)
}
watch(app.selection.revealRequest, (request) => request && followShared(request.id))
followShared(app.selection.selectedId.value)

// --- keyboard ----------------------------------------------------------------------------------------

function moveTo(index: number, extend: boolean): void {
  const target = visible.value[Math.max(0, Math.min(visible.value.length - 1, index))]
  if (!target) return
  if (extend) selection.extend(target.key, visible.value)
  else selection.select(target.key)
  syncDetails()
  void scrollTo(target.key)
}

async function scrollTo(key: string): Promise<void> {
  await Promise.resolve()
  gridEl.value?.querySelector<HTMLElement>(`[data-key="${CSS.escape(key)}"]`)?.scrollIntoView?.({ block: 'nearest' })
}

function onKey(event: KeyboardEvent): void {
  if (event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable="true"]')) return
  const list = visible.value
  if (list.length === 0) return
  const at = list.findIndex((l) => l.key === selection.focused.value)
  const current = at >= 0 ? list[at] : undefined
  switch (event.key) {
    case 'ArrowDown':
      moveTo(at < 0 ? 0 : at + 1, event.shiftKey)
      break
    case 'ArrowUp':
      moveTo(at < 0 ? 0 : at - 1, event.shiftKey)
      break
    case 'Home':
      moveTo(0, event.shiftKey)
      break
    case 'End':
      moveTo(list.length - 1, event.shiftKey)
      break
    case 'ArrowRight':
      if (current?.collapsible && current.collapsed) toggleCollapse(current.collapseKey!)
      break
    case 'ArrowLeft':
      if (current?.collapsible && !current.collapsed) toggleCollapse(current.collapseKey!)
      break
    default:
      return
  }
  event.preventDefault()
}

const gridEl = ref<HTMLElement | null>(null)
const stops: Array<() => void> = []
onMounted(() => {
  stops.push(
    commands.on('tree.expandAll', () => (collapsed.value = new Set())),
    commands.on('tree.collapseAll', () => (collapsed.value = new Set(collapsibleKeys(lines.value)))),
  )
})
onBeforeUnmount(() => {
  stops.forEach((stop) => stop())
  commands.run('details.close')
})

// --- layout ------------------------------------------------------------------------------------------

const HANDLE = 28
const ID_COL = 104
const TEXT_MIN = 280
const TAG_COL = 150
const END_COL = 36
const template = computed(() => `${HANDLE}px ${ID_COL}px minmax(${TEXT_MIN}px, 1fr)${columns.value.map(() => ` ${TAG_COL}px`).join('')}${editable.value ? ` ${END_COL}px` : ''}`)
const minWidth = computed(() => HANDLE + ID_COL + TEXT_MIN + columns.value.length * TAG_COL + (editable.value ? END_COL : 0))

function textPad(line: RegisterLine): string {
  return `${line.indent * 24}px`
}

// --- conflicts (409) -----------------------------------------------------------------------------------

async function copy(text: string): Promise<void> {
  try {
    await navigator.clipboard?.writeText(text)
  } catch {
    // no clipboard permission: the text stays selectable on screen
  }
}
function conflictLabel(item: { kind: string; id?: string | undefined; index?: number | undefined }): string {
  if (item.id) return item.id
  return item.index !== undefined ? `row ${item.index + 1}` : item.kind
}
</script>

<template>
  <section class="reg" data-testid="requirements-view" :data-view="viewId" :data-layout="layout">
    <div v-if="!snapshot.hasPlan.value" class="empty" data-testid="register-empty">No plan to show.</div>
    <template v-else>
      <p v-if="legacy" class="legacy" role="note" data-testid="register-legacy-notice">
        These requirements are still in the old <code>requirements/L*.md</code> files, so the register is read-only. Run
        <code>planner migrate</code> to convert the plan.
      </p>

      <div v-if="editable && $slots.toolbar" class="toolbar" role="toolbar" aria-label="Edit the register" data-testid="register-toolbar">
        <slot name="toolbar" :view="view" />
      </div>

      <div v-for="c in edits.conflicts.value" :key="c.id" class="conflict" role="alert" data-testid="register-conflict">
        <span class="msg">
          <strong>{{ conflictLabel(c.item) }}</strong> was changed by someone else while you were editing it.
          <template v-if="c.yours !== null">
            Your text was not saved: <q class="yours" data-testid="register-conflict-yours">{{ c.yours }}</q>
          </template>
        </span>
        <button v-if="c.yours !== null" type="button" data-testid="register-conflict-copy" @click="copy(c.yours)">Copy</button>
        <button type="button" aria-label="Dismiss" data-testid="register-conflict-dismiss" @click="edits.dismissConflict(c.id)">✕</button>
      </div>

      <div class="scroll">
        <div
          ref="gridEl"
          class="grid"
          role="treegrid"
          aria-label="Requirements register"
          aria-multiselectable="true"
          tabindex="0"
          data-testid="register-grid"
          :style="{ minWidth: minWidth + 'px' }"
          @keydown="onKey"
        >
          <div class="row head" role="row" :style="{ gridTemplateColumns: template }" data-testid="register-header">
            <span class="cell" role="columnheader" aria-label="Move" />
            <span class="cell" role="columnheader">ID</span>
            <span class="cell" role="columnheader">Text</span>
            <span v-for="col in columns" :key="col.id" class="cell" role="columnheader" :data-column="col.id" data-testid="register-column">
              <slot v-if="editable && $slots['column-header']" name="column-header" :column="col" :view="view" />
              <template v-else>{{ col.name }}</template>
            </span>
            <span v-if="editable" class="cell end" role="columnheader" aria-label="Add column">
              <slot name="header-end" :view="view" />
            </span>
          </div>

          <div
            v-for="line in visible"
            :key="line.key"
            class="row"
            :class="[`kind-${line.kind}`, { selected: selection.has(line.key) }]"
            role="row"
            :aria-level="line.indent + 1"
            :aria-expanded="line.collapsible ? !line.collapsed : undefined"
            :aria-selected="selection.has(line.key)"
            :style="{ gridTemplateColumns: template }"
            data-testid="register-row"
            :data-key="line.key"
            :data-kind="line.kind"
            :data-id="line.record?.id"
            :data-index="line.row.index ?? undefined"
            :data-indent="line.indent"
            @click="onRowClick(line, $event)"
          >
            <span class="cell handle" role="gridcell">
              <slot v-if="editable" name="handle" :line="line" :view="view" />
            </span>

            <span class="cell id" role="gridcell" data-testid="register-id">{{ line.record?.id ?? '' }}</span>

            <span class="cell text" role="gridcell" :style="{ paddingLeft: textPad(line) }" data-testid="register-text">
              <button
                v-if="line.collapsible"
                type="button"
                class="twisty"
                tabindex="-1"
                :aria-label="line.collapsed ? `Expand ${line.row.text}` : `Collapse ${line.row.text}`"
                data-testid="register-toggle"
                @click.stop="toggleCollapse(line.collapseKey!)"
              >
                {{ line.collapsed ? '▸' : '▾' }}
              </button>
              <span v-else class="twisty spacer" />

              <template v-if="line.kind === 'title'">
                <slot v-if="editable && $slots['row-text']" name="row-text" :line="line" :view="view" />
                <strong v-else class="title-text" data-testid="register-title">{{ line.row.text }}</strong>
                <span v-if="line.collapsed" class="hidden-count" data-testid="register-hidden-count">({{ line.contained }})</span>
              </template>
              <template v-else-if="line.kind === 'note'">
                <slot v-if="editable && $slots['row-text']" name="row-text" :line="line" :view="view" />
                <span v-else class="note-text" data-testid="register-note"><span class="pencil" aria-hidden="true">✎</span> {{ line.row.text }}</span>
              </template>
              <template v-else>
                <span
                  v-if="line.kind === 'assumption'"
                  class="marker"
                  title="Assumption"
                  data-testid="register-assumption-marker"
                ><span class="sr-only">Assumption: </span>A</span>
                <slot v-if="editable && $slots.statement" name="statement" :line="line" :view="view" />
                <span v-else class="statement" v-bind="originAttrs(line.record?.provenance)" data-testid="register-statement">{{ line.record?.statement ?? '' }}</span>
              </template>
            </span>

            <span v-for="col in columns" :key="col.id" class="cell tag" role="gridcell" :data-column="col.id" data-testid="register-tag">
              <slot v-if="editable && $slots.tag" name="tag" :line="line" :column="col" :value="line.row.tags[col.id] ?? ''" :view="view" />
              <template v-else>{{ line.row.tags[col.id] ?? '' }}</template>
            </span>
            <span v-if="editable" class="cell end" role="gridcell" />
          </div>

          <p v-if="visible.length === 0" class="empty" data-testid="register-empty">
            {{ layout === 'none' ? 'No requirements yet.' : 'The register is empty.' }}
          </p>
        </div>
      </div>

      <footer class="foot" data-testid="register-status">
        <span data-testid="register-counts">{{ summary }}</span>
        <template v-if="edits.saving.value">
          <span class="sep" aria-hidden="true">|</span>
          <span data-testid="register-saving" role="status">Saving…</span>
        </template>
        <slot v-if="editable" name="status" :view="view" />
      </footer>
    </template>
  </section>
</template>

<style scoped>
.reg {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--pp-bg);
  padding-right: var(--pp-details-width, 0px);
}
.legacy {
  flex: none;
  margin: 0;
  padding: 8px 16px;
  border-bottom: 1px solid var(--pp-border);
  background: var(--pp-hover);
}
.toolbar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  padding: 0 12px;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-border);
}
.conflict {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 16px;
  border-bottom: 1px solid var(--pp-border);
  background: var(--pp-hover);
}
.conflict .msg {
  flex: 1;
}
.scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.grid {
  outline-offset: -2px;
}
.row {
  display: grid;
  align-items: center;
  min-height: 30px;
  border-bottom: 1px solid var(--pp-hairline);
  cursor: default;
}
.row:not(.head):hover {
  background: var(--pp-hover);
}
.row.selected {
  background: var(--pp-accent-tint);
  box-shadow: inset 3px 0 0 var(--pp-accent);
}
.row.head {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--pp-bg);
  border-bottom: 1px solid var(--pp-hairline);
  color: var(--pp-muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.cell {
  min-width: 0;
  padding: 0 8px;
}
.cell.handle {
  padding: 0 4px;
  color: var(--pp-muted);
}
/* A column being renamed or a header menu: typed text keeps its case. */
.row.head :deep(input),
.row.head :deep([role='menu']),
.row.head :deep([role='dialog']) {
  text-transform: none;
  letter-spacing: normal;
  font-weight: 400;
}
.cell.id {
  font-family: var(--pp-font-mono);
  font-size: 12px;
  color: var(--pp-muted);
  white-space: nowrap;
}
.row.selected .cell.id {
  color: var(--pp-accent);
}
.cell.text {
  display: flex;
  align-items: baseline;
  gap: 4px;
  padding-top: 5px;
  padding-bottom: 5px;
  padding-right: 12px;
}
.cell.tag {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.twisty {
  flex: none;
  width: 16px;
  padding: 0;
  border: 0;
  background: none;
  font-size: 12px;
  line-height: 1;
  color: var(--pp-muted);
  cursor: pointer;
}
.twisty.spacer {
  cursor: default;
}
.title-text {
  font-size: 14px;
}
.hidden-count {
  color: var(--pp-muted);
}
.note-text {
  font-style: italic;
  color: var(--pp-muted);
}
.statement {
  min-width: 0;
}
.marker {
  flex: none;
  padding: 0 5px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  font-size: 10px;
  font-weight: 700;
  line-height: 14px;
  color: var(--pp-muted);
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
.empty {
  padding: 24px;
  color: var(--pp-muted);
}
.foot {
  flex: none;
  display: flex;
  gap: 12px;
  padding: 4px 16px;
  border-top: 1px solid var(--pp-border);
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
