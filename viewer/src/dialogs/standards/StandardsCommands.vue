<script setup lang="ts">
// Listens to View > Industry standards > Import standard… (the browser's file dialog, then the
// file is added as one edit) and Save standard… (the Save standard dialog).
import { onBeforeUnmount, ref } from 'vue'
import { useAppContext } from '@/app/context'
import { importFile, saveDialogOpen, STANDARD_FILE_TYPES } from './standards'

const ctx = useAppContext()
const input = ref<HTMLInputElement | null>(null)

const offs = [
  ctx.commands.on('standards.import', () => {
    if (!input.value) return
    input.value.value = ''
    input.value.click()
  }),
  ctx.commands.on('standards.save', () => (saveDialogOpen.value = true)),
]
onBeforeUnmount(() => offs.forEach((off) => off()))

async function chosen(): Promise<void> {
  const file = input.value?.files?.[0]
  if (file) await importFile(ctx, file)
}
</script>

<template>
  <input
    ref="input"
    type="file"
    class="hidden"
    :accept="STANDARD_FILE_TYPES"
    aria-hidden="true"
    tabindex="-1"
    data-testid="standards-import-input"
    @change="chosen"
  />
</template>

<style scoped>
.hidden {
  display: none;
}
</style>
