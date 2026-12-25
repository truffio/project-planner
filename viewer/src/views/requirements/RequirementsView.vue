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
import { useChangeAttrs } from '@/components/shell/changeMarks'
import ConflictBanner from '@/components/shell/ConflictBanner.vue'
import type { RegisterOutline } from '@/contract/edit'
import type { Register, Requirements } from '@/contract/snapshot'
import { useColumnWidths, type WidthKey } from './columnWidths'
import { REGISTER_VIEW, type RegisterView } from './context'
import { buildLines, collapsibleKeys, countLines, summaryText, type RegisterLine } from './model'
import { createRegisterSelection } from './selection'
import { showSelected } from './details'
import RowMenu from './RowMenu.vue'
import { currentKind, kindsFor, submitChangeKind } from './kinds'
import type { TargetRowKind } from '@/contract/edit'

const props = defineProps<{ viewId?: ViewId }>()

const app = useAppContext()
const { snapshot, commands, edits } = app
const changeAttrs = useChangeAttrs()
/** The tooltip of a column's resize handle (#371). */
const RESIZE_HINT = 'Drag to resize the column · double-click for its default width'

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
const outline: RegisterOutline = props.viewId === 'sow' || props.viewId === 'standards' ? props.viewId : 'requirements'
const summary = computed(() => summaryText(counts.value, outline))
const emptyText = computed(() => {
  if (outline === 'sow') return 'No statement-of-work items yet.'
  if (outline === 'standards') return 'No industry standards yet. Import one with View › Industry standards › Import standard…'
  return layout.value === 'none' ? 'No requirements yet.' : 'The register is empty.'
})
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
  outline,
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

/** Show the selection in the panel, opening it (#365): one requirement selected shows it; no row,
 *  several rows, or a title or note shows it empty. */
function showDetails(): void {
  const key = selection.single.value
  showSelected(app, outline, key === null ? undefined : lines.value.byKey.get(key), selection.count.value)
}

/** While the panel is open it follows the selection (#358). While it is closed a click only selects;
 *  the row menu's "Show more info" or the toolbar button opens it (#365). */
function syncDetails(): void {
  if (app.detailsId.value !== null) showDetails()
}

const detailsOpen = computed(() => app.detailsId.value !== null)

/** The toolbar button (#365): opens the panel on the selection, or closes it when open. */
function toggleDetails(): void {
  if (detailsOpen.value) commands.run('details.close')
  else showDetails()
}

// --- the row menu (right-click, #365) ---------------------------------------------------------------

const rowMenu = ref<{ key: string; x: number; y: number } | null>(null)
const rowMenuLine = computed(() => (rowMenu.value ? lines.value.byKey.get(rowMenu.value.key) : undefined))

/** A right-click selects the row (unless it is one of several selected) and opens its menu. */
function onRowContextMenu(line: RegisterLine, event: MouseEvent): void {
  if (event.target instanceof HTMLElement && event.target.closest('input, textarea, select')) return
  event.preventDefault()
  if (!selection.has(line.key)) {
    selection.select(line.key)
    syncDetails()
  }
  rowMenu.value = { key: line.key, x: event.clientX, y: event.clientY }
}

/** The menu key (or Shift+F10) on the grid: the menu of the focused row, under it. */
function openRowMenuByKey(line: RegisterLine): void {
  const el = gridEl.value?.querySelector<HTMLElement>(`[data-key="${CSS.escape(line.key)}"]`)
  const box = el?.getBoundingClientRect()
  if (!selection.has(line.key)) {
    selection.select(line.key)
    syncDetails()
  }
  rowMenu.value = { key: line.key, x: (box?.left ?? 0) + 120, y: (box?.bottom ?? 0) }
}

function closeRowMenu(): void {
  rowMenu.value = null
  gridEl.value?.focus()
}

/** "Change to" (#344): with the edit token, for the one row right-clicked. */
const menuKinds = computed(() => (editable.value ? kindsFor(outline) : []))
const menuCurrent = computed(() => {
  const line = rowMenuLine.value
  if (!line || selection.count.value > 1) return null
  return currentKind(line)
})
const menuChangeHint = computed(() => (selection.count.value > 1 ? 'Select one row to change its kind' : ''))

/** The row right-clicked becomes `kind` in place; the selection follows it. */
function changeKind(kind: TargetRowKind): void {
  const line = rowMenuLine.value
  rowMenu.value = null
  gridEl.value?.focus()
  if (line) void submitChangeKind(edits, line, kind)
}

/** "Show more info": the details panel on the row right-clicked. */
function showMoreInfo(): void {
  const line = rowMenuLine.value
  rowMenu.value = null
  if (line && !selection.has(line.key)) selection.select(line.key)
  showDetails()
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
    case 'ContextMenu':
      if (current) openRowMenuByKey(current)
      break
    case 'F10':
      if (!event.shiftKey || !current) return
      openRowMenuByKey(current)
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

// Resizable columns (#356): drag a header's right edge; the widths are kept in the preferences.
const widths = useColumnWidths(app.prefs, outline, columns, editable)
const template = widths.template
const minWidth = widths.minWidth
const columnLabel = (key: WidthKey): string => (key === 'id' ? 'ID' : key === 'text' ? 'Text' : (columns.value.find((c) => c.id === key)?.name ?? key))

function textPad(line: RegisterLine): string {
  return `${line.indent * 24}px`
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

      <div class="toolbar" role="toolbar" aria-label="Edit the register" data-testid="register-toolbar">
        <slot v-if="editable && $slots.toolbar" name="toolbar" :view="view" />
        <span v-else class="spacer" />
        <button
          type="button"
          class="details-btn"
          :class="{ on: detailsOpen }"
          :aria-pressed="detailsOpen"
          title="Show more info about the selected row (the details panel)"
          data-testid="register-details-button"
          @mousedown.prevent
          @click="toggleDetails"
        >
          <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
            <rect x="1.5" y="2.5" width="13" height="11" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.3" />
            <path d="M10 2.5v11" stroke="currentColor" stroke-width="1.3" />
          </svg>
          Details
        </button>
      </div>

      <ConflictBanner :edits="edits" prefix="register" />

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
            <span v-for="key in ['id', 'text']" :key="key" class="cell sized" role="columnheader">
              {{ key === 'id' ? 'ID' : 'Text' }}
              <span
                class="resizer"
                :class="{ dragging: widths.dragging.value === key }"
                role="separator"
                aria-orientation="vertical"
                tabindex="0"
                :title="RESIZE_HINT"
                :aria-label="`Resize the ${columnLabel(key)} column`"
                :aria-valuenow="widths.width(key)"
                data-testid="column-resizer"
                :data-column="key"
                @pointerdown="widths.startDrag(key, $event)"
                @keydown="widths.onKey(key, $event)"
                @dblclick.stop="widths.reset(key)"
                @click.stop
              />
            </span>
            <span v-for="col in columns" :key="col.id" class="cell sized" role="columnheader" :data-column="col.id" data-testid="register-column">
              <slot v-if="editable && $slots['column-header']" name="column-header" :column="col" :view="view" />
              <template v-else>{{ col.name }}</template>
              <span
                class="resizer"
                :class="{ dragging: widths.dragging.value === col.id }"
                role="separator"
                aria-orientation="vertical"
                tabindex="0"
                :title="RESIZE_HINT"
                :aria-label="`Resize the ${col.name} column`"
                :aria-valuenow="widths.width(col.id)"
                data-testid="column-resizer"
                :data-column="col.id"
                @pointerdown="widths.startDrag(col.id, $event)"
                @keydown="widths.onKey(col.id, $event)"
                @dblclick.stop="widths.reset(col.id)"
                @click.stop
              />
            </span>
            <span v-if="editable" class="cell end" role="columnheader" aria-label="Add column">
              <slot name="header-end" :view="view" />
            </span>
          </div>

          <div
            v-for="line in visible"
            :key="line.domKey"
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
            v-bind="changeAttrs(line.record?.id)"
            @click="onRowClick(line, $event)"
            @contextmenu="onRowContextMenu(line, $event)"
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
            {{ emptyText }}
          </p>
        </div>
      </div>

      <Teleport to="body">
        <RowMenu
          v-if="rowMenu"
          :x="rowMenu.x"
          :y="rowMenu.y"
          :can-show="!!rowMenuLine?.record"
          :kinds="menuKinds"
          :current="menuCurrent"
          :change-hint="menuChangeHint"
          @show="showMoreInfo"
          @change="changeKind"
          @close="closeRowMenu"
        />
      </Teleport>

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
.toolbar .spacer {
  flex: 1;
}
/* Opens the details panel on the selection, or closes it (#365); pressed while the panel is open. */
.details-btn {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-sm);
  background: var(--pp-bg);
  color: var(--pp-text);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.details-btn:hover {
  background: var(--pp-hover);
}
.details-btn.on {
  border-color: var(--pp-accent);
  background: var(--pp-accent-tint);
  color: var(--pp-accent);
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
.cell.sized {
  position: relative;
}
/* The right edge of a header cell: drag it to resize the column (#356). It is always drawn as a
   divider between the headers, so it can be found (#371); under the pointer, focused or dragged it
   turns into a wider accent bar. The header cell is only as tall as its text, so the handle has a
   height of its own, centred on the cell: inset from a 14 px cell, the divider had no height. */
.resizer {
  position: absolute;
  top: 50%;
  right: -5px;
  width: 10px;
  height: 28px;
  margin-top: -14px;
  z-index: 2;
  cursor: col-resize;
  touch-action: none;
}
.resizer::after {
  content: '';
  position: absolute;
  top: 5px;
  bottom: 5px;
  left: 4px;
  width: 2px;
  border-radius: 1px;
  background: var(--pp-border);
  transition: background-color 0.1s, top 0.1s, bottom 0.1s;
}
.resizer:hover::after,
.resizer:focus-visible::after,
.resizer.dragging::after {
  top: 0;
  bottom: 0;
  left: 3px;
  width: 4px;
  border-radius: 2px;
  background: var(--pp-accent, #1e5a44);
}
.resizer:focus-visible {
  outline: none;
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
