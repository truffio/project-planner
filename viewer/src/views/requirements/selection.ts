// The register's selection: the rows the owner has selected, shared by the view, the toolbar, the
// editable cells and the keyboard handling. Several rows can be selected (Ctrl-click, Shift-click).
// It is the extension point R09 (arranging) builds on: it only holds keys (RegisterLine.key); what
// the keys mean for an edit is for the code that sends it.
import { computed, ref, shallowRef } from 'vue'
import { rangeKeys, type RegisterLine } from './model'

export function createRegisterSelection() {
  const selected = shallowRef<ReadonlySet<string>>(new Set())
  /** The row a Shift-click extends from. */
  const anchor = ref<string | null>(null)
  /** The row last clicked or moved to: the one with the keyboard focus. */
  const focused = ref<string | null>(null)
  /** Counts the owner's own selection actions (click, Ctrl-click, Shift-click, clear); `set` and
   *  `reconcile` leave it alone. A Ctrl-click on the focused row changes neither anchor nor focus. */
  const touched = ref(0)

  const count = computed(() => selected.value.size)
  /** The single selected row, or null when none or several. */
  const single = computed(() => (selected.value.size === 1 ? [...selected.value][0]! : null))

  function set(keys: Iterable<string>): void {
    selected.value = new Set(keys)
  }
  const has = (key: string): boolean => selected.value.has(key)

  /** Plain click: only this row. */
  function select(key: string): void {
    touched.value++
    set([key])
    anchor.value = key
    focused.value = key
  }
  /** Ctrl/Cmd-click: add or remove this row. */
  function toggle(key: string): void {
    touched.value++
    const next = new Set(selected.value)
    if (!next.delete(key)) next.add(key)
    selected.value = next
    anchor.value = key
    focused.value = key
  }
  /** Shift-click: every visible row from the anchor to this one. */
  function extend(key: string, visible: readonly RegisterLine[]): void {
    touched.value++
    const from = anchor.value ?? focused.value ?? key
    set(rangeKeys(visible, from, key))
    focused.value = key
  }
  function clear(): void {
    touched.value++
    selected.value = new Set()
    anchor.value = null
    focused.value = null
  }
  /** The selected rows among `lines`, in display order. */
  function ordered(lines: readonly RegisterLine[]): RegisterLine[] {
    return lines.filter((l) => selected.value.has(l.key))
  }
  /** After the data changed: drop the keys of rows that no longer exist. */
  function reconcile(exists: (key: string) => boolean): void {
    const keep = [...selected.value].filter(exists)
    if (keep.length !== selected.value.size) set(keep)
    if (anchor.value !== null && !exists(anchor.value)) anchor.value = null
    if (focused.value !== null && !exists(focused.value)) focused.value = null
  }

  return { selected, anchor, focused, touched, count, single, has, select, toggle, extend, clear, set, ordered, reconcile }
}

export type RegisterSelection = ReturnType<typeof createRegisterSelection>
