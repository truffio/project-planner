import { defineContribution } from '@/app/registry'
import SaveStandardDialog from './SaveStandardDialog.vue'
import StandardsCommands from './StandardsCommands.vue'

export default defineContribution({ overlays: [StandardsCommands, SaveStandardDialog] })
