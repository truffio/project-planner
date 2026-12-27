<script setup lang="ts">
// "Work with AI" (the evergreen button in the menu bar, Help > Work with AI…): a short, static dialog on
// changing the plan by talking to any AI assistant that can use MCP servers (screen S12, D56, D59, D60).
// It closes with the ✕, the Close window button, a click outside it, or Escape (#235).
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useAppContext } from '@/app/context'
import { useEscape } from '@/dialogs/shared/escape'
import { EXAMPLES, SETUP_COMMAND, setupLine } from './setup'

const ctx = useAppContext()
const open = ref(false)
const page = ref<HTMLElement | null>(null)
const copied = ref(false)

const folder = computed(() => ctx.snapshot.folder.value)
// Empty until the service has said how the planner is started here, so a wrong line is never copied.
const command = ref('')

async function loadCommand(): Promise<void> {
  try {
    const { mcp_command } = await ctx.workspace.info()
    command.value = mcp_command ? setupLine(mcp_command) : SETUP_COMMAND
  } catch {
    command.value = SETUP_COMMAND
  }
}

const off = ctx.commands.on('ai.guide', () => {
  open.value = true
})
onBeforeUnmount(off)

watch(open, (isOpen) => {
  if (isOpen) {
    void nextTick(() => page.value?.focus())
    void loadCommand()
  }
  copied.value = false
})

function close(): void {
  open.value = false
}
useEscape(open, close)

async function copy(): Promise<void> {
  try {
    await navigator.clipboard.writeText(command.value)
    copied.value = true
  } catch {
    copied.value = false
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
        <p class="lead">Tell the assistant what to build or change, in plain words. It works through the planner, and you see the result here.</p>

        <ol class="steps">
          <li>
            <h2>Give your assistant the planner</h2>
            <p class="muted">Any AI assistant that can use MCP servers can work on your plan. Add the planner to it once:</p>
            <p v-if="folder" class="muted small">
              Run it in this folder: <code data-testid="ai-guide-folder">{{ folder }}</code>
            </p>
            <p v-else class="muted">
              Open or create a project first:
              <button type="button" class="link" @click="openProject">File › Open project…</button>
            </p>
            <p class="muted small">For example, Claude Code:</p>
            <div class="code-row">
              <code class="code pre" data-testid="ai-guide-command">{{ command }}</code>
              <button type="button" class="copy" data-testid="ai-guide-copy" :disabled="!command" @click="copy">{{ copied ? 'Copied' : 'Copy' }}</button>
            </div>
            <p class="muted small">In another assistant, add an MCP server with the same command in its settings.</p>
          </li>
          <li>
            <h2>Say what you want</h2>
            <ul class="examples" data-testid="ai-guide-examples">
              <li v-for="e in EXAMPLES" :key="e">“{{ e }}”</li>
            </ul>
          </li>
          <li>
            <h2>Watch the plan change here</h2>
            <p class="muted">
              Changes appear as they are saved. What the assistant estimated itself is in <em class="proposed">italics</em>: it is proposed,
              not a fact. Values you state are yours.
            </p>
          </li>
          <li>
            <h2>Accept or correct</h2>
            <p class="muted">
              Correct any value by saying so. When the proposals look right, say “keep those”: they become confirmed. Before removing
              something other items depend on, the assistant asks you.
            </p>
            <p class="muted">There is no undo yet: to reverse a change, ask for the opposite change.</p>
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
  white-space: pre-wrap;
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
  font-style: italic;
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
