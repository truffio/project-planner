<script setup lang="ts">
// The empty-folder state (S4, wireframe states-pc.svg): "No plan found in this folder" with a link to
// the format guide. The shell swaps it for the plan as soon as a snapshot with a plan arrives, so
// nothing here polls or reloads.
import { useAppContext } from '@/app/context'
import { FORMAT_GUIDE_URL } from './guide'

const { snapshot } = useAppContext()
</script>

<template>
  <section class="empty" data-testid="empty-folder" data-state="empty">
    <h2>No plan found in this folder</h2>
    <p v-if="snapshot.folder.value" class="folder" data-testid="empty-folder-path">{{ snapshot.folder.value }}</p>
    <p>Ask an agent to create a plan, or start from the example in the format guide.</p>
    <a class="guide" :href="FORMAT_GUIDE_URL" target="_blank" rel="noopener noreferrer" data-testid="open-format-guide">Open format guide</a>
    <p class="watching" data-testid="empty-folder-watching">
      <em>The viewer keeps watching: the plan appears as soon as files are added.</em>
    </p>
  </section>
</template>

<style scoped>
.empty {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  text-align: center;
}
h2 {
  margin: 0;
  font-size: 16px;
}
p {
  margin: 0;
  color: var(--pp-muted);
}
.folder {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}
.guide {
  display: inline-flex;
  align-items: center;
  height: 28px;
  padding: 0 24px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
  color: var(--pp-text);
  text-decoration: none;
}
.guide:hover {
  background: var(--pp-hover);
}
.watching {
  font-size: 12px;
}
</style>
