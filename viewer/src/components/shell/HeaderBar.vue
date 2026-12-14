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
// Without Git there is no branch to show (#263); changes are saved straight to the files.
const inGit = computed(() => project.value?.in_git !== false)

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
      <span
        v-if="project"
        class="folder"
        data-testid="folder"
        :title="inGit ? undefined : 'Not in Git: changes are saved straight to the files and cannot be undone there.'"
        >{{ folder }}</span
      >
    </div>
    <span v-if="hasSnapshot && inGit" class="chip branch" :class="{ none: !snapshot.branch.value }" data-testid="branch-chip">
      {{ snapshot.branch.value ? `Branch: ${snapshot.branch.value}` : 'No Git branch' }}
    </span>
    <StatusChip />
  </header>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  gap: 8px;
  height: var(--pp-header-height);
  padding: 0 20px;
  background: var(--pp-bg);
  border-bottom: 1px solid var(--pp-hairline);
  flex: none;
}
.title {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-right: auto;
  min-width: 0;
}
.project-name {
  font-family: var(--pp-font-display);
  font-size: var(--pp-text-title);
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 22px;
  text-align: left;
  padding: 0;
  border: 0;
  background: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.project-name span {
  font-family: var(--pp-font);
  font-size: 13px;
  font-weight: 400;
  color: var(--pp-muted);
}
button.project-name {
  cursor: pointer;
}
button.project-name:hover span {
  color: var(--pp-accent);
}
.folder {
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  color: var(--pp-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--pp-hairline);
  border-radius: 13px;
  background: var(--pp-bg);
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  white-space: nowrap;
}
.chip.branch::before {
  content: '';
  width: 6px;
  height: 6px;
  border: 1.5px solid var(--pp-muted);
  border-radius: 50%;
}
.chip.none {
  font-family: var(--pp-font);
  color: var(--pp-muted);
}
.chip.none::before {
  display: none;
}
</style>
