<script setup lang="ts">
// The menu bar: File, View, Project, Help (S1, S1a), then the "Work with AI" button. Entries come
// from app/menus.ts; the same table drives the keyboard shortcuts. An entry with a submenu (View >
// Industry standards, #363) opens it to its right on hover, click, Enter or the right arrow; the left
// arrow or Esc closes it again. The `end` slot is the right end of the bar (the Find box, T11).
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { isEntryEnabled, MENUS, type MenuEntry } from '@/app/menus'

const ctx = useAppContext()
const open = ref<string | null>(null)
/** The entry whose submenu is open. */
const sub = ref<string | null>(null)
const root = ref<HTMLElement | null>(null)

const state = computed(() => ({
  view: ctx.view.current.value,
  showDependencyLines: ctx.view.showDependencyLines.value,
  hasProject: !ctx.snapshot.noProject.value,
}))

const isEnabled = (entry: MenuEntry): boolean => isEntryEnabled(entry, state.value)

function openAiGuide(): void {
  close()
  ctx.run('ai.guide', undefined, 'Work with AI')
}
const isChecked = (entry: MenuEntry): boolean => !!entry.checked && entry.checked(state.value)

function close(): void {
  open.value = null
  sub.value = null
}

function toggle(id: string): void {
  open.value = open.value === id ? null : id
}

function hover(id: string): void {
  if (open.value !== null && open.value !== id) {
    open.value = id
    sub.value = null
  }
}

function hoverEntry(entry: MenuEntry): void {
  sub.value = entry.submenu && isEnabled(entry) ? entry.id : null
}

async function openSub(entry: MenuEntry): Promise<void> {
  if (!isEnabled(entry)) return
  sub.value = entry.id
  await nextTick()
  subItems(entry.id)[0]?.focus()
}

function activate(entry: MenuEntry): void {
  if (!isEnabled(entry)) return
  if (entry.submenu) {
    void openSub(entry)
    return
  }
  close()
  ctx.run(entry.command, entry.payload as never, entry.label)
}

function onOutside(event: MouseEvent): void {
  if (root.value && !root.value.contains(event.target as Node)) close()
}

watch(open, (id) => {
  if (id === null) sub.value = null
  if (id === null) document.removeEventListener('mousedown', onOutside)
  else document.addEventListener('mousedown', onOutside)
})
onBeforeUnmount(() => document.removeEventListener('mousedown', onOutside))

// --- keyboard: arrows move, Esc closes, Enter activates (native button) ---
function items(menuId: string): HTMLButtonElement[] {
  const list = root.value?.querySelector(`[data-testid="menu-${menuId}-list"]`)
  return list ? [...list.querySelectorAll<HTMLButtonElement>(':scope > li > button:not([disabled])')] : []
}

function subItems(entryId: string): HTMLButtonElement[] {
  const list = root.value?.querySelector(`[data-testid="submenu-${entryId}-list"]`)
  return list ? [...list.querySelectorAll<HTMLButtonElement>(':scope > li > button:not([disabled])')] : []
}

function onSubKey(event: KeyboardEvent, entryId: string): void {
  const list = subItems(entryId)
  const at = list.indexOf(document.activeElement as HTMLButtonElement)
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const step = event.key === 'ArrowDown' ? 1 : list.length - 1
    list[(at + step) % list.length]?.focus()
  } else if (event.key === 'ArrowLeft' || event.key === 'Escape') {
    event.preventDefault()
    sub.value = null
    root.value?.querySelector<HTMLButtonElement>(`[data-testid="menu-item-${entryId}"]`)?.focus()
  } else if (event.key === 'ArrowRight') {
    event.preventDefault() // a submenu has no submenu: nothing to the right
  } else {
    return
  }
  event.stopPropagation()
}

async function onTitleKey(event: KeyboardEvent, id: string): Promise<void> {
  const index = MENUS.findIndex((m) => m.id === id)
  if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    open.value = id
    await nextTick()
    items(id)[0]?.focus()
  } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault()
    const next = MENUS[(index + (event.key === 'ArrowRight' ? 1 : MENUS.length - 1)) % MENUS.length]!
    if (open.value !== null) open.value = next.id
    root.value?.querySelector<HTMLButtonElement>(`[data-testid="menu-${next.id}"]`)?.focus()
  }
}

async function onItemKey(event: KeyboardEvent, menuId: string): Promise<void> {
  const list = items(menuId)
  const at = list.indexOf(document.activeElement as HTMLButtonElement)
  const focused = MENUS.find((m) => m.id === menuId)?.entries.find((e) => list[at]?.dataset.testid === `menu-item-${e.id}`)
  if (event.key === 'ArrowRight' && focused?.submenu) {
    event.preventDefault()
    await openSub(focused)
    return
  }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') sub.value = null
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    list[(at + 1) % list.length]?.focus()
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    list[(at - 1 + list.length) % list.length]?.focus()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    close()
    root.value?.querySelector<HTMLButtonElement>(`[data-testid="menu-${menuId}"]`)?.focus()
  } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    event.preventDefault()
    const index = MENUS.findIndex((m) => m.id === menuId)
    const next = MENUS[(index + (event.key === 'ArrowRight' ? 1 : MENUS.length - 1)) % MENUS.length]!
    open.value = next.id
    await nextTick()
    items(next.id)[0]?.focus()
  }
}
</script>

<template>
  <nav ref="root" class="menubar" role="menubar" aria-label="Main menu" data-testid="menubar">
    <div v-for="menu in MENUS" :key="menu.id" class="menu">
      <button
        type="button"
        role="menuitem"
        aria-haspopup="menu"
        class="title"
        :class="{ active: open === menu.id }"
        :aria-expanded="open === menu.id"
        :data-testid="`menu-${menu.id}`"
        @click="toggle(menu.id)"
        @mouseenter="hover(menu.id)"
        @keydown="onTitleKey($event, menu.id)"
      >
        {{ menu.label }}
      </button>
      <ul
        v-if="open === menu.id"
        class="dropdown"
        role="menu"
        :aria-label="menu.label"
        :data-testid="`menu-${menu.id}-list`"
        @keydown="onItemKey($event, menu.id)"
      >
        <template v-for="entry in menu.entries" :key="entry.id">
          <li v-if="entry.separatorBefore" class="separator" role="separator" />
          <li role="none" class="item">
            <button
              type="button"
              class="entry"
              :class="{ active: sub === entry.id }"
              :role="entry.checked && !entry.submenu ? 'menuitemcheckbox' : 'menuitem'"
              :aria-checked="entry.checked && !entry.submenu ? isChecked(entry) : undefined"
              :aria-haspopup="entry.submenu ? 'menu' : undefined"
              :aria-expanded="entry.submenu ? sub === entry.id : undefined"
              :disabled="!isEnabled(entry)"
              :data-testid="`menu-item-${entry.id}`"
              :data-checked="entry.checked ? isChecked(entry) : undefined"
              @click="activate(entry)"
              @mouseenter="hoverEntry(entry)"
            >
              <span class="check" aria-hidden="true">{{ isChecked(entry) ? '✓' : '' }}</span>
              <span class="label">{{ entry.label }}</span>
              <span v-if="entry.shortcut" class="shortcut">{{ entry.shortcut.display }}</span>
              <span v-if="entry.submenu" class="arrow" aria-hidden="true">›</span>
            </button>
            <ul
              v-if="entry.submenu && sub === entry.id"
              class="dropdown submenu"
              role="menu"
              :aria-label="entry.label"
              :data-testid="`submenu-${entry.id}-list`"
              @keydown="onSubKey($event, entry.id)"
            >
              <li v-for="item in entry.submenu" :key="item.id" role="none">
                <button
                  type="button"
                  class="entry"
                  role="menuitem"
                  :disabled="!isEnabled(item)"
                  :data-testid="`menu-item-${item.id}`"
                  @click="activate(item)"
                >
                  <span class="check" aria-hidden="true" />
                  <span class="label">{{ item.label }}</span>
                </button>
              </li>
            </ul>
          </li>
        </template>
      </ul>
    </div>
    <button
      type="button"
      class="ai"
      data-testid="ai-guide-button"
      title="How to change this plan by talking to an AI assistant"
      @click="openAiGuide"
    >
      <svg class="ai-icon" width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
        <path d="M8 1.5l1.6 4.4 4.4 1.6-4.4 1.6L8 13.5 6.4 9.1 2 7.5l4.4-1.6z" fill="currentColor" />
        <path d="M13 1l.6 1.4L15 3l-1.4.6L13 5l-.6-1.4L11 3l1.4-.6z" fill="currentColor" opacity="0.75" />
      </svg>
      Work with AI
    </button>
    <div class="end"><slot name="end" /></div>
  </nav>
</template>

<style scoped>
.menubar {
  position: relative;
  display: flex;
  align-items: center;
  height: var(--pp-menubar-height);
  padding: 0 12px;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-hairline);
  flex: none;
  z-index: 100;
}
.menu {
  position: relative;
}
.title {
  height: 26px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  font-weight: 500;
  cursor: pointer;
}
.title.active,
.title:hover {
  background: var(--pp-hairline);
}
.dropdown {
  position: absolute;
  top: 100%;
  left: 0;
  width: 300px;
  margin: 0;
  padding: 0;
  list-style: none;
  padding: 4px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-popover);
}
.entry {
  display: flex;
  align-items: center;
  width: 100%;
  height: 30px;
  padding: 0 10px 0 0;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  text-align: left;
  cursor: pointer;
}
.item {
  position: relative;
}
.submenu {
  top: -5px;
  left: calc(100% + 4px);
  width: 220px;
}
.arrow {
  font-size: 15px;
  line-height: 1;
  color: var(--pp-muted);
}
.entry.active,
.entry:hover:not(:disabled),
.entry:focus-visible {
  background: var(--pp-hover);
}
.entry:disabled {
  color: var(--pp-muted);
  opacity: 0.55;
  cursor: default;
}
.check {
  width: 26px;
  text-align: center;
  font-weight: 700;
  color: var(--pp-accent);
}
.label {
  flex: 1;
}
.shortcut {
  font-family: var(--pp-font-mono);
  font-size: 11px;
  color: var(--pp-muted);
}
.separator {
  height: 1px;
  margin: 4px 0;
  background: var(--pp-hairline);
}
/* Stands out from the plain menu titles on purpose: the way to work on the plan (AI first). */
.ai {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  margin-left: 10px;
  padding: 0 12px 0 10px;
  border: 0;
  border-radius: 13px;
  background: var(--pp-accent);
  color: var(--pp-on-accent);
  font-size: var(--pp-text-label);
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  box-shadow: 0 1px 2px rgb(23 32 28 / 18%);
}
.ai:hover {
  background: var(--pp-accent-hover);
}
.ai:focus-visible {
  outline: 2px solid var(--pp-accent);
  outline-offset: 2px;
}
.ai-icon {
  flex: none;
}
.end {
  margin-left: auto;
  display: flex;
  align-items: center;
}
</style>
