import type { RegisterView } from './context'

/**
 * Deleting requirements and assumptions asks for confirmation (TO #190).
 * The toolbar's Delete (arrange/, R09) calls `requestRequirementDelete`; the
 * confirmation dialog and the `delete_requirement` edits belong to fields/ (R10),
 * which registers the handler in its `install()`.
 */
export type RequirementDeleteHandler = (ids: string[], view: RegisterView) => void

let handler: RequirementDeleteHandler | null = null

export function onRequirementDeleteRequest(h: RequirementDeleteHandler | null): void {
  handler = h
}

/** Returns false when no handler is registered (nothing is deleted). */
export function requestRequirementDelete(ids: string[], view: RegisterView): boolean {
  if (!handler || ids.length === 0) return false
  handler(ids, view)
  return true
}
