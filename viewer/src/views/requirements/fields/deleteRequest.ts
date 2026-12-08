// Asking before a requirement or assumption is deleted (S8 wireframe state e, TO #190). Two ways in, one
// dialog: the details panel's footer and the toolbar's Delete (arrange/ calls `requestRequirementDelete`,
// which reaches `askDelete` through the hand-off registered in install()). The dialog lives in its own
// small Vue app on <body>, because the toolbar's Delete has no component of ours around it.
import { createApp, type App } from 'vue'
import type { EditsStore } from '@/stores/edits'
import DeleteDialog from './DeleteDialog.vue'
import { pendingDelete } from './deleteState'

let app: App | null = null
let host: HTMLElement | null = null

function ensureHost(): void {
  if (app && host?.isConnected) return
  app?.unmount()
  host?.remove()
  host = document.createElement('div')
  host.setAttribute('data-testid', 'register-delete-host')
  document.body.appendChild(host)
  app = createApp(DeleteDialog)
  app.mount(host)
}

/** Ask whether to delete these requirements or assumptions; nothing is sent until the owner confirms. */
export function askDelete(ids: string[], edits: EditsStore): void {
  if (ids.length === 0) return
  ensureHost()
  pendingDelete.value = { ids: [...ids], edits }
}

/** Remove the dialog's app (tests). */
export function disposeDeleteDialog(): void {
  pendingDelete.value = null
  app?.unmount()
  host?.remove()
  app = null
  host = null
}
