import { defineContribution } from '@/app/registry'
import EmptyFolder from './EmptyFolder.vue'
import FormatGuideCommand from './FormatGuideCommand'

export default defineContribution({ states: { empty: EmptyFolder }, overlays: [FormatGuideCommand] })
