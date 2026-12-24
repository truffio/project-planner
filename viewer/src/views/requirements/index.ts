import { defineContribution } from '@/app/registry'
import EditableRegister from './EditableRegister.vue'
import SowRegister from './SowRegister.vue'
import StandardsRegister from './StandardsRegister.vue'
import { installParts } from './parts'

installParts()

// The statement of work (#359) is the same register on the SOW items.
export default defineContribution({ views: { requirements: EditableRegister, sow: SowRegister, standards: StandardsRegister } })
