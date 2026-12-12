<script setup lang="ts">
// The Find box at the right end of the menu bar (S1 element 5): jump to a task by name or ID. Ctrl+F
// (the `find.focus` command) focuses it. Typing lists the matches; choosing one (click, or arrows and
// Enter) selects it and reveals it: its groups expand and the views scroll to it.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useAppContext } from '@/app/context'
import { findIndex, type FindResult } from './findIndex'

const LIMIT = 50
const { snapshot, selection, commands } = useAppContext()

const inputRef = ref<HTMLInputElement | null>(null)
const listRef = ref<HTMLElement | null>(null)
const query = ref('')
const open = ref(false)
const active = ref(0)

const result = computed<FindResult>(() => (query.value.trim() ? findIndex(snapshot.rows.value).search(query.value, LIMIT) : { matches: [], total: 0 }))
const showList = computed(() => open.value && query.value.trim() !== '' && snapshot.hasPlan.value)

function onInput(event: Event): void {
  query.value = (event.target as HTMLInputElement).value
  active.value = 0
  open.value = true
}

function choose(i: number): void {
  const match = result.value.matches[i]
  if (!match) return
  selection.reveal(match.row.id)
  open.value = false
}

function move(delta: number): void {
  const n = result.value.matches.length
  if (n === 0) return
  active.value = (active.value + delta + n) % n
  void nextTick(() => listRef.value?.querySelector('.active')?.scrollIntoView?.({ block: 'nearest' }))
}

function onKeydown(event: KeyboardEvent): void {
  switch (event.key) {
    case 'ArrowDown':
      open.value = true
      move(1)
      break
    case 'ArrowUp':
      move(-1)
      break
    case 'Enter':
      choose(active.value)
      break
    case 'Escape':
      if (open.value && query.value) open.value = false
      else {
        query.value = ''
        inputRef.value?.blur()
      }
      break
    default:
      return
  }
  event.preventDefault()
}

function focus(): void {
  inputRef.value?.focus()
  inputRef.value?.select()
  if (query.value) open.value = true
}

// Close the list when the focus leaves the box (a click on a match runs first: mousedown.prevent).
function onBlur(): void {
  open.value = false
}

let off: (() => void) | null = null
onMounted(() => {
  off = commands.on('find.focus', focus)
})
onBeforeUnmount(() => off?.())
</script>

<template>
  <div v-if="!snapshot.noProject.value" class="find" data-testid="find">
    <input
      ref="inputRef"
      class="find-input"
      type="search"
      placeholder="Find task by name or ID… Ctrl+F"
      aria-label="Find task by name or ID"
      autocomplete="off"
      spellcheck="false"
      role="combobox"
      :aria-expanded="showList"
      aria-controls="find-results"
      data-testid="find-input"
      :value="query"
      @input="onInput"
      @keydown="onKeydown"
      @focus="open = true"
      @blur="onBlur"
    />
    <div v-if="showList" id="find-results" ref="listRef" class="results" role="listbox" data-testid="find-results" @mousedown.prevent>
      <p v-if="result.total === 0" class="empty" data-testid="find-empty">No match</p>
      <button
        v-for="(m, i) in result.matches"
        :key="m.row.id"
        type="button"
        class="match"
        :class="{ active: i === active }"
        role="option"
        :aria-selected="i === active"
        data-testid="find-result"
        :data-row-id="m.row.id"
        tabindex="-1"
        @click="choose(i)"
        @mouseenter="active = i"
      >
        <span class="wbs">{{ m.row.wbs }}</span>
        <span class="name">{{ m.row.name }}</span>
        <span class="id">{{ m.row.id }}</span>
      </button>
      <p v-if="result.total > result.matches.length" class="more" data-testid="find-more">
        {{ result.total - result.matches.length }} more — keep typing to narrow down
      </p>
    </div>
  </div>
</template>

<style scoped>
.find {
  position: relative;
  width: 248px;
}
.find-input {
  width: 100%;
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  background: var(--pp-bg);
  font: inherit;
  font-size: 12px;
}
.find-input:focus {
  outline: none;
  border-color: var(--pp-accent);
}
.find-input::placeholder {
  color: var(--pp-muted);
}
.results {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  width: 380px;
  max-height: 360px;
  overflow-y: auto;
  padding: 4px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-popover);
  z-index: 200;
}
.match {
  display: flex;
  gap: 8px;
  width: 100%;
  height: 28px;
  padding: 0 10px;
  border: 0;
  background: none;
  text-align: left;
  font-size: 12px;
  align-items: center;
  cursor: pointer;
}
.match {
  border-radius: var(--pp-radius-sm);
}
.match.active {
  background: var(--pp-accent-tint);
}
.wbs {
  flex: none;
  width: 56px;
  font-family: var(--pp-font-mono);
  color: var(--pp-muted);
}
.name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.id {
  flex: none;
  font-family: var(--pp-font-mono);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--pp-muted);
}
.empty,
.more {
  margin: 0;
  padding: 6px 10px;
  font-size: 12px;
  color: var(--pp-muted);
}
.more {
  border-top: 1px solid var(--pp-hairline);
  font-style: italic;
}
</style>
