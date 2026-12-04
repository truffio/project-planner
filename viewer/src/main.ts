import { createApp } from 'vue'
import App from '@/app/App.vue'
import { APP_CONTEXT, createAppContext } from '@/app/context'
import { viewFromUrl } from '@/app/views'
import '@/app/theme.css'

const ctx = createAppContext()
const urlView = viewFromUrl(window.location.search)
if (urlView) ctx.view.setView(urlView)
createApp(App).provide(APP_CONTEXT, ctx).mount('#app')
ctx.start()
