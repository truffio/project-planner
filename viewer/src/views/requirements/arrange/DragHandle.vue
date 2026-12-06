<script setup lang="ts">
// The drag handle ⋮⋮ of a row. Press and move to drag the row (with the rows nested under it, or the
// whole selection when the row is selected); the toolbar draws the drop indicator.
import { useAppContext } from '@/app/context'
import type { RegisterView } from '../context'
import type { RegisterLine } from '../model'
import { arrangeFor, HANDLE_GLYPH_PX } from './controller'

const props = defineProps<{ line: RegisterLine; view: RegisterView }>()
const ctl = arrangeFor(props.view, useAppContext())

function onPointerDown(event: PointerEvent): void {
  ctl.gridEl.value = (event.currentTarget as HTMLElement).closest<HTMLElement>('[data-testid="register-grid"]')
  ctl.startDrag(props.line, event)
}
</script>

<template>
  <span
    class="drag-handle"
    role="button"
    tabindex="-1"
    :aria-label="`Drag to move ${line.record?.id ?? line.row.text ?? 'row'}`"
    :style="{ fontSize: HANDLE_GLYPH_PX + 'px' }"
    data-testid="register-handle"
    @pointerdown="onPointerDown"
  >⋮⋮</span>
</template>

<style scoped>
.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 24px;
  font-weight: 700;
  line-height: 1;
  color: var(--pp-muted);
  cursor: grab;
  user-select: none;
  touch-action: none;
}
.drag-handle:hover {
  color: var(--pp-text);
}
</style>
