<script setup lang="ts">
// A centred message in place of a view: connecting, service unreachable, first build, empty folder.
defineProps<{ title: string; text?: string; state: string }>()
</script>

<template>
  <section class="body-state" data-testid="body-state" :data-state="state">
    <h2>{{ title }}</h2>
    <p v-if="text">{{ text }}</p>
    <slot />
  </section>
</template>

<style scoped>
.body-state {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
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
</style>
