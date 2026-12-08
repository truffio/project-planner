<script setup lang="ts">
// File > Open project…: a plan folder by its path (typed, or chosen with Browse… in the system's
// folder dialog), or one of the recent projects. Opening switches the service to that folder; every
// open page then reloads on it.
import { computed, nextTick, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import type { RecentProject, WorkspaceInfo } from '@/stores/workspace'
import { projectDialog } from './project'

const ctx = useAppContext()
const open = computed(() => projectDialog.value === 'open')
const dialog = ref<HTMLElement | null>(null)
const input = ref<HTMLInputElement | null>(null)
const folder = ref('')
const info = ref<WorkspaceInfo | null>(null)
const error = ref('')
const busy = ref(false)

const recent = computed<RecentProject[]>(() => (info.value?.recent ?? []).filter((r) => r.folder !== info.value?.folder))

watch(open, async (isOpen) => {
  if (!isOpen) return
  folder.value = ''
  error.value = ''
  busy.value = false
  await nextTick()
  input.value?.focus()
  try {
    info.value = await ctx.workspace.info()
  } catch {
    info.value = null
  }
})

function close(): void {
  if (!busy.value) projectDialog.value = null
}
useEscape(open, close)

async function openFolder(path: string): Promise<void> {
  if (!path.trim()) {
    error.value = 'Give the folder of the plan (the one holding plan.yaml).'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const answer = await ctx.workspace.open(path.trim())
    if (answer.ok) {
      projectDialog.value = null
      ctx.projectChanged()
      return
    }
    error.value = answer.message
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
  busy.value = false
}

async function browse(): Promise<void> {
  busy.value = true
  try {
    const chosen = await ctx.workspace.pick('Open a project folder', folder.value || info.value?.folder || info.value?.suggested_parent)
    if (chosen) {
      folder.value = chosen
      busy.value = false
      await openFolder(chosen)
      return
    }
  } catch {
    // cancelled or not available: the typed path still works
  }
  busy.value = false
}
</script>

<template>
  <div v-if="open" class="backdrop" data-testid="open-project-backdrop" @mousedown.self="close">
    <form
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="open-project-title"
      data-testid="open-project-dialog"
      @keydown="trapTab(dialog, $event)"
      @submit.prevent="openFolder(folder)"
    >
      <h2 id="open-project-title">Open project</h2>
      <label class="field">
        <span class="label">Plan folder</span>
        <span class="row">
          <input
            ref="input"
            v-model="folder"
            type="text"
            class="input mono"
            placeholder="C:\Plans\House renovation"
            autocomplete="off"
            spellcheck="false"
            :disabled="busy"
            data-testid="open-project-folder"
          />
          <button v-if="info?.picker" type="button" class="secondary" :disabled="busy" data-testid="open-project-browse" @click="browse">Browse…</button>
        </span>
        <span class="hint">The folder that holds <code>plan.yaml</code>.</span>
      </label>

      <template v-if="recent.length">
        <h3>Recent</h3>
        <ul class="recent" data-testid="open-project-recent">
          <li v-for="r in recent" :key="r.folder">
            <button type="button" class="recent-item" :disabled="busy" :title="r.folder" @click="openFolder(r.folder)">
              <span class="name">{{ r.name }}</span>
              <span class="path">{{ r.folder }}</span>
            </button>
          </li>
        </ul>
      </template>

      <p v-if="error" class="error" role="alert" data-testid="open-project-error">{{ error }}</p>

      <div class="buttons">
        <span class="spacer" />
        <button type="button" :disabled="busy" data-testid="open-project-cancel" @click="close">Cancel</button>
        <button type="submit" class="primary" :disabled="busy" data-testid="open-project-confirm">Open</button>
      </div>
    </form>
  </div>
</template>

<style scoped src="./dialog.css"></style>
