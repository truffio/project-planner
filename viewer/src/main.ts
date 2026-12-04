import { createApp } from 'vue'
import App from '@/app/App.vue'
import { APP_CONTEXT, createAppContext } from '@/app/context'
import '@/app/theme.css'

const ctx = createAppContext()
createApp(App).provide(APP_CONTEXT, ctx).mount('#app')
ctx.start()
