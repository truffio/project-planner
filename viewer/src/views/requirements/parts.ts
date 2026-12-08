import type { Component } from 'vue'
import * as arrange from './arrange'
import * as columns from './columns'
import * as fields from './fields'

/** One editing part of the register: the slots it fills (RequirementsView slot name -> component). */
export interface RegisterPart {
  slots: Partial<Record<string, Component>>
  install?: () => void
}

/** Order matters only if two parts fill the same slot (they must not). */
export const parts: RegisterPart[] = [arrange, fields, columns]

let installed = false
/** Run each part's `install()` once (e.g. registering details-panel editors). */
export function installParts(): void {
  if (installed) return
  installed = true
  for (const p of parts) p.install?.()
}
