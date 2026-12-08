// The delete question on screen (see deleteRequest.ts); kept apart so the dialog and the code that
// mounts it do not import each other.
import { shallowRef } from 'vue'
import type { EditsStore } from '@/stores/edits'

export interface DeleteAsk {
  ids: string[]
  edits: EditsStore
}

/** The question on screen; null when none. */
export const pendingDelete = shallowRef<DeleteAsk | null>(null)
