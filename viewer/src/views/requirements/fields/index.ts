// Editing the content of the register (R10): the statement in its row, the tag cells, and, in the
// details panel, every field and tag of a requirement (#357) and the delete button. Columns are in ../columns.
import type { Component } from 'vue'
import { registerRequirementPanelParts } from '@/dialogs/details/fieldEditor'
import { onRequirementDeleteRequest } from '../deleteRequest'
import { askDelete } from './deleteRequest'
import PanelFieldEditor from './PanelFieldEditor.vue'
import PanelFooter from './PanelFooter.vue'
import PanelTagEditor from './PanelTagEditor.vue'
import StatementCell from './StatementCell.vue'
import TagCell from './TagCell.vue'

/** Slots this part fills in RequirementsView (see ../README.md). */
export const slots: Partial<Record<string, Component>> = {
  statement: StatementCell,
  tag: TagCell,
}

/** Run once when the register is first shown. */
export function install(): void {
  registerRequirementPanelParts({ fieldEditor: PanelFieldEditor, tagEditor: PanelTagEditor, footer: PanelFooter })
  // The toolbar's Delete (R09) hands over the selected IDs; the same confirmation as the panel's.
  onRequirementDeleteRequest((ids, view) => askDelete(ids, view.edits))
}
