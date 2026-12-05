<script setup lang="ts">
// Organizer (experiment, issue #157): requirements and assumptions grouped by tags the user drags into
// the grouping well. Read-only: arranging tags is a display choice, remembered per folder.
import { computed, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import type { Requirement } from '@/contract/snapshot'
import {
  applyFilter,
  buildTree,
  groupKeys,
  normalise,
  placeTag,
  removeTag,
  tagPalette,
  visibleRows,
  type FilterState,
  type Grouping,
} from './model'

defineProps<{ viewId?: ViewId }>()

const { snapshot, prefs } = useAppContext()

const PREF = 'organizerGrouping'
const DRAG_TYPE = 'text/x-planner-tag'

const records = computed<Requirement[]>(() => snapshot.snapshot.value?.requirements.records ?? [])
const palette = computed(() => tagPalette(records.value))
const folder = computed(() => snapshot.snapshot.value?.meta.folder ?? null)

const grouping = ref<Grouping>([])
watch(
  folder,
  () => {
    grouping.value = normalise(prefs.get<Grouping>(PREF, []))
  },
  { immediate: true },
)
function setGrouping(next: Grouping): void {
  grouping.value = next
  prefs.set(PREF, next)
}

const filter = ref<Map<string, FilterState>>(new Map())
function cycleFilter(tag: string): void {
  const next = new Map(filter.value)
  const state = next.get(tag)
  if (!state) next.set(tag, 'include')
  else if (state === 'include') next.set(tag, 'exclude')
  else next.delete(tag)
  filter.value = next
}

const filtered = computed(() => applyFilter(records.value, filter.value))
const tree = computed(() => buildTree(filtered.value, grouping.value))
const collapsed = ref<ReadonlySet<string>>(new Set())
const rows = computed(() => visibleRows(tree.value, collapsed.value))
const selected = ref<string | null>(null)
const selectedRecord = computed(() => records.value.find((r) => r.id === selected.value) ?? null)

function toggle(key: string): void {
  const next = new Set(collapsed.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsed.value = next
}
const collapseAll = () => (collapsed.value = new Set(groupKeys(tree.value)))
const expandAll = () => (collapsed.value = new Set())

// --- drag and drop ---------------------------------------------------------------------------------
const dragOver = ref<string | null>(null)
function onDragStart(e: DragEvent, tag: string): void {
  e.dataTransfer?.setData(DRAG_TYPE, tag)
  e.dataTransfer?.setData('text/plain', tag)
  if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move'
}
function dropTag(e: DragEvent): string | null {
  dragOver.value = null
  return e.dataTransfer?.getData(DRAG_TYPE) || e.dataTransfer?.getData('text/plain') || null
}
function onDropLevel(e: DragEvent, level: number, index?: number): void {
  const tag = dropTag(e)
  if (tag) setGrouping(placeTag(grouping.value, tag, level, index))
}
function onDropPalette(e: DragEvent): void {
  const tag = dropTag(e)
  if (tag) setGrouping(removeTag(grouping.value, tag))
}
const inWell = computed(() => new Set(grouping.value.flat()))

const shown = computed(() => `${filtered.value.length} of ${records.value.length} items`)
</script>

<template>
  <section class="org" data-testid="organizer-view">
    <aside class="palette" data-testid="org-palette" @dragover.prevent @drop.prevent="onDropPalette">
      <h2>Tags</h2>
      <p class="hint">Drag a tag into the grouping bar. Click to filter: once shows only items with it, twice hides them.</p>
      <p v-if="!palette.length" class="empty" data-testid="org-no-tags">No tags yet. Add <code>Tags: RFT, Technical</code> to requirements.</p>
      <ul>
        <li v-for="t in palette" :key="t.tag">
          <button
            type="button"
            class="chip"
            :class="[filter.get(t.tag), { grouped: inWell.has(t.tag) }]"
            draggable="true"
            data-testid="org-tag"
            :data-tag="t.tag"
            :title="filter.get(t.tag) === 'include' ? 'Showing only these' : filter.get(t.tag) === 'exclude' ? 'Hiding these' : 'Click to filter, drag to group'"
            @dragstart="onDragStart($event, t.tag)"
            @click="cycleFilter(t.tag)"
          >
            <span v-if="filter.get(t.tag) === 'exclude'">⊘ </span>{{ t.tag }} <span class="n">{{ t.count }}</span>
          </button>
        </li>
      </ul>
    </aside>

    <div class="main">
      <div class="well" data-testid="org-well">
        <span class="label">Group by</span>
        <template v-for="(level, li) in grouping" :key="li">
          <span v-if="li > 0" class="sep">›</span>
          <span
            class="level"
            :class="{ over: dragOver === `l${li}` }"
            data-testid="org-level"
            @dragover.prevent="dragOver = `l${li}`"
            @dragleave="dragOver = null"
            @drop.prevent.stop="onDropLevel($event, li)"
          >
            <span
              v-for="(tag, ti) in level"
              :key="tag"
              class="chip in-well"
              draggable="true"
              data-testid="org-well-tag"
              :data-tag="tag"
              @dragstart="onDragStart($event, tag)"
              @dragover.prevent
              @drop.prevent.stop="onDropLevel($event, li, ti)"
            >
              {{ tag }}
              <button type="button" class="x" :aria-label="`Remove ${tag}`" @click="setGrouping(removeTag(grouping, tag))">×</button>
            </span>
          </span>
        </template>
        <span
          class="level new"
          :class="{ over: dragOver === 'new' }"
          data-testid="org-new-level"
          @dragover.prevent="dragOver = 'new'"
          @dragleave="dragOver = null"
          @drop.prevent.stop="onDropLevel($event, grouping.length)"
        >
          {{ grouping.length ? '+ drop here for a sub-level' : 'Drop tags here to group' }}
        </span>
        <span class="tools">
          <button type="button" data-testid="org-expand" @click="expandAll">Expand all</button>
          <button type="button" data-testid="org-collapse" @click="collapseAll">Collapse all</button>
          <button v-if="grouping.length" type="button" data-testid="org-clear" @click="setGrouping([])">Clear</button>
        </span>
      </div>
      <p class="summary" data-testid="org-summary">{{ shown }} · {{ filtered.filter((r) => r.uncovered).length }} without task</p>

      <div class="list" role="tree" data-testid="org-list">
        <p v-if="!records.length" class="empty">No requirements in this plan.</p>
        <template v-for="row in rows" :key="row.key">
          <div
            v-if="row.kind === 'group'"
            class="row group"
            role="treeitem"
            :aria-expanded="!collapsed.has(row.key)"
            :style="{ paddingLeft: `${row.depth * 18 + 6}px` }"
            data-testid="org-group"
            :data-key="row.key"
            @click="toggle(row.key)"
          >
            <span class="twisty">{{ collapsed.has(row.key) ? '▸' : '▾' }}</span>
            <strong>{{ row.label }}</strong>
            <span class="n">({{ row.count }})</span>
            <span v-if="row.uncovered" class="warn">· {{ row.uncovered }} without task</span>
          </div>
          <div
            v-else
            class="row item"
            role="treeitem"
            :class="{ selected: selected === row.record.id }"
            :style="{ paddingLeft: `${row.depth * 18 + 24}px` }"
            data-testid="org-item"
            :data-id="row.record.id"
            @click="selected = row.record.id"
          >
            <span class="id">{{ row.record.id }}</span>
            <span class="stmt">{{ row.record.statement }}</span>
            <span v-if="row.alsoIn.length" class="also" data-testid="org-also">also in {{ row.alsoIn.join(', ') }}</span>
            <span v-if="row.record.uncovered" class="warn">⚠ no task</span>
            <span v-else-if="row.record.tasks.length" class="ok" :title="row.record.tasks.join(', ')">✓ {{ row.record.tasks.length }}</span>
          </div>
        </template>
      </div>

      <footer v-if="selectedRecord" class="detail" data-testid="org-detail">
        <strong>{{ selectedRecord.id }}</strong> · {{ selectedRecord.level }} · {{ selectedRecord.status ?? '—' }}
        <p>{{ selectedRecord.statement }}</p>
        <p class="meta">
          Tags: {{ selectedRecord.tags.join(', ') || '—' }} · Source: {{ selectedRecord.source ?? '—' }} · Tasks:
          {{ selectedRecord.tasks.join(', ') || 'none' }}
        </p>
      </footer>
    </div>
  </section>
</template>

<style scoped>
.org { display: flex; height: 100%; min-height: 0; font-size: 13px; }
.palette { width: 220px; border-right: 1px solid #ddd; padding: 8px; overflow: auto; background: #fafafa; }
.palette h2 { font-size: 13px; margin: 0 0 4px; }
.palette ul { list-style: none; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 4px; }
.hint, .empty { color: #666; font-size: 12px; }
.chip { border: 1px solid #bbb; border-radius: 12px; padding: 2px 8px; background: #fff; cursor: grab; font: inherit; }
.chip.include { background: #dbe9ff; border-color: #4a7bd0; }
.chip.exclude { background: #eee; color: #888; text-decoration: line-through; }
.chip.grouped { font-weight: 600; }
.chip .n { color: #888; font-size: 11px; }
.main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.well { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 6px 8px; border-bottom: 1px solid #ddd; }
.well .label { color: #555; }
.level { display: inline-flex; gap: 4px; padding: 3px; border: 1px dashed #aaa; border-radius: 6px; min-height: 24px; }
.level.new { color: #888; padding: 3px 10px; }
.level.over { background: #eef4ff; border-color: #4a7bd0; }
.in-well { background: #f2f2f2; }
.x { border: 0; background: none; cursor: pointer; padding: 0 0 0 2px; color: #777; }
.tools { margin-left: auto; display: flex; gap: 4px; }
.summary { margin: 0; padding: 4px 8px; color: #555; font-size: 12px; }
.list { flex: 1; overflow: auto; }
.row { display: flex; gap: 8px; align-items: baseline; padding: 3px 6px; border-bottom: 1px solid #f0f0f0; cursor: default; }
.group { background: #f7f7f7; cursor: pointer; }
.item.selected { background: #e3edff; }
.twisty { width: 12px; }
.id { font-family: ui-monospace, monospace; min-width: 84px; }
.stmt { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.also { color: #7a5; font-size: 11px; white-space: nowrap; }
.warn { color: #b26b00; white-space: nowrap; }
.ok { color: #2a7a2a; white-space: nowrap; }
.n { color: #888; }
.detail { border-top: 1px solid #ddd; padding: 6px 8px; max-height: 30%; overflow: auto; }
.detail p { margin: 4px 0; }
.detail .meta { color: #555; font-size: 12px; }
</style>
