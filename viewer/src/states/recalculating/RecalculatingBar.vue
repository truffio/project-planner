<script setup lang="ts">
// "Recalculating" without blocking anything (S4: no blocking overlay, ever): a thin moving line under
// the menu bar while a build is under way, in step with the status chip ("↻ Recalculating…"). The
// previous results stay on screen and fully usable; the line takes no clicks. Before the first build
// the shell shows its own "Recalculating…" message in the body, and the line shows there too.
import { useAppContext } from '@/app/context'

const { snapshot } = useAppContext()
</script>

<template>
  <div v-if="snapshot.pending.value" class="bar" role="progressbar" aria-label="Recalculating" aria-busy="true" data-testid="recalculating-bar">
    <span class="run" />
  </div>
</template>

<style scoped>
.bar {
  position: fixed;
  z-index: 30;
  top: calc(var(--pp-header-height) + var(--pp-menubar-height));
  left: 0;
  right: 0;
  height: 3px;
  overflow: hidden;
  background: var(--pp-hairline);
  pointer-events: none;
}
.run {
  display: block;
  width: 30%;
  height: 100%;
  background: var(--pp-border);
  animation: slide 1.4s ease-in-out infinite;
}
@keyframes slide {
  from {
    transform: translateX(-100%);
  }
  to {
    transform: translateX(340%);
  }
}
@media (prefers-reduced-motion: reduce) {
  .run {
    width: 100%;
    animation: none;
  }
}
</style>
