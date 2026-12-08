import { defineContribution } from '@/app/registry'
import NewProjectDialog from './NewProjectDialog.vue'
import OpenProjectDialog from './OpenProjectDialog.vue'
import ProjectCommands from './ProjectCommands'

export default defineContribution({ overlays: [ProjectCommands, OpenProjectDialog, NewProjectDialog] })
