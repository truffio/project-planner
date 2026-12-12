<script setup lang="ts">
// File > New project…: a plan from scratch. The service writes plan.yaml (format, project ID, name,
// start), AGENTS.md (the instructions an AI assistant reads in the folder) and, when ticked, starts a
// Git repository; then it opens the new project. It never writes into a folder that holds files.
import { computed, nextTick, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '@/dialogs/shared/escape'
import { trapTab } from '@/dialogs/shared/focusTrap'
import type { WorkspaceInfo } from '@/stores/workspace'
import { folderNameFrom, isValidProjectId, joinPath, nextMonday, projectDialog, proposeProjectId } from './project'

const ctx = useAppContext()
const open = computed(() => projectDialog.value === 'new')
const dialog = ref<HTMLElement | null>(null)
const nameInput = ref<HTMLInputElement | null>(null)

const info = ref<WorkspaceInfo | null>(null)
const name = ref('')
const location = ref('')
const folderName = ref('')
const folderNameEdited = ref(false)
const projectId = ref('')
const start = ref('')
const git = ref(true)
const error = ref('')
const busy = ref(false)

const proposedId = computed(() => proposeProjectId(name.value))
const effectiveId = computed(() => projectId.value.trim() || proposedId.value)
const target = computed(() => joinPath(location.value.trim(), folderName.value.trim(), info.value?.separator ?? '/'))

watch(name, (value) => {
  if (!folderNameEdited.value) folderName.value = folderNameFrom(value)
})

watch(open, async (isOpen) => {
  if (!isOpen) return
  name.value = ''
  folderName.value = ''
  folderNameEdited.value = false
  projectId.value = ''
  start.value = nextMonday(new Date())
  error.value = ''
  busy.value = false
  await nextTick()
  nameInput.value?.focus()
  try {
    info.value = await ctx.workspace.info()
    location.value = info.value.suggested_parent
    git.value = info.value.git
  } catch {
    info.value = null
  }
})

function close(): void {
  if (!busy.value) projectDialog.value = null
}
useEscape(open, close)

function problem(): string {
  if (!name.value.trim()) return 'Give the project a name.'
  if (!location.value.trim()) return 'Choose where the project folder goes.'
  if (!folderName.value.trim()) return 'Give the project folder a name.'
  if (projectId.value.trim() && !isValidProjectId(projectId.value.trim()))
    return 'The project ID uses capital letters, digits and hyphens, and starts with a letter (for example RENO).'
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start.value)) return 'Give the start date.'
  return ''
}

async function create(): Promise<void> {
  error.value = problem()
  if (error.value) return
  busy.value = true
  try {
    const answer = await ctx.workspace.create({
      folder: target.value,
      name: name.value.trim(),
      id: effectiveId.value,
      start: start.value,
      git: git.value && (info.value?.git ?? false),
    })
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
    const chosen = await ctx.workspace.pick('Where should the project folder go?', location.value || undefined)
    if (chosen) location.value = chosen
  } catch {
    // cancelled or not available: the typed path still works
  }
  busy.value = false
}
</script>

<template>
  <div v-if="open" class="backdrop" data-testid="new-project-backdrop" @mousedown.self="close">
    <form
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="new-project-title"
      data-testid="new-project-dialog"
      @keydown="trapTab(dialog, $event)"
      @submit.prevent="create"
    >
      <h2 id="new-project-title">New project</h2>

      <label class="field">
        <span class="label">Project name</span>
        <input ref="nameInput" v-model="name" type="text" class="input" placeholder="House renovation" autocomplete="off" :disabled="busy" data-testid="new-project-name" />
      </label>

      <div class="pair">
        <label class="field">
          <span class="label">Project ID</span>
          <input
            v-model="projectId"
            type="text"
            class="input mono"
            :placeholder="proposedId"
            autocomplete="off"
            spellcheck="false"
            :disabled="busy"
            data-testid="new-project-id"
            @input="projectId = projectId.toUpperCase()"
          />
        </label>
        <label class="field">
          <span class="label">Start</span>
          <input v-model="start" type="date" class="input" :disabled="busy" data-testid="new-project-start" />
        </label>
      </div>

      <label class="field">
        <span class="label">Location</span>
        <span class="row">
          <input v-model="location" type="text" class="input mono" autocomplete="off" spellcheck="false" :disabled="busy" data-testid="new-project-location" />
          <button v-if="info?.picker" type="button" class="secondary" :disabled="busy" data-testid="new-project-browse" @click="browse">Browse…</button>
        </span>
      </label>

      <label class="field">
        <span class="label">Folder name</span>
        <input
          v-model="folderName"
          type="text"
          class="input mono"
          autocomplete="off"
          spellcheck="false"
          :disabled="busy"
          data-testid="new-project-folder-name"
          @input="folderNameEdited = true"
        />
        <span class="hint mono" data-testid="new-project-target">{{ target }}</span>
      </label>

      <label v-if="info?.git" class="check">
        <input v-model="git" type="checkbox" :disabled="busy" data-testid="new-project-git" />
        <span>Start a Git repository (every change can then be reviewed as a diff)</span>
      </label>

      <p class="note">Creates <code>plan.yaml</code> and <code>AGENTS.md</code>, the instructions an AI assistant follows in this folder.</p>

      <p v-if="error" class="error" role="alert" data-testid="new-project-error">{{ error }}</p>

      <div class="buttons">
        <span class="spacer" />
        <button type="button" :disabled="busy" data-testid="new-project-cancel" @click="close">Cancel</button>
        <button type="submit" class="primary" :disabled="busy" data-testid="new-project-confirm">Create</button>
      </div>
    </form>
  </div>
</template>

<style scoped src="./dialog.css"></style>
