<script setup lang="ts">
// Brief notices, top right under the header (wireframe states-pc.svg: branch switch).
import { useAppContext } from '@/app/context'

const { toasts } = useAppContext()
</script>

<template>
  <div class="toasts" role="status" aria-live="polite" data-testid="toasts">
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
  box-shadow: 0 2px 8px rgb(0 0 0 / 15%);
  pointer-events: auto;
}
.close {
  border: 0;
  background: none;
  cursor: pointer;
  color: var(--pp-muted);
}
</style>
