<script setup lang="ts">
// View > Industry standards > Save standard… (#363): which standard to save (the values of the
// Standard column), then the browser's save dialog with the standard's name as the file name. Only
// that standard's rows and requirements go in the file; it imports again with Import standard….
import { computed, nextTick, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import { standardNames } from '@/stores/standards'
import { saveDialogOpen, saveText } from './standards'

const ctx = useAppContext()
const dialog = ref<HTMLElement | null>(null)
const choice = ref('')
const error = ref('')
const busy = ref(false)

const names = computed(() => standardNames(ctx.snapshot.snapshot.value?.std_register))

watch(saveDialogOpen, async (isOpen) => {
  if (!isOpen) return
  choice.value = names.value[0] ?? ''
  error.value = ''
  busy.value = false
  await nextTick()
  dialog.value?.querySelector<HTMLInputElement>('input:checked, button.primary')?.focus()
})

function close(): void {
  if (!busy.value) saveDialogOpen.value = false
}
useEscape(saveDialogOpen, close)

async function save(): Promise<void> {
  if (!choice.value) return
  busy.value = true
  error.value = ''
  try {
    const file = await ctx.standards.exportStandard(choice.value)
    if (!file.ok) {
      error.value = file.message
      busy.value = false
      return
    }
    const saved = await saveText(file.fileName, file.text)
    busy.value = false
    if (!saved) return // the save dialog was cancelled: choose again or cancel
    saveDialogOpen.value = false
    ctx.toasts.push(`Saved the standard “${choice.value}”.`)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
    busy.value = false
  }
}
</script>

<template>
  <div v-if="saveDialogOpen" class="backdrop" data-testid="save-standard-backdrop" @mousedown.self="close">
    <form
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="save-standard-title"
      data-testid="save-standard-dialog"
      @keydown="trapTab(dialog, $event)"
      @submit.prevent="save"
    >
      <h2 id="save-standard-title">Save standard</h2>
      <template v-if="names.length">
        <p class="note">Choose the standard to save. Its rows and requirements are saved to a file that can be imported again.</p>
        <fieldset class="choices" data-testid="save-standard-choices">
          <legend class="label">Standard</legend>
          <label v-for="name in names" :key="name" class="choice">
            <input v-model="choice" type="radio" name="standard" :value="name" :disabled="busy" />
            <span>{{ name }}</span>
          </label>
        </fieldset>
      </template>
      <p v-else class="note" data-testid="save-standard-none">
        There is no standard to save yet. Import one with View › Industry standards › Import standard…
      </p>

      <p v-if="error" class="error" role="alert" data-testid="save-standard-error">{{ error }}</p>

      <div class="buttons">
        <span class="spacer" />
        <button type="button" :disabled="busy" data-testid="save-standard-cancel" @click="close">Cancel</button>
        <button v-if="names.length" type="submit" class="primary" :disabled="busy || !choice" data-testid="save-standard-confirm">Save…</button>
      </div>
    </form>
  </div>
</template>

<style scoped src="../project/dialog.css"></style>
<style scoped>
.choices {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 260px;
  overflow: auto;
  margin: 0;
  padding: 0;
  border: 0;
}
.choices legend {
  margin-bottom: 4px;
}
.choice {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 30px;
  padding: 0 8px;
  border-radius: var(--pp-radius-sm);
  cursor: pointer;
}
.choice:hover {
  background: var(--pp-hover);
}
</style>
