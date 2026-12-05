import type { Component } from 'vue'

/** Slots this part fills in RequirementsView (see ../README.md). Filled by its task. */
export const slots: Partial<Record<string, Component>> = {}

/** Run once when the register is first shown. */
export function install(): void {}
