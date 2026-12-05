import { defineContribution } from '@/app/registry'
import EditableRegister from './EditableRegister.vue'
import { installParts } from './parts'

installParts()

export default defineContribution({ views: { requirements: EditableRegister } })
