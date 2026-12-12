<script setup lang="ts">
// "Work with AI" (the evergreen button in the menu bar, Help > Work with AI…): a short, static dialog on
// changing the plan by talking to an AI assistant. A first version; the owner will refine it.
// It closes with the ✕, the Close window button, a click outside it, or Escape (#235).
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '@/dialogs/shared/escape'
import { FORMAT_GUIDE_URL } from '@/states/empty/guide'

const ctx = useAppContext()
const open = ref(false)
const page = ref<HTMLElement | null>(null)
const copied = ref<string | null>(null)

const folder = computed(() => ctx.snapshot.folder.value)
const command = computed(() => (folder.value ? `cd "${folder.value}"\nclaude` : 'claude'))

const EXAMPLES = [
  'Read brief.md and draft the WBS, with an estimate for each task.',
  'Add a 3-day task "Paint the hall" after plastering, for Eve.',
  'Which tasks have no estimate or no one assigned?',
  'Move the start of the project to 3 May and tell me what changes.',
]

const off = ctx.commands.on('ai.guide', () => {
  open.value = true
})
onBeforeUnmount(off)

watch(open, (isOpen) => {
  if (isOpen) void nextTick(() => page.value?.focus())
  copied.value = null
})

function close(): void {
  open.value = false
}
useEscape(open, close)

async function copy(key: string, text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = key
  } catch {
    copied.value = null
  }
}

function openProject(): void {
  close()
  ctx.run('project.openDialog')
}
</script>

<template>
  <div v-if="open" class="backdrop" data-testid="ai-guide-backdrop" @mousedown.self="close">
    <section ref="page" class="dialog" role="dialog" aria-modal="true" aria-labelledby="ai-guide-title" tabindex="-1" data-testid="ai-guide">
      <header class="top">
        <h1 id="ai-guide-title">Work on your plan with an AI assistant</h1>
        <button type="button" class="x" aria-label="Close" data-testid="ai-guide-close" @click="close">✕</button>
      </header>
      <div class="body">
        <p class="lead">
          Your plan is a folder of text files. An AI assistant on your computer reads and changes them for you; this viewer shows every
          change as soon as a file is saved.
        </p>

        <ol class="steps">
          <li>
            <h2>Open a terminal in the project folder</h2>
            <template v-if="folder">
              <div class="code-row">
                <code class="code" data-testid="ai-guide-folder">{{ folder }}</code>
                <button type="button" class="copy" @click="copy('folder', folder)">{{ copied === 'folder' ? 'Copied' : 'Copy' }}</button>
              </div>
            </template>
            <p v-else class="muted">
              Open or create a project first:
              <button type="button" class="link" @click="openProject">File › Open project…</button>
            </p>
          </li>
          <li>
            <h2>Start your assistant there</h2>
            <p class="muted">For example Claude Code:</p>
            <div class="code-row">
              <code class="code pre" data-testid="ai-guide-command">{{ command }}</code>
              <button type="button" class="copy" @click="copy('command', command)">{{ copied === 'command' ? 'Copied' : 'Copy' }}</button>
            </div>
            <p class="muted small">
              It follows <code>AGENTS.md</code> in the folder (New project writes it) and the
              <a :href="FORMAT_GUIDE_URL" target="_blank" rel="noopener noreferrer">plan format guide</a>.
            </p>
          </li>
          <li>
            <h2>Say what you want, in plain words</h2>
            <ul class="examples">
              <li v-for="e in EXAMPLES" :key="e">“{{ e }}”</li>
            </ul>
          </li>
          <li>
            <h2>Check the result here</h2>
            <p class="muted">
              Values the assistant estimates are marked <strong class="proposed">proposed</strong> until you confirm them. Gaps and problems
              show in amber.
            </p>
          </li>
          <li>
            <h2>Keep what you accept</h2>
            <p class="muted"><code>git diff</code> shows exactly what changed; commit what you accept, or ask the assistant to undo the rest.</p>
          </li>
        </ol>
      </div>
      <footer class="foot">
        <button type="button" class="close" data-testid="ai-guide-close-window" @click="close">Close window</button>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.backdrop {
  position: fixed;
  inset: 0;
  z-index: 200;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--pp-scrim);
}
.dialog {
  display: flex;
  flex-direction: column;
  width: 640px;
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 48px);
  background: var(--pp-bg);
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  box-shadow: var(--pp-shadow-dialog);
}
.dialog:focus {
  outline: none;
}
.top {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 20px 16px 0 24px;
}
.body {
  min-height: 0;
  overflow: auto;
  padding: 0 24px 4px;
}
.foot {
  display: flex;
  justify-content: flex-end;
  padding: 12px 24px 16px;
  border-top: 1px solid var(--pp-hairline);
}
.close {
  height: 32px;
  padding: 0 16px;
  border: 1px solid var(--pp-accent);
  border-radius: var(--pp-radius-md);
  background: var(--pp-accent);
  color: var(--pp-on-accent);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.close:hover {
  border-color: var(--pp-accent-hover);
  background: var(--pp-accent-hover);
}
h1 {
  flex: 1;
  margin: 0;
  font-family: var(--pp-font-display);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 28px;
}
.x {
  flex: none;
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: var(--pp-radius-sm);
  background: none;
  color: var(--pp-muted);
  font-size: 16px;
  cursor: pointer;
}
.x:hover {
  background: var(--pp-hover);
  color: var(--pp-text);
}
.lead {
  margin: 8px 0 22px;
  font-size: 15px;
  line-height: 22px;
  color: var(--pp-muted);
}
.steps {
  margin: 0;
  padding: 0;
  list-style: none;
  counter-reset: step;
}
.steps > li {
  position: relative;
  padding: 0 0 22px 44px;
  counter-increment: step;
}
.steps > li::before {
  content: counter(step);
  position: absolute;
  left: 0;
  top: -2px;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--pp-accent-tint);
  color: var(--pp-accent);
  font-weight: 700;
  line-height: 28px;
  text-align: center;
}
h2 {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 600;
}
p {
  margin: 0 0 6px;
  line-height: 20px;
}
.muted {
  color: var(--pp-muted);
}
.small {
  font-size: var(--pp-text-label);
}
.code-row {
  display: flex;
  align-items: stretch;
  gap: 8px;
  margin: 4px 0 8px;
}
.code {
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border: 1px solid var(--pp-hairline);
  border-radius: var(--pp-radius-md);
  background: var(--pp-shade);
  font-family: var(--pp-font-mono);
  font-size: var(--pp-text-label);
  overflow-wrap: anywhere;
}
.code.pre {
  white-space: pre;
  overflow-x: auto;
}
code {
  font-family: var(--pp-font-mono);
  font-size: 0.92em;
}
.copy {
  flex: none;
  padding: 0 12px;
  border: 1px solid var(--pp-border);
  border-radius: var(--pp-radius-md);
  background: var(--pp-bg);
  font-size: var(--pp-text-label);
  cursor: pointer;
}
.copy:hover {
  background: var(--pp-hover);
}
.examples {
  margin: 4px 0 0;
  padding-left: 18px;
  color: var(--pp-text);
}
.examples li {
  margin-bottom: 4px;
}
.proposed {
  color: var(--pp-warn);
  font-weight: 600;
}
.link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--pp-accent);
  text-decoration: underline;
  cursor: pointer;
}
a {
  color: var(--pp-accent);
}
</style>
