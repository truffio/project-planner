<script setup lang="ts">
// The end of the register's status bar: "Saved hh:mm" and the last change (S8). Nothing marks new rows.
import { computed } from 'vue'
import { useAppContext } from '@/app/context'
import type { RegisterView } from '../context'
import { arrangeFor } from './controller'

const props = defineProps<{ view: RegisterView }>()
const ctl = arrangeFor(props.view, useAppContext())

const savedAt = computed(() => props.view.edits.lastSavedAt.value)
const savedText = computed(() => {
  const d = savedAt.value
  if (!d) return null
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
})
// The last change is only named while it is still the last thing saved (another part may have saved since).
const change = computed(() => {
  const last = ctl.lastChange.value
  return last && last.savedAt !== null && last.savedAt === savedAt.value ? last.text : null
})
</script>

<template>
  <template v-if="savedText">
    <span class="sep" aria-hidden="true">|</span>
    <span data-testid="register-saved">Saved {{ savedText }}</span>
  </template>
  <template v-if="change">
    <span class="sep" aria-hidden="true">|</span>
    <span data-testid="register-last-change">Last change: {{ change }}</span>
  </template>
</template>
