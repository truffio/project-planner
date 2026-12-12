// Keyboard shortcuts: Ctrl (or Cmd) + a key, from the menu table, plus Ctrl+F for Find. A shortcut is
// only taken (and the browser's own action suppressed) when the entry is enabled in the current view
// and somebody handles the command; otherwise the browser keeps its behaviour (page zoom, find in page).
import type { AppContext } from './context'
import { ALL_ENTRIES, FIND_SHORTCUT, isEntryEnabled, type MenuEntry, type Shortcut } from './menus'

type KeyEventLike = Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'metaKey' | 'shiftKey' | 'altKey'>

export function matchesShortcut(event: KeyEventLike, shortcut: Shortcut): boolean {
  if (!(event.ctrlKey || event.metaKey) || event.altKey) return false
  const key = event.key.toLowerCase()
  return shortcut.keys.some((k) => k.key.toLowerCase() === key && (k.shift === undefined || k.shift === event.shiftKey))
}

/** The menu entry a key event triggers, if any. */
export function entryForEvent(event: KeyEventLike): MenuEntry | null {
  return ALL_ENTRIES.find((e) => e.shortcut && matchesShortcut(event, e.shortcut)) ?? null
}

/** Handle a key event. Returns true when it was taken (the caller should preventDefault). */
export function handleShortcut(event: KeyEventLike, ctx: AppContext): boolean {
  if (matchesShortcut(event, FIND_SHORTCUT)) {
    return ctx.commands.has('find.focus') ? ctx.commands.run('find.focus') : false
  }
  const entry = entryForEvent(event)
  if (!entry) return false
  const state = {
    view: ctx.view.current.value,
    showDependencyLines: ctx.view.showDependencyLines.value,
    hasProject: !ctx.snapshot.noProject.value,
  }
  if (!isEntryEnabled(entry, state)) return false
  ctx.run(entry.command, entry.payload as never, entry.label)
  return true
}

/** Listen on `target` (the window); returns the function that stops. */
export function installShortcuts(target: Pick<Window, 'addEventListener' | 'removeEventListener'>, ctx: AppContext): () => void {
  const listener = (event: Event): void => {
    const e = event as KeyboardEvent
    if (e.defaultPrevented) return
    if (handleShortcut(e, ctx)) e.preventDefault()
  }
  target.addEventListener('keydown', listener)
  return () => target.removeEventListener('keydown', listener)
}
