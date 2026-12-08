<script setup lang="ts">
// The start screen: no project is open (`planner view` outside a plan folder). Open a project, create
// one, or pick a recent one; the "Work with AI" page explains the AI-first way of working.
import { onMounted, ref } from 'vue'
import { useAppContext } from '@/app/context'
import type { RecentProject } from '@/stores/workspace'

const ctx = useAppContext()
const recent = ref<RecentProject[]>([])
const error = ref('')
const busy = ref(false)

onMounted(async () => {
  try {
    recent.value = (await ctx.workspace.info()).recent
  } catch {
    recent.value = []
  }
})

async function openRecent(folder: string): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    const answer = await ctx.workspace.open(folder)
    if (answer.ok) {
      ctx.projectChanged()
      return
    }
    error.value = answer.message
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
  busy.value = false
}
</script>

<template>
  <div class="start" data-testid="start-screen">
    <div class="card">
      <h1>Project planner</h1>
      <p class="lead">Open a plan folder, or start a new project from scratch.</p>
      <div class="actions">
        <button type="button" class="primary" data-testid="start-open" @click="ctx.run('project.openDialog')">Open project…</button>
        <button type="button" data-testid="start-new" @click="ctx.run('project.newDialog')">New project…</button>
      </div>

      <template v-if="recent.length">
        <h2>Recent projects</h2>
        <ul class="recent" data-testid="start-recent">
          <li v-for="r in recent" :key="r.folder">
            <button type="button" class="recent-item" :disabled="busy" :title="r.folder" @click="openRecent(r.folder)">
              <span class="name">{{ r.name }}</span>
              <span class="path">{{ r.folder }}</span>
            </button>
          </li>
        </ul>
      </template>
      <p v-if="error" class="error" role="alert" data-testid="start-error">{{ error }}</p>

      <p class="ai">
        New here? Plans are written with an AI assistant:
        <button type="button" class="link" data-testid="start-ai-guide" @click="ctx.run('ai.guide')">see how to work with AI</button>.
      </p>
    </div>
  </div>
</template>

<style scoped>
.start {
  display: flex;
  justify-content: center;
  height: 100%;
  overflow: auto;
  background: var(--pp-shade);
}
.card {
  align-self: flex-start;
  width: 560px;
  max-width: calc(100% - 32px);
  margin: 64px 0 32px;
  padding: 32px 36px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: 0 1px 3px rgb(23 32 28 / 6%);
}
h1 {
  margin: 0;
  font-family: var(--pp-font-display);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.lead {
  margin: 6px 0 20px;
  font-size: 14px;
  color: var(--pp-muted);
}
.actions {
  display: flex;
  gap: 10px;
}
.actions button {
  height: 36px;
  padding: 0 18px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-md);
  background: var(--pp-bg);
  font-weight: 500;
  cursor: pointer;
}
.actions button:hover {
  background: var(--pp-hover);
}
.actions button.primary {
  border-color: var(--pp-accent);
  background: var(--pp-accent);
  color: var(--pp-on-accent);
  font-weight: 600;
}
.actions button.primary:hover {
  background: var(--pp-accent-hover);
}
h2 {
  margin: 28px 0 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--pp-muted);
}
.recent {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.recent-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  text-align: left;
  cursor: pointer;
}
.recent-item:hover:not(:disabled) {
  background: var(--pp-hover);
}
.name {
  font-weight: 600;
}
.path {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--pp-font-mono);
  font-size: 11px;
  color: var(--pp-muted);
}
.error {
  margin: 12px 0 0;
  padding: 8px 10px;
  border-radius: var(--pp-radius-md);
  background: var(--pp-warn-tint);
  color: var(--pp-warn);
}
.ai {
  margin: 28px 0 0;
  padding-top: 16px;
  border-top: 1px solid var(--pp-hairline);
  color: var(--pp-muted);
}
.link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--pp-accent);
  font-weight: 600;
  text-decoration: underline;
  cursor: pointer;
}
</style>
