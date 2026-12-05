<script setup lang="ts">
// Organizer (experiment, issue #157): requirements and assumptions grouped by a tree of tags the user
// builds by dragging: a tag dropped on "top level" is a top-level group; dropped on a group (in the
// Groups panel or on a group row of the list) it nests under it, to any depth. Read-only: the
// arrangement is a display choice, remembered per folder.
import { computed, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import type { Requirement } from '@/contract/snapshot'
import {
  applyFilter,
  buildTree,
  groupKeys,
  moveTag,
  removeTag,
  sanitize,
  specRows,
  tagPalette,
  visibleRows,
  type FilterState,
  type GroupTree,
} from './model'

defineProps<{ viewId?: ViewId }>()

const { snapshot, prefs } = useAppContext()

const PREF = 'organizerTree'
const DRAG_TYPE = 'text/x-planner-tag'

const records = computed<Requirement[]>(() => snapshot.snapshot.value?.requirements.records ?? [])
const palette = computed(() => tagPalette(records.value))
const folder = computed(() => snapshot.snapshot.value?.meta.folder ?? null)

const grouping = ref<GroupTree>([])
watch(folder, () => (grouping.value = sanitize(prefs.get<unknown>(PREF, []))), { immediate: true })
function setGrouping(next: GroupTree): void {
  grouping.value = next
  prefs.set(PREF, next)
}
const editorRows = computed(() => specRows(grouping.value))
const inTree = computed(() => new Set(editorRows.value.map((r) => r.tag)))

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
/** Drop on a group (parent tag) or on the top-level zone (null). */
function onDropInto(e: DragEvent, parent: string | null): void {
  const tag = dropTag(e)
  if (tag) setGrouping(moveTag(grouping.value, tag, parent))
}
function onDropPalette(e: DragEvent): void {
  const tag = dropTag(e)
  if (tag) setGrouping(removeTag(grouping.value, tag))
}

const shown = computed(() => `${filtered.value.length} of ${records.value.length} items`)
</script>

<template>
  <section class="org" data-testid="organizer-view">
    <aside class="side">
      <div class="palette" data-testid="org-palette" @dragover.prevent @drop.prevent="onDropPalette">
        <h2>Tags</h2>
        <p class="hint">Drag a tag into Groups. Click to filter: once shows only items with it, twice hides them.</p>
        <p v-if="!palette.length" class="empty" data-testid="org-no-tags">No tags yet. Add <code>Tags: RFT, Technical</code> to requirements.</p>
        <ul>
          <li v-for="t in palette" :key="t.tag">
            <button
              type="button"
              class="chip"
              :class="[filter.get(t.tag), { grouped: inTree.has(t.tag) }]"
              draggable="true"
              data-testid="org-tag"
              :data-tag="t.tag"
              @dragstart="onDragStart($event, t.tag)"
              @click="cycleFilter(t.tag)"
            >
              <span v-if="filter.get(t.tag) === 'exclude'">⊘ </span>{{ t.tag }} <span class="n">{{ t.count }}</span>
            </button>
          </li>
        </ul>
      </div>

      <div class="groups" data-testid="org-groups">
        <h2>Groups</h2>
        <p class="hint">Drop a tag on a group to nest it inside, on "top level" for a new top group. Drag back to Tags to remove.</p>
        <div
          v-for="r in editorRows"
          :key="r.tag"
          class="spec"
          :class="{ over: dragOver === r.tag }"
          :style="{ marginLeft: `${r.depth * 16}px` }"
          draggable="true"
          data-testid="org-spec"
          :data-tag="r.tag"
          :data-parent="r.parent ?? ''"
          @dragstart.stop="onDragStart($event, r.tag)"
          @dragover.prevent.stop="dragOver = r.tag"
          @dragleave="dragOver = null"
          @drop.prevent.stop="onDropInto($event, r.tag)"
        >
          <span class="grip">⋮⋮</span> {{ r.tag }}
          <button type="button" class="x" :aria-label="`Remove ${r.tag}`" @click="setGrouping(removeTag(grouping, r.tag))">×</button>
        </div>
        <div
          class="top"
          :class="{ over: dragOver === '__top' }"
          data-testid="org-top"
          @dragover.prevent="dragOver = '__top'"
          @dragleave="dragOver = null"
          @drop.prevent.stop="onDropInto($event, null)"
        >
          {{ editorRows.length ? '+ top level' : 'Drop a tag here to start grouping' }}
        </div>
        <button v-if="editorRows.length" type="button" class="clear" data-testid="org-clear" @click="setGrouping([])">Clear groups</button>
      </div>
    </aside>

    <div class="main">
      <div class="bar">
        <span class="summary" data-testid="org-summary">{{ shown }} · {{ filtered.filter((r) => r.uncovered).length }} without task</span>
        <span class="tools">
          <button type="button" data-testid="org-expand" @click="expandAll">Expand all</button>
          <button type="button" data-testid="org-collapse" @click="collapseAll">Collapse all</button>
        </span>
      </div>

      <div class="list" role="tree" data-testid="org-list">
        <p v-if="!records.length" class="empty">No requirements in this plan.</p>
        <template v-for="row in rows" :key="row.key">
          <div
            v-if="row.kind === 'group'"
            class="row group"
            role="treeitem"
            :class="{ over: row.tag !== null && dragOver === `row:${row.key}` }"
            :aria-expanded="!collapsed.has(row.key)"
            :style="{ paddingLeft: `${row.depth * 18 + 6}px` }"
            data-testid="org-group"
            :data-key="row.key"
            @click="toggle(row.key)"
            @dragover.prevent="row.tag !== null && (dragOver = `row:${row.key}`)"
            @dragleave="dragOver = null"
            @drop.prevent="row.tag !== null && onDropInto($event, row.tag)"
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
.side { width: 240px; border-right: 1px solid #ddd; overflow: auto; background: #fafafa; }
.palette, .groups { padding: 8px; }
.groups { border-top: 1px solid #ddd; }
.side h2 { font-size: 13px; margin: 0 0 4px; }
.palette ul { list-style: none; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 4px; }
.hint, .empty { color: #666; font-size: 12px; margin: 0 0 6px; }
.chip { border: 1px solid #bbb; border-radius: 12px; padding: 2px 8px; background: #fff; cursor: grab; font: inherit; }
.chip.include { background: #dbe9ff; border-color: #4a7bd0; }
.chip.exclude { background: #eee; color: #888; text-decoration: line-through; }
.chip.grouped { font-weight: 600; }
.chip .n, .n { color: #888; font-size: 11px; }
.spec { display: flex; align-items: center; gap: 4px; padding: 3px 6px; margin-bottom: 3px; background: #fff; border: 1px solid #ccc; border-radius: 4px; cursor: grab; }
.spec .x { margin-left: auto; }
.grip { color: #aaa; font-size: 10px; }
.top { padding: 6px; border: 1px dashed #aaa; border-radius: 4px; color: #888; text-align: center; }
.over { background: #eef4ff !important; border-color: #4a7bd0 !important; }
.x { border: 0; background: none; cursor: pointer; padding: 0 0 0 2px; color: #777; }
.clear { margin-top: 6px; }
.main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.bar { display: flex; align-items: center; padding: 4px 8px; border-bottom: 1px solid #ddd; }
.summary { color: #555; font-size: 12px; }
.tools { margin-left: auto; display: flex; gap: 4px; }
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
.detail { border-top: 1px solid #ddd; padding: 6px 8px; max-height: 30%; overflow: auto; }
.detail p { margin: 4px 0; }
.detail .meta { color: #555; font-size: 12px; }
</style>
