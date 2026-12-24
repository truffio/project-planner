<script setup lang="ts">
// Gives the components inside it another edit client as `useAppContext().edits` (#359): the
// statement of work's (`ctx.sowEdits`) or the industry standards' (`ctx.stdEdits`, #363) in their
// views and in the details panel of one of their records, so
// the register view and its editing parts work on it unchanged.
import { provide } from 'vue'
import { APP_CONTEXT, useAppContext, type AppContext } from './context'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ edits: AppContext['edits'] }>()
const ctx = useAppContext()
provide(APP_CONTEXT, { ...ctx, edits: props.edits })
</script>

<template>
  <slot />
</template>
