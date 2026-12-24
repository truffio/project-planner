// Where the editing of a requirement's fields plugs into the details panel (R10). The panel shows
// every field and tag as text; a component registered here is drawn in place of the text of each field,
// another in place of each tag (#357), and another at the foot of the panel (for "Delete requirement…").
// Nothing registered, nothing editable.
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

/** The props the panel gives a tag editor: one per column of the register (#357). */
export interface TagEditorProps {
  /** The requirement's ID: its row in the register is the one tagged. */
  id: string
  /** The column's id, for set_tag. */
  column: string
  /** The column's name. */
  label: string
  /** The row's value in that column; '' when it has none. */
  value: string
}

/** The props the panel gives the footer component. */
export interface PanelFooterProps {
  id: string
  fingerprint: string
  kind: 'requirement' | 'assumption'
  statement: string
}

export const requirementPanelParts = shallowRef<{ fieldEditor: Component | null; tagEditor: Component | null; footer: Component | null }>({
  fieldEditor: null,
  tagEditor: null,
  footer: null,
})

/** Register the editor components (null removes one). The panel updates at once. */
export function registerRequirementPanelParts(parts: { fieldEditor?: Component | null; tagEditor?: Component | null; footer?: Component | null }): void {
  requirementPanelParts.value = { ...requirementPanelParts.value, ...parts }
}
