// Editing the tag columns of the register (R10): + in the header (add), and each column's header menu
// (rename, move left or right, remove with confirmation). Tags and fields are in ../fields.
import type { Component } from 'vue'
import AddColumn from './AddColumn.vue'
import ColumnHeader from './ColumnHeader.vue'

/** Slots this part fills in RequirementsView (see ../README.md). */
export const slots: Partial<Record<string, Component>> = {
  'column-header': ColumnHeader,
  'header-end': AddColumn,
}

/** Run once when the register is first shown. Nothing to register: the parts are all slots. */
export function install(): void {}
