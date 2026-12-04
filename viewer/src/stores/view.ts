// The current view (one of VIEWS) and the dependency-lines switch. Both are plain UI state: a snapshot
// update or a branch switch does not touch them, so the owner stays where they were. They are also
// remembered per folder (prefs) across page reloads.
import { ref, watch } from 'vue'
import { DEFAULT_VIEW, isViewId, type ViewId } from '@/app/views'
import type { PrefsStore } from './prefs'

export function createViewStore(prefs?: PrefsStore) {
  const current = ref<ViewId>(DEFAULT_VIEW)
  const showDependencyLines = ref(true)
  let chosen = false // the owner picked a view in this session: do not override it from prefs

  function setView(id: ViewId): void {
    chosen = true
    current.value = id
    prefs?.set('view', id)
  }

  function setDependencyLines(show: boolean): void {
    showDependencyLines.value = show
    prefs?.set('dependencyLines', show)
  }

  function toggleDependencyLines(): void {
    setDependencyLines(!showDependencyLines.value)
  }

  if (prefs) {
    // The folder becomes known with the first snapshot: apply what was remembered for it.
    watch(
      prefs.folder,
      (folder) => {
        if (folder === null) return
        const saved = prefs.get<unknown>('view', null)
        if (!chosen && isViewId(saved)) current.value = saved
        const deps = prefs.get<unknown>('dependencyLines', null)
        if (typeof deps === 'boolean') showDependencyLines.value = deps
      },
      { immediate: true, flush: 'sync' },
    )
  }

  return { current, showDependencyLines, setView, setDependencyLines, toggleDependencyLines }
}

export type ViewStore = ReturnType<typeof createViewStore>
