<script setup lang="ts">
// Wires the editing parts into the read-only register (RequirementsView).
// Each part lives in its own folder and exports `slots` (slot name -> component)
// and an optional `install()` run once: arrange/ (R09), fields/ and columns/ (R10).
// The view only renders slots when the page can edit (see README.md).
import RequirementsView from './RequirementsView.vue'
import { parts } from './parts'

const slotEntries = parts.flatMap((p) => Object.entries(p.slots))
</script>

<template>
  <RequirementsView>
    <template v-for="[name, comp] in slotEntries" :key="name" #[name]="props">
      <component :is="comp" v-bind="props" />
    </template>
  </RequirementsView>
</template>
