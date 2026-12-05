// Arranging the register (R09): the toolbar (+ Element, Outdent / Indent, move, Delete, "n selected"),
// the drag handles, titles and notes edited in place, the keyboard (Tab, Shift+Tab, Alt+Up/Down) and
// the "Saved hh:mm / last change" part of the status bar. Each fills a slot of RequirementsView; see
// ../README.md. Everything is sent with the edit client (`view.edits.submit`).
import type { Component } from 'vue'
import ArrangeStatus from './ArrangeStatus.vue'
import ArrangeToolbar from './ArrangeToolbar.vue'
import DragHandle from './DragHandle.vue'
import RowText from './RowText.vue'

/** Slots this part fills in RequirementsView. */
export const slots: Partial<Record<string, Component>> = {
  toolbar: ArrangeToolbar,
  handle: DragHandle,
  'row-text': RowText,
  status: ArrangeStatus,
}

/** Run once when the register is first shown. Nothing to register: the parts are plain slot components. */
export function install(): void {}
