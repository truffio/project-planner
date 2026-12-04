import { defineContribution } from '@/app/registry'
import DetailsPanel from './DetailsPanel.vue'
import './details' // brings the `details.open` / `details.close` command types

export default defineContribution({ overlays: [DetailsPanel] })
