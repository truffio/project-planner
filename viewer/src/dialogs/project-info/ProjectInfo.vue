<script setup lang="ts">
// Project info (S5, wireframe project-info-pc.svg): the settings behind the results, read-only. A
// setting that took its default is marked; the file to edit is named. Opens from Project ▸ Project
// info… or by clicking the project name (`projectInfo.open`).
import { computed, onBeforeUnmount, ref } from 'vue'
import { useAppContext } from '@/app/context'
import AnchoredPopover from '../shared/AnchoredPopover.vue'
import { filesToEdit, locationLines, resultLines, settingLines } from './projectInfo'

const { commands, snapshot } = useAppContext()

const open = ref(false)
const anchor = ref<HTMLElement | null>(null)

const off = commands.on('projectInfo.open', (payload) => {
  const next = payload?.anchor ?? null
  if (open.value && next !== null && next === anchor.value) {
    open.value = false // the project name toggles it
    return
  }
  anchor.value = next
  open.value = true
})
onBeforeUnmount(off)

const snap = computed(() => snapshot.snapshot.value)
const project = computed(() => snap.value?.project ?? null)
const settings = computed(() => (project.value ? settingLines(project.value) : []))
const location = computed(() => (snap.value ? locationLines(snap.value) : []))
const results = computed(() => (snap.value ? resultLines(snap.value) : []))
const files = computed(() => (project.value ? filesToEdit(project.value) : []))

defineExpose({ open })
</script>

<template>
  <AnchoredPopover :open="open" :anchor="anchor" title="Project info" :width="480" below-menu-bar testid="project-info" @close="open = false">
    <p v-if="!project" class="none" data-testid="project-info-none">There is no project yet: no plan has been calculated.</p>
    <dl v-else class="info" data-testid="project-info-list">
      <template v-for="line in settings" :key="line.id">
        <dt>{{ line.label }}</dt>
        <dd :data-testid="`info-${line.id}`" :data-default="line.isDefault">
          <span v-for="(v, i) in line.values" :key="i" class="value">
            {{ v }}<span v-if="i === 0 && line.isDefault" class="mark" title="Not set in the files: the default is used.">default</span>
          </span>
          <span v-if="line.note" class="note">{{ line.note }}</span>
        </dd>
      </template>
      <template v-for="line in location" :key="line.id">
        <dt>{{ line.label }}</dt>
        <dd :data-testid="`info-${line.id}`">
          <span v-for="(v, i) in line.values" :key="i" class="value">{{ v }}</span>
        </dd>
      </template>
    </dl>
    <template v-if="project && results.length">
      <h3>Results so far</h3>
      <dl class="info" data-testid="project-info-results">
        <template v-for="line in results" :key="line.id">
          <dt>{{ line.label }}</dt>
          <dd :data-testid="`info-${line.id}`" :data-incomplete="line.incomplete">
            <span v-for="(v, i) in line.values" :key="i" class="value">
              {{ v }}<span v-if="i === 0 && line.incomplete" class="mark">incomplete</span>
            </span>
            <span v-if="line.note" class="note">{{ line.note }}</span>
          </dd>
        </template>
      </dl>
    </template>
    <template v-if="project" #footer>
      <span data-testid="info-edit-note">Read-only — edit {{ files.join(' / ') }} to change.</span>
    </template>
  </AnchoredPopover>
</template>

<style scoped>
.none {
  margin: 8px 0;
  color: var(--pp-muted);
}
.info {
  display: grid;
  grid-template-columns: 160px 1fr;
  row-gap: 6px;
  margin: 4px 0 8px;
}
dt {
  color: var(--pp-muted);
}
dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
.value {
  display: block;
}
.mark {
  display: inline-block;
  margin-left: 8px;
  padding: 0 6px;
  border: 1px solid var(--pp-border);
  border-radius: 8px;
  font-size: 11px;
  color: var(--pp-muted);
}
.note {
  display: block;
  font-size: 12px;
  color: var(--pp-muted);
}
h3 {
  margin: 12px 0 4px;
  padding-top: 8px;
  border-top: 1px solid var(--pp-hairline);
  font-size: 11px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--pp-muted);
}
</style>
