// Listens to File > Open project… and New project… and shows the matching dialog.
import { defineComponent, onBeforeUnmount } from 'vue'
import { useAppContext } from '@/app/context'
import { projectDialog } from './project'

export default defineComponent({
  name: 'ProjectCommands',
  setup() {
    const ctx = useAppContext()
    const offs = [
      ctx.commands.on('project.openDialog', () => (projectDialog.value = 'open')),
      ctx.commands.on('project.newDialog', () => (projectDialog.value = 'new')),
    ]
    onBeforeUnmount(() => offs.forEach((off) => off()))
    return () => null
  },
})
