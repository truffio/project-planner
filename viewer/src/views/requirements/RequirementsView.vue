<script setup lang="ts">
// Requirements tree (S8): needs -> requirements by level -> implementing WBS tasks, with a detail pane
// for the selected record. Read-only. A task shares the app-wide selection (WBS, Gantt); a requirement
// record is selected locally, because the shared selection only holds row ids.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import type { ViewId } from '@/app/views'
import { buildTree, groupKeys, visibleRows, type TreeNode } from './model'

defineProps<{ viewId?: ViewId }>()

const { snapshot, selection, commands } = useAppContext()

const onlyUncovered = ref(false)
const collapsed = ref<ReadonlySet<string>>(new Set())
const selectedRecord = ref<string | null>(null)
const listEl = ref<HTMLElement | null>(null)

const reqs = computed(() => snapshot.snapshot.value?.requirements ?? null)
const tree = computed(() => buildTree(reqs.value, snapshot.rowsById.value))
const rows = computed(() => visibleRows(tree.value, collapsed.value, onlyUncovered.value))
const hasRecords = computed(() => (reqs.value?.records.length ?? 0) > 0)
const files = computed(() => reqs.value?.files ?? [])

const counts = computed(() => tree.value.counts)
const summary = computed(() => {
  const c = counts.value
  return `${c.needs} ${c.needs === 1 ? 'need' : 'needs'} · ${c.requirements} ${c.requirements === 1 ? 'requirement' : 'requirements'} · ${c.uncovered} without task · ${c.tasksWithout} ${c.tasksWithout === 1 ? 'task' : 'tasks'} without requirement`
})

// --- detail ---------------------------------------------------------------------------------------

const record = computed(() => (selectedRecord.value ? (tree.value.recordsById.get(selectedRecord.value) ?? null) : null))
const taskRow = computed(() => {
  if (record.value) return null
  const id = selection.selectedId.value
  return id ? (snapshot.rowsById.value.get(id) ?? null) : null
})

function dash(value: string | null | undefined): string {
  return value ? value : '—'
}
function day(value: string | null | undefined): string {
  return value ? value.slice(0, 10) : '—'
}
function taskLabel(id: string): string {
  const row = snapshot.rowsById.value.get(id)
  return row ? `${row.wbs}  ${row.name}` : id
}
function knownTasks(ids: string[]): string[] {
  return ids.filter((id) => snapshot.rowsById.value.has(id))
}

// --- selection --------------------------------------------------------------------------------

function isSelected(node: TreeNode): boolean {
  return node.kind === 'task' ? selection.selectedId.value === node.id && selectedRecord.value === null : selectedRecord.value === node.id
}

function selectNode(node: TreeNode): void {
  if (node.kind === 'task') selectTask(node.id)
  else selectedRecord.value = node.id
}
function selectTask(id: string): void {
  selectedRecord.value = null
  selection.select(id, { reveal: true })
}
function selectRecord(id: string): void {
  selectedRecord.value = id
  revealId(id)
}

function toggle(node: TreeNode): void {
  const next = new Set(collapsed.value)
  if (!next.delete(node.key)) next.add(node.key)
  collapsed.value = next
}

/** Expand the groups above the first occurrence of `id`, leave the filter if it hides it, scroll to it. */
function revealId(id: string): void {
  const nodes = tree.value.byId.get(id)
  const node = nodes?.[0]
  if (!node) return
  if (collapsed.value.size > 0) {
    const next = new Set(collapsed.value)
    for (const key of node.ancestors) next.delete(key)
    collapsed.value = next
  }
  if (onlyUncovered.value && !rows.value.some((r) => r.node.id === id)) onlyUncovered.value = false
  void nextTick(() => {
    const el = listEl.value?.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)
    el?.scrollIntoView?.({ block: 'nearest' })
  })
}

// A task selected elsewhere (or a reveal request): show it here.
watch(
  () => selection.selectedId.value,
  (id) => {
    if (id === null) return
    selectedRecord.value = null
    revealId(id)
  },
)
watch(
  () => selection.revealRequest.value,
  (req) => {
    if (req) revealId(req.id)
  },
)

// A new snapshot may drop the selected record.
watch(tree, (t) => {
  if (selectedRecord.value && !t.recordsById.has(selectedRecord.value)) selectedRecord.value = null
})

const stops: Array<() => void> = []
onMounted(() => {
  stops.push(
    commands.on('tree.expandAll', () => (collapsed.value = new Set())),
    commands.on('tree.collapseAll', () => (collapsed.value = new Set(groupKeys(tree.value)))),
  )
  if (selection.selectedId.value) revealId(selection.selectedId.value)
})
onBeforeUnmount(() => stops.forEach((stop) => stop()))

// --- keyboard ---------------------------------------------------------------------------------

function onKey(event: KeyboardEvent): void {
  const list = rows.value
  if (list.length === 0) return
  let index = list.findIndex((r) => isSelected(r.node))
  const current = index >= 0 ? list[index] : undefined
  switch (event.key) {
    case 'ArrowDown':
      index = Math.min(list.length - 1, index + 1)
      break
    case 'ArrowUp':
      index = Math.max(0, index < 0 ? 0 : index - 1)
      break
    case 'ArrowRight':
      if (current?.expandable && !current.expanded) toggle(current.node)
      event.preventDefault()
      return
    case 'ArrowLeft':
      if (current?.expanded) toggle(current.node)
      event.preventDefault()
      return
    default:
      return
  }
  event.preventDefault()
  const target = list[index]
  if (target) selectNode(target.node)
}

function rightLabel(node: TreeNode): string {
  if (node.kind !== 'req' || !node.record) return ''
  return node.record.provenance?.kind === 'proposed' ? 'proposed' : ''
}
</script>

<template>
  <section class="req" data-testid="requirements-view" :data-view="viewId">
    <div v-if="!snapshot.hasPlan.value" class="note" data-testid="req-empty">No plan to show.</div>
    <div v-else-if="!hasRecords && counts.tasksWithout === 0" class="note" data-testid="req-empty">
      No requirements defined. Add them under <code>requirements/</code>.
    </div>
    <template v-else>
      <div class="panes">
        <div class="left">
          <header class="bar">
            <span class="title">Needs → requirements → WBS tasks</span>
            <label class="filter">
              <input v-model="onlyUncovered" type="checkbox" data-testid="req-filter" />
              Only items without coverage
            </label>
          </header>
          <div
            ref="listEl"
            class="list"
            tabindex="0"
            role="tree"
            aria-label="Requirements"
            data-testid="req-tree"
            @keydown="onKey"
          >
            <div
              v-for="r in rows"
              :key="r.node.key"
              class="row"
              :class="{ selected: isSelected(r.node), context: r.context, task: r.node.kind === 'task' }"
              role="treeitem"
              :aria-level="r.node.depth + 1"
              :aria-expanded="r.expandable ? r.expanded : undefined"
              :aria-selected="isSelected(r.node)"
              :data-testid="r.node.kind === 'task' ? 'req-task' : 'req-record'"
              :data-id="r.node.id"
              :data-key="r.node.key"
              :data-uncovered="r.node.uncovered ? 'true' : undefined"
              :style="{ paddingLeft: 16 + r.node.depth * 22 + 'px' }"
              @click="selectNode(r.node)"
            >
              <button
                v-if="r.expandable"
                class="twisty"
                type="button"
                tabindex="-1"
                :aria-label="r.expanded ? 'Collapse' : 'Expand'"
                data-testid="req-toggle"
                @click.stop="toggle(r.node)"
              >
                {{ r.expanded ? '▾' : '▸' }}
              </button>
              <span v-else class="twisty spacer" />
              <template v-if="r.node.kind === 'req' && r.node.record">
                <span class="id">{{ r.node.id }}</span>
                <span class="statement">{{ r.node.record.statement }}</span>
                <span v-if="r.node.uncovered" class="flag" data-testid="req-flag">⚠ no task</span>
                <span v-else-if="rightLabel(r.node)" class="muted-right">{{ rightLabel(r.node) }}</span>
              </template>
              <template v-else-if="r.node.row">
                <span class="badge">WBS</span>
                <span class="task-name">{{ r.node.row.wbs }}&nbsp; {{ r.node.row.name }}</span>
              </template>
            </div>
            <p v-if="onlyUncovered && rows.length === 0" class="note-inline" data-testid="req-none">
              Every requirement has coverage.
            </p>
            <p v-if="tree.tasksWithout.length" class="without" data-testid="req-without">
              Tasks serving no requirement:
              <template v-for="(t, i) in tree.tasksWithout" :key="t.id">
                <span v-if="i > 0"> · </span>
                <a
                  href="#"
                  class="task-link"
                  :class="{ selected: selection.selectedId.value === t.id && !selectedRecord }"
                  data-testid="req-without-task"
                  :data-id="t.id"
                  @click.prevent="selectTask(t.id)"
                  >{{ t.wbs }} {{ t.name }}</a
                >
              </template>
            </p>
          </div>
        </div>

        <aside class="detail" data-testid="req-detail">
          <template v-if="record">
            <header class="bar"><h2>{{ record.id }}</h2></header>
            <dl>
              <dt>Type</dt>
              <dd data-field="type">{{ dash(record.level === 'need' ? 'Need' : record.type) }}</dd>
              <dt>Statement</dt>
              <dd data-field="statement">{{ record.statement }}</dd>
              <dt>Parent(s)</dt>
              <dd data-field="parents">
                <template v-if="record.parents.length">
                  <template v-for="(p, i) in record.parents" :key="p">
                    <span v-if="i > 0">, </span>
                    <a v-if="tree.recordsById.has(p)" href="#" class="link" @click.prevent="selectRecord(p)">{{ p }}</a>
                    <span v-else>{{ p }}</span>
                  </template>
                </template>
                <template v-else>—</template>
              </dd>
              <dt>Source</dt>
              <dd data-field="source">{{ dash(record.source) }}</dd>
              <dt>Status</dt>
              <dd data-field="status">{{ dash(record.status) }}</dd>
              <dt>Children</dt>
              <dd data-field="children">
                <template v-if="record.children.length">
                  <template v-for="(c, i) in record.children" :key="c">
                    <span v-if="i > 0">, </span>
                    <a v-if="tree.recordsById.has(c)" href="#" class="link" @click.prevent="selectRecord(c)">{{ c }}</a>
                    <span v-else>{{ c }}</span>
                  </template>
                </template>
                <template v-else>—</template>
              </dd>
              <dt>Implemented by</dt>
              <dd data-field="tasks">
                <template v-if="knownTasks(record.tasks).length">
                  <div v-for="id in knownTasks(record.tasks)" :key="id">
                    <a href="#" class="link" data-testid="req-detail-task" @click.prevent="selectTask(id)">{{ taskLabel(id) }}</a>
                    (WBS)
                  </div>
                </template>
                <span v-else-if="record.uncovered" class="flag-text">⚠ no task</span>
                <template v-else>—</template>
              </dd>
              <dt>File</dt>
              <dd data-field="file">{{ record.file }}</dd>
            </dl>
          </template>
          <template v-else-if="taskRow">
            <header class="bar"><h2>{{ taskRow.wbs }} {{ taskRow.name }}</h2></header>
            <dl>
              <dt>Task</dt>
              <dd data-field="task">{{ taskRow.id }}</dd>
              <dt>Status</dt>
              <dd data-field="status">{{ dash(taskRow.results.status) }}</dd>
              <dt>Start</dt>
              <dd>{{ day(taskRow.results.start) }}</dd>
              <dt>Finish</dt>
              <dd>{{ day(taskRow.results.finish) }}</dd>
              <dt>Requirements</dt>
              <dd data-field="requirements">
                <template v-if="taskRow.requirements?.length">
                  <template v-for="(id, i) in taskRow.requirements" :key="id">
                    <span v-if="i > 0">, </span>
                    <a v-if="tree.recordsById.has(id)" href="#" class="link" @click.prevent="selectRecord(id)">{{ id }}</a>
                    <span v-else>{{ id }}</span>
                  </template>
                </template>
                <span v-else class="muted">none (informational)</span>
              </dd>
              <dt>File</dt>
              <dd>{{ taskRow.file }}</dd>
            </dl>
          </template>
          <p v-else class="hint" data-testid="req-detail-empty">Select a record or a task to see its details.</p>
        </aside>
      </div>
      <footer class="foot" data-testid="req-summary">
        <span>{{ summary }}</span>
        <span v-if="files.length">&nbsp;&nbsp;|&nbsp;&nbsp;{{ files.join(', ') }}</span>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.req {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--pp-bg);
}
.panes {
  flex: 1;
  display: flex;
  min-height: 0;
}
.left {
  flex: 0 0 53%;
  display: flex;
  flex-direction: column;
  min-width: 0;
  border-right: 1px solid var(--pp-border);
}
.bar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  height: 30px;
  padding: 0 12px;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-border);
  color: var(--pp-muted);
  font-size: 12px;
}
.title {
  font-weight: 700;
}
.filter {
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}
.list {
  flex: 1;
  overflow: auto;
  min-height: 0;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 30px;
  padding-right: 12px;
  border-bottom: 1px solid #eee;
  cursor: default;
  white-space: nowrap;
}
.row:hover {
  background: var(--pp-hover);
}
.row.selected {
  background: var(--pp-selected);
}
.row.context {
  color: var(--pp-muted);
}
.twisty {
  flex: none;
  width: 14px;
  padding: 0;
  border: 0;
  background: none;
  cursor: pointer;
  font-size: 12px;
  line-height: 1;
}
.id {
  flex: none;
  min-width: 96px;
  font-size: 12px;
  font-weight: 700;
}
.statement,
.task-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.task .task-name {
  color: var(--pp-muted);
}
.badge {
  flex: none;
  padding: 0 4px;
  border: 1px solid var(--pp-border);
  border-radius: 3px;
  background: #fff;
  font-size: 9px;
  font-weight: 700;
  line-height: 15px;
}
.flag {
  flex: none;
  font-size: 12px;
  font-weight: 700;
}
.muted-right {
  flex: none;
  font-size: 12px;
  color: var(--pp-muted);
}
.without,
.note-inline {
  margin: 0;
  padding: 8px 16px;
  font-size: 12px;
  font-style: italic;
  color: var(--pp-muted);
}
.task-link {
  color: inherit;
}
.task-link.selected {
  background: var(--pp-selected);
}
.detail {
  flex: 1;
  min-width: 0;
  overflow: auto;
}
.detail h2 {
  margin: 0;
  font-size: 15px;
  color: var(--pp-text);
}
.detail .bar {
  height: 44px;
  justify-content: flex-start;
}
dl {
  display: grid;
  grid-template-columns: 134px 1fr;
  gap: 12px 0;
  margin: 0;
  padding: 16px;
}
dt {
  color: var(--pp-muted);
}
dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
.link {
  color: inherit;
}
.flag-text {
  font-weight: 700;
}
.muted,
.hint {
  color: var(--pp-muted);
}
.hint {
  padding: 16px;
  margin: 0;
}
.note {
  padding: 24px;
  color: var(--pp-muted);
}
.foot {
  flex: none;
  padding: 4px 16px;
  border-top: 1px solid var(--pp-border);
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
