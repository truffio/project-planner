<script setup lang="ts">
// The statement of work (#359): the register (EditableRegister) on the SOW items, with the edit
// client that reads sow_register as its register and sends register: "sow".
import EditsScope from '@/app/EditsScope.vue'
import { useAppContext } from '@/app/context'
import EditableRegister from './EditableRegister.vue'

defineOptions({ inheritAttrs: false })
const { sowEdits } = useAppContext()
</script>

<template>
  <EditsScope :edits="sowEdits">
    <EditableRegister view-id="sow" />
  </EditsScope>
</template>
