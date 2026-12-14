<script setup lang="ts">
// One WBS line: the chosen columns, with the hierarchy (indent, expand / collapse) in the Name column.
// A click selects; a double-click opens the details (S3); the triangle expands or collapses.
import { computed } from 'vue'
import { originAttrs } from '@/components/provenance/origin'
import { useChangeAttrs } from '@/components/shell/changeMarks'
import type { Row } from '@/contract/snapshot'
import type { Cell, ColumnDef } from './columns'
import type { PlanModel } from './model'

const props = defineProps<{
  row: Row
  model: PlanModel
  columns: readonly ColumnDef[]
  widths: readonly number[]
  hasChildren: boolean
  collapsed: boolean
  selected: boolean
}>()
const emit = defineEmits<{ select: [id: string]; open: [id: string]; toggle: [id: string] }>()
const changeAttrs = useChangeAttrs()

const INDENT = 16
const MARKER: Partial<Record<Row['kind'], string>> = { milestone: '◆', track: '↻' }

const cells = computed(() => props.columns.map((c) => c.cell(props.row, props.model)))
/** A cell's tooltip and `data-origin` (its value's origin; a cell of several values marks each one). */
function cellAttrs(cell: Cell): Record<string, string> {
  if (cell.segments) return cell.title ? { title: cell.title } : {}
  const attrs: Record<string, string> = { ...originAttrs(cell.provenance, cell.title !== undefined) }
  if (cell.title !== undefined) attrs.title = cell.title
  return attrs
}
const strong = computed(() => props.row.kind === 'group' || props.row.kind === 'sprint_series')
const band = computed(() => props.row.kind === 'sprint_series' || props.row.kind === 'track')
</script>

<template>
  <div
    class="wbs-row"
    :class="{ selected, strong, band }"
    data-testid="wbs-row"
    :data-row-id="row.id"
    :data-kind="row.kind"
    :data-depth="row.depth"
    :aria-selected="selected"
    v-bind="changeAttrs(row.id)"
    role="row"
    @click="emit('select', row.id)"
    @dblclick="emit('open', row.id)"
  >
    <template v-for="(col, i) in columns" :key="col.id">
      <div
        v-if="col.id === 'name'"
        class="cell name"
        :style="{ width: `${widths[i]}px`, paddingLeft: `${4 + row.depth * INDENT}px` }"
        :title="cells[i]!.text"
        data-column="name"
      >
        <button
          v-if="hasChildren"
          type="button"
          class="toggle"
          tabindex="-1"
          data-testid="wbs-toggle"
          :aria-expanded="!collapsed"
          :aria-label="collapsed ? 'Expand' : 'Collapse'"
          @click.stop="emit('toggle', row.id)"
          @dblclick.stop
        >
          {{ collapsed ? '▸' : '▾' }}
        </button>
        <span v-if="MARKER[row.kind]" class="marker">{{ MARKER[row.kind] }}</span>
        <span class="text" v-bind="originAttrs(cells[i]!.provenance, true)">{{ cells[i]!.text }}</span>
      </div>
      <div
        v-else
        class="cell"
        :class="cells[i]!.className"
        :style="{ width: `${widths[i]}px` }"
        :data-column="col.id"
        v-bind="cellAttrs(cells[i]!)"
      >
        <template v-if="cells[i]!.segments">
          <template v-for="(seg, k) in cells[i]!.segments" :key="k"
            ><template v-if="k > 0">, </template><span v-bind="originAttrs(seg.provenance)" data-testid="wbs-segment">{{ seg.text }}</span></template
          >
        </template>
        <template v-else>{{ cells[i]!.text }}</template>
      </div>
    </template>
  </div>
</template>

<style scoped>
.wbs-row {
  position: absolute;
  top: 0;
  left: 0;
  display: flex;
  align-items: center;
  height: 30px;
  min-width: 100%;
  border-bottom: 1px solid var(--pp-hairline);
  font-size: var(--pp-text-body);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  cursor: default;
  user-select: none;
}
.wbs-row.band {
  background: var(--pp-shade);
}
.wbs-row.selected {
  background: var(--pp-accent-tint);
  box-shadow: inset 3px 0 0 var(--pp-accent);
}
.cell {
  flex: none;
  padding: 0 8px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cell[data-column='wbs'],
.cell[data-column='taskId'],
.cell[data-column='file'] {
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  color: var(--pp-muted);
}
.selected .cell[data-column='wbs'] {
  color: var(--pp-accent);
}
.cell:not(.name) {
  font-size: var(--pp-text-label);
}
.cell.name {
  display: flex;
  align-items: center;
}
.strong .cell.name {
  font-weight: 600;
}
.selected .cell.name {
  font-weight: 500;
}
.selected.strong .cell.name {
  font-weight: 600;
}
.cell.muted {
  color: var(--pp-muted);
}
.cell.strong {
  font-weight: 600;
}
/* A gap or an overload in the Status column: the attention colour. */
.cell.flag {
  font-size: 11px;
  font-weight: 600;
  color: var(--pp-warn);
}
.toggle {
  flex: none;
  width: 14px;
  height: 20px;
  margin-right: 2px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--pp-text);
  font-size: 10px;
  line-height: 20px;
  cursor: pointer;
}
.marker {
  flex: none;
  margin-right: 5px;
  font-size: 10px;
  color: var(--pp-accent);
}
.text {
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
