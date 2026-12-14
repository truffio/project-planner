// The row marks of S11: a view binds `v-bind="changeAttrs(id)"` on the element of an item (a WBS row,
// a register row, a person, a backlog item) and gets `data-change="added|changed"` while the
// assistant's change is fresh. `changeMarks.css` draws the mark once, for every view, in the left
// margin of the element's first cell. A view without the changes store (a bare test) shows no marks.
import { inject } from 'vue'
import { APP_CONTEXT, type AppContext } from '@/app/context'
import type { ChangesStore } from '@/stores/changes'
import './changeMarks.css'

/** The changes store of the running app, or null when the context has none. */
export function useChanges(): ChangesStore | null {
  const ctx = inject(APP_CONTEXT, null) as (AppContext & { changes?: ChangesStore }) | null
  return ctx?.changes ?? null
}

/** `changeAttrs(id)`: the attributes of the item `id`; empty unless the assistant just changed it. */
export function useChangeAttrs(): (id: string | null | undefined) => { 'data-change'?: 'added' | 'changed' } {
  const changes = useChanges()
  return (id) => (changes ? changes.attrs(id) : {})
}
