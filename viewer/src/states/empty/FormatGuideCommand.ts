// Renderless: answers the Help ▸ Plan format guide… command by opening the guide.
import { defineComponent, onBeforeUnmount } from 'vue'
import { useAppContext } from '@/app/context'
import { openFormatGuide } from './guide'

export default defineComponent({
  name: 'FormatGuideCommand',
  setup() {
    const off = useAppContext().commands.on('help.formatGuide', openFormatGuide)
    onBeforeUnmount(off)
    return () => null
  },
})
