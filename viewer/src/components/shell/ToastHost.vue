<script setup lang="ts">
// Brief notices, top right under the header (wireframe states-pc.svg: branch switch).
import { onBeforeUnmount, onMounted } from 'vue'
import { useAppContext } from '@/app/context'
import { useChanges } from './changeMarks'

const { toasts } = useAppContext()
const changes = useChanges()
const notice = changes?.notice

// The owner's next click clears the change marks (S11 element 1).
let stopClicks: (() => void) | null = null
onMounted(() => {
  stopClicks = changes?.watchClicks(document) ?? null
})
onBeforeUnmount(() => stopClicks?.())
</script>

<template>
  <div class="toasts" role="status" aria-live="polite" data-testid="toasts">
    <div v-if="notice" :key="notice.id" class="notice" data-testid="change-notice" :data-author="notice.author">
      <div class="body">
        <strong class="title" data-testid="change-notice-title">{{ notice.title }}</strong>
        <span class="text" data-testid="change-notice-text">{{ notice.text }}</span>
      </div>
      <button type="button" class="close" aria-label="Dismiss" data-testid="change-notice-close" @click="changes?.dismissNotice()">✕</button>
    </div>
    <div v-for="t in toasts.toasts" :key="t.id" class="toast" :class="`toast-${t.kind}`" data-testid="toast">
      <span>{{ t.text }}</span>
      <button type="button" class="close" aria-label="Dismiss" @click="toasts.dismiss(t.id)">✕</button>
    </div>
  </div>
</template>

<style scoped>
.toasts {
  position: fixed;
  top: calc(var(--pp-header-height) + 8px);
  right: 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  z-index: 1000;
  pointer-events: none;
}
.toast {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 36px;
  padding: 0 8px 0 16px;
  background: var(--pp-bg);
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  box-shadow: var(--pp-shadow-popover);
  pointer-events: auto;
}
.notice {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 320px;
  max-width: 420px;
  padding: 10px 8px 10px 14px;
  background: var(--pp-bg);
  border: 1.5px solid var(--pp-text);
  border-radius: 6px;
  box-shadow: var(--pp-shadow-popover);
  pointer-events: auto;
}
.notice .body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1;
}
.notice .text {
  color: var(--pp-muted);
  font-size: var(--pp-text-label);
}
.close {
  border: 0;
  background: none;
  cursor: pointer;
  color: var(--pp-muted);
}
</style>
