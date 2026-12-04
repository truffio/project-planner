// One selected id shared by every view (B07): selecting a task anywhere selects it everywhere.
// "Reveal" asks the views to bring it into sight: expand its ancestors (done by the app wiring) and
// scroll to it (done by each view when it sees a new request).
import { ref, shallowRef } from 'vue'

export interface RevealRequest {
  id: string
  /** Increases with every request, so asking again for the same id still triggers watchers. */
  seq: number
}

export function createSelectionStore() {
  const selectedId = ref<string | null>(null)
  const revealRequest = shallowRef<RevealRequest | null>(null)
  let seq = 0

  /** Select a row id (null clears). With `reveal`, also ask the views to scroll it into sight. */
  function select(id: string | null, options: { reveal?: boolean } = {}): void {
    selectedId.value = id
    if (id !== null && options.reveal) reveal(id)
  }

  /** Select the id and ask every view to bring it into sight (expand its groups, scroll to it). */
  function reveal(id: string): void {
    selectedId.value = id
    revealRequest.value = { id, seq: ++seq }
  }

  function clear(): void {
    selectedId.value = null
  }

  /** After the data changed: keep the selection only while its id still exists. */
  function reconcile(exists: (id: string) => boolean): void {
    if (selectedId.value !== null && !exists(selectedId.value)) selectedId.value = null
  }

  return { selectedId, revealRequest, select, reveal, clear, reconcile }
}

export type SelectionStore = ReturnType<typeof createSelectionStore>
