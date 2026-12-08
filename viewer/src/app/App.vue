<script setup lang="ts">
// The shell: header, menu bar, the current view, status bar, notices and the overlays that later
// tasks contribute (registry.ts). Which view is shown is the view store's business; a snapshot
// update never remounts it (no key on the snapshot), so scroll and local state survive.
import { computed, onBeforeUnmount, onMounted } from 'vue'
import BodyState from '@/components/shell/BodyState.vue'
import HeaderBar from '@/components/shell/HeaderBar.vue'
import MenuBar from '@/components/shell/MenuBar.vue'
import PlaceholderView from '@/components/shell/PlaceholderView.vue'
import StatusBar from '@/components/shell/StatusBar.vue'
import ToastHost from '@/components/shell/ToastHost.vue'
import { useAppContext } from './context'
import { registry as defaultRegistry, type Registry } from './registry'
import { installShortcuts } from './shortcuts'

const props = defineProps<{ registry?: Registry }>()
const ctx = useAppContext()
const { snapshot, view } = ctx
const reg = computed(() => props.registry ?? defaultRegistry)

type Body = { kind: 'start' | 'connecting' | 'unreachable' | 'building' | 'empty' | 'view' }

const body = computed<Body>(() => {
  if (snapshot.noProject.value) return { kind: 'start' }
  const snap = snapshot.snapshot.value
  if (!snap) return { kind: snapshot.loadError.value ? 'unreachable' : 'connecting' }
  if (snap.meta.state === 'empty') return { kind: 'empty' }
  if (!snapshot.hasPlan.value) return { kind: 'building' } // placeholder before the first build
  return { kind: 'view' }
})

const viewComponent = computed(() => reg.value.view(view.current.value) ?? PlaceholderView)

let uninstall: (() => void) | null = null
onMounted(() => {
  uninstall = installShortcuts(window, ctx)
})
onBeforeUnmount(() => uninstall?.())
</script>

<template>
  <div class="app" data-testid="app">
    <HeaderBar />
    <MenuBar>
      <template #end>
        <component :is="c" v-for="(c, i) in reg.menubar" :key="i" />
      </template>
    </MenuBar>
    <main class="body" data-testid="app-body" :data-view="view.current.value" :data-body="body.kind">
      <component :is="reg.startState" v-if="body.kind === 'start' && reg.startState" />
      <BodyState v-else-if="body.kind === 'start'" state="empty" title="No project open" text="Open or create a project from the File menu." />
      <BodyState v-else-if="body.kind === 'connecting'" state="connecting" title="Connecting…" text="Waiting for the service." />
      <BodyState
        v-else-if="body.kind === 'unreachable'"
        state="unreachable"
        title="The service is not reachable"
        :text="snapshot.loadError.value ?? ''"
      >
        <p class="hint">Trying again automatically.</p>
      </BodyState>
      <BodyState v-else-if="body.kind === 'building'" state="building" title="Recalculating…" text="The first results are being calculated." />
      <component :is="reg.emptyState" v-else-if="body.kind === 'empty' && reg.emptyState" />
      <BodyState v-else-if="body.kind === 'empty'" state="empty" title="No plan found in this folder">
        <p class="hint">Ask an agent to create a plan, or start from the example in the format guide.</p>
        <button type="button" class="guide" data-testid="open-format-guide" @click="ctx.run('help.formatGuide', undefined, 'The format guide')">
          Open format guide
        </button>
        <p class="hint small"><em>The viewer keeps watching: the plan appears as soon as files are added.</em></p>
      </BodyState>
      <component :is="viewComponent" v-else :view-id="view.current.value" />
    </main>
    <StatusBar />
    <ToastHost />
    <component :is="o" v-for="(o, i) in reg.overlays" :key="`overlay-${i}`" />
  </div>
</template>

<style scoped>
.app {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
}
.body {
  position: relative;
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}
.hint {
  margin: 0;
  color: var(--pp-muted);
}
.hint.small {
  font-size: 12px;
}
.guide {
  height: 28px;
  padding: 0 24px;
  border: 1px solid var(--pp-border);
  border-radius: 4px;
  background: var(--pp-bg);
  cursor: pointer;
}
</style>
