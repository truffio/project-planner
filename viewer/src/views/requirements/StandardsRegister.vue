<script setup lang="ts">
// The industry standards (#363): the register (EditableRegister) on the requirements of the
// standards, with the edit client that reads std_register as its register and sends
// register: "standards". A standard is added with View > Industry standards > Import standard…,
// as a title naming it with its rows below, tagged with its name in the Standard column.
import EditsScope from '@/app/EditsScope.vue'
import { useAppContext } from '@/app/context'
import EditableRegister from './EditableRegister.vue'

defineOptions({ inheritAttrs: false })
const { stdEdits } = useAppContext()
</script>

<template>
  <EditsScope :edits="stdEdits">
    <EditableRegister view-id="standards" />
  </EditsScope>
</template>
