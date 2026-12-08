// Where the editing of a requirement's fields plugs into the details panel (R10). The panel shows
// every field as text; a component registered here is drawn in place of the text of each field, and
// another at the foot of the panel (for "Delete requirement…"). Nothing registered, nothing editable.
import { shallowRef, type Component } from 'vue'

/** The props the panel gives a field editor. */
export interface FieldEditorProps {
  /** The requirement's ID. */
  id: string
  /** The `field` for set_field: level, requirement_type, statement, provenance.ref, status, ... */
  field: string
  label: string
  /** The value as written; '' when there is none. */
  value: string
  /** The record's fingerprint from the snapshot. */
  fingerprint: string
  multiline: boolean
}

/** The props the panel gives the footer component. */
export interface PanelFooterProps {
  id: string
  fingerprint: string
  kind: 'requirement' | 'assumption'
  statement: string
}

export const requirementPanelParts = shallowRef<{ fieldEditor: Component | null; footer: Component | null }>({ fieldEditor: null, footer: null })

/** Register the editor components (null removes one). The panel updates at once. */
export function registerRequirementPanelParts(parts: { fieldEditor?: Component | null; footer?: Component | null }): void {
  requirementPanelParts.value = { ...requirementPanelParts.value, ...parts }
}
