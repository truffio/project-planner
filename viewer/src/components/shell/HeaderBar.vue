<script setup lang="ts">
// The header (S1): project name (opens Project info), folder, branch chip and status chip.
import { computed, ref } from 'vue'
import { useAppContext } from '@/app/context'
import StatusChip from './StatusChip.vue'

const ctx = useAppContext()
const { snapshot } = ctx
const nameButton = ref<HTMLElement | null>(null)

const project = computed(() => snapshot.snapshot.value?.project ?? null)
const folder = computed(() => snapshot.folder.value)
const hasSnapshot = computed(() => snapshot.snapshot.value !== null)

function openProjectInfo(): void {
  ctx.run('projectInfo.open', { anchor: nameButton.value }, 'Project info')
}
</script>

<template>
  <header class="header" data-testid="header">
    <div class="title">
      <button
        v-if="project"
        ref="nameButton"
        type="button"
        class="project-name"
        data-testid="project-name"
        title="Project info"
        @click="openProjectInfo"
      >
        {{ project.name }} <span aria-hidden="true">ⓘ</span>
      </button>
      <span v-else class="project-name plain" data-testid="project-name">{{ folder ?? 'Project planner' }}</span>
      <span v-if="project" class="folder" data-testid="folder">{{ folder }}</span>
    </div>
    <span v-if="hasSnapshot" class="chip branch" :class="{ none: !snapshot.branch.value }" data-testid="branch-chip">
      {{ snapshot.branch.value ? `Branch: ${snapshot.branch.value}` : 'No Git branch' }}
    </span>
    <StatusChip />
  </header>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  gap: 10px;
  height: var(--pp-header-height);
  padding: 0 20px;
  background: var(--pp-chrome);
  border-bottom: 1px solid var(--pp-border);
  flex: none;
}
.title {
  display: flex;
  flex-direction: column;
  justify-content: center;
  margin-right: 30px;
  min-width: 0;
}
.project-name {
  font-size: 16px;
  font-weight: 700;
  text-align: left;
  padding: 0;
  border: 0;
  background: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
button.project-name {
  cursor: pointer;
}
.folder {
  font-size: 11px;
  color: var(--pp-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.chip {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 12px;
  border: 1px solid var(--pp-border);
  border-radius: 12px;
  background: var(--pp-bg);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.chip.none {
  font-weight: 400;
  color: var(--pp-muted);
}
</style>
