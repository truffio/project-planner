<script setup lang="ts">
// The foot of a requirement's details panel: Delete requirement… (assumptions too), which asks first.
import { useAppContext } from '@/app/context'
import type { PanelFooterProps } from '@/dialogs/details/fieldEditor'
import { askDelete } from './deleteRequest'

const props = defineProps<PanelFooterProps>()
const { edits } = useAppContext()
</script>

<template>
  <div class="foot" data-testid="details-footer">
    <button type="button" class="delete" data-testid="details-delete" @click="askDelete([props.id], edits)">Delete requirement…</button>
    <p class="hint">Saved to the requirements file when you leave a field.</p>
  </div>
</template>

<style scoped>
.foot {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--pp-hairline);
}
.delete {
  height: 28px;
  padding: 0 12px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
  color: inherit;
  font: inherit;
  cursor: pointer;
}
.delete:hover {
  background: var(--pp-hover);
}
.hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--pp-muted);
}
</style>
