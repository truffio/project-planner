<script setup lang="ts">
// Conflicts (409) of calendar or people edits: somebody else changed the item since the snapshot the
// edit was made from. Nothing was written; the next snapshot shows their version. What was typed is
// offered with Copy so it is not lost. The banner itself is shared by every editable view
// (components/shell/ConflictBanner.vue, S11).
import type { ConflictItemKind } from '@/contract/edit'
import ConflictBanner from '@/components/shell/ConflictBanner.vue'
import type { EditsStore } from '@/stores/edits'

defineProps<{ edits: EditsStore; kinds: ConflictItemKind[]; names?: Record<string, string> }>()
</script>

<template>
  <ConflictBanner :edits="edits" :kinds="kinds" :names="names" prefix="plan" />
</template>
