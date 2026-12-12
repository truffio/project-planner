import { createApp } from 'vue'
import App from '@/app/App.vue'
import { APP_CONTEXT, createAppContext } from '@/app/context'
import { viewFromUrl } from '@/app/views'
// Fonts are bundled so the viewer looks the same offline (#229).
import '@fontsource-variable/inter'
import '@fontsource-variable/inter-tight'
import '@fontsource-variable/jetbrains-mono'
import '@/app/theme.css'

const ctx = createAppContext()
const urlView = viewFromUrl(window.location.search)
if (urlView) ctx.view.setView(urlView)
createApp(App).provide(APP_CONTEXT, ctx).mount('#app')
ctx.start()
