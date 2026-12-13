// Where a value came from, as the views show it (S10, D59, D67). One convention for every view: the
// element that holds a value carries `data-origin="<kind>"` (owner, source, proposed, confirmed; absent
// when no provenance was recorded). `provenance.css` italicises `data-origin="proposed"` once, for
// every view, so a view only has to bind `originAttrs(provenance)` on its value element; it never
// decides the look itself. The tooltip says the origin in words (not colour alone).
import type { Provenance, ProvenanceKind } from '@/contract/snapshot'
import { describeProvenance } from '@/dialogs/shared/format'
import './provenance.css'

export const ORIGIN_KINDS: readonly ProvenanceKind[] = ['owner', 'source', 'proposed', 'confirmed']

export interface OriginAttrs {
  'data-origin'?: ProvenanceKind
  title?: string
}

/** The provenance of a value that is still only proposed (never a fact until the owner confirms it). */
export function isProposed(p: Provenance | null | undefined): boolean {
  return p?.kind === 'proposed'
}

/** The origin in words, first letter capitalised: "Proposed by the assistant · 12 Dec 2026 — not from the brief · reasoning". */
export function originTitle(p: Provenance | null | undefined): string | undefined {
  if (!p) return undefined
  const text = describeProvenance(p).text
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/**
 * The attributes of a value element: `data-origin` and a tooltip with the origin in words. Nothing
 * for a value without provenance. `title` is left out when `keepTitle` is true (the element has its own).
 */
export function originAttrs(p: Provenance | null | undefined, keepTitle = false): OriginAttrs {
  if (!p) return {}
  const attrs: OriginAttrs = { 'data-origin': p.kind }
  const title = keepTitle ? undefined : originTitle(p)
  if (title) attrs.title = title
  return attrs
}
